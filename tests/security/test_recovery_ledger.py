import copy,json
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID,uuid4
import pytest

from agent_privacy.broker.recovery import DisclosureLedger
from agent_privacy.common.errors import PrivacyError
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import RequestMoreRequest
from tests.phase3_helpers import setup_phase3,optimization_input

pytestmark=[pytest.mark.security,pytest.mark.phase4]


def request(mission,token,field,*,rid=None,step=None,call='call'):
    return RequestMoreRequest(**versions(),mission_id=mission,tool_call_id=call,workflow_step_id=step or uuid4(),requested_field_ids=[field],purpose='TASK_CONTINUATION',requested_representation='EXACT',continuation_token=token,agent_reason='Synthetic test',request_id=rid or uuid4())


def test_scoped_single_use_nonce_and_release_without_budget_spend(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);clock=[1000.0]
    ledger=DisclosureLedger(tmp_path/'ledger.sqlite3',h.store,h.cfg['budgets'],clock=lambda:clock[0]);field=h.fields['/id'].field_id;step=uuid4()
    token=ledger.issue_token(h.mission,tool_call_id='call',workflow_step_id=step,field_ids=[field])
    req=request(h.mission,token,field,step=step);prior=ledger.reserve_request(req,max_privacy=1.0)
    assert prior['status']=='RESERVED' and ledger.reserve_request(req,max_privacy=1.0)==prior
    for bad in [req.model_copy(update={'mission_id':uuid4(),'request_id':uuid4()}),req.model_copy(update={'workflow_step_id':uuid4(),'request_id':uuid4()}),req.model_copy(update={'requested_field_ids':[uuid4()],'request_id':uuid4()}),req.model_copy(update={'request_id':uuid4()})]:
        with pytest.raises(PrivacyError):ledger.reserve_request(bad,max_privacy=1.0)
    ledger.release_request(h.mission,req.request_id)
    state=ledger.private_state(h.mission);assert state['privacy_spent']==state['recovery_spent']==0 and not state['reservations']
    ledger.reserve_request(req,max_privacy=1.0);clock[0]+=h.cfg['budgets']['token_ttl_seconds']+1
    assert not ledger.private_state(h.mission)['reservations']
    with pytest.raises(PrivacyError):ledger.reserve_request(req.model_copy(update={'request_id':uuid4()}),max_privacy=1.0)


def test_concurrent_reservations_cannot_exceed_budget(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);settings={**h.cfg['budgets'],'privacy_limit':1.0}
    ledger=DisclosureLedger(tmp_path/'ledger.sqlite3',h.store,settings);field=h.fields['/id'].field_id;step=uuid4()
    tokens=[ledger.issue_token(h.mission,tool_call_id='call',workflow_step_id=step,field_ids=[field]) for _ in range(12)]
    def reserve(token):
        try:ledger.reserve_request(request(h.mission,token,field,step=step),max_privacy=1.0);return True
        except PrivacyError:return False
    with ThreadPoolExecutor(max_workers=6) as pool:outcomes=list(pool.map(reserve,tokens))
    assert sum(outcomes)==1
    assert sum(e['privacy'] for e in ledger.private_state(h.mission)['reservations'].values())==1.0


def test_mission_close_revokes_all_recovery(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);ledger=DisclosureLedger(tmp_path/'ledger.sqlite3',h.store,h.cfg['budgets']);fid=h.fields['/id'].field_id;step=uuid4()
    token=ledger.issue_token(h.mission,tool_call_id='call',workflow_step_id=step,field_ids=[fid]);ledger.close_mission(h.mission)
    with pytest.raises(PrivacyError):ledger.reserve_request(request(h.mission,token,fid,step=step),max_privacy=1.0)
    with pytest.raises(PrivacyError):ledger.issue_token(h.mission,tool_call_id='call',workflow_step_id=step,field_ids=[fid])


