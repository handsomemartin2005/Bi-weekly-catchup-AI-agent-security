from uuid import uuid4
import pytest

from agent_privacy.runtime.support import wire
from tests.runtime_helpers import harness,tool_spec

pytestmark=[pytest.mark.unit,pytest.mark.phase1]


def test_declared_required_is_not_necessity_and_unknown_fields_remain(tmp_path,dictionary_snapshot):
    *_,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    schema={'type':'object','properties':{'id':{'type':'string'},'email':{'type':'string','x-personal':True,'x-sensitive-labels':['C2.EMAIL']}},'required':['email'],'additionalProperties':False}
    result=capture.capture(mission,'a',tool_spec(capture.store,mission,schema),wire({'id':'A','email':'synthetic@example.test','undeclared':'private'}))
    bindings=result.contract.core.binding.items
    assert next(b for b in bindings if b.schema_field_path=='/email').schema_required is True
    assert result.contract.core.validation.status=='MISMATCH'
    assert any(b.status=='UNDECLARED_FIELD' for b in bindings)
    assert len(result.normalized.field_registry.fields)==3
    assert not any(hasattr(b,'task_necessary') for b in bindings)


def test_inferred_contract_never_infers_safe_behavior(tmp_path,dictionary_snapshot):
    *_,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    result=capture.capture(mission,'a',tool_spec(capture.store,mission,None),wire({'id':'A'}))
    contract=result.contract.core.contract
    assert contract.source=='INFERRED' and contract.behavior.retry_semantics=='UNKNOWN'
    assert not result.contract.declared_paths


@pytest.mark.parametrize('schema,status',[
    ({'type':'object','properties':{'value':{'type':'string','nullable':True}}},'VALID'),
    ({'type':'object','properties':{'value':{'$ref':'#/$defs/x'}},'$defs':{'x':{'type':['string','null']}}},'VALID'),
    ({'type':'object','if':{'properties':{'x':{'const':1}}}},'UNSUPPORTED'),
    ({'$ref':'https://external.invalid/schema'},'UNSUPPORTED'),
])
def test_core_openapi_nullable_local_refs_and_unsupported_keywords(tmp_path,dictionary_snapshot,schema,status):
    *_,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    result=capture.capture(mission,'a',tool_spec(capture.store,mission,schema),wire({'value':None}))
    assert result.contract.core.validation.status==status
