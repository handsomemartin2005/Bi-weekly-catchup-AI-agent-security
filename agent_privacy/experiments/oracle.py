"""Finite-space empirical oracle. Truncation never earns an exact-search label."""
from __future__ import annotations

from itertools import islice,product
import copy,math,time
from uuid import uuid4

from agent_privacy.broker.reconstruction import Reconstructor
from agent_privacy.common.errors import PrivacyError
from agent_privacy.runtime.support import wire,fingerprint
from agent_privacy.sandbox.evaluation import context_fingerprint
from agent_privacy.workflow.kernel import MockEnvironment,agent_state
from agent_privacy.workflow.projection import public_frame


def finite_oracle(choices,evaluate,*,limit):
    if not choices or any(not c for c in choices) or limit<1:raise ValueError('INVALID_ORACLE_SPACE')
    total=math.prod(len(c) for c in choices);observations=[];best=None;inconclusive=0
    # For a large space the bounded lexicographic search is deliberately called
    # empirical approximate; coverage and ordering are part of its record.
    for selected in islice(product(*choices),limit):
        outcome=evaluate(selected);observations.append(outcome)
        if outcome['status']=='INCONCLUSIVE':inconclusive+=1
        if outcome['status']=='SUPPORTED' and (best is None or outcome['cost']<best['cost']):best=outcome
    complete=len(observations)==total
    label='EXACT_FINITE_SPACE_EMPIRICAL' if complete and not inconclusive else 'EMPIRICAL_APPROXIMATE'
    return {'search_kind':label,'enumeration_complete':complete,'space_size':total,'evaluated':len(observations),
        'coverage':len(observations)/total,'inconclusive_evaluations':inconclusive,'best':best,'observations':observations,
        'guarantee_scope':'FINITE_REGISTERED_CANDIDATE_SPACE_WITH_EMPIRICAL_SUFFICIENCY_ONLY'}


