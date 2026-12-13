import copy
import pytest

from agent_privacy.common.errors import PrivacyError
from agent_privacy.privacy_cost.model import PrivacyCostModel
from tests.phase3_helpers import setup_phase3

pytestmark=[pytest.mark.unit,pytest.mark.phase3]


def test_nonnegative_cost_and_precision_monotonicity(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);costs={c.candidate_id:c.cost for c in h.costs.costs}
    field=h.fields['/email'].field_id
    kinds={c.kind:costs[c.candidate_id] for c in h.registry.core.candidates if c.field_ids==[field]}
    assert kinds['EXACT'].privacy_score>=kinds['MASKED'].privacy_score>=kinds['WITHHELD'].privacy_score==0
    assert all(c.privacy_score>=0 and c.uncertainty_upper>=c.privacy_score for c in costs.values())
    assert all('NOT_HARM_PROBABILITY' in c.reason_codes for c in costs.values())


def test_invalid_weights_fail_closed(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);bad=copy.deepcopy(h.cfg['cost']);bad['sensitivity']['C1']=-1
    with pytest.raises(PrivacyError):PrivacyCostModel(bad)
