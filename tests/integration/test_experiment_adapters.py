import copy,json,subprocess,sys
import pytest

from agent_privacy.experiments.dataset import make_case,write_dataset
from agent_privacy.experiments.runner import engineering_case
from agent_privacy.workflow.engine import WorkflowEngine
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.integration,pytest.mark.preparation]


@pytest.mark.parametrize('domain',['commerce','calendar','messaging','travel'])
def test_single_step_has_real_answer_oracle_and_no_mutation(tmp_path,domain):
    case=make_case(domain,'query_value','development',11)
    with WorkflowEngine(ROOT,work_dir=tmp_path,overrides={'agent':{'abstention_probability':0.0}}) as engine:
        result=engine.run(domain,task=case.task,fixture=case.fixture)
        assert result.summary['task_success'],result.summary
        assert result.summary['tool_calls']==1 and result.summary['safe_deliveries']==1
        assert not result.private_trace['environment']['writes']
        assert result.summary['selected_confirmation_trials']==20
        assert result.summary['actual_m9_trials']>=40
        assert result.summary['actual_m9_trials']==sum(result.summary['actual_m9_trials_by_role'].values())
        assert all(e.evidence.successes==20 for e in engine._selected_runs)
        for e in engine._selected_runs:
            receipt=engine.store.get_json(engine.services.context('optimizer',__import__('uuid').UUID(result.summary['mission_id'])),e.reference,expected_kind='EVIDENCE')
            assert receipt['trial_role']=='CONFIRMATION' and min(receipt['seeds'])==100000


@pytest.mark.parametrize('method',['B0','B1','B2','B3','B4','B5'])
def test_all_controls_execute_only_in_closed_study_scope(method):
    case=make_case('commerce','query_value','development',4)
    result=engineering_case(ROOT,case,method,canary_secret=b's'*32,overrides={'agent':{'abstention_probability':0.0}})
    assert result.summary['scope']=='ISOLATED_SYNTHETIC_STUDY_CONTROL'
    assert result.summary['safe_deliveries']==0 and result.summary['actual_m9_trials']==0
    assert result.summary['formal_experiments_run'] is False
    if method=='B0':
        assert result.summary['task_success'] and result.summary['production_policy_violations']>0
        assert result.summary['sensitive_fields_exposed']>0


def test_no_sandbox_ablation_cannot_publish_and_measurement_is_retained():
    case=make_case('messaging','query_value','development',4)
    result=engineering_case(ROOT,case,'A08_NO_M9_SANDBOX',canary_secret=b's'*32,overrides={'agent':{'abstention_probability':0.0}})
    assert result.summary['error_code']=='EVIDENCE_UNAVAILABLE'
    assert not result.summary['task_success'] and result.summary['safe_deliveries']==0
    assert result.summary['actual_sandbox_processes']==0 and result.summary['canary_telemetry']['mapping_exposed'] is False


def test_study_run_cli_defaults_to_dry_run_and_execute_without_protocol_is_denied(tmp_path):
    dataset=tmp_path/'cases.jsonl';write_dataset([make_case('commerce','query_value','test',0)],dataset)
    output=tmp_path/'must-not-exist';base=[sys.executable,'-m','agent_privacy','study','run','--project-root',str(ROOT),'--dataset',str(dataset),'--output',str(output),'--method','B7']
    result=subprocess.run(base,capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and json.loads(result.stdout)['execution_started'] is False and not output.exists()
    refused=subprocess.run([*base,'--execute'],capture_output=True,text=True,timeout=30)
    assert refused.returncode==2 and not output.exists() and 'Traceback' not in refused.stderr


def test_oracle_uses_real_mock_recovery_and_never_releases_a_production_response(tmp_path):
    from agent_privacy.experiments.oracle import oracle_case
    from agent_privacy.experiments.variants import StudyEngine
    case=make_case('commerce','query_value','test',4)
    with StudyEngine(ROOT,'B7',work_dir=tmp_path,canary_secret=b's'*32,overrides={'agent':{'abstention_probability':0.0}}) as engine:
        result=oracle_case(engine,case,limit=2)
        assert result['oracle_scope']=='FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY'
        assert result['evaluated']==2 and result['search_kind']=='EMPIRICAL_APPROXIMATE'
        assert result['best'] is not None and result['best']['recovery_interaction_cost']>0
        assert engine.evaluator.trials==40 and not engine._receipts