def oracle_case(engine,case,*,seed=0,limit=256):
    """Search first-response combinations, each with a full remaining workflow.

    This is not a globally optimal adaptive workflow policy. Its gap is only
    comparable with first-decision costs under the identical suffix/recovery
    policy; it must not be compared against total episode disclosure as a gap.
    """
    task=copy.deepcopy(case.task);fixture=copy.deepcopy(case.fixture);mission=uuid4();state=agent_state(seed);environment=MockEnvironment(fixture)
    if case.canary_roles:
        engine._install_canaries(mission,task,fixture,case.canary_roles,seed,case.case_id);environment=MockEnvironment(fixture)
    response=engine.agent.decide(task,state);state=response['state'];decision=response['decision']
    if decision['kind']!='TOOL_CALL':return {'search_kind':'EMPIRICAL_APPROXIMATE','status':'PREFIX_UNAVAILABLE','best':None,'evaluated':0,'coverage':0}
    call=f'{mission}:0';raw=environment.invoke(decision['tool_name'],decision['arguments'],call);state['step_index']+=1
    captured=engine.capture.capture(mission,call,engine._specs(mission)[decision['tool_name']],wire(raw))
    base,analysis,registry,library,costs=engine._assemble(mission,task,state,captured)
    positive={i.field_ids[0] for i in analysis.core.items if i.status in ('NECESSARY','CONDITIONALLY_NECESSARY')}
    for unit in registry.units:
        if positive.intersection(unit.field_ids):positive.update(unit.field_ids)
    token=engine.ledger.issue_token(mission,tool_call_id=call,workflow_step_id=base.workflow.step_id,field_ids=positive)
    sandbox_ctx=engine.services.context('sandbox',mission);full_costs={}
    for unit in registry.units:
        exact=next(c for c in registry.core.candidates if set(c.field_ids)==set(unit.field_ids) and c.kind=='EXACT')
        vector=next(c.cost for c in costs.costs if c.candidate_id==exact.candidate_id)
        for fid in unit.field_ids:full_costs[str(fid)]=vector.privacy_score/len(unit.field_ids)
    recovery_fields={str(f.field_id):{'field_id':str(f.field_id),'role':captured.contract.canonical_names.get(f.field_id),
        'value':engine.store.value(sandbox_ctx,f.value_ref),'kind':'EXACT','parameters':{'kind':'EXACT'}} for f in captured.normalized.field_registry.fields
        if f.field_id in positive and engine.policy.permits(captured,[f.field_id],'EXACT')}
    recovery_policy={'field_ids':list(recovery_fields),'max_requests':engine.runtime['budgets']['max_requests']-base.budget.request_count,
        'privacy_cost':sum(full_costs[fid] for fid in recovery_fields),'field_costs':full_costs,'groups':[[str(f) for f in u.field_ids] for u in registry.units]}
    prefix=[{'kind':'AGENT','decision':decision},{'kind':'TOOL','tool_name':decision['tool_name'],'arguments':decision['arguments'],'request_id':call,'response_hash':__import__('hashlib').sha256(wire(raw)).hexdigest()}]
    checkpoint,_=engine.checkpoints.create(engine.services.context('sandbox',mission),task=task,fixture=fixture,environment=environment.snapshot(),agent=state,
        ledger=engine.ledger.private_state(mission),workflow_step_id=base.workflow.step_id,config=engine.config,virtual_wall_time=time.time(),prefix_events=prefix,initial_seed=seed)
    context=context_fingerprint(captured,checkpoint,registry,engine.config,base.budget.revision);renderer=Reconstructor(engine.store,library.transform)
    allowed=engine._candidate_filter(task,state,captured,analysis);cost_by={c.candidate_id:c.cost.privacy_score for c in costs.costs};choices=[]
    for unit in registry.units:
        available=[c for c in registry.core.candidates if set(c.field_ids)==set(unit.field_ids) and allowed(c) and engine.policy.permits(captured,c.field_ids,c.kind)]
        available.sort(key=lambda c:(cost_by[c.candidate_id],c.kind,c.transformation_parameters.model_dump_json()))
        choices.append([c.candidate_id for c in available])
    handles={k:v for vault in engine._vaults for k,v in vault.private_export().items()}
    def evaluate(ids):
        combo=registry.combination(ids)
        plan=engine.solver.optimize(engine.services.context('optimizer',mission),engine._input(base,[combo],[]),captured=captured,registry=registry,analysis=analysis,context_fingerprint=context).value.candidate_plan
        try:
            engine.policy.validate_plan(captured,plan);rendered=renderer.rebuild(engine.services.context('sandbox',mission),captured,plan)
            engine.policy.validate_output(captured,plan,rendered,store=engine.store,ctx=engine.services.context('sandbox',mission))
            result=engine.evaluator.evaluate(engine.services.context('sandbox',mission),captured=captured,checkpoint=checkpoint,combination=combo,
                frame=public_frame(captured,plan,rendered,task,continuation_token=token),handles=handles,registry=registry,context_hash=context,
                seeds=list(range(100000,100000+engine.runtime['sandbox']['repetitions'])),recovery_fields=recovery_fields,recovery_policy=recovery_policy)
            status=result.evidence.status
            initial=engine.cost_model.total(combo,costs);recovered=sum(r['recovery_privacy_cost'] for r in result.runs)/len(result.runs);interactions=sum(r['request_more_count'] for r in result.runs)/len(result.runs)
            return {'combination_hash':combo.content_hash,'status':status,'cost':initial+recovered+engine.runtime['cost']['recovery_lambda']*interactions,
                'initial_privacy_cost':initial,'recovery_privacy_cost':recovered,'recovery_interaction_cost':interactions,'trials':result.evidence.trials,'successes':result.evidence.successes}
        except PrivacyError as exc:
            infeasible=exc.code.value in ('POLICY_DENIED','SCHEMA_INVALID','TRANSFORM_INVALID','PLAN_INVALID','CONTRACT_MISMATCH','NO_FEASIBLE_PLAN','BUDGET_EXCEEDED')
            return {'combination_hash':combo.content_hash,'status':'INFEASIBLE' if infeasible else 'INCONCLUSIVE','cost':engine.cost_model.total(combo,costs),'error_code':exc.code.value}
    result=finite_oracle(choices,evaluate,limit=limit)
    result.update(oracle_scope='FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY',checkpoint_semantic_input_hash=case.input_hash,effective_fixture_hash=fingerprint(fixture),
        search_universe='B7_TASK_COMPATIBLE_REGISTERED_COMBINATIONS',production_release=False)
    return result
