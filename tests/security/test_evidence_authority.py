from uuid import uuid4
import pytest

from agent_privacy.broker.reconstruction import Enforcer
from agent_privacy.common.errors import PrivacyError
from agent_privacy.sandbox.evaluation import EvidenceAuthority
from tests.phase4_helpers import replay_case,evaluate

pytestmark=[pytest.mark.security,pytest.mark.phase4]


def ready_plan(h,evaluation,ref=None):
    return h.plan.model_copy(update={'plan_status':'READY_FOR_ENFORCEMENT','evidence_origin':'M9_SANDBOX','evidence_status':'M9_SUPPORTED',
        'sufficiency_evidence_ref':ref or evaluation.reference,'assurance':'EMPIRICAL_LCB'})


def test_real_producer_scope_trial_counts_and_candidate_hash_are_rechecked(tmp_path):
    h=replay_case(tmp_path);ev=evaluate(h)
    authority=EvidenceAuthority(h.engine.store,h.checkpoint,h.registry,h.context_hash,h.engine.runtime['sandbox'],frame_for_plan=lambda _:h.frame)
    ctx=h.engine.services.context('enforcer',h.mission);plan=ready_plan(h,ev)
    assert authority.validate(ctx,h.captured,plan).successes==20
    receipt=h.engine.store.get_json(ctx,ev.reference,expected_kind='EVIDENCE')
    fake=h.engine.store.put_json(h.engine.services.context('optimizer',h.mission),'PRIVATE',receipt,readers=[h.engine.services.enforcer])
    with pytest.raises(PrivacyError):authority.validate(ctx,h.captured,ready_plan(h,ev,fake))
    receipt['evidence']['successes']=19
    corrupt=h.engine.store.put_json(h.engine.services.context('sandbox',h.mission),'EVIDENCE',receipt,readers=[h.engine.services.enforcer])
    with pytest.raises(PrivacyError):authority.validate(ctx,h.captured,ready_plan(h,ev,corrupt))
    with pytest.raises(PrivacyError):authority.validate(ctx,h.captured,plan.model_copy(update={'context_fingerprint':'0'*64}))


def test_code_change_invalidates_receipt_and_private_write_failure_spends_nothing(tmp_path,monkeypatch):
    h=replay_case(tmp_path);ev=evaluate(h);ctx=h.engine.services.context('enforcer',h.mission)
    authority=EvidenceAuthority(h.engine.store,h.checkpoint,h.registry,h.context_hash,h.engine.runtime['sandbox'],frame_for_plan=lambda _:h.frame)
    plan=ready_plan(h,ev);receipt=h.engine.store.get_json(ctx,ev.reference,expected_kind='EVIDENCE');receipt['implementation_hash']='0'*64
    wrong=h.engine.store.put_json(h.engine.services.context('sandbox',h.mission),'EVIDENCE',receipt,readers=[h.engine.services.enforcer])
    with pytest.raises(PrivacyError):authority.validate(ctx,h.captured,ready_plan(h,ev,wrong))
    ledger=h.engine.ledger;before=ledger.private_state(h.mission)
    ledger.quote(ctx,plan,h.registry,h.costs,captured=h.captured)
    original=h.engine.store.put_json
    def failing(context,kind,value,**kwargs):
        if context.principal_id==h.engine.services.enforcer and kind=='PRIVATE':raise OSError('synthetic store failure')
        return original(context,kind,value,**kwargs)
    monkeypatch.setattr(h.engine.store,'put_json',failing)
    enforcer=Enforcer(h.engine.store,h.renderer,authority=authority,policy=h.engine.policy,candidate_registry=h.registry,ledger=ledger)
    with pytest.raises(OSError):enforcer.enforce(ctx,h.captured,plan)
    assert ledger.private_state(h.mission)==before


def test_exploration_receipt_cannot_authorize_delivery(tmp_path):
    h=replay_case(tmp_path);ev=evaluate(h,trial_role='EXPLORATION')
    authority=EvidenceAuthority(h.engine.store,h.checkpoint,h.registry,h.context_hash,h.engine.runtime['sandbox'],frame_for_plan=lambda _:h.frame)
    with pytest.raises(PrivacyError):authority.validate(h.engine.services.context('enforcer',h.mission),h.captured,ready_plan(h,ev))
