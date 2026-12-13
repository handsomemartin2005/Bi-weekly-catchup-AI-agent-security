import copy,json,time
from types import SimpleNamespace
from uuid import uuid4

from agent_privacy.broker.reconstruction import Reconstructor
from agent_privacy.runtime.support import wire
from agent_privacy.sandbox.evaluation import context_fingerprint
from agent_privacy.workflow.engine import WorkflowEngine
from agent_privacy.workflow.kernel import task_for,synthetic_fixture,MockEnvironment,agent_state,agent_decision
from agent_privacy.workflow.projection import public_frame
from tests.runtime_helpers import ROOT


def replay_case(path,domain='commerce',*,agent_mode='mock-deterministic-v1'):
    engine=WorkflowEngine(ROOT,work_dir=path,overrides={'agent':{'abstention_probability':0.0}})
    mission=uuid4();task=task_for(domain,agent_mode=agent_mode);fixture=synthetic_fixture(domain);env=MockEnvironment(fixture)
    state,decision=agent_decision(task,agent_state(0),engine.representation_specs,engine.runtime['agent'])
    call='initial';raw=env.invoke(decision['tool_name'],decision['arguments'],call);state['step_index']+=1
    spec=engine._specs(mission)[decision['tool_name']];captured=engine.capture.capture(mission,call,spec,wire(raw))
    base,analysis,registry,library,costs=engine._assemble(mission,task,state,captured)
    needed={i.field_ids[0] for i in analysis.core.items if i.status in ('NECESSARY','CONDITIONALLY_NECESSARY')}
    ids=[]
    for unit in registry.units:
        kind='EXACT' if set(unit.field_ids)&needed else 'DROP'
        ids.append(next(c.candidate_id for c in registry.core.candidates if set(c.field_ids)==set(unit.field_ids) and c.kind==kind))
    combo=registry.combination(ids)
    prefix=[{'kind':'AGENT','decision':decision},{'kind':'TOOL','tool_name':decision['tool_name'],'arguments':decision['arguments'],'request_id':call,'response_hash':__import__('hashlib').sha256(wire(raw)).hexdigest()}]
    manifest,_=engine.checkpoints.create(engine.services.context('sandbox',mission),task=task,fixture=fixture,environment=env.snapshot(),agent=state,
        ledger=engine.ledger.private_state(mission),workflow_step_id=base.workflow.step_id,config=engine.config,virtual_wall_time=time.time(),prefix_events=prefix,initial_seed=0)
    context=context_fingerprint(captured,manifest,registry,engine.config,base.budget.revision)
    plan=engine.solver.optimize(engine.services.context('optimizer',mission),engine._input(base,[combo],[]),captured=captured,registry=registry,analysis=analysis,context_fingerprint=context).value.candidate_plan
    renderer=Reconstructor(engine.store,library.transform);rendered=renderer.rebuild(engine.services.context('sandbox',mission),captured,plan)
    frame=public_frame(captured,plan,rendered,task)
    return SimpleNamespace(engine=engine,mission=mission,task=task,fixture=fixture,environment=env,state=state,captured=captured,base=base,analysis=analysis,registry=registry,
        library=library,costs=costs,combo=combo,checkpoint=manifest,context_hash=context,plan=plan,renderer=renderer,frame=frame)


def evaluate(h,**kwargs):
    return h.engine.evaluator.evaluate(h.engine.services.context('sandbox',h.mission),captured=h.captured,checkpoint=h.checkpoint,combination=h.combo,
        frame=h.frame,handles={},registry=h.registry,context_hash=h.context_hash,seeds=list(range(20)),**kwargs)
