import pytest

from agent_privacy.workflow.kernel import MockEnvironment, synthetic_fixture, task_for, warm_zones


@pytest.mark.parametrize(('stamp', 'correct'), [
    ('2026-11-18T14:00:00Z', True), ('2026-11-18T14:00:00+00:00', True),
    ('2026-11-18T09:00:00-05:00', True), ('2026-11-18T09:00:00Z', False),
    ('2026-11-18T14:00:00', False), ('invalid', False),
])
def test_calendar_final_state_scores_the_instant(stamp, correct):
    warm_zones(['America/New_York'])
    fixture = synthetic_fixture('calendar', 0)
    event = fixture['records']['alpha']
    event['timezone'] = 'America/New_York'
    environment = MockEnvironment(fixture)
    result = {'event_id':event['id'], 'start_utc':stamp, 'status':'CONFIRMED'}
    environment.state['writes'] = [result]
    environment.state['results'] = {event['id']:result.copy()}
    assert environment.oracle(task_for('calendar')) is correct
