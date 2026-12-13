import hashlib
import json
from uuid import uuid4
import pytest

from agent_privacy.common.errors import PrivacyError
from agent_privacy.normalization.normalizer import validate_normalized
from agent_privacy.runtime.support import versions,wire
from agent_privacy.schemas.models import ResponseEnvelope
from tests.runtime_helpers import harness

pytestmark=[pytest.mark.unit,pytest.mark.phase1]


def normalize(h,payload,fmt='JSON',mission=None,call='read'):
    services,store,ids,norm,*_=h;mission=mission or uuid4();ctx=services.context('broker',mission)
    ref,digest=store.capture(ctx,call,payload,readers=[services.normalizer,services.enforcer])
    env=ResponseEnvelope(**versions(),response_id=ids.response_id(mission,call),mission_id=mission,tool_name='mock.read',tool_call_id=call,
        received_at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc),source_format=fmt,raw_payload_ref=ref,normalization_status='QUARANTINED',content_hash=digest,tool_contract_ref=None)
    return norm.normalize(services.context('normalizer',mission),env)


def test_tree_flat_registry_arrays_null_empty_and_escaped_keys(tmp_path,dictionary_snapshot):
    h=harness(tmp_path,snapshot=dictionary_snapshot);services,store,*_=h;mission=uuid4()
    data={'rows':[{'id':'a'},{'id':'a'},None,{},[]],'a/b':{'~x':'synthetic'}}
    result=normalize(h,wire(data),mission=mission);validate_normalized(result)
    fields={f.source_path:f for f in result.field_registry.fields}
    assert fields['/rows/0/id'].field_id!=fields['/rows/1/id'].field_id
    assert fields['/rows/2'].data_type=='NULL' and fields['/rows/3'].data_type=='OBJECT' and fields['/rows/4'].data_type=='ARRAY'
    ctx=services.context('enforcer',mission)
    assert store.value(ctx,fields['/a~1b/~0x'].value_ref)=='synthetic'
    second=normalize(h,wire(data),mission=mission)
    assert {f.source_path:f.field_id for f in second.field_registry.fields}=={p:f.field_id for p,f in fields.items()}
    assert store.object_count(services.context('root',mission),'RAW')==1


@pytest.mark.parametrize('value',[None,False,17,1.25,'synthetic',[],{}])
def test_root_scalars_and_empty_containers(tmp_path,dictionary_snapshot,value):
    h=harness(tmp_path,snapshot=dictionary_snapshot);result=normalize(h,wire(value))
    assert len(result.field_registry.fields)==1
    assert h[1].value(h[0].context('enforcer',result.envelope.mission_id),result.field_registry.fields[0].value_ref)==value


def test_xml_copy_has_raw_lineage_and_precise_index_location(tmp_path,dictionary_snapshot):
    h=harness(tmp_path,snapshot=dictionary_snapshot);result=normalize(h,b'<root a="x"><item>one</item><item>two</item></root>','XML')
    store=h[1];ctx=h[0].context('normalizer',result.envelope.mission_id)
    target=next(f for f in result.field_registry.fields if f.source_path=='/children/1/text')
    assert store.value(ctx,target.value_ref)=='two'
    copy=store.get_json(ctx,result.normalized_copy_refs[0],expected_kind='NORMALIZED')
    document=store.get_json(ctx,copy['offset_map_ref'],expected_kind='DOCUMENT')
    assert document['raw_ref']==result.envelope.raw_payload_ref
    assert document['source_map']['/children/1/text']['xpath']=='/*[1]/*[2]/text()'


@pytest.mark.parametrize('payload,fmt',[(b'{"x":1,"x":2}','JSON'),(b'{"x":1e999}','JSON'),(b'bad json','JSON'),
    (b'<!DOCTYPE root [<!ENTITY x SYSTEM "file:///secret">]><root>&x;</root>','XML'),(b'\xff','TEXT'),(b'x','OTHER')])
def test_parse_failures_never_return_raw_payload(tmp_path,dictionary_snapshot,payload,fmt):
    with pytest.raises(PrivacyError):normalize(harness(tmp_path,snapshot=dictionary_snapshot),payload,fmt)


def test_structural_validator_rejects_wrong_registry_scope_and_location(tmp_path,dictionary_snapshot):
    result=normalize(harness(tmp_path,snapshot=dictionary_snapshot),wire({'x':[1,2]}))
    first=result.field_registry.fields[0]
    for bad in [
        result.model_copy(update={'tree':result.tree.model_copy(update={'response_id':uuid4()})}),
        result.model_copy(update={'field_registry':result.field_registry.model_copy(update={'fields':[first.model_copy(update={'source_path':'/wrong'}),*result.field_registry.fields[1:]]})}),
    ]:
        with pytest.raises(PrivacyError):validate_normalized(bad)