def ledger_plan(h,ledger,*,kind='EXACT',prefix=0,suffix=4):
    from types import SimpleNamespace
    from agent_privacy.schemas.models import MaskedParameters
    fid=h.fields['/id'].field_id
    source=next(c for c in h.registry.core.candidates if c.field_ids==[fid] and c.kind==kind)
    if kind=='MASKED':source=source.model_copy(update={'transformation_parameters':MaskedParameters(kind='MASKED',template_id='MASK_V1',prefix_count=prefix,suffix_count=suffix)})
    registry=SimpleNamespace(by_id={source.candidate_id:source},fields=h.registry.fields)
    plan=SimpleNamespace(plan_id=uuid4(),response_id=h.registry.response_id,budget_revision=ledger.private_state(h.mission)['revision'],
        field_decisions=[SimpleNamespace(candidate_id=source.candidate_id)],group_decisions=[])
    plan.model_dump_json=lambda:json.dumps([str(plan.plan_id),source.model_dump(mode='json')],sort_keys=True)
    return plan,registry


def test_atomic_commit_retries_and_crash_result_are_durable(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);path=tmp_path/'ledger.sqlite3'
    ledger=DisclosureLedger(path,h.store,h.cfg['budgets']);fid=h.fields['/id'].field_id;step=uuid4()
    token=ledger.issue_token(h.mission,tool_call_id='call',workflow_step_id=step,field_ids=[fid]);req=request(h.mission,token,fid,step=step)
    ledger.reserve_request(req,max_privacy=10.0);plan,registry=ledger_plan(h,ledger)
    ctx=h.services.context('enforcer',h.mission)
    ref=h.store.put_json(ctx,'PRIVATE',{'safe':'durable'},readers=[h.services.broker])
    ledger.quote(ctx,plan,registry,h.costs,captured=h.captured,request_id=req.request_id)
    revision=ledger.commit_plan(ctx,plan,None,delivery_ref=ref)
    state=ledger.private_state(h.mission)
    assert ledger.commit_plan(ctx,plan,None,delivery_ref=ref)==revision
    assert ledger.private_state(h.mission)==state
    # Simulate loss of all process-local quotes before finish_request.
    restored=DisclosureLedger(path,h.store,h.cfg['budgets'])
    prior=restored.reserve_request(req,max_privacy=0)
    assert prior['status']=='PLAN_COMMITTED' and prior['result_ref']==ref
    restored.finish_request(h.mission,req.request_id,ref)
    assert restored.reserve_request(req,max_privacy=0)['status']=='COMMITTED'
    assert restored.private_state(h.mission)['privacy_spent']==state['privacy_spent']
    assert restored.private_state(h.mission)['request_count']==1
    with pytest.raises(PrivacyError):restored.reserve_request(req.model_copy(update={'request_id':uuid4()}),max_privacy=0)
    with pytest.raises(PrivacyError):restored.finish_request(h.mission,req.request_id,'different-ref')


def test_cumulative_mask_union_and_exact_history_are_monotone(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);ledger=DisclosureLedger(tmp_path/'ledger.sqlite3',h.store,h.cfg['budgets'],precision_caps={'order_id':0.8})
    ctx=h.services.context('enforcer',h.mission)
    plan,registry=ledger_plan(h,ledger,kind='MASKED',prefix=3,suffix=0)
    ledger.quote(ctx,plan,registry,h.costs,captured=h.captured);ledger.commit_plan(ctx,plan,None)
    plan,registry=ledger_plan(h,ledger,kind='MASKED',prefix=0,suffix=3)
    # ORD-A has length five; complementary slices reconstruct full value.
    with pytest.raises(PrivacyError):ledger.quote(ctx,plan,registry,h.costs,captured=h.captured)
    exact=DisclosureLedger(tmp_path/'exact.sqlite3',h.store,h.cfg['budgets'])
    for kind in ['EXACT','MASKED','EXACT']:
        plan,registry=ledger_plan(h,exact,kind=kind);increment=exact.quote(ctx,plan,registry,h.costs,captured=h.captured)
        if kind=='MASKED' or exact.private_state(h.mission)['disclosed']:assert increment==0
        exact.commit_plan(ctx,plan,None)
        assert all(e['precision']==1.0 for e in exact.private_state(h.mission)['disclosed'].values())


@pytest.mark.parametrize('bad',[float('nan'),float('inf'),-1,True])
def test_invalid_reservation_amounts_fail_closed(tmp_path,dictionary_snapshot,bad):
    h=setup_phase3(tmp_path/'runtime',dictionary_snapshot);ledger=DisclosureLedger(tmp_path/'ledger.sqlite3',h.store,h.cfg['budgets'])
    with pytest.raises(PrivacyError):ledger.reserve_request(request(h.mission,'unknown',h.fields['/id'].field_id),max_privacy=bad)
