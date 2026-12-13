from __future__ import annotations

from uuid import uuid4

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import SafeResponse
from agent_privacy.schemas.validation import validate_contract_json


class ProtectedDelivery:
    """The only history-writing API accepts a privately stored Enforcer receipt."""
    def __init__(self,store,*,ledger=None):self.store=store;self.ledger=ledger;self._history={};self._delivered={}

    def deliver(self,ctx,receipt,*,expected_response_id):
        if receipt.response_id!=expected_response_id:raise PrivacyError(ErrorCode.PLAN_INVALID)
        if self.ledger is None:raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        self.ledger.validate_receipt(ctx,receipt)
        metadata=self.store.metadata(ctx,receipt.safe_response_ref)
        if metadata.producer!=self.store.services.enforcer or metadata.kind!='PRIVATE':raise PrivacyError(ErrorCode.PLAN_INVALID)
        safe=validate_contract_json(SafeResponse,self.store.read_bytes(ctx,receipt.safe_response_ref,expected_kind='PRIVATE'))
        if safe.response_id!=receipt.response_id or safe.plan_id!=receipt.plan_id:raise PrivacyError(ErrorCode.PLAN_INVALID)
        key=(ctx.mission_id,receipt.receipt_id)
        if key not in self._delivered:
            self._history.setdefault(ctx.mission_id,[]).append(safe.model_dump(mode='json'));self._delivered[key]=safe
        return self._delivered[key].model_copy(deep=True)

    def error(self,ctx,response_id,code: ErrorCode):
        safe=SafeResponse(**versions(),response_id=response_id,plan_id=uuid4(),status='ERROR',payload={'code':code.value},
            safe_contract_id=uuid4(),withheld_field_ids=[],continuation_token=None,reason_codes=[code.value])
        self._history.setdefault(ctx.mission_id,[]).append(safe.model_dump(mode='json'))
        self.store.audit.record(ctx,'ADAPTER','MINIMAL_ERROR',reason_codes=[code.value],status='DENIED')
        return safe

    def history(self,mission):
        import copy
        return copy.deepcopy(self._history.get(mission,[]))
