from uuid import uuid4
import json
import pytest

from agent_privacy.common.errors import PrivacyError
from agent_privacy.graph.knowledge import GraphBuilder,GraphRepository,validate_graph,logical_hash
from tests.runtime_helpers import harness,tool_spec

pytestmark=[pytest.mark.unit,pytest.mark.phase2]


def build(h,snapshot):
    services,store,*_=h;mission=uuid4();ctx=services.context('graph',mission)
    schema={'type':'object','properties':{'amount':{'type':'integer','x-canonical-name':'amount'},'currency':{'type':'string','x-canonical-name':'currency'},'email':{'type':'string','x-sensitive-labels':['C2.EMAIL']}}}
    spec=tool_spec(store,mission,schema,groups=[('/amount','/currency')]);builder=GraphBuilder(store,ctx)
    return builder,builder.build(snapshot,[spec]),spec,ctx


def test_offline_graph_provenance_groups_and_snapshot_integrity(tmp_path,dictionary_snapshot):
    h=harness(tmp_path/'runtime',snapshot=dictionary_snapshot);builder,graph,spec,ctx=build(h,dictionary_snapshot)
    validate_graph(graph)
    assert all(e.evidence and e.source for e in graph.edges)
    assert any(e.relation=='MUST_CO_OCCUR_WITH' for e in graph.edges)
    assert any(n.node_type=='SensitiveSubcategory' and n.canonical_key=='C5.DIAGNOSIS' for n in graph.nodes)
    assert graph.content_hash==builder.build(dictionary_snapshot,[spec]).content_hash
    repo=GraphRepository(tmp_path/'graphs');repo.publish(graph)
    assert repo.load('graph-v1').content_hash==graph.content_hash
    assert repo.rollback('graph-v1').content_hash==graph.content_hash
    path=tmp_path/'graphs/graph-v1.json';path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(PrivacyError):repo.load('graph-v1')


def test_inferred_edge_does_not_overwrite_declared_and_conflict_is_retained(tmp_path,dictionary_snapshot):
    services,store,*_=harness(tmp_path,snapshot=dictionary_snapshot);builder=GraphBuilder(store,services.context('graph',uuid4()))
    a=builder.node('CanonicalField','a');b=builder.node('CanonicalField','b')
    builder.edge(a,b,'DEPENDS_ON',status='DECLARED');builder.edge(a,b,'DEPENDS_ON',status='INFERRED',confidence=0.2)
    assert {e.status for e in builder.edges.values()}=={'DECLARED','INFERRED'}
    assert builder.conflicts


def test_dangling_edges_and_unvalidated_snapshots_are_not_published(tmp_path,dictionary_snapshot):
    h=harness(tmp_path/'runtime',snapshot=dictionary_snapshot);builder,graph,spec,ctx=build(h,dictionary_snapshot)
    bad=graph.model_copy(update={'edges':[graph.edges[0].model_copy(update={'target_node_id':uuid4()}),*graph.edges[1:]]})
    with pytest.raises(PrivacyError):validate_graph(bad)
    with pytest.raises(PrivacyError):GraphRepository(tmp_path/'repo').publish(graph.model_copy(update={'validation_status':'DRAFT'}))
