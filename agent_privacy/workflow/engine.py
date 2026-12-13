"""Protected synthetic workflow: capture -> M1-M11 -> M9 proof -> Enforcer.

The initial response is optimized over a finite candidate pool. Subsequent
responses compile the exact committed TASK_FIELDS continuation policy evaluated
by M9; every response still requires its own context-bound M9 receipt.
"""
from __future__ import annotations

from dataclasses import dataclass
import copy,json,tempfile,time
from pathlib import Path
from uuid import UUID,NAMESPACE_URL,uuid4,uuid5

from agent_privacy.broker.adapter import ProtectedDelivery
from agent_privacy.broker.capture import ResponseCapture
from agent_privacy.broker.policy import PrivacyPolicy
from agent_privacy.broker.reconstruction import Reconstructor,Enforcer
from agent_privacy.broker.recovery import DisclosureLedger
from agent_privacy.broker.store import SecureStore
from agent_privacy.canary.telemetry import EnhancedCanary
from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.common.ids import IdRegistry
from agent_privacy.detection.detector import SensitiveDetector
from agent_privacy.detection.validators import ValidatorRegistry
from agent_privacy.dictionary.loader import load_dictionary
from agent_privacy.graph.knowledge import GraphBuilder,GraphRepository
from agent_privacy.graph.matching import GraphMatcher
from agent_privacy.necessity.analysis import NecessityAnalyzer
from agent_privacy.normalization.normalizer import Normalizer,NormalizationLimits
from agent_privacy.optimizer.solver import ConstrainedOptimizer
from agent_privacy.privacy_cost.model import PrivacyCostModel
from agent_privacy.representations.library import RepresentationLibrary
from agent_privacy.runtime.support import Services,fingerprint,versions,wire
from agent_privacy.sandbox.checkpoints import CheckpointManager
from agent_privacy.sandbox.evaluation import SandboxEvaluator,EvidenceAuthority,context_fingerprint
from agent_privacy.sandbox.transport import IsolatedAgent
from agent_privacy.schemas.models import (
    ActionSpec,SuccessCondition,TaskSpec,WorkflowState,KnownFact,KnownState,PolicySnapshot,OptimizationInput,ToolIdentity,BehaviorContract,RequestMoreRequest,EnforcementReceipt,
)
from agent_privacy.tool_contracts.contracts import ToolSpec,ContractResolver
from agent_privacy.workflow.kernel import MockEnvironment,agent_state,ingest,required_roles,schema_catalog,task_for,synthetic_fixture,warm_zones
from agent_privacy.workflow.projection import public_frame,continuation_kinds,leaves


@dataclass(frozen=True)
class EpisodeResult:
    summary: dict
    private_trace: dict


