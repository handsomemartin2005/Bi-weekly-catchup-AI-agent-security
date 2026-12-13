from __future__ import annotations

import json,re
from uuid import uuid4

from agent_privacy.runtime.support import versions
from agent_privacy.graph.knowledge import validate_graph,stable_id
from agent_privacy.graph.similarity import similarity
from agent_privacy.schemas.models import MatchedField,MatchedSubgraph,Evidence,GraphNode


class GraphMatcher:
    def __init__(self,store,*,semantic_threshold,scoring=None):self.store=store;self.threshold=semantic_threshold;self.scoring=scoring or {}

    def match(self,ctx,normalized,contract,graph,detections=None,*,exact_only=False):
        validate_graph(graph);tool=contract.core.contract.tool
        known=any(n.node_type=='ToolVersion' and n.canonical_key==str(tool.tool_id)+'@'+tool.version for n in graph.nodes)
        schema_nodes={};canonical={};aliases={};nodes={n.node_id:n for n in graph.nodes}
        for n in graph.nodes:
            if n.node_type=='SchemaField':
                meta=json.loads(n.canonical_key)
                if meta['tool_id']==str(tool.tool_id) and meta['version']==tool.version and meta['direction']=='OUTPUT':schema_nodes[meta['path']]=(n,meta)
            elif n.node_type=='CanonicalField':canonical[n.canonical_key]=n
        for e in (() if exact_only else graph.edges):
            if e.relation=='ALIAS_OF':aliases[nodes[e.source_node_id].canonical_key]=nodes[e.target_node_id]
        bindings={b.field_id:b for b in contract.core.binding.items};matches=[];unmatched=[];local=set();provisional=[];conflicts=[]
        for f in normalized.field_registry.fields:
            binding=bindings.get(f.field_id);method='UNMATCHED';candidate=None;confidence=None;proposed=[]
            name=contract.canonical_names.get(f.field_id,'UNKNOWN')
            if known and binding is not None and binding.schema_field_path in schema_nodes:
                node,meta=schema_nodes[binding.schema_field_path]
                expected=meta['type'];types=expected if isinstance(expected,list) else [expected]
                if f.data_type.lower() in types or f.data_type=='INTEGER' and 'number' in types:
                    candidate=node;method='TOOL_PATH_EXACT';confidence=1.0
                else:conflicts.append(f.field_id)
            if candidate is None and known and f.field_id not in conflicts:
                if name in canonical:candidate=canonical[name];method='CANONICAL_EXACT';confidence=self.scoring.get('canonical_confidence')
                elif not exact_only and name in aliases:candidate=aliases[name];method='ALIAS';confidence=self.scoring.get('alias_confidence')
                elif not exact_only:
                    scores=sorted([(similarity(name,key),str(n.node_id),n) for key,n in canonical.items()],reverse=True)
                    if scores and scores[0][0]>=self.threshold and (len(scores)<2 or scores[0][0]>scores[1][0]):
                        candidate=scores[0][2];method='SEMANTIC';confidence=scores[0][0]
            if not exact_only and candidate is None and known and detections is not None and f.field_id not in conflicts:
                sensitive={stable_id('SensitiveSubcategory',d.category+'.'+d.subcategory) for d in detections.detections if d.field_id==f.field_id and d.confirmation_status=='CONFIRMED'}
                proposed=[e for e in graph.edges if e.relation=='SENSITIVE_AS' and e.target_node_id in sensitive]
                if proposed:
                    method='PATTERN';confidence=self.scoring.get('pattern_confidence')
                    local.update(e.source_node_id for e in proposed);local.update(e.target_node_id for e in proposed)
            if candidate is None:
                unmatched.append(f.field_id)
                provisional.append(GraphNode(node_id=stable_id('PROVISIONAL',str(f.field_id)),node_type='SchemaField',canonical_key='UNMATCHED:'+str(f.field_id),source_refs=[],provisional=True))
            else:local.add(candidate.node_id)
            evidence_ref=self.store.put_json(ctx,'PRIVATE',{'field_id':str(f.field_id),'node_id':str(candidate.node_id) if candidate else None,'method':method,'graph_version':graph.graph_version,'graph_hash':graph.content_hash,'known_tool_version':known},
                readers=[self.store.services.necessity,self.store.services.optimizer,self.store.services.enforcer,self.store.services.sandbox])
            evidence=Evidence(evidence_id=uuid4(),kind='GRAPH_MATCH' if candidate else 'GRAPH_UNMATCHED',source_ref=evidence_ref,field_ids=[f.field_id],span=None,confidence=confidence)
            relations=[e for e in graph.edges if candidate.node_id in (e.source_node_id,e.target_node_id)] if candidate and not exact_only else proposed
            matches.append(MatchedField(field_id=f.field_id,graph_node_id=candidate.node_id if candidate else None,match_method=method,confidence=confidence,evidence=[evidence],candidate_relations=relations))
        edges=[] if exact_only else [e for e in graph.edges if e.source_node_id in local or e.target_node_id in local]
        expanded=local|{e.source_node_id for e in edges}|{e.target_node_id for e in edges}
        conflict_refs=[]
        if conflicts:
            conflict_refs.append(self.store.put_json(ctx,'PRIVATE',{'reason':'TYPE_MISMATCH','field_ids':list(map(str,conflicts))},readers=[self.store.services.necessity,self.store.services.enforcer]))
        return MatchedSubgraph(**versions(graph=graph.graph_version),response_id=normalized.envelope.response_id,matched_fields=matches,
            nodes=[n for n in graph.nodes if n.node_id in expanded]+provisional,edges=edges,unmatched_field_ids=unmatched,conflict_refs=conflict_refs)
