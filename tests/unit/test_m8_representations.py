import copy,json
import pytest
from pydantic import TypeAdapter

from agent_privacy.common.errors import PrivacyError
from agent_privacy.representations.library import KINDS,transform_value
from agent_privacy.schemas.models import TransformParameters
from tests.phase3_helpers import setup_phase3
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.unit,pytest.mark.phase3]
SPECS=json.loads((ROOT/'configs/representation_specs.json').read_text(encoding='utf-8'))
PARAMS=TypeAdapter(TransformParameters)


@pytest.mark.parametrize('parameters,value,expected',[
    ({'kind':'EXACT'},'synthetic','synthetic'),({'kind':'DROP'},'synthetic',None),({'kind':'WITHHELD'},'synthetic',None),
    ({'kind':'MASKED','template_id':'MASK_V1','prefix_count':0,'suffix_count':4},'123456789','*****6789'),
    ({'kind':'BOOLEAN','predicate_id':'NONEMPTY'},0,True),({'kind':'ENUM','mapping_id':'PRESENCE_V1'},'a','PRESENT'),
    ({'kind':'RANGE','binning_spec_id':'TENS_V1'},37,{'lower':30,'upper':40}),
    ({'kind':'AGGREGATE','operation':'SUM','grouping_spec_id':None},[2,3],5),
    ({'kind':'COARSE_TEXT','template_id':'TOPIC_V1','vocabulary_id':'TOPICS_V1'},'my clinic diagnosis','health'),
])
def test_actual_transformations(parameters,value,expected):
    params=PARAMS.validate_python(parameters)
    assert transform_value(params.kind,value,params,specs=SPECS)==expected


def test_handle_is_purpose_bound_and_never_contains_raw_reference_or_value(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);field=h.fields['/id']
    candidate=next(c for c in h.registry.core.candidates if c.field_ids==[field.field_id] and c.kind=='OPAQUE_HANDLE')
    result=h.library.transform('OPAQUE_HANDLE','ORD-A',candidate.transformation_parameters,field_id=field.field_id)
    token=result['handle'];assert 'ORD-A' not in token and field.value_ref not in token
    assert h.library.vault.resolve(h.mission,token,'mock.action','id')=='ORD-A'
    with pytest.raises(PrivacyError):h.library.vault.resolve(h.mission,token,'mail.send','recipient')
    with pytest.raises(PrivacyError):h.library.vault.resolve(__import__('uuid').uuid4(),token,'mock.action','id')
    assert set(h.library.specs)==set(KINDS)
    descriptor=h.store.get_json(h.services.context('enforcer',h.mission),candidate.preview_ref)
    assert 'preview' not in descriptor and 'ORD-A' not in json.dumps(descriptor)


def test_atomic_candidates_and_registered_parameters(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);members={h.fields[p].field_id for p in ('/amount','/currency')}
    assert any(set(c.field_ids)==members for c in h.registry.core.candidates)
    with pytest.raises(PrivacyError):h.registry.combination([h.registry.core.candidates[0].candidate_id])
    with pytest.raises(PrivacyError):transform_value('MASKED','secret',PARAMS.validate_python({'kind':'MASKED','template_id':'ARBITRARY','prefix_count':0,'suffix_count':1}),specs=SPECS)
