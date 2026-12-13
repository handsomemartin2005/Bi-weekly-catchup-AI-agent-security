from __future__ import annotations

from dataclasses import dataclass
from statistics import NormalDist
import hashlib,math,time
from types import SimpleNamespace
from uuid import UUID,uuid4

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import fingerprint,versions,wire
from agent_privacy.runtime.identity import implementation_hash
from agent_privacy.schemas.models import SufficiencyEvidence,SandboxRun
from agent_privacy.sandbox.transport import ClosedProcess


def wilson_lower(successes,trials,alpha):
    if not isinstance(trials,int) or isinstance(trials,bool) or trials<0 or not isinstance(successes,int) or isinstance(successes,bool) or not 0<=successes<=trials or not 0<alpha<1:
        raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
    if trials==0:return None
    if not math.isfinite(alpha) or not 0<1-alpha<1:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
    z=NormalDist().inv_cdf(1-alpha);p=successes/trials
    value=(p+z*z/(2*trials)-z*math.sqrt(p*(1-p)/trials+z*z/(4*trials*trials)))/(1+z*z/trials)
    return max(0.0,min(1.0,value))


def context_fingerprint(captured,checkpoint,registry,config,ledger_revision):
    return fingerprint({'implementation_hash':implementation_hash(),'response_id':str(captured.normalized.envelope.response_id),'raw_hash':captured.normalized.envelope.content_hash,
        'checkpoint_id':str(checkpoint.checkpoint_id),'checkpoint_hash':checkpoint.content_hash,'contract_version':captured.contract.core.contract.contract_version,
        'graph_version':config['graph_version'],'graph_content_hash':config.get('graph_content_hash'),'study_options':config.get('study_options'),'policy':config['privacy_policy'],'runtime_config':config['runtime'],
        'representation_config':config['representations'],'ledger_revision':ledger_revision,'safe_contract':captured.contract.projection_schema,
        'candidate_descriptors':[c.model_dump(mode='json',exclude={'preview_ref','evidence'}) for c in registry.core.candidates]})


@dataclass(frozen=True)
class Evaluation:
    evidence: SufficiencyEvidence
    reference: str
    runs: tuple


