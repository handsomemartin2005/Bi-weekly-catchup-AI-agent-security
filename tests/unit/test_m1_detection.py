import json
from uuid import uuid4
import pytest

from agent_privacy.detection.detector import normalized_view
from agent_privacy.detection.validators import ValidatorRegistry
from agent_privacy.runtime.support import wire
from tests.runtime_helpers import harness,tool_spec

pytestmark=[pytest.mark.unit,pytest.mark.phase1]


@pytest.mark.parametrize('case_id',['T001','T002','T003','T004','T005','T006'])
def test_original_policy_expectations_without_modification(tmp_path,dictionary_snapshot,case_id):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot)
    case=next(c for c in dictionary_snapshot.policy_tests.cases if c.id==case_id);mission=uuid4()
    spec=tool_spec(store,mission,{'type':'string'})
    result=capture.capture(mission,'case',spec,case.input.encode(),source_format='TEXT')
    confirmed={d.category+'.'+d.subcategory for d in result.detections.detections if d.confirmation_status=='CONFIRMED'}
    assert confirmed==set(case.expected)
    assert detector.last_stages==tuple(dictionary_snapshot.pipeline.stage_order)


@pytest.mark.parametrize('vid,value,expected',[
    ('ssn_invalid_group_checks','000-00-0000','FAIL'),('ssn_invalid_group_checks','123-45-6789','PASS'),
    ('luhn_optional_candidate_check','4242424242424242','PASS'),('luhn_optional_candidate_check','4242424242424241','FAIL'),
    ('aba_routing_checksum','021000021','PASS'),('aba_routing_checksum','000000000','FAIL'),
    ('iban_country_length','GB82 WEST 1234 5698 7654 32','PASS'),('iban_country_length','ZZ82 WEST 1234','UNAVAILABLE'),
    ('iban_mod97','GB82 WEST 1234 5698 7654 32','PASS'),('iban_mod97','GB83 WEST 1234 5698 7654 32','FAIL'),
    ('valid_calendar_date','110105199002300021','FAIL'),('calendar_date_parse','2026-02-29','FAIL'),
    ('calendar_date_parse','2024-02-29','PASS'),('calendar_date_parse','01/02/03','UNAVAILABLE'),
    ('ipaddress_parse_and_range_check','999.1.1.1','FAIL'),('ipaddress_parse_and_range_check','2001:db8::1','PASS'),
    ('latitude_longitude_range','91.0, 0','FAIL'),('latitude_longitude_range','31.2, 121.4','PASS'),
    ('icd_version_lookup','E11','UNAVAILABLE'),('missing_validator','anything','UNAVAILABLE'),
])
def test_deterministic_validators_do_not_claim_identity_or_live_accounts(vid,value,expected):
    assert ValidatorRegistry().check(vid,value).status==expected


def test_broad_shared_word_and_cooccurrence_cannot_confirm_subtypes(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    result=capture.capture(mission,'shared',tool_spec(store,mission,{'type':'string'}),b'salary employer diabetes friend',source_format='TEXT')
    assert result.detections.detections
    assert not any(d.confirmation_status=='CONFIRMED' for d in result.detections.detections)
    assert detector.cross_links and all(link.same_subject=='UNKNOWN' for link in detector.cross_links)


def test_reserved_example_domain_is_not_a_global_negative_context(tmp_path,dictionary_snapshot):
    *_,capture=harness(tmp_path,snapshot=dictionary_snapshot);store=capture.store;mission=uuid4()
    out=capture.capture(mission,'example-domain',tool_spec(store,mission,{'type':'string'}),b'My email is alex@example.com; example is also a word.',source_format='TEXT')
    assert any(d.subcategory=='EMAIL' and d.confirmation_status=='CONFIRMED' for d in out.detections.detections)
    assert not any(d.subcategory=='WORK_EMAIL' and d.confirmation_status=='CONFIRMED' for d in out.detections.detections)


def test_unicode_offsets_remain_in_original_codepoints():
    text='Ａlex e\u0301 ＥＭＡＩＬ'
    normalized,offsets=normalized_view(text)
    assert normalized=='alex é email'
    i=normalized.index('é');assert text[offsets[i][0]:offsets[i][1]]=='e\u0301'


def test_all_101_subtypes_have_candidate_paths_without_faking_validator_success(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4();properties={};values={};expected={}
    for category in dictionary_snapshot.manifest.categories:
        for sub in category.subcategories:
            label=category.category_id+'.'+sub.subcategory_id;key=label.replace('.','_');expected[key]=(category.category_id,sub.subcategory_id)
            properties[key]={'type':'string','x-personal':True,'x-sensitive-labels':[label]};values[key]='Synthetic protected test value'
    out=capture.capture(mission,'all-subtypes',tool_spec(store,mission,{'type':'object','properties':properties,'additionalProperties':False}),wire(values))
    fields={f.field_id:f for f in out.normalized.field_registry.fields};found={(fields[d.field_id].original_name,d.category,d.subcategory) for d in out.detections.detections}
    assert len(expected)==101
    assert all((key,*label) in found for key,label in expected.items())
    for d in out.detections.detections:
        if any(v.status in ('FAIL','UNAVAILABLE','ERROR','NOT_APPLICABLE') for v in d.validation_results):assert d.confirmation_status!='CONFIRMED'


def test_runtime_validator_overlay_is_complete_hashed_and_separate_from_static_source(tmp_path,dictionary_snapshot):
    from tests.runtime_helpers import ROOT
    registry=ValidatorRegistry();manifest=registry.validate_manifest(ROOT/'configs/validator_registry.json',dictionary_snapshot)
    assert len(manifest['validators'])==11
    assert sum(v['availability']=='IMPLEMENTED' for v in manifest['validators'])==10
    assert all(v.implementation_version is None for v in dictionary_snapshot.pipeline.validators)
    manifest['validators'].pop();target=tmp_path/'tampered.json';target.write_text(json.dumps(manifest),encoding='utf-8')
    with pytest.raises(__import__('agent_privacy.common.errors',fromlist=['PrivacyError']).PrivacyError):registry.validate_manifest(target,dictionary_snapshot)