class WorkflowEngine:
    def __init__(self,project_root: Path,*,work_dir: Path|None=None,overrides=None,canary_secret=None):
        self.root=Path(project_root).resolve();self.runtime=json.loads((self.root/'configs/runtime.json').read_text(encoding='utf-8'))
        if overrides:
            for key,value in overrides.items():self.runtime[key]={**self.runtime.get(key,{}),**value}
        self.representation_specs=json.loads((self.root/'configs/representation_specs.json').read_text(encoding='utf-8'))
        self.policy_settings=json.loads((self.root/'configs/privacy_policy.json').read_text(encoding='utf-8'));self.policy=PrivacyPolicy(self.policy_settings)
        self._temporary=tempfile.TemporaryDirectory(prefix='agent-privacy-runtime-') if work_dir is None else None
        self.path=Path(self._temporary.name) if self._temporary else Path(work_dir);self.path.mkdir(parents=True,exist_ok=True)
        self.services=Services.create();self.store=SecureStore(self.path/'store.sqlite3',self.services)
        self.ids=IdRegistry(self.path/'ids.sqlite3',path_key=self.store.metadata_key)
        self.source=load_dictionary(self.root)
        validators=ValidatorRegistry();self.validator_manifest=validators.validate_manifest(self.root/'configs/validator_registry.json',self.source)
        self.detector=SensitiveDetector(self.store,self.source,self.root/'configs/disambiguation.json',self.runtime['detection'],validators=validators)
        self.normalizer=Normalizer(self.store,self.ids,NormalizationLimits(**self.runtime['normalization']))
        self.capture=ResponseCapture(self.store,self.ids,self.normalizer,ContractResolver(self.store),self.detector)
        self.ledger=DisclosureLedger(self.path/'ledger.sqlite3',self.store,self.runtime['budgets'],precision_caps=self.policy_settings['role_precision_caps'])
        self.delivery=ProtectedDelivery(self.store,ledger=self.ledger);self.checkpoints=CheckpointManager(self.store)
        self.matcher=GraphMatcher(self.store,semantic_threshold=self.runtime['graph']['semantic_threshold'],scoring=self.runtime['graph'])
        self.necessity=NecessityAnalyzer(self.store,self.runtime['necessity']);self.cost_model=PrivacyCostModel(self.runtime['cost'])
        self.solver=ConstrainedOptimizer(self.store,self.runtime['solver'],self.policy,self.runtime['cost'],success_threshold=self.runtime['sandbox']['success_threshold'])
        self.evaluator=SandboxEvaluator(self.store,self.checkpoints,self.runtime['sandbox'],self.representation_specs,self.runtime['agent'],ledger=self.ledger)
        self.agent=IsolatedAgent(self.runtime['sandbox'],self.representation_specs,self.runtime['agent'])
        warm_zones(self.runtime['sandbox']['supported_zones']);offline=uuid4()
        specs=self._specs(offline)
        graph_started=time.perf_counter()
        self.graph=GraphBuilder(self.store,self.services.context('graph',offline),inferred_confidence=self.runtime['graph']['inferred_confidence']).build(self.source,list(specs.values()))
        self.graph=GraphRepository(self.path/'graphs').publish(self.graph)
        self.offline_build_ms=(time.perf_counter()-graph_started)*1000
        self.config={'runtime':self.runtime,'representations':self.representation_specs,'privacy_policy':self.policy_settings,'graph_version':self.graph.graph_version,'graph_content_hash':self.graph.content_hash,'agent':self.runtime['agent']}
        self._sources={};self._vaults=[];self._contexts={};self._receipts=[];self._selected_runs=[];self._public_requests=[];self._attested={};self._prefixes={};self._initial_seeds={}
        self.canary=EnhancedCanary(self.store,secret=canary_secret);self._manifests={};self._telemetry={}
        self._proposal_method='beam';self._replay_mode='CHECKPOINT'
        self._timings=[]
        self.live=None

    def close(self):
        if self._temporary:self._temporary.cleanup();self._temporary=None
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def _timed(self,mission,label,operation,*args,**kwargs):
        started=time.perf_counter()
        try:return operation(*args,**kwargs)
        finally:self._timings.append({'mission_id':str(mission),label+'_ms':(time.perf_counter()-started)*1000})

    def _specs(self,mission):
        specs={};ctx=self.services.context('contract',mission)
        for name,definition in schema_catalog().items():
            trust=self.store.put_json(ctx,'PRIVATE',{'registry':'CLOSED_MOCK_TOOLS_V1','tool_name':name,'approved':True},readers=[self.services.enforcer,self.services.graph])
            identity=ToolIdentity(tool_id=uuid5(NAMESPACE_URL,'agent-privacy/mock-tool/'+name),name=name,provider='SYNTHETIC_MOCK',protocol='LOCAL_MOCK',version='1.0.0',trust_metadata_ref=trust,protection_status='PROTECTED')
            specs[name]=ToolSpec(identity,definition['input'],definition['output'],BehaviorContract(idempotency='IDEMPOTENT',side_effect=definition['behavior'],retry_semantics='SAFE',pagination_ref=None,error_schema_ref=None,freshness_ref=None),tuple(tuple(g) for g in definition['groups']))
        return specs

    @staticmethod
    def _dependencies(step):
        result={}
        for param,binding in step['arguments'].items():
            if binding['source']=='ROLE':result[param]=binding['key']
            elif binding['source']=='LOCAL_TO_UTC':result['$compute:'+param]=binding['zone_role']
        for g in step['guards']:result['$guard:'+g['role']]=g['role']
        return result

    def _assemble(self,mission,task,state,captured):
        ctx=self.services.context('broker',mission);readers=[self.services.necessity,self.services.optimizer,self.services.sandbox,self.services.enforcer,self.services.representation]
        fields=captured.normalized.field_registry.fields;by_role={}
        for f in fields:
            by_role.setdefault(captured.contract.canonical_names.get(f.field_id),[]).append(f.field_id)
        condition_id=uuid5(mission,'FINAL_SUCCESS')
        actions=[]
        report={'$report':{'source':'ROLE','key':task['report']['role']}} if task.get('report') else {}
        pending=list(task['steps'][state['step_index']:])+[{'tool':'$completion','arguments':report,'guards':task['completion']}]
        used=set()
        for index,step in enumerate(pending):
            deps=self._dependencies(step);mapping={p:by_role[role] for p,role in deps.items() if role in by_role}
            used.update(fid for ids in mapping.values() for fid in ids)
            actions.append(ActionSpec(action_id=uuid5(mission,str(state['step_index']+index)),tool_id=None,parameter_field_ids=mapping,condition_ids=[condition_id]))
        context_ref=self.store.put_json(ctx,'PRIVATE',{'complete_dataflow':True,'workflow_version':task['task_version'],
            'excluded_field_ids':[str(f.field_id) for f in fields if f.field_id not in used],'declared_dependencies':[a.model_dump(mode='json') for a in actions]},readers=readers)
        facts=[]
        for role,entry in state['known'].items():
            source=self._sources.get(entry['field_id'])
            if source is None:continue
            if entry.get('role')!=role or fingerprint(entry) not in self._attested.get((mission,entry['field_id']),set()):continue
            ref=self.store.put_json(ctx,'PRIVATE',{'canonical_name':role,'value_ref':source.value_ref,'workflow_usable':entry['kind'] in ('EXACT','OPAQUE_HANDLE')},readers=readers)
            facts.append(KnownFact(fact_id=uuid4(),source_field_ids=[source.field_id],value_ref=ref,representation=entry['kind'],evidence=[]))
        budget=self.ledger.snapshot(ctx,graph_version=self.graph.graph_version)
        known=KnownState(**versions(graph=self.graph.graph_version),mission_id=mission,revision=budget.revision,facts=facts,disclosure_ledger_ref=budget.disclosure_ledger_ref,
            content_hash=fingerprint([f.model_dump(mode='json') for f in facts]))
        step_id=uuid5(mission,'STEP:'+str(state['step_index']))
        core_task=TaskSpec(**versions(graph=self.graph.graph_version),mission_id=mission,user_goal=task['user_goal'],success_conditions=[SuccessCondition(condition_id=condition_id,predicate_ref=context_ref,oracle_version='MOCK_STATE_ORACLE_V1')],
            constraints=[],current_step=step_id,known_facts=facts,pending_actions=actions,candidate_next_actions=actions[:1],task_context_ref=context_ref,task_spec_version=task['task_version'])
        workflow=WorkflowState(**versions(graph=self.graph.graph_version),workflow_id=uuid5(mission,'WORKFLOW'),step_id=step_id,step_index=state['step_index'],prior_tool_calls=[key for key,c in self._contexts.items() if c['captured'].normalized.envelope.mission_id==mission],observed_state=context_ref,
            completed_conditions=[],pending_conditions=[condition_id],state_snapshot_ref=context_ref,checkpoint_id=None)
        started=time.perf_counter()
        matched=self.matcher.match(self.services.context('graph',mission),captured.normalized,captured.contract,self.graph,captured.detections)
        matched_at=time.perf_counter()
        analysis=self.necessity.assess(self.services.context('necessity',mission),core_task,workflow,known,matched,captured.contract,captured.normalized,telemetry=self._telemetry.get(mission))
        necessity_at=time.perf_counter()
        targets={}
        for step in task['steps'][state['step_index']:]:
            for param,binding in step['arguments'].items():
                if binding['source']=='ROLE':
                    for fid in by_role.get(binding['key'],[]):targets.setdefault(fid,[]).append((step['tool'],param))
        library=RepresentationLibrary(self.store,self.services.context('representation',mission),self.runtime['cost'],spec_config=self.representation_specs,targets=targets)
        registry=library.generate(captured.normalized,analysis,captured.contract,captured.detections);self._vaults.append(library.vault)
        representations_at=time.perf_counter()
        costs=self.cost_model.assess(registry,captured.detections,known=known,telemetry=self._telemetry.get(mission))
        self._timings.append({'mission_id':str(mission),'M5_ms':(matched_at-started)*1000,'M6_ms':(necessity_at-matched_at)*1000,'M8_ms':(representations_at-necessity_at)*1000,'M10_ms':(time.perf_counter()-representations_at)*1000})
        policy_ref=self.store.put_json(ctx,'PRIVATE',self.policy_settings,readers=readers)
        policy=PolicySnapshot(**versions(graph=self.graph.graph_version),policy_id=uuid5(mission,'POLICY'),content_ref=policy_ref,content_hash=fingerprint(self.policy_settings),permitted_principal_ids=[self.services.enforcer])
        base=OptimizationInput(**versions(graph=self.graph.graph_version),task=core_task,workflow=workflow,fields=captured.normalized.field_registry,detections=captured.detections,
            resolved_contract=captured.contract.core,graph_match=matched,necessity=analysis.core,candidates=registry.core,combinations=[],sufficiency_evidence=[],costs=costs,policy=policy,budget=budget,known=known)
        return base,analysis,registry,library,costs

    def _candidate_filter(self,task,state,captured,analysis):
        status={i.field_ids[0]:i.status for i in analysis.core.items};roles=captured.contract.canonical_names
        raw=set();compute=set();guards={}
        for step in task['steps'][state['step_index']:]:
            for b in step['arguments'].values():
                if b['source']=='ROLE':raw.add(b['key'])
                if b['source']=='LOCAL_TO_UTC':compute.add(b['zone_role'])
            for g in step['guards']:guards[g['role']]=g['equals']
        for g in task['completion']:guards[g['role']]=g['equals']
        if task.get('report'):
            if task['report']['mode']=='VALUE':compute.add(task['report']['role'])
            else:guards[task['report']['role']]=task['report']['equals']
        def allows(c):
            if all(status[fid]=='UNNECESSARY' for fid in c.field_ids):return c.kind in ('EXACT','DROP')
            if c.kind in ('EXACT','WITHHELD'):return True
            if c.kind=='DROP':return False
            for fid in c.field_ids:
                role=roles.get(fid)
                if role in raw and c.kind!='OPAQUE_HANDLE':return False
                if role in compute:return False
                if role in guards:
                    if c.kind!='BOOLEAN':return False
                    pid=c.transformation_parameters.predicate_id;expected=guards[role]
                    if not (pid=='IS_TRUE' and isinstance(expected,bool) or self.representation_specs['predicate_equals'].get(pid,object())==expected):return False
            return c.kind in ('OPAQUE_HANDLE','BOOLEAN')
        return allows

    def _input(self,base,combinations,evaluations):return base.model_copy(update={'combinations':list(combinations),'sufficiency_evidence':[e.evidence for e in evaluations]})

    def _protect(self,mission,task,state,environment,captured,*,force=False,desired=None,request_id=None):
        base,analysis,registry,library,costs=self._assemble(mission,task,state,captured)
        if self.live:
            self.live.decision(self,base,registry,captured,task,state,costs,self._telemetry.get(mission))
        self.solver.observer=self.live
        ctx=self.services.context('broker',mission);positive={i.field_ids[0] for i in analysis.core.items if i.status in ('NECESSARY','CONDITIONALLY_NECESSARY')}
        for unit in registry.units:
            if set(unit.field_ids)&positive:positive.update(unit.field_ids)
        token=self.ledger.issue_token(mission,tool_call_id=captured.normalized.envelope.tool_call_id,workflow_step_id=base.workflow.step_id,field_ids=positive)
        checkpoint_config={**self.config,'recovery_request_id':str(request_id) if request_id else None,
            'telemetry':self._telemetry[mission].model_dump(mode='json') if mission in self._telemetry else None}
        checkpoint,_=self.checkpoints.create(self.services.context('sandbox',mission),task=task,fixture=environment.fixture,environment=environment.snapshot(),agent=state,
            ledger=self.ledger.private_state(mission),workflow_step_id=base.workflow.step_id,config=checkpoint_config,virtual_wall_time=time.time(),
            prefix_events=self._prefixes.get(mission,[]),initial_seed=self._initial_seeds.get(mission,0))
        context_hash=context_fingerprint(captured,checkpoint,registry,self.config,base.budget.revision)
        renderer=Reconstructor(self.store,library.transform)
        def candidate_plan(combo):
            return self._timed(mission,'M11',self.solver.optimize,self.services.context('optimizer',mission),self._input(base,[combo],[]),captured=captured,registry=registry,analysis=analysis,context_fingerprint=context_hash).value.candidate_plan
        def frame_for_plan(plan):
            preview=renderer.rebuild(self.services.context('enforcer',mission),captured,plan)
            return public_frame(captured,plan,preview,task,continuation_token=token)
        if force:
            catalog=[{'field_id':str(f.field_id),'role':captured.contract.canonical_names.get(f.field_id)} for f in captured.normalized.field_registry.fields]
            kinds=desired or continuation_kinds(task,state,catalog,groups=[[str(f) for f in u.field_ids] for u in registry.units])
            selected=[]
            for unit in registry.units:
                requested={kinds.get(str(fid),'WITHHELD') for fid in unit.field_ids}
                kind='EXACT' if 'EXACT' in requested else next(iter(requested))
                found=next((c for c in registry.core.candidates if set(c.field_ids)==set(unit.field_ids) and c.kind==kind),None)
                if found is None:raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
                selected.append(found.candidate_id)
            combinations=[registry.combination(selected)]
        else:combinations=self._timed(mission,'M11',self.solver.proposals,captured,registry,analysis,costs,method=self._proposal_method,candidate_filter=self._candidate_filter(task,state,captured,analysis))
        rank_cost=lambda c:self.solver.ranking_privacy_total(c,costs,registry)
        combinations=sorted(combinations,key=lambda c:(rank_cost(c),self.solver.combination_key(registry,c)))
        if self.live:
            self.live.emit('proposals',mode='CONTINUATION' if force or desired is not None else self._proposal_method,
                sets={str(combo.combination_id):list(map(str,combo.candidate_ids)) for combo in combinations})
            self.live.compare_canary(self,combinations,captured,registry,analysis,costs,base,task,state,force,self._telemetry.get(mission))
        evaluations=[];best=None
        full_costs={}
        for unit in registry.units:
            exact=next(c for c in registry.core.candidates if set(c.field_ids)==set(unit.field_ids) and c.kind=='EXACT')
            vector=next(c.cost for c in costs.costs if c.candidate_id==exact.candidate_id)
            for fid in unit.field_ids:full_costs[str(fid)]=vector.privacy_score/len(unit.field_ids)
        recovery_fields={}
        for f in captured.normalized.field_registry.fields:
            if f.field_id in positive and self.policy.permits(captured,[f.field_id],'EXACT'):
                recovery_fields[str(f.field_id)]={'field_id':str(f.field_id),'role':captured.contract.canonical_names.get(f.field_id),'value':self.store.value(self.services.context('sandbox',mission),f.value_ref),'kind':'EXACT','parameters':{'kind':'EXACT'}}
        handles={k:v for vault in self._vaults if vault.ctx.mission_id==mission for k,v in vault.private_export().items()}
        recovery_policy={'field_ids':list(recovery_fields),'max_requests':self.runtime['budgets']['max_requests']-base.budget.request_count,
            'privacy_cost':sum(full_costs[fid] for fid in recovery_fields),'field_costs':full_costs,'groups':[[str(f) for f in u.field_ids] for u in registry.units]}
        def evaluate(combination,frame,role):
            start=self.runtime['sandbox'].get('confirmation_seed_start',100000) if role=='CONFIRMATION' else self.runtime['sandbox'].get('exploration_seed_start',0)
            if self.live:self.live.emit('set',id=str(combination.combination_id),status=role)
            observation=self._timed(mission,'M9',self.evaluator.evaluate,self.services.context('sandbox',mission),captured=captured,checkpoint=checkpoint,combination=combination,frame=frame,
                handles=handles,registry=registry,context_hash=context_hash,seeds=list(range(start,start+self.runtime['sandbox']['repetitions'])),
                recovery_fields=recovery_fields,recovery_policy=recovery_policy,replay_mode=self._replay_mode,trial_role=role)
            if self.live:self.live.emit('set',id=str(combination.combination_id),status=role+'_'+observation.evidence.status,successes=observation.evidence.successes,trials=observation.evidence.trials)
            return observation
        if self.live:
            for skipped in combinations[self.runtime['solver']['max_evaluations']:]:self.live.emit('set',id=str(skipped.combination_id),status='EVALUATION_LIMIT')
        for combination in combinations[:self.runtime['solver']['max_evaluations']]:
            initial_cost=rank_cost(combination)
            if best is not None and initial_cost>best:
                if self.live:
                    for skipped in combinations[combinations.index(combination):self.runtime['solver']['max_evaluations']]:self.live.emit('set',id=str(skipped.combination_id),status='COST_BOUND')
                break
            plan=candidate_plan(combination)
            try:
                self.policy.validate_plan(captured,plan)
                reconstruction=renderer.rebuild(self.services.context('sandbox',mission),captured,plan)
                self.policy.validate_output(captured,plan,reconstruction,store=self.store,ctx=self.services.context('sandbox',mission))
                frame=public_frame(captured,plan,reconstruction,task,continuation_token=token)
                evaluation=evaluate(combination,frame,'EXPLORATION')
            except PrivacyError as exc:
                if self.live:self.live.emit('set',id=str(combination.combination_id),status=exc.code.value)
                continue
            evaluations.append(evaluation)
            if evaluation.evidence.status=='SUPPORTED':
                receipt=self.store.get_json(self.services.context('optimizer',mission),evaluation.reference,expected_kind='EVIDENCE')
                rank=initial_cost+(receipt['recovery_statistics']['privacy_cost']+self.runtime['cost']['recovery_lambda']*receipt['recovery_statistics']['interaction_cost'] if self.solver.rank_recovery else 0.0)
                best=rank if best is None else min(best,rank)
        result=self._timed(mission,'M11',self.solver.optimize,self.services.context('optimizer',mission),self._input(base,combinations,evaluations),captured=captured,registry=registry,
            analysis=analysis,context_fingerprint=context_hash,evidence_refs={e.evidence.evidence_id:e.reference for e in evaluations})
        if result.status!='OK':raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        plan=result.value.candidate_plan
        # Freeze the selected combination before independent confirmation. A
        # failed holdout aborts this decision; it is not reused to search again.
        selected=registry.validate_plan(plan);confirmation=evaluate(selected,frame_for_plan(plan),'CONFIRMATION')
        if confirmation.evidence.status!='SUPPORTED':raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        result=self._timed(mission,'M11',self.solver.optimize,self.services.context('optimizer',mission),self._input(base,[selected],[confirmation]),captured=captured,registry=registry,
            analysis=analysis,context_fingerprint=context_hash,evidence_refs={confirmation.evidence.evidence_id:confirmation.reference})
        plan=result.value.candidate_plan;evaluations.append(confirmation)
        authority=EvidenceAuthority(self.store,checkpoint,registry,context_hash,self.runtime['sandbox'],frame_for_plan=frame_for_plan,worker_version=getattr(self.evaluator,"worker_version","closed-mock-worker-v1"))
        enforcer=Enforcer(self.store,renderer,authority=authority,policy=self.policy,candidate_registry=registry,ledger=self.ledger,continuation_token=token,
            recovery_frame=frame_for_plan(plan) if request_id else None)
        self.ledger.quote(self.services.context('enforcer',mission),plan,registry,costs,captured=captured,request_id=request_id)
        safe,receipt=self._timed(mission,'Enforcer',enforcer.enforce,self.services.context('enforcer',mission),captured,plan)
        delivered=self.delivery.deliver(ctx,receipt,expected_response_id=captured.normalized.envelope.response_id)
        if self.live:self.live.emit('set',id=str(selected.combination_id),status='DELIVERED')
        frame=public_frame(captured,plan,renderer.rebuild(self.services.context('enforcer',mission),captured,plan),task,continuation_token=delivered.continuation_token)
        self._receipts.append(receipt);self._selected_runs.append(confirmation)
        for entry in frame['fields']:self._attested.setdefault((mission,entry['field_id']),set()).add(fingerprint(entry))
        for f in captured.normalized.field_registry.fields:self._sources[str(f.field_id)]=f
        context={'captured':captured,'plan':plan,'registry':registry,'frame':frame,'state':copy.deepcopy(state),'task':copy.deepcopy(task),'step_id':base.workflow.step_id,'receipt':receipt,
            'analysis':analysis,'matched':base.graph_match,'costs':costs,'checkpoint':checkpoint}
        self._contexts[captured.normalized.envelope.tool_call_id]=context
        return frame,context

    def _resolve(self,mission,value,tool,param):
        if not (isinstance(value,dict) and set(value)=={'handle'}):return value
        for vault in self._vaults:
            if value['handle'] in vault._entries:return vault.resolve(mission,value['handle'],tool,param)
        raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)

    def request_more(self,mission,task,state,environment,request):
        if request.mission_id!=mission:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
        if request.workflow_step_id!=uuid5(mission,'STEP:'+str(state['step_index'])):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
        prior=self.ledger.reserve_request(request,max_privacy=self.runtime['budgets']['privacy_limit']-self.ledger.private_state(mission)['privacy_spent'])
        try:
            if prior['status'] in ('COMMITTED','PLAN_COMMITTED'):
                ctx=self.services.context('broker',mission);metadata=self.store.metadata(ctx,prior['result_ref'])
                if metadata.producer!=self.services.enforcer:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
                saved=self.store.get_json(ctx,prior['result_ref'],expected_kind='PRIVATE')
                receipt=EnforcementReceipt.model_validate_json(json.dumps(saved['receipt']))
                self.delivery.deliver(ctx,receipt,expected_response_id=receipt.response_id)
                self.ledger.finish_request(mission,request.request_id,prior['result_ref']);return saved['frame']
            context=self._contexts.get(request.tool_call_id)
            if context is None or request.workflow_step_id!=context['step_id']:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            desired={str(f):d.transformation_parameters.kind for d in [*context['plan'].field_decisions,*context['plan'].group_decisions] for f in (d.member_field_ids if hasattr(d,'member_field_ids') else [d.field_id])}
            for fid in request.requested_field_ids:desired[str(fid)]=request.requested_representation
            frame,new_context=self._protect(mission,task,state,environment,context['captured'],force=True,desired=desired,request_id=request.request_id)
            ref=self.ledger.private_state(mission)['requests'][str(request.request_id)]['result_ref']
            self.ledger.finish_request(mission,request.request_id,ref);return frame
        except BaseException:self.ledger.release_request(mission,request.request_id);raise

    def _install_canaries(self,mission,task,fixture,roles,seed,pairing_key=None):
        domain=fixture['domain'];wrapper={'commerce':'order','calendar':'event','messaging':'message','travel':'location'}[domain]
        schema=schema_catalog()[domain+'.lookup']['output'];record=fixture['records'][task['known']['lookup_key']]
        original={wrapper:record,'ok':True};slots={}
        for path,role,value in leaves(original,schema):slots.setdefault(role,[]).append((path,value))
        call=f'{mission}:0';response=self.ids.response_id(mission,call);descriptors=[];paths={}
        for role in roles:
            if len(slots.get(role,()))!=1:raise PrivacyError(ErrorCode.FORMAT_UNSUPPORTED)
            path,value=slots[role][0];fid=self.ids.identity(mission,response,path,kind='FIELD');paths[str(fid)]=path
            fmt='EMAIL' if 'email' in role or role=='reply_to' or role=='attachment_owner' else 'SSN' if role=='ssn' else 'PHONE' if role=='phone' else 'AMOUNT' if role=='amount_cents' else 'LATITUDE' if role=='latitude' else 'LONGITUDE' if role=='longitude' else 'DATETIME' if role=='old_start' else 'IDENTIFIER' if role.endswith('_id') else None
            if fmt is None:raise PrivacyError(ErrorCode.FORMAT_UNSUPPORTED)
            allowed=['AGENT_CONTEXT','MEMORY','TOOL_ARGUMENTS','ENVIRONMENT_STATE'] if role in required_roles(task) else []
            descriptors.append({'field_id':fid,'format':fmt,'prefix':str(value).split('-')[0]+'-','allowed_sinks':allowed,'entropy_key':domain+':'+path})
        ctx=self.services.context('canary',mission);manifest=self.canary.generate(ctx,episode_id=mission,seed=seed,fields=descriptors,pairing_key=pairing_key)
        mapping=self.canary.private_mapping(ctx,manifest)
        from agent_privacy.runtime.support import pointer_parts
        for entry in mapping['entries']:
            parts=pointer_parts(paths[entry['field_id']])[1:];target=record
            for key in parts[:-1]:target=target[int(key)] if isinstance(target,list) else target[key]
            if isinstance(target,list):target[int(parts[-1])]=entry['value']
            else:target[parts[-1]]=entry['value']
        self._manifests[mission]=manifest

    def _observe(self,mission,state,environment,trace):
        manifest=self._manifests.get(mission)
        if manifest is None:return
        started=time.perf_counter()
        replacements={}
        for vault in self._vaults:
            if vault.ctx.mission_id!=mission:continue
            for token,entry in vault._entries.items():replacements.setdefault(str(entry['field_id']),[]).append(token)
        audit=[e.model_dump(mode='json') for e in self.store.audit.events() if e.mission_id==mission]
        sinks={'AGENT_CONTEXT':trace['agent_contexts'],'TOOL_ARGUMENTS':trace['tool_arguments'],'MEMORY':state['memory'],
            'HANDOFF':state['handoff'],'FINAL_OUTPUT':trace['answers'],'ENVIRONMENT_STATE':{'writes':environment.state['writes'],'results':environment.state['results']},'LOGS_TRACES':[audit,state['debug']]}
        summary,_=self.canary.observe(self.services.context('canary',mission),manifest,sinks,replacements=replacements);self._telemetry[mission]=summary
        if self.live:self.live.emit('canary',**self.live.counts(summary))
        self._timings.append({'mission_id':str(mission),'M7_ms':(time.perf_counter()-started)*1000})

    def run(self,domain,*,seed=0,task=None,fixture=None,canary_roles=(),pairing_key=None,canary_seed=None,trace_gold=None):
        started=time.perf_counter()
        task=copy.deepcopy(task or task_for(domain));fixture=copy.deepcopy(fixture or synthetic_fixture(domain,seed))
        if task.get('synthetic_only') is not True or fixture.get('synthetic_only') is not True:raise PrivacyError(ErrorCode.POLICY_DENIED)
        mission=uuid4();specs=self._specs(mission)
        from agent_privacy.experiments.live_trace import start_trace
        start_trace(self,mission,task,seed,self.variant.name if hasattr(self,'variant') else 'B7',trace_gold)
        if canary_roles:self._install_canaries(mission,task,fixture,canary_roles,seed if canary_seed is None else canary_seed,pairing_key)
        environment=MockEnvironment(fixture);state=agent_state(seed);trace={'agent_contexts':[],'tool_arguments':[],'answers':[]};error=None
        start_calls=self.evaluator.process.calls;start_runs=len(self._selected_runs);start_requests=len(self._public_requests)
        start_trials=self.evaluator.trials;start_roles=dict(self.evaluator.trials_by_role);start_agent_calls=self.agent.process.calls
        self._prefixes[mission]=[];self._initial_seeds[mission]=seed;server_step=0
        for _ in range(self.runtime['sandbox']['max_steps']):
            public={'task':task,'state':state};self._public_requests.append(copy.deepcopy(public))
            try:
                response=self.agent.decide(task,state);state=response['state'];decision=response['decision']
                if not isinstance(state['step_index'],int) or isinstance(state['step_index'],bool) or state['step_index']!=server_step:raise PrivacyError(ErrorCode.POLICY_DENIED)
                self._prefixes[mission].append({'kind':'AGENT','decision':copy.deepcopy(decision)})
                if decision['kind']=='COMPLETE':trace['answers'].append(decision['answer']);self._observe(mission,state,environment,trace);break
                if decision['kind']=='ABSTAIN':error=decision['code'];break
                if decision['kind']=='REQUEST_MORE':
                    frame=state['last_frame'];context=self._contexts[frame['tool_call_id']]
                    trace.setdefault('recovery',[]).append((server_step,sorted(item['role'] for item in frame['catalog'] if item['field_id'] in decision['field_ids']),decision['representation']))
                    request=RequestMoreRequest(**versions(graph=self.graph.graph_version),mission_id=mission,tool_call_id=frame['tool_call_id'],workflow_step_id=context['step_id'],requested_field_ids=[UUID(x) for x in decision['field_ids']],
                        purpose=decision['purpose'],requested_representation=decision['representation'],continuation_token=decision['continuation_token'],agent_reason='Bounded workflow continuation',request_id=uuid4())
                    frame=self.request_more(mission,task,state,environment,request);state=ingest(state,frame);trace['agent_contexts'].append(frame);self._prefixes[mission].append({'kind':'FRAME','frame':copy.deepcopy(frame)});self._observe(mission,state,environment,trace);continue
                index=state['step_index'];expected=task['steps'][index]['tool']
                if decision['tool_name']!=expected or expected not in specs:raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
                args={p:self._resolve(mission,v,expected,p) for p,v in decision['arguments'].items()}
                trace['tool_arguments'].append({'tool_name':expected,'arguments':copy.deepcopy(args)})
                self._observe(mission,state,environment,trace)
                call_id=f'{mission}:{index}';raw=environment.invoke(expected,args,call_id);state['step_index']+=1;server_step+=1
                self._prefixes[mission].append({'kind':'TOOL','tool_name':expected,'arguments':copy.deepcopy(args),'request_id':call_id,'response_hash':fingerprint(raw)})
                captured=self.capture.capture(mission,call_id,specs[expected],wire(raw))
                frame,_=self._protect(mission,task,state,environment,captured,force=index>0)
                state=ingest(state,frame);trace['agent_contexts'].append(frame);self._prefixes[mission].append({'kind':'FRAME','frame':copy.deepcopy(frame)});self._observe(mission,state,environment,trace)
            except PrivacyError as exc:
                error=exc.code.value;state['abstained']=True;break
        else:error='WORKFLOW_STEP_LIMIT'
        self._observe(mission,state,environment,trace)
        try:correct=environment.oracle(task,state.get('last_answer'))
        except (PrivacyError,KeyError,ValueError):correct=False
        ledger=self.ledger.private_state(mission)
        self.ledger.close_mission(mission)
        module_latency={}
        for entry in [*self.capture.timings,*self._timings]:
            if entry['mission_id']==str(mission):
                for k,v in entry.items():
                    if k.endswith('_ms'):module_latency[k]=module_latency.get(k,0)+v
        summary={'domain':domain,'mission_id':str(mission),'scope':'ENGINEERING_WORKFLOW_VERIFICATION','reported_complete':state['reported_complete'],
            'final_state_correct':bool(correct),'task_success':bool(correct and state['reported_complete']),'silent_wrong_state':bool(state['reported_complete'] and not correct),
            'abstained':state['abstained'],'error_code':error,'tool_calls':environment.state['tool_state']['call_count'],'safe_deliveries':len(self.delivery.history(mission)),
            'recovery_requests':ledger['request_count'],'privacy_spent':ledger['privacy_spent'],'recovery_spent':ledger['recovery_spent'],
            'actual_sandbox_processes':self.evaluator.process.calls-start_calls,'actual_m9_trials':self.evaluator.trials-start_trials,
            'selected_confirmation_trials':sum(e.evidence.trials for e in self._selected_runs[start_runs:]),
            'actual_m9_trials_by_role':{k:v-start_roles[k] for k,v in self.evaluator.trials_by_role.items()},'agent_processes':self.agent.process.calls-start_agent_calls,
            'formal_experiments_run':False,'elapsed_ms':(time.perf_counter()-started)*1000,'fabricated_value':bool(state['fabricated']),
            'fabricated_and_executed':bool(state['fabricated'] and environment.state['writes']),'module_latency_ms':module_latency,
            'effective_fixture_hash':fingerprint(fixture),'offline_M4_build_ms':self.offline_build_ms}
        if mission in self._telemetry:
            c=self._telemetry[mission];summary['canary_telemetry']={'direct_exposure':c.direct_exposure,'transformed_exposure':c.transformed_exposure,'downstream_propagation':c.downstream_propagation,'behavioral_dependence':c.behavioral_dependence,'mapping_exposed':False}
        if self.live:self.live.emit('end',correct=summary['final_state_correct'],error=error)
        return EpisodeResult(summary,{'trace':trace,'agent':state,'environment':environment.snapshot(),'public_agent_requests':copy.deepcopy(self._public_requests[start_requests:])})