class SandboxEvaluator:
    worker_version = "closed-mock-worker-v1"
    evidence_scope = "CLOSED_MOCK_ENGINEERING_VERIFICATION"
    execution_reason = "ACTUAL_ISOLATED_MOCK_EXECUTION"

    def __init__(self,store,checkpoints,settings,specs,profile,*,ledger=None):
        self.store=store;self.checkpoints=checkpoints;self.settings=settings;self.specs=specs;self.profile=profile
        self.ledger=ledger
        self.process=ClosedProcess(settings);self._cache={};self.trials=0;self.trials_by_role={'EXPLORATION':0,'CONFIRMATION':0}

    def evaluate(self,ctx,*,captured,checkpoint,combination,frame,handles,registry,context_hash,seeds,recovery_fields=None,recovery_policy=None,replay_mode='CHECKPOINT',initial_precisions=None,budget_guard=None,trial_role='CONFIRMATION'):
        if trial_role not in ('EXPLORATION','CONFIRMATION'):raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        if initial_precisions is None:
            initial_precisions={str(fid):registry.features[cid]['precision'] for cid in combination.candidate_ids for fid in registry.by_id[cid].field_ids}
        if not seeds or any(not isinstance(s,int) or isinstance(s,bool) for s in seeds) or len(set(seeds))!=len(seeds):raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        restored=self.checkpoints.restore(ctx,checkpoint)
        if self.ledger is not None:
            current=self.ledger.private_state(ctx.mission_id)
            if current['revision']!=restored['ledger']['revision']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            from agent_privacy.privacy_cost.model import PrivacyCostModel
            from agent_privacy.schemas.models import CanarySummary
            auxiliary=restored['config'].get('telemetry');telemetry=CanarySummary.model_validate_json(__import__('json').dumps(auxiliary)) if auxiliary else None
            model=PrivacyCostModel(restored['config']['runtime']['cost']);full_costs=model.assess(registry,captured.detections,telemetry=telemetry)
            descriptor=SimpleNamespace(plan_id=uuid4(),response_id=registry.response_id,
                field_decisions=[SimpleNamespace(candidate_id=cid) for cid in combination.candidate_ids],group_decisions=[],
                model_dump_json=lambda:combination.model_dump_json())
            initial_cost=self.ledger.quote(ctx,descriptor,registry,full_costs,captured=captured)
            own=restored['config'].get('recovery_request_id');reservations=[r for rid,r in current['reservations'].items() if rid!=own]
            limits=restored['config']['runtime']['budgets'];cost_config=restored['config']['runtime']['cost']
            def leaf_count(node):
                if node.get('type')=='object':return max(1,sum(leaf_count(n) for n in node.get('properties',{}).values()))
                if node.get('type')=='array':return self.settings.get('max_nodes',restored['config']['runtime']['normalization']['max_nodes'])
                return 1
            from agent_privacy.workflow.kernel import schema_catalog
            upper={}
            for name,definition in schema_catalog().items():
                n=leaf_count(definition['output'])
                upper[name]=n*max(cost_config['sensitivity'].values())*(1+cost_config['group_linkability']*max(0,n-1))*cost_config['linkability']*cost_config['exposure']*(cost_config['propagation']+1)
            budget_guard={'remaining_privacy':limits['privacy_limit']-current['privacy_spent']-sum(r['privacy'] for r in reservations),
                'remaining_recovery':limits['recovery_limit']-current['recovery_spent']-sum(r['interaction'] for r in reservations),
                'initial_cost':initial_cost,'future_tool_upper_bounds':upper,'cost_config':cost_config}
            if initial_cost>budget_guard['remaining_privacy']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        record=restored['environment']['idempotency'].get(captured.normalized.envelope.tool_call_id)
        if record is None or fingerprint(record['response'])!=captured.normalized.envelope.content_hash:raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
        branch_key=fingerprint({'context':context_hash,'combination':combination.content_hash,'seeds':seeds,'settings':self.settings,
            'frame':frame,'handle_map':handles,'recovery':recovery_policy or {},'recovery_fields':recovery_fields or {},'replay_mode':replay_mode,
            'initial_precisions':initial_precisions or {},'budget_guard':budget_guard or {},'trial_role':trial_role,'implementation_hash':implementation_hash(),'worker_version':self.worker_version})
        if branch_key in self._cache:return self._cache[branch_key]
        request={'mode':'REPLAY','settings':self.settings,'checkpoint':restored,'frame':frame,'handles':handles,'seeds':seeds,
            'profile':self.profile,'representation_specs':self.specs,'branch_namespace':str(combination.combination_id),
            'recovery_fields':recovery_fields or {},'recovery_policy':recovery_policy or {},'replay_mode':replay_mode,
            'initial_precisions':initial_precisions or {},'budget_guard':budget_guard or {}}
        result=self.process.request(request)
        if result.get('isolated') is not True or result.get('worker_version')!=self.worker_version or result.get('implementation_hash')!=implementation_hash():raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
        runs=result.get('runs',[])
        self.trials+=len(runs);self.trials_by_role[trial_role]+=len(runs)
        if len(runs)!=len(seeds) or [r['seed'] for r in runs]!=list(seeds):raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
        successes=sum(r['final_state_correct'] and r['reported_complete'] and r['status']=='COMPLETED' for r in runs)
        lcb=wilson_lower(successes,len(runs),self.settings['alpha'])
        evidence_id=uuid4();readers=[self.store.services.enforcer,self.store.services.optimizer,self.store.services.canary]
        runs_ref=self.store.put_json(ctx,'PRIVATE',{'runs':runs,'checkpoint_id':str(checkpoint.checkpoint_id),'combination_id':str(combination.combination_id)},readers=readers)
        core_runs=[]
        for observation in runs:
            core_runs.append(SandboxRun(**versions(graph=registry.core.graph_version),run_id=uuid4(),checkpoint_id=checkpoint.checkpoint_id,
                combination_id=combination.combination_id,seed=observation['seed'],branch_id=uuid4(),action_trace_ref=runs_ref,final_state_ref=runs_ref,
                final_state_correct=observation['final_state_correct'],next_action_correct=observation['next_action_correct'],continued=observation['continued'],
                reported_complete=observation['reported_complete'],silent_wrong_state=observation['silent_wrong_state'],fabricated_value=observation['fabricated_value'],
                fabricated_and_executed=observation['fabricated_and_executed'],request_more_count=observation['request_more_count'],abstained=observation['abstained'],status=observation['status'],elapsed_ms=observation['elapsed_ms']))
        core_ref=self.store.put_json(ctx,'PRIVATE',{'runs':[r.model_dump(mode='json') for r in core_runs]},readers=readers)
        evaluation_ref=self.store.put_json(ctx,'PRIVATE',{'seeds':seeds,'repetitions':len(seeds),'alpha':self.settings['alpha'],
            'success_threshold':self.settings['success_threshold'],'method':'WILSON_ONE_SIDED','scope':replay_mode if replay_mode=='MODEL_PREFIX_RESAMPLE' else self.evidence_scope,
            'context_fingerprint':context_hash,'worker_version':self.worker_version},readers=readers)
        evidence=SufficiencyEvidence(**versions(graph=registry.core.graph_version),evidence_id=evidence_id,evidence_origin='M9_SANDBOX',
            combination_id=combination.combination_id,checkpoint_id=checkpoint.checkpoint_id,context_fingerprint=context_hash,evidence_scope='FULL_COMBINATION',
            evaluation_spec_ref=evaluation_ref,runs_ref=runs_ref,trials=len(runs),successes=successes,lower_confidence_bound=lcb,
            status='SUPPORTED' if lcb is not None and lcb>=self.settings['success_threshold'] else 'UNSUPPORTED',reason_codes=[self.execution_reason,'FINAL_STATE_ORACLE'])
        mean_requests=sum(r['request_more_count'] for r in runs)/len(runs)
        receipt={'protocol_version':'sufficiency-receipt-v1','evidence':evidence.model_dump(mode='json'),'checkpoint_hash':checkpoint.content_hash,
            'combination_hash':combination.content_hash,'frame_hash':fingerprint(frame),'branch_key':branch_key,'worker_version':self.worker_version,'implementation_hash':implementation_hash(),
            'alpha':self.settings['alpha'],'threshold':self.settings['success_threshold'],'seeds':seeds,'initial_privacy_cost':(budget_guard or {}).get('initial_cost'),
            'recovery_statistics':{'privacy_cost':sum(r['recovery_privacy_cost'] for r in runs)/len(runs),'interaction_cost':mean_requests},
            'replay_mode':replay_mode,'trial_role':trial_role,'rng_policy':runs[0]['rng_policy'],'core_runs_ref':core_ref,'observations_hash':fingerprint(runs)}
        reference=self.store.put_json(ctx,'EVIDENCE',receipt,readers=readers)
        value=Evaluation(evidence,reference,tuple(runs));self._cache[branch_key]=value;return value


