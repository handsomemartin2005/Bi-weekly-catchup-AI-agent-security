import copy,math
from statistics import NormalDist
import pytest

from agent_privacy.common.errors import PrivacyError
from agent_privacy.sandbox.evaluation import wilson_lower,EvidenceAuthority
from tests.phase4_helpers import replay_case,evaluate

pytestmark=[pytest.mark.unit,pytest.mark.phase4]


def test_wilson_is_not_an_all_success_equals_one_shortcut():
    z=NormalDist().inv_cdf(0.95)
    assert wilson_lower(0,0,0.05) is None
    assert wilson_lower(0,20,0.05)==pytest.approx(0,abs=1e-14)
    assert wilson_lower(20,20,0.05)==pytest.approx(20/(20+z*z))
    assert wilson_lower(20,20,0.05)<1
    assert wilson_lower(19,20,0.05)<wilson_lower(20,20,0.05)
    for k,n in [(2,1),(-1,1),(0,-1)]:
        with pytest.raises(PrivacyError):wilson_lower(k,n,0.05)


def test_checkpoint_restores_all_components_without_aliasing(tmp_path):
    h=replay_case(tmp_path);manager=h.engine.checkpoints;ctx=h.engine.services.context('sandbox',h.mission)
    restored=manager.restore(ctx,h.checkpoint)
    assert restored['environment']==h.environment.snapshot()
    assert restored['agent']['rng_state'] and 'queue' in restored['environment'] and 'idempotency' in restored['environment']
    assert 'memory' in restored['agent'] and 'ledger' in restored
    restored['environment']['records']['alpha']['status']='MUTATED'
    again=manager.restore(ctx,h.checkpoint)
    assert again['environment']['records']['alpha']['status']=='PAID'
    with pytest.raises(PrivacyError):manager.restore(h.engine.services.context('sandbox',__import__('uuid').uuid4()),h.checkpoint)


def test_actual_replay_and_cold_prefix_agree_on_state_and_actions(tmp_path):
    h=replay_case(tmp_path);before=h.environment.snapshot()
    warm=evaluate(h);cold=evaluate(h,replay_mode='COLD_PREFIX')
    assert warm.evidence.evidence_origin=='M9_SANDBOX' and warm.evidence.successes==20
    assert cold.evidence.successes==20 and h.environment.snapshot()==before
    for a,b in zip(warm.runs,cold.runs):
        assert a['calls']==b['calls'] and a['final_state']==b['final_state']
        assert a['prefix_tool_calls']==0 and b['prefix_tool_calls']==1
    assert evaluate(h).reference==warm.reference
    assert h.engine.evaluator.trials==40
    assert h.engine.evaluator.trials_by_role=={'EXPLORATION':0,'CONFIRMATION':40}


def test_silent_wrong_state_is_rejected_despite_agent_report(tmp_path):
    h=replay_case(tmp_path,agent_mode='mock-always-complete-v1')
    # Restore a legitimate executed prefix; the suffix actor falsely claims done.
    result=evaluate(h)
    assert result.evidence.successes==0 and result.evidence.status=='UNSUPPORTED'
    assert all(r['silent_wrong_state'] for r in result.runs)
