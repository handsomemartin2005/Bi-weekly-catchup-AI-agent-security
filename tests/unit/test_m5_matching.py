from types import SimpleNamespace
from uuid import uuid4
import json
import pytest

from agent_privacy.graph.knowledge import GraphBuilder
from agent_privacy.graph.matching import GraphMatcher,similarity
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import FieldRecord,FieldRegistry,ContractBinding,ContractBindingItem,GraphSnapshot

pytestmark=[pytest.mark.unit,pytest.mark.phase2]


class MetadataStore:
    def __init__(self):
        self.services=SimpleNamespace(necessity=uuid4(),optimizer=uuid4(),enforcer=uuid4(),sandbox=uuid4())
    def put_json(self,*args,**kwargs):return 'sr_'+'A'*43


@pytest.mark.parametrize('canonical,expected',[('email','CANONICAL_EXACT'),('contact','ALIAS'),('email contact','SEMANTIC'),('unrelated','UNMATCHED')])
def test_matching_tiers_without_live_normalizer_or_broker(canonical,expected):
    store=MetadataStore();builder=GraphBuilder(store,None);tool=SimpleNamespace(tool_id=uuid4(),version='1.0')
    builder.node('ToolVersion',str(tool.tool_id)+'@1.0');node=builder.node('CanonicalField','email')
    alias=builder.node('SemanticConcept','contact');builder.edge(alias,node,'ALIAS_OF')
    graph=GraphSnapshot(**versions(graph='graph-v1'),snapshot_id=uuid4(),nodes=list(builder.nodes.values()),edges=list(builder.edges.values()),source_refs=[],content_hash='0'*64,validation_status='VALIDATED',published_at=None)
    from agent_privacy.graph.knowledge import logical_hash
    graph=graph.model_copy(update={'content_hash':logical_hash(graph)})
    rid=uuid4();fid=uuid4()
    field=FieldRecord(field_id=fid,response_id=rid,node_id=uuid4(),source_path='/value',parent_path='',original_name='value',canonical_name='UNKNOWN',value_ref='sr_'+'A'*43,data_type='STRING',language=None,region=None,normalization_status='ORIGINAL',schema_binding_ref=None,contract_binding_ref=None)
    normal=SimpleNamespace(envelope=SimpleNamespace(response_id=rid),field_registry=FieldRegistry(**versions(),response_id=rid,fields=[field]))
    binding=ContractBinding(**versions(),response_id=rid,contract_id=uuid4(),items=[ContractBindingItem(field_id=fid,schema_field_path='/value',schema_required=False,status='BOUND',evidence=[])])
    contract=SimpleNamespace(core=SimpleNamespace(contract=SimpleNamespace(tool=tool),binding=binding),canonical_names={fid:canonical})
    result=GraphMatcher(store,semantic_threshold=0.4).match(None,normal,contract,graph)
    assert result.matched_fields[0].match_method==expected
    assert bool(result.unmatched_field_ids)==(expected=='UNMATCHED')
