import pytest

from agent_privacy.necessity.analysis import NecessityAnalyzer
from tests.phase3_helpers import setup_phase3

pytestmark=[pytest.mark.unit,pytest.mark.phase3]


def test_required_field_can_be_unnecessary_and_optional_future_field_is_needed(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot)
    status={h.registry.fields[i.field_ids[0]].source_path:i for i in h.analysis.core.items}
    assert status['/email'].status=='UNNECESSARY'
    assert status['/id'].status=='NECESSARY'
    assert status['/future_token'].status=='CONDITIONALLY_NECESSARY'
    assert status['/future_token'].downstream_paths and len(status['/future_token'].downstream_paths[0])==4


def test_absence_of_use_without_closed_dataflow_is_unknown(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot,closed=False)
    assert next(i for i in h.analysis.core.items if i.field_ids==[h.fields['/email'].field_id]).status=='UNKNOWN'


def test_atomic_group_member_is_conditionally_needed(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot,direct=('/amount',),future=())
    currency=next(i for i in h.analysis.core.items if i.field_ids==[h.fields['/currency'].field_id])
    assert currency.status=='CONDITIONALLY_NECESSARY' and 'MUST_CO_OCCUR' in currency.constraint_flags


def test_task_change_changes_necessity_without_relabelling_schema(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot,direct=('/email',),future=())
    item=next(i for i in h.analysis.core.items if i.field_ids==[h.fields['/email'].field_id])
    assert item.status=='NECESSARY'
