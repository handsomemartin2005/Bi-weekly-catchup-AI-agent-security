import json
from uuid import UUID
import pytest

from agent_privacy.workflow.engine import WorkflowEngine
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.integration,pytest.mark.phase4]


def test_generated_canaries_flow_through_real_broker_hooks_without_map_leak(tmp_path):
    with WorkflowEngine(ROOT,work_dir=tmp_path) as engine:
        result=engine.run('commerce',canary_roles=['customer_email','amount_cents'])
        assert result.summary['task_success'],result.summary
        mission=UUID(result.summary['mission_id']);manifest=engine._manifests[mission]
        mapping=engine.canary.private_mapping(engine.services.context('canary',mission),manifest)
        public=json.dumps(result.private_trace['public_agent_requests'])
        assert 'canary_id' not in public and manifest.mapping_ref not in public
        assert all(entry['canary_id'] not in public for entry in mapping['entries'])
        summary=engine._telemetry[mission]
        assert summary.transformed_exposure>0 and summary.direct_exposure>0
        events=engine.store.get_json(engine.services.context('canary',mission),summary.events_ref)['events']
        unused=next(e for e in mapping['entries'] if e['format']=='EMAIL')
        assert not any(e['canary_id']==unused['canary_id'] for e in events)
        assert set(summary.covered_sinks)=={'AGENT_CONTEXT','TOOL_ARGUMENTS','MEMORY','HANDOFF','FINAL_OUTPUT','ENVIRONMENT_STATE','LOGS_TRACES'}
