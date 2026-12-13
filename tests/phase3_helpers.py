from types import SimpleNamespace
import json
from uuid import uuid4

from agent_privacy.broker.policy import PrivacyPolicy
from agent_privacy.graph.knowledge import GraphBuilder
from agent_privacy.graph.matching import GraphMatcher
from agent_privacy.necessity.analysis import NecessityAnalyzer
from agent_privacy.privacy_cost.model import PrivacyCostModel
from agent_privacy.representations.library import RepresentationLibrary
from agent_privacy.runtime.support import versions,wire
from agent_privacy.schemas.models import (
    TaskSpec,SuccessCondition,ActionSpec,WorkflowState,KnownState,BudgetLedger,PolicySnapshot,OptimizationInput,
)
from tests.runtime_helpers import ROOT,harness,tool_spec


def setup_phase3(path,snapshot,*,direct=('/id',),future=('/future_token',),closed=True,groups=(('/amount','/currency'),)):
    services,store,ids,norm,detector,capture=harness(path,snapshot=snapshot);mission=uuid4()
    cfg=json.loads((ROOT/'configs/runtime.json').read_text(encoding='utf-8'))
    schema={'type':'object','properties':{
        'id':{'type':'string','x-canonical-name':'order_id'},
        'email':{'type':'string','x-canonical-name':'email','x-personal':True,'x-sensitive-labels':['C2.EMAIL']},
        'amount':{'type':'integer','x-canonical-name':'amount','x-personal':True,'x-sensitive-labels':['C4.CURRENCY_AMOUNT']},
        'currency':{'type':'string','x-canonical-name':'currency'},'future_token':{'type':'string','x-canonical-name':'future_token'},
    },'required':['email'],'additionalProperties':False}
    spec=tool_spec(store,mission,schema,groups=groups)
    graph=GraphBuilder(store,services.context('graph',mission)).build(snapshot,[spec])
    captured=capture.capture(mission,'initial',spec,wire({'id':'ORD-A','email':'synthetic-private@example.test','amount':100,'currency':'USD','future_token':'T'}))
    matched=GraphMatcher(store,semantic_threshold=cfg['graph']['semantic_threshold']).match(services.context('graph',mission),captured.normalized,captured.contract,graph,captured.detections)
    fields={f.source_path:f for f in captured.normalized.field_registry.fields};used={fields[p].field_id for p in (*direct,*future)}
    readers=[getattr(services,r) for r in ('necessity','optimizer','enforcer','sandbox','representation')]
    ctx=services.context('broker',mission)
    reference=store.put_json(ctx,'PRIVATE',{'complete_dataflow':closed,'excluded_field_ids':[str(f.field_id) for f in fields.values() if f.field_id not in used],'version':'ENGINEERING_CLOSED_WORKFLOW_V1'},readers=readers)
    condition=SuccessCondition(condition_id=uuid4(),predicate_ref=reference,oracle_version='ENGINEERING_FIXTURE_ONLY')
    now=ActionSpec(action_id=uuid4(),tool_id=spec.identity.tool_id,parameter_field_ids={p:[fields[p].field_id] for p in direct},condition_ids=[condition.condition_id])
    later=ActionSpec(action_id=uuid4(),tool_id=spec.identity.tool_id,parameter_field_ids={p:[fields[p].field_id] for p in future},condition_ids=[condition.condition_id])
    step=uuid4();task=TaskSpec(**versions(graph=graph.graph_version),mission_id=mission,user_goal='Synthetic engineering workflow',success_conditions=[condition],constraints=[],current_step=step,known_facts=[],pending_actions=[now,later],candidate_next_actions=[now],task_context_ref=reference,task_spec_version='task-v1')
    workflow=WorkflowState(**versions(graph=graph.graph_version),workflow_id=uuid4(),step_id=step,step_index=0,prior_tool_calls=[],observed_state=reference,completed_conditions=[],pending_conditions=[condition.condition_id],state_snapshot_ref=reference,checkpoint_id=None)
    known=KnownState(**versions(graph=graph.graph_version),mission_id=mission,revision=0,facts=[],disclosure_ledger_ref=reference,content_hash='0'*64)
    analysis=NecessityAnalyzer(store,cfg['necessity']).assess(services.context('necessity',mission),task,workflow,known,matched,captured.contract,captured.normalized)
    policy_cfg=json.loads((ROOT/'configs/privacy_policy.json').read_text());policy=PrivacyPolicy(policy_cfg)
    policy_ref=store.put_json(ctx,'PRIVATE',policy_cfg,readers=readers)
    policy_core=PolicySnapshot(**versions(graph=graph.graph_version),policy_id=uuid4(),content_ref=policy_ref,content_hash='0'*64,permitted_principal_ids=[services.enforcer])
    budget=BudgetLedger(**versions(graph=graph.graph_version),mission_id=mission,revision=0,request_count=0,privacy_spent=0.0,recovery_spent=0.0,reserved_privacy=0.0,reserved_recovery=0.0,limits_ref=reference,disclosure_ledger_ref=reference)
    targets={fields['/id'].field_id:[('mock.action','id')]}
    library=RepresentationLibrary(store,services.context('representation',mission),cfg['cost'],spec_config=json.loads((ROOT/'configs/representation_specs.json').read_text(encoding='utf-8')),targets=targets)
    registry=library.generate(captured.normalized,analysis,captured.contract,captured.detections)
    costs=PrivacyCostModel(cfg['cost']).assess(registry,captured.detections,known=known)
    return SimpleNamespace(services=services,store=store,mission=mission,captured=captured,matched=matched,graph=graph,task=task,workflow=workflow,
        known=known,analysis=analysis,fields=fields,library=library,registry=registry,costs=costs,cfg=cfg,policy=policy,policy_core=policy_core,budget=budget)


def optimization_input(h,combos,evidence=()):
    return OptimizationInput(**versions(graph=h.graph.graph_version),task=h.task,workflow=h.workflow,fields=h.captured.normalized.field_registry,
        detections=h.captured.detections,resolved_contract=h.captured.contract.core,graph_match=h.matched,necessity=h.analysis.core,
        candidates=h.registry.core,combinations=list(combos),sufficiency_evidence=list(evidence),costs=h.costs,policy=h.policy_core,budget=h.budget,known=h.known)
