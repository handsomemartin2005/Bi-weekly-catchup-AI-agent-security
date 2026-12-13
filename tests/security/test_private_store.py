from dataclasses import replace
from datetime import datetime,timezone,timedelta
import json,sqlite3
from uuid import uuid4
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent_privacy.broker.store import SecureStore
from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.common.ids import IdRegistry
from agent_privacy.runtime.support import Services

pytestmark=[pytest.mark.security,pytest.mark.phase1]


def test_single_encrypted_raw_record_acl_alias_and_clean_audit(tmp_path):
    services=Services.create();store=SecureStore(tmp_path/'private.sqlite3',services);mission=uuid4()
    broker=services.context('broker',mission);normal=services.context('normalizer',mission);detector=services.context('detector',mission)
    raw=b'{"email":"synthetic-secret@example.test"}'
    ref,digest=store.capture(broker,'call',raw,readers=[services.normalizer])
    assert store.capture(broker,'call',raw,readers=[services.normalizer])[0]==ref
    assert store.object_count(services.context('root',mission),'RAW')==1
    with pytest.raises(PrivacyError):store.capture(broker,'call',b'changed')
    alias=store.alias(normal,ref,'/email',readers=[services.detector])
    assert store.value(detector,alias)=='synthetic-secret@example.test'
    with pytest.raises(PrivacyError):store.read_bytes(detector,ref)
    with pytest.raises(PrivacyError):store.read_bytes(services.context('normalizer',uuid4()),ref)
    with pytest.raises(PrivacyError):store.read_bytes(normal.model_copy(update={'purpose_code':'OTHER_PURPOSE'}),ref)
    assert b'synthetic-secret' not in (tmp_path/'private.sqlite3').read_bytes()
    logs=json.dumps([e.model_dump(mode='json') for e in store.audit.events()])
    assert 'synthetic-secret' not in logs and ref not in logs and alias not in logs and digest not in logs


def test_expiry_revoke_and_ciphertext_tampering(tmp_path):
    services=Services.create();clock=[datetime.now(timezone.utc).timestamp()]
    store=SecureStore(tmp_path/'p.sqlite3',services,clock=lambda:clock[0]);mission=uuid4();ctx=services.context('broker',mission)
    ref=store.put_json(ctx,'PRIVATE',{'secret':'synthetic'},ttl=1)
    clock[0]+=2
    with pytest.raises(PrivacyError) as error:store.get_json(ctx,ref)
    assert error.value.code==ErrorCode.REF_EXPIRED
    clock[0]-=2;ref=store.put_json(ctx,'PRIVATE',{'secret':'synthetic'})
    store.revoke(services.context('root',mission),ref)
    with pytest.raises(PrivacyError):store.get_json(ctx,ref)
    ref=store.put_json(ctx,'PRIVATE',{'secret':'synthetic'})
    with sqlite3.connect(store.path) as db:db.execute('UPDATE objects SET payload=? WHERE ref=?',(b'bad',ref))
    with pytest.raises(PrivacyError) as error:store.get_json(ctx,ref)
    assert error.value.code==ErrorCode.INTEGRITY_MISMATCH


def test_optimizer_cannot_forge_sandbox_evidence(tmp_path):
    services=Services.create();store=SecureStore(tmp_path/'p.sqlite3',services);mission=uuid4()
    with pytest.raises(PrivacyError):store.put_json(services.context('optimizer',mission),'EVIDENCE',{'origin':'M9_SANDBOX'})


def test_store_reopen_requires_external_key_and_same_service_identity(tmp_path):
    services=Services.create();key=AESGCM.generate_key(bit_length=256);mission=uuid4();ctx=services.context('broker',mission)
    store=SecureStore(tmp_path/'p.sqlite3',services,key=key);ref=store.put_json(ctx,'PRIVATE',{'value':'synthetic'})
    assert SecureStore(store.path,services,key=key).get_json(ctx,ref)=={'value':'synthetic'}
    with pytest.raises(PrivacyError):SecureStore(store.path,services).get_json(ctx,ref)


def test_runtime_id_paths_are_keyed_metadata_not_cleartext(tmp_path):
    key=b'x'*32;ids=IdRegistry(tmp_path/'ids.sqlite3',path_key=key);mission=uuid4();response=ids.response_id(mission,'private-call-name')
    fid=ids.identity(mission,response,'/synthetic-private-key',kind='FIELD')
    assert b'synthetic-private-key' not in ids.path.read_bytes() and b'private-call-name' not in ids.path.read_bytes()
    assert IdRegistry(ids.path,path_key=key).identity(mission,response,'/synthetic-private-key',kind='FIELD')==fid
    with pytest.raises(PrivacyError):IdRegistry(ids.path,path_key=b'z'*32)