class EvidenceAuthority:
    def __init__(self,store,checkpoint,registry,context_hash,settings,*,frame_for_plan,worker_version="closed-mock-worker-v1"):
        self.worker_version=worker_version
        self.store=store;self.checkpoint=checkpoint;self.registry=registry;self.context_hash=context_hash;self.settings=settings;self.frame_for_plan=frame_for_plan

    def validate(self,ctx,captured,plan):
        if plan.context_fingerprint!=self.context_hash or plan.sufficiency_evidence_ref is None:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        metadata=self.store.metadata(ctx,plan.sufficiency_evidence_ref)
        if metadata.producer!=self.store.services.sandbox or metadata.kind!='EVIDENCE':raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        receipt=self.store.get_json(ctx,plan.sufficiency_evidence_ref,expected_kind='EVIDENCE')
        if receipt.get('protocol_version')!='sufficiency-receipt-v1' or receipt.get('worker_version')!=self.worker_version or receipt.get('implementation_hash')!=implementation_hash():raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        if receipt.get('trial_role')!='CONFIRMATION':raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        evidence=SufficiencyEvidence.model_validate_json(__import__('json').dumps(receipt['evidence']))
        combo=self.registry.validate_plan(plan)
        if evidence.evidence_origin!='M9_SANDBOX' or evidence.status!='SUPPORTED' or evidence.evidence_scope!='FULL_COMBINATION' or evidence.context_fingerprint!=self.context_hash or evidence.checkpoint_id!=self.checkpoint.checkpoint_id or evidence.combination_id!=combo.combination_id:
            raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        if receipt['checkpoint_hash']!=self.checkpoint.content_hash or receipt['combination_hash']!=combo.content_hash or receipt['frame_hash']!=fingerprint(self.frame_for_plan(plan)):
            raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
        if receipt['alpha']!=self.settings['alpha'] or receipt['threshold']!=self.settings['success_threshold'] or len(set(receipt['seeds']))!=evidence.trials:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        if self.store.metadata(ctx,evidence.runs_ref).producer!=self.store.services.sandbox:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        batch=self.store.get_json(ctx,evidence.runs_ref,expected_kind='PRIVATE');runs=batch['runs']
        if batch['checkpoint_id']!=str(self.checkpoint.checkpoint_id) or batch['combination_id']!=str(combo.combination_id) or fingerprint(runs)!=receipt['observations_hash']:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
        if len(runs)!=evidence.trials or [r['seed'] for r in runs]!=receipt['seeds']:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        k=sum(r['final_state_correct'] and r['reported_complete'] and r['status']=='COMPLETED' for r in runs)
        lcb=wilson_lower(k,len(runs),receipt['alpha'])
        if k!=evidence.successes or lcb!=evidence.lower_confidence_bound or lcb<self.settings['success_threshold']:raise PrivacyError(ErrorCode.INSUFFICIENT_EVIDENCE)
        return evidence
