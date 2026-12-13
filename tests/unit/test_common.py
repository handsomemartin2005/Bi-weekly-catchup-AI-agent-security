from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from uuid import uuid4

import pytest

from agent_privacy.common.errors import ErrorCode, PrivacyError, sanitized_error
from agent_privacy.common.ids import IdRegistry
from agent_privacy.common.versions import CONTRACT_SCHEMA_VERSION, VERSION_FIELDS, validate_versions

pytestmark=pytest.mark.unit


def test_ids_are_random_stable_persistent_and_instance_specific(tmp_path):
    mission=uuid4();path=tmp_path/'ids.sqlite3';registry=IdRegistry(path)
    response=registry.response_id(mission,'call-a')
    field=registry.identity(mission,response,'/items/0/id',kind='FIELD')
    assert field.version==4
    assert IdRegistry(path).response_id(mission,'call-a')==response
    assert IdRegistry(path).identity(mission,response,'/items/0/id',kind='FIELD')==field
    assert registry.identity(mission,response,'/items/1/id',kind='FIELD')!=field
    assert registry.identity(mission,response,'/items/0/id',kind='NODE')!=field
    assert registry.response_id(mission,'call-b')!=response
    assert registry.response_id(uuid4(),'call-a')!=response


def test_id_scope_conflicts_do_not_disclose_values(tmp_path):
    registry=IdRegistry(tmp_path/'ids.sqlite3');mission=uuid4();response=registry.response_id(mission,'a')
    for wrong in [uuid4()]:
        with pytest.raises(PrivacyError) as error:registry.identity(wrong,response,'/synthetic-private',kind='FIELD')
        assert str(error.value)=='ID_SCOPE_CONFLICT'
        assert 'synthetic-private' not in repr(error.value)
    for path,kind in [('not-a-pointer','FIELD'),('/a~2b','FIELD'),('/a','VALUE')]:
        with pytest.raises(PrivacyError):registry.identity(mission,response,path,kind=kind)


def test_concurrent_identity_requests_are_idempotent(tmp_path):
    registry=IdRegistry(tmp_path/'ids.sqlite3');mission=uuid4();response=registry.response_id(mission,'a')
    with ThreadPoolExecutor(max_workers=6) as pool:
        ids=list(pool.map(lambda _:registry.identity(mission,response,'/a',kind='FIELD'),range(24)))
    assert len(set(ids))==1


def test_corrupt_id_store_returns_closed_code(tmp_path):
    path=tmp_path/'ids.sqlite3';path.write_bytes(b'synthetic_private_not_a_database')
    with pytest.raises(PrivacyError) as error:IdRegistry(path)
    assert error.value.code==ErrorCode.ID_STORE_UNAVAILABLE
    assert 'synthetic_private' not in str(error.value)


def test_versions_require_explicit_null_and_exact_snapshot():
    expected={k:None for k in VERSION_FIELDS};expected['schema_version']=CONTRACT_SCHEMA_VERSION
    validate_versions(expected,expected)
    for value in [{k:v for k,v in expected.items() if k!='model_version'},{**expected,'schema_version':'1.0.0-design.1'},{**expected,'graph_version':'other'}]:
        with pytest.raises(PrivacyError) as error:validate_versions(value,expected)
        assert error.value.code==ErrorCode.VERSION_INCOMPATIBLE


def test_errors_are_closed_and_never_reflect_exception_inputs():
    assert len(ErrorCode)>25
    public=sanitized_error(ValueError('synthetic_secret sr_'+'A'*43))
    assert set(public)=={'code','trace_id'}
    assert public['code']=='INTERNAL_ERROR'
    assert 'synthetic_secret' not in json.dumps(public)
    failure=PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE).as_module_failure()
    assert failure.code=='EVIDENCE_UNAVAILABLE' and failure.evidence_ref is None
