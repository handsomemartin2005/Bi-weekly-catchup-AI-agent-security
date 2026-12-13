from __future__ import annotations

from itertools import product
import math
from uuid import uuid4

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import (
    FieldDecision,GroupDecision,RecoveryPolicy,ResponsePlan,OptimizationResult,ModuleResult,ModuleFailure,
)


class ConstrainedOptimizer:
    def __init__(self,store,settings,policy,cost_settings,*,success_threshold,rank_privacy=True,rank_recovery=True):
        self.store=store;self.settings=settings;self.policy=policy;self.cost_settings=cost_settings;self.threshold=success_threshold
        self.rank_privacy=rank_privacy;self.rank_recovery=rank_recovery

    def ranking_privacy_total(self,combination,assessment,registry):
        costs={c.candidate_id:c.cost.privacy_score for c in assessment.costs}
        return math.fsum(costs[cid] if self.rank_privacy else float(registry.by_id[cid].kind not in ('DROP','WITHHELD')) for cid in combination.candidate_ids)

    @staticmethod
    def candidate_key(registry,candidate):
        return (tuple(sorted(registry.fields[fid].source_path for fid in candidate.field_ids)),candidate.kind,candidate.transformation_parameters.model_dump_json())

    def combination_key(self,registry,combination):
        return tuple(sorted(self.candidate_key(registry,registry.by_id[cid]) for cid in combination.candidate_ids))

    def proposals(self,captured,registry,analysis,costs,*,method='beam',candidate_filter=None):
        if captured.contract.core.validation.status!='VALID':raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        if captured.contract.core.contract.source!='DECLARED' and not self.policy.settings['allow_inferred_release']:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
        cost={c.candidate_id:(c.cost.privacy_score if self.rank_privacy else float(registry.by_id[c.candidate_id].kind not in ('DROP','WITHHELD'))) for c in costs.costs};necessity={i.field_ids[0]:i for i in analysis.core.items if i.group_id is None}
        choices=[]
        for unit in registry.units:
            available=[]
            outcomes={}
            for candidate in registry.core.candidates:
                if set(candidate.field_ids)!=set(unit.field_ids):continue
                if not self.policy.permits(captured,candidate.field_ids,candidate.kind):reason='POLICY'
                elif candidate_filter and not candidate_filter(candidate):reason='WORKFLOW'
                else:
                    reason='ELIGIBLE'
                    available.append(candidate)
                outcomes[str(candidate.candidate_id)]=reason
            distinct={}
            for c in available:distinct.setdefault(c.transformation_parameters.model_dump_json(),c)
            available=list(distinct.values())
            if getattr(self,'observer',None):
                eligible={str(candidate.candidate_id) for candidate in available}
                self.observer.emit('filter',outcomes={key:'DUPLICATE' if status=='ELIGIBLE' and key not in eligible else status for key,status in outcomes.items()})
            if not available:raise PrivacyError(ErrorCode.NO_FEASIBLE_PLAN)
            def heuristic(c):
                penalty=0.0
                if c.kind in ('DROP','WITHHELD'):
                    states={necessity[fid].status for fid in c.field_ids}
                    if states&{'NECESSARY','CONDITIONALLY_NECESSARY'}:penalty=self.settings['necessary_omission_penalty']
                    elif 'UNKNOWN' in states:penalty=self.settings['unknown_omission_penalty']
                return cost[c.candidate_id]+penalty
            choices.append(sorted(available,key=lambda c:(heuristic(c),cost[c.candidate_id],self.candidate_key(registry,c))))
        seeds=[]
        for mode in ('EXACT','WITHHELD'):
            seed=[]
            for options in choices:
                chosen=next((c for c in options if c.kind==mode),options[0]);seed.append(chosen.candidate_id)
            seeds.append(tuple(seed))
        if method=='exact':
            count=1
            for options in choices:count*=len(options)
            if count>self.settings['exact_combination_limit']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            generated=[tuple(c.candidate_id for c in combination) for combination in product(*choices)]
        elif method=='greedy':
            generated=[tuple(options[0].candidate_id for options in choices)]
            best=[next((c for c in options if c.kind=='EXACT'),options[0]) for options in choices]
            for i,options in enumerate(choices):
                for c in options:
                    candidate=list(best);candidate[i]=c;generated.append(tuple(x.candidate_id for x in candidate))
        else:
            beam=[(0.0,())]
            for options in choices:
                additions=[]
                for prior,ids in beam:
                    for c in options:
                        state={necessity[fid].status for fid in c.field_ids};penalty=0.0
                        if c.kind in ('DROP','WITHHELD'):
                            penalty=self.settings['necessary_omission_penalty'] if state&{'NECESSARY','CONDITIONALLY_NECESSARY'} else self.settings['unknown_omission_penalty'] if 'UNKNOWN' in state else 0.0
                        additions.append((prior+cost[c.candidate_id]+penalty,(*ids,c.candidate_id)))
                beam=sorted(additions,key=lambda item:(item[0],tuple(self.candidate_key(registry,registry.by_id[cid]) for cid in item[1])))[:self.settings['beam_width']]
                if getattr(self,'observer',None):
                    self.observer.emit('beam',expanded=len(additions),kept=len(beam),
                        surviving_prefixes=[list(map(str,ids)) for _,ids in beam])
            generated=[ids for _,ids in beam]
        unique={}
        for ids in [*seeds,*generated]:
            combo=registry.combination(ids);unique[combo.combination_id]=combo
        return list(unique.values())

    def optimize(self,ctx,inputs,*,captured,registry,analysis,context_fingerprint,evidence_refs=None):
        evidence_refs=evidence_refs or {};recovery_stats={}
        costs={c.candidate_id:c.cost.privacy_score for c in inputs.costs.costs};combos={c.combination_id:c for c in inputs.combinations}
        actual_scores={cid:math.fsum(costs[x] for x in c.candidate_ids) for cid,c in combos.items()}
        scores={cid:self.ranking_privacy_total(c,inputs.costs,registry) for cid,c in combos.items()}
        available=[];synthetic=[]
        for evidence in inputs.sufficiency_evidence:
            combo=combos.get(evidence.combination_id)
            if combo is None or evidence.context_fingerprint!=context_fingerprint or evidence.evidence_scope!='FULL_COMBINATION':continue
            if evidence.status!='SUPPORTED' or evidence.lower_confidence_bound is None:continue
            if evidence.evidence_origin=='SYNTHETIC_TEST':synthetic.append((scores[combo.combination_id],combo,evidence));continue
            ref=evidence_refs.get(evidence.evidence_id)
            if ref is None:continue
            try:
                metadata=self.store.metadata(ctx,ref)
                payload=self.store.get_json(ctx,ref,expected_kind='EVIDENCE')
                if metadata.producer!=self.store.services.sandbox or payload.get('protocol_version')!='sufficiency-receipt-v1' or payload.get('evidence')!=evidence.model_dump(mode='json'):continue
            except PrivacyError:continue
            # The configured threshold is not inferred from an observed all-success run.
            if evidence.lower_confidence_bound>=self.threshold:
                stats=payload.get('recovery_statistics',{})
                recovery_stats[evidence.evidence_id]=stats
                rank=scores[combo.combination_id]+(float(stats.get('privacy_cost',0))+self.cost_settings['recovery_lambda']*float(stats.get('interaction_cost',0)) if self.rank_recovery else 0.0)
                available.append((rank,combo,evidence))
        if available:
            _,combo,evidence=min(available,key=lambda v:(v[0],self.combination_key(registry,v[1])));state='READY_FOR_ENFORCEMENT';origin='M9_SANDBOX';evidence_status='M9_SUPPORTED'
        elif synthetic:
            _,combo,evidence=min(synthetic,key=lambda v:(v[0],self.combination_key(registry,v[1])));state='SYNTHETIC_TEST_ONLY';origin='SYNTHETIC_TEST';evidence_status=state
        elif combos:
            combo=min(combos.values(),key=lambda c:(scores[c.combination_id],self.combination_key(registry,c)));evidence=None;state='EVIDENCE_UNAVAILABLE';origin='NONE';evidence_status=state
        else:
            value=OptimizationResult(**versions(graph=inputs.graph_version),status='NO_FEASIBLE_PLAN',candidate_plan=None,reason_codes=['NO_FEASIBLE_PLAN'])
            return ModuleResult(**versions(graph=inputs.graph_version),status='INCONCLUSIVE',value=value,failure=None)
        field_decisions=[];group_decisions=[];necessity={i.field_ids[0]:i for i in analysis.core.items if i.group_id is None}
        evidence_ref=None
        if evidence is not None:
            # Preserve the actual producer: only M9 may mint EVIDENCE. The optimizer
            # records a pointer, never republishes a copied object as trusted M9.
            evidence_ref=evidence_refs.get(evidence.evidence_id)
            if evidence_ref is None:raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        trace=self.store.put_json(ctx,'PRIVATE',{'combination':combo.model_dump(mode='json'),'reason':state},readers=[self.store.services.enforcer,self.store.services.sandbox])
        detected={}
        for d in inputs.detections.detections:detected.setdefault(d.field_id,set()).add(d.category)
        for cid in combo.candidate_ids:
            c=registry.by_id[cid];fid=c.field_ids[0];kind=c.kind
            args=dict(field_id=fid,source_path=registry.fields[fid].source_path,candidate_id=cid,representation_id=c.representation_id,
                decision='ALLOW' if kind=='EXACT' else 'DROP' if kind=='DROP' else 'WITHHOLD' if kind=='WITHHELD' else 'TRANSFORM',
                transformation_parameters=c.transformation_parameters,necessity_score=necessity[fid].score,
                sensitivity_labels=sorted(set().union(*(detected.get(f,set()) for f in c.field_ids))),confidence=None,reason_codes=['HARD_CONSTRAINTS_CHECKED',state],evidence_refs=[trace])
            if c.group_id is None:field_decisions.append(FieldDecision(**args))
            else:group_decisions.append(GroupDecision(**args,group_id=c.group_id,member_field_ids=c.field_ids))
        plan=ResponsePlan(**versions(graph=inputs.graph_version),plan_id=uuid4(),plan_status='READY_FOR_ENFORCEMENT' if available else 'CANDIDATE_ONLY',
            evidence_origin=origin,evidence_status=evidence_status,response_id=registry.response_id,mission_id=ctx.mission_id,tool_call_id=captured.normalized.envelope.tool_call_id,
            plan_version='0.1.0',field_decisions=field_decisions,group_decisions=group_decisions,withheld_paths=[registry.fields[f].source_path for cid in combo.candidate_ids if registry.by_id[cid].kind in ('DROP','WITHHELD') for f in registry.by_id[cid].field_ids],
            confidence=evidence.lower_confidence_bound if evidence and available else None,assurance='EMPIRICAL_LCB' if available else 'INCONCLUSIVE',reason_codes=[state],
            recovery_policy=RecoveryPolicy(enabled=True,policy_ref=inputs.policy.content_ref,budget_ref=inputs.budget.limits_ref,
                permitted_field_ids=[i.field_ids[0] for i in analysis.core.items if i.status in ('NECESSARY','CONDITIONALLY_NECESSARY','UNKNOWN')],
                permitted_representations=['EXACT','MASKED','BOOLEAN','ENUM','RANGE','OPAQUE_HANDLE'],purpose_codes=['TASK_CONTINUATION']),
            continuation_token_ref=None,source_map_ref=trace,privacy_cost=actual_scores[combo.combination_id],recovery_cost=float(recovery_stats.get(evidence.evidence_id,{}).get('interaction_cost',0)) if evidence else 0.0,sufficiency_evidence_ref=evidence_ref,
            combination_id=combo.combination_id,context_fingerprint=context_fingerprint,budget_revision=inputs.budget.revision)
        result=OptimizationResult(**versions(graph=inputs.graph_version),status=state,candidate_plan=plan,reason_codes=[state])
        outer='OK' if available else 'PARTIAL' if synthetic else 'EVIDENCE_UNAVAILABLE'
        failure=ModuleFailure(code='EVIDENCE_UNAVAILABLE',retryability='UNKNOWN',evidence_ref=None,trace_id=ctx.trace_id) if outer=='EVIDENCE_UNAVAILABLE' else None
        return ModuleResult(**versions(graph=inputs.graph_version),status=outer,value=result,failure=failure)
