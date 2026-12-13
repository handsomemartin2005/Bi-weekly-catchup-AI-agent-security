from uuid import uuid4
import json
import pytest

from agent_privacy.broker.adapter import ProtectedDelivery
from agent_privacy.broker.reconstruction import Reconstructor,Enforcer
from agent_privacy.common.errors import PrivacyError,ErrorCode
from agent_privacy.runtime.support import wire
from tests.runtime_helpers import harness,tool_spec,draft_plan

pytestmark=[pytest.mark.integration,pytest.mark.phase1]


def test_capture_quarantine_candidate_reconstruction_is_not_delivery(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    schema={'type':'object','properties':{'id':{'type':'string'},'email':{'type':'string'}}}
    captured=capture.capture(mission,'a',tool_spec(store,mission,schema),wire({'id':'A','email':'synthetic-secret@example.test'}))
    renderer=Reconstructor(store);plan=draft_plan(store,captured,drop=['/email']);ctx=services.context('enforcer',mission)
    preview=renderer.rebuild(ctx,captured,plan)
    assert preview.payload=={'id':'A'}
    adapter=ProtectedDelivery(store)
    with pytest.raises(PrivacyError) as error:Enforcer(store,renderer).enforce(ctx,captured,plan)
    assert error.value.code==ErrorCode.EVIDENCE_UNAVAILABLE
    assert adapter.history(mission)==[]
    safe=adapter.error(services.context('broker',mission),captured.normalized.envelope.response_id,error.value.code)
    assert safe.status=='ERROR' and 'synthetic-secret' not in json.dumps(adapter.history(mission))


def test_forged_ready_marker_without_authoritative_evidence_is_rejected(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    captured=capture.capture(mission,'a',tool_spec(store,mission,{'type':'string'}),b'synthetic secret',source_format='TEXT')
    plan=draft_plan(store,captured)
    fake=plan.model_copy(update={'plan_status':'READY_FOR_ENFORCEMENT','evidence_origin':'M9_SANDBOX','evidence_status':'M9_SUPPORTED','assurance':'EMPIRICAL_LCB','sufficiency_evidence_ref':plan.source_map_ref})
    with pytest.raises(PrivacyError) as error:Enforcer(store,Reconstructor(store)).enforce(services.context('enforcer',mission),captured,fake)
    assert error.value.code==ErrorCode.EVIDENCE_UNAVAILABLE


def test_plan_missing_field_or_wrong_identity_is_rejected(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    captured=capture.capture(mission,'a',tool_spec(store,mission,{'type':'object','properties':{'x':{'type':'integer'},'y':{'type':'integer'}}}),wire({'x':1,'y':2}))
    plan=draft_plan(store,captured);renderer=Reconstructor(store);ctx=services.context('enforcer',mission)
    for wrong in [plan.model_copy(update={'field_decisions':plan.field_decisions[:1]}),plan.model_copy(update={'response_id':uuid4()})]:
        with pytest.raises(PrivacyError):renderer.rebuild(ctx,captured,wrong)


def test_unprotected_tool_is_rejected_before_capture(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    from dataclasses import replace
    spec=tool_spec(store,mission,{'type':'string'})
    spec=replace(spec,identity=spec.identity.model_copy(update={'protection_status':'UNPROTECTED'}))
    with pytest.raises(PrivacyError) as error:capture.capture(mission,'a',spec,b'synthetic-private')
    assert error.value.code==ErrorCode.UNPROTECTED_TOOL
    assert store.object_count(services.context('root',mission),'RAW')==0
