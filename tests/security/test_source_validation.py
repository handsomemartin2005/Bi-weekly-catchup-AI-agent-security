from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.dictionary.loader import load_dictionary, M1_ROOT

pytestmark=pytest.mark.security


def update(path,change):
    obj=json.loads(path.read_text(encoding='utf-8'));change(obj)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


@pytest.mark.parametrize('attack,expected',[
    ('tamper_source',ErrorCode.INTEGRITY_MISMATCH),
    ('wrong_cross_hash',ErrorCode.INTEGRITY_MISMATCH),
    ('missing_validator_id',ErrorCode.RULE_INVALID),
    ('drop_unused_icd_validator',ErrorCode.RULE_INVALID),
    ('wrong_source_root',ErrorCode.SOURCE_PATH_INVALID),
    ('wrong_stage_order',ErrorCode.SCHEMA_INVALID),
    ('cooccurrence_as_identity',ErrorCode.SCHEMA_INVALID),
    ('missing_validator_as_pass',ErrorCode.SCHEMA_INVALID),
    ('lexicon_as_confirmed',ErrorCode.SCHEMA_INVALID),
    ('false_file_version',ErrorCode.VERSION_INCOMPATIBLE),
    ('false_implementation',ErrorCode.VALIDATOR_UNRESOLVED),
    ('wrong_cross_categories',ErrorCode.RULE_INVALID),
    ('extra_source',ErrorCode.SOURCE_LOCK_INVALID),
    ('missing_source',ErrorCode.SOURCE_FILE_MISSING),
    ('duplicate_lock_entry',ErrorCode.SOURCE_LOCK_INVALID),
    ('lock_path_escape',ErrorCode.SOURCE_PATH_INVALID),
])
def test_source_and_composition_attacks_fail_closed(bundle_copy,attack,expected):
    root=bundle_copy;pipeline=root/'dictionary/pipeline_manifest.yaml';lock=root/'configs/source_lock.json'
    if attack=='tamper_source':
        p=root/M1_ROOT/'DETECTION_POLICY.yaml';p.write_bytes(p.read_bytes()+b' ')
    elif attack=='wrong_cross_hash':update(pipeline,lambda o:o['cross_category_rules'][0].update(sha256='0'*64))
    elif attack=='missing_validator_id':update(pipeline,lambda o:o.update(validators=[v for v in o['validators'] if v['validator_id']!='valid_calendar_date']))
    elif attack=='drop_unused_icd_validator':update(pipeline,lambda o:o.update(validators=[v for v in o['validators'] if v['validator_id']!='icd_version_lookup']))
    elif attack=='wrong_source_root':update(pipeline,lambda o:o.update(source_root='..'))
    elif attack=='wrong_stage_order':update(pipeline,lambda o:o['stage_order'].reverse())
    elif attack=='cooccurrence_as_identity':update(pipeline,lambda o:o['safeguards'].update(cooccurrence_may_assert_same_subject=True))
    elif attack=='missing_validator_as_pass':update(pipeline,lambda o:o['safeguards'].update(missing_validator_may_pass=True))
    elif attack=='lexicon_as_confirmed':update(pipeline,lambda o:o['safeguards'].update(broad_lexicon_may_confirm_subcategory=True))
    elif attack=='false_file_version':update(pipeline,lambda o:o['validator_files'][0].update(artifact_version='9.9.9'))
    elif attack=='false_implementation':update(pipeline,lambda o:o['validators'][0].update(status='IMPLEMENTED',implementation_version='forged',implementation_sha256='0'*64))
    elif attack=='wrong_cross_categories':update(pipeline,lambda o:o['cross_category_rules'][0].update(categories=['C1']))
    elif attack=='extra_source':(root/'sources/extra.txt').write_text('synthetic_private',encoding='utf-8')
    elif attack=='missing_source':(root/M1_ROOT/'DETECTION_POLICY.yaml').unlink()
    elif attack=='duplicate_lock_entry':update(lock,lambda o:o['archives'][0]['files'].append(o['archives'][0]['files'][0]))
    elif attack=='lock_path_escape':update(lock,lambda o:o['archives'][0]['files'][0].update(path='../synthetic_private'))
    with pytest.raises(PrivacyError) as error:load_dictionary(root)
    assert error.value.code==expected
    assert 'synthetic_private' not in str(error.value)


def test_parser_still_rejects_duplicate_keys_with_consistent_file_hashes(bundle_copy):
    root=bundle_copy;relative=M1_ROOT+'/regex_patterns/identity/cn_id_card.yaml';path=root/relative
    raw=path.read_text(encoding='utf-8').replace('"category": "C1"','"category": "C1", "category": "C1"')
    path.write_text(raw,encoding='utf-8');payload=path.read_bytes()
    def relock(o):
        item=next(f for a in o['archives'] for f in a['files'] if f['path']==relative)
        item.update(bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest())
    update(root/'configs/source_lock.json',relock)
    with pytest.raises(PrivacyError) as error:load_dictionary(root)
    assert error.value.code==ErrorCode.DUPLICATE_KEY


def test_taxonomy_cannot_be_relabelled_even_with_consistent_hashes(bundle_copy):
    root=bundle_copy;relative=M1_ROOT+'/manifest.yaml';path=root/relative
    update(path,lambda o:o['categories'][0].update(name_en='Changed'))
    payload=path.read_bytes();digest=hashlib.sha256(payload).hexdigest()
    def relock(o):
        next(f for a in o['archives'] for f in a['files'] if f['path']==relative).update(bytes=len(payload),sha256=digest)
    update(root/'configs/source_lock.json',relock)
    update(root/'dictionary/pipeline_manifest.yaml',lambda o:o['source_manifest'].update(sha256=digest))
    with pytest.raises(PrivacyError) as error:load_dictionary(root)
    assert error.value.code==ErrorCode.RULE_INVALID


def test_loading_sources_never_requires_network(project_root,monkeypatch):
    import socket
    def forbidden(*a,**k):raise AssertionError('Network access forbidden')
    monkeypatch.setattr(socket,'create_connection',forbidden)
    assert load_dictionary(project_root).source_files_verified==323
