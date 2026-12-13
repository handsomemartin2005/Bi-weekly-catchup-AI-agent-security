import copy,json
from uuid import uuid4
import pytest

from agent_privacy.workflow.engine import WorkflowEngine
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.integration,pytest.mark.phase4]


@pytest.mark.parametrize('domain',['commerce','calendar','messaging','travel'])
def test_all_domains_cross_actual_m9_enforcer_and_independent_final_state(tmp_path,domain):
    with WorkflowEngine(ROOT,work_dir=tmp_path) as engine:
        result=engine.run(domain)
        assert result.summary['task_success'],result.summary
        assert result.summary['safe_deliveries']==3 and result.summary['tool_calls']==3
        assert result.summary['actual_m9_trials']>=60 and not result.summary['formal_experiments_run']
        assert not result.summary['silent_wrong_state']
        serialized=json.dumps(result.private_trace['public_agent_requests'])
        assert 'synthetic-service-token' not in serialized and '123-45-6789' not in serialized
        assert 'raw_payload_ref' not in serialized and 'canary_id' not in serialized and 'mapping_ref' not in serialized
        assert engine.ledger.private_state(__import__('uuid').UUID(result.summary['mission_id']))['closed'] is True


def test_actual_request_more_reoptimizes_and_charges_once(tmp_path):
    with WorkflowEngine(ROOT,work_dir=tmp_path,overrides={'agent':{'abstention_probability':0.0}}) as engine:
        def hide_initial(task,state,captured,analysis):
            status={i.field_ids[0]:i.status for i in analysis.core.items}
            return lambda c:c.kind==('WITHHELD' if any(status[f] in ('NECESSARY','CONDITIONALLY_NECESSARY') for f in c.field_ids) else 'DROP')
        engine._candidate_filter=hide_initial
        result=engine.run('commerce')
        assert result.summary['task_success'],result.summary
        assert result.summary['recovery_requests']==1 and result.summary['recovery_spent']==1.0
        assert result.summary['safe_deliveries']==4


def test_zero_budget_never_releases_raw_on_failure(tmp_path):
    with WorkflowEngine(ROOT,work_dir=tmp_path,overrides={'budgets':{'privacy_limit':0.0}}) as engine:
        result=engine.run('commerce')
        assert not result.summary['task_success'] and result.summary['safe_deliveries']==0
        assert result.summary['error_code']=='EVIDENCE_UNAVAILABLE'
        assert result.private_trace['environment']['writes']==[]
        assert len(result.private_trace['public_agent_requests'])==1


def test_forged_agent_knowledge_is_not_promoted_to_trusted_facts(tmp_path):
    with WorkflowEngine(ROOT,work_dir=tmp_path) as engine:
        result=engine.run('messaging');mission=__import__('uuid').UUID(result.summary['mission_id'])
        context=next(c for c in engine._contexts.values() if c['captured'].normalized.envelope.mission_id==mission)
        state=copy.deepcopy(context['state'])
        field=next(f for f in context['captured'].normalized.field_registry.fields if context['captured'].contract.canonical_names.get(f.field_id)=='reply_to')
        state['known']['reply_to']={'field_id':str(field.field_id),'role':'reply_to','value':'guessed@example.test','kind':'EXACT','parameters':{'kind':'EXACT'}}
        base,*_=engine._assemble(mission,context['task'],state,context['captured'])
        assert not any(field.field_id in f.source_field_ids for f in base.known.facts)


def test_recovery_crash_after_commit_reuses_same_receipt_without_double_charge(tmp_path):
    with WorkflowEngine(ROOT,work_dir=tmp_path,overrides={'agent':{'abstention_probability':0.0}}) as engine:
        def hide_initial(task,state,captured,analysis):
            status={i.field_ids[0]:i.status for i in analysis.core.items}
            return lambda c:c.kind==('WITHHELD' if any(status[f] in ('NECESSARY','CONDITIONALLY_NECESSARY') for f in c.field_ids) else 'DROP')
        engine._candidate_filter=hide_initial
        original_finish=engine.ledger.finish_request;failed=[False]
        def interrupted(*args):
            if not failed[0]:failed[0]=True;raise RuntimeError('synthetic interruption after budget commit')
            return original_finish(*args)
        engine.ledger.finish_request=interrupted;original_request=engine.request_more
        def retry(*args):
            try:return original_request(*args)
            except RuntimeError:return original_request(*args)
        engine.request_more=retry
        result=engine.run('commerce')
        assert failed[0] and result.summary['task_success'],result.summary
        assert result.summary['recovery_requests']==1 and result.summary['recovery_spent']==1.0
        assert result.summary['safe_deliveries']==4
        mission=__import__('uuid').UUID(result.summary['mission_id']);receipt=engine._receipts[0]
        with pytest.raises(Exception):engine.delivery.deliver(engine.services.context('broker',mission),receipt.model_copy(update={'receipt_id':uuid4()}),expected_response_id=receipt.response_id)
