from __future__ import annotations

from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import PrivacyCostVector,CandidateCost,CostAssessment
from agent_privacy.common.errors import ErrorCode,PrivacyError
import math


class PrivacyCostModel:
    def __init__(self,settings):
        values=[*settings['sensitivity'].values(),*settings['precision'].values(),settings['linkability'],settings['exposure'],settings['propagation'],settings['recovery_lambda'],settings['public_sensitivity'],settings['group_linkability']]
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<0 for x in values):raise PrivacyError(ErrorCode.POLICY_DENIED)
        if any(x>1 for x in settings['precision'].values()) or settings['uncertainty_multiplier']<1:raise PrivacyError(ErrorCode.POLICY_DENIED)
        self.settings=settings

    def candidate(self,candidate,registry,detections,*,known_field_ids=(),telemetry=None):
        known=set(known_field_ids);labels={}
        for record in detections.detections:
            if record.confirmation_status!='REJECTED':labels.setdefault(record.field_id,set()).add(record.category)
        features=registry.features[candidate.candidate_id];precision=features['precision']
        sensitivities=[max([self.settings['sensitivity'][c] for c in labels.get(fid,())] or [self.settings['public_sensitivity']]) for fid in candidate.field_ids if fid not in known]
        sensitivity=math.fsum(sensitivities)
        linkability=features['linkability']*float(self.settings['linkability'])
        exposure=float(self.settings['exposure']);propagation=float(self.settings['propagation'])
        if telemetry is not None:propagation+=min(1.0,float(telemetry.downstream_propagation)/max(1,len(candidate.field_ids)))
        privacy=sensitivity*precision*linkability*exposure*propagation
        return PrivacyCostVector(sensitivity=sensitivity,precision=precision,linkability=linkability,exposure=exposure,propagation=propagation,
            recovery=0.0,privacy_score=privacy,recovery_score=0.0,aggregate_score=privacy,uncertainty_lower=privacy,uncertainty_upper=privacy*self.settings['uncertainty_multiplier'],
            weight_version=self.settings['weight_version'],reason_codes=['ORDINAL_ENGINEERING_WEIGHTS','NOT_HARM_PROBABILITY'])

    def assess(self,registry,detections,*,known=None,telemetry=None):
        known_ids={fid for fact in known.facts if fact.representation=='EXACT' for fid in fact.source_field_ids} if known is not None else set()
        return CostAssessment(**versions(graph=registry.core.graph_version),response_id=registry.response_id,known_state_revision=known.revision if known else 0,
            costs=[CandidateCost(candidate_id=c.candidate_id,combination_id=None,cost=self.candidate(c,registry,detections,known_field_ids=known_ids,telemetry=telemetry)) for c in registry.core.candidates])

    def total(self,combination,assessment):
        costs={c.candidate_id:c.cost for c in assessment.costs if c.candidate_id is not None}
        return math.fsum(costs[cid].privacy_score for cid in combination.candidate_ids)
