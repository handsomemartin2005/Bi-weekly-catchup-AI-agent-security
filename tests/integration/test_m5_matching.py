from dataclasses import replace
from uuid import uuid4
import pytest

from agent_privacy.graph.knowledge import GraphBuilder
from agent_privacy.graph.matching import GraphMatcher
from agent_privacy.runtime.support import wire
from tests.runtime_helpers import harness,tool_spec

pytestmark=[pytest.mark.integration,pytest.mark.phase2]


def test_schema_exact_and_unknown_version_conservative_match(tmp_path,dictionary_snapshot):
    services,store,ids,norm,detector,capture=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4()
    spec=tool_spec(store,mission,{'type':'object','properties':{'id':{'type':'string','x-canonical-name':'order_id'}}})
    graph=GraphBuilder(store,services.context('graph',mission)).build(dictionary_snapshot,[spec])
    captured=capture.capture(mission,'a',spec,wire({'id':'A'}));matcher=GraphMatcher(store,semantic_threshold=0.55)
    matched=matcher.match(services.context('graph',mission),captured.normalized,captured.contract,graph)
    assert matched.matched_fields[0].match_method=='TOOL_PATH_EXACT' and not matched.unmatched_field_ids
    changed=replace(spec,identity=spec.identity.model_copy(update={'version':'unknown'}))
    other=capture.capture(mission,'b',changed,wire({'id':'A'}))
    unknown=matcher.match(services.context('graph',mission),other.normalized,other.contract,graph)
    assert unknown.unmatched_field_ids and any(n.provisional for n in unknown.nodes)
