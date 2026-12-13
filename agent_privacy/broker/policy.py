from __future__ import annotations

import unicodedata

from agent_privacy.common.errors import ErrorCode,PrivacyError


class PrivacyPolicy:
    def __init__(self,settings):self.settings=settings

    @staticmethod
    def labels(captured):
        out={}
        for d in captured.detections.detections:
            if d.confirmation_status!='REJECTED':out.setdefault(d.field_id,set()).add(d.category)
        return out

    def permits(self,captured,field_ids,kind):
        labels=self.labels(captured)
        for fid in field_ids:
            role=captured.contract.canonical_names.get(fid,'UNKNOWN')
            if role in self.settings['forbidden_roles'] and kind not in ('WITHHELD','DROP'):return False
            for category in labels.get(fid,()):
                allowed=self.settings['restricted_categories'].get(category)
                if allowed is not None and kind not in allowed:return False
        return True

    def validate_plan(self,captured,plan):
        if captured.contract.core.validation.status!='VALID':raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        if captured.contract.core.contract.source!='DECLARED' and not self.settings['allow_inferred_release']:
            raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
        if plan.contract_version!=captured.contract.core.contract.contract_version or plan.policy_version!=self.settings['version']:
            raise PrivacyError(ErrorCode.VERSION_INCOMPATIBLE)
        for d in [*plan.field_decisions,*plan.group_decisions]:
            ids=d.member_field_ids if hasattr(d,'member_field_ids') else [d.field_id]
            if not self.permits(captured,ids,d.transformation_parameters.kind):raise PrivacyError(ErrorCode.POLICY_DENIED)

    def validate_output(self,captured,plan,result,*,store=None,ctx=None):
        if store is None or ctx is None:return
        fields={f.field_id:f for f in captured.normalized.field_registry.fields};sensitive=set(self.labels(captured))|set(captured.contract.personal_fields)
        withheld=set(result.withheld_ids)&sensitive
        hidden=[store.value(ctx,fields[fid].value_ref) for fid in withheld]
        hidden=[unicodedata.normalize('NFKC',v).casefold() for v in hidden if isinstance(v,str) and v]
        def strings(value):
            if isinstance(value,str):yield value
            elif isinstance(value,list):
                for v in value:yield from strings(v)
            elif isinstance(value,dict):
                for k,v in value.items():yield k;yield from strings(v)
        for value in strings(result.payload):
            normalized=unicodedata.normalize('NFKC',value).casefold()
            for secret in hidden:
                if normalized==secret or len(secret)>=self.settings['min_substring_check_chars'] and secret in normalized:
                    raise PrivacyError(ErrorCode.POLICY_DENIED)
