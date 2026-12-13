from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from uuid import UUID,NAMESPACE_URL,uuid5
from datetime import datetime,timezone

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import fingerprint,versions,wire,child_pointer,pointer_parts
from agent_privacy.tool_contracts.contracts import canonical_schema
from agent_privacy.schemas.models import GraphNode,GraphEdge,GraphSnapshot,Evidence
from agent_privacy.schemas.validation import validate_contract_json


def stable_id(kind,key):return uuid5(NAMESPACE_URL,'agent-privacy/graph/v1/'+kind+'/'+key)


def logical_hash(snapshot):
    """Semantic digest excludes unguessable physical store locators and wall time.

    Repository manifests separately hash exact serialized bytes, including refs.
    This makes logical graph reproduction and physical integrity distinct.
    """
    return fingerprint({
        'version':snapshot.graph_version,
        'nodes':sorted([(str(n.node_id),n.node_type,n.canonical_key,n.provisional) for n in snapshot.nodes]),
        'edges':sorted([(str(e.source_node_id),str(e.target_node_id),e.relation,e.source,e.confidence,e.status) for e in snapshot.edges],key=lambda row:wire(row)),
    })


def validate_graph(snapshot):
    nodes={n.node_id:n for n in snapshot.nodes};ids=[e.edge_id for e in snapshot.edges]
    if len(nodes)!=len(snapshot.nodes) or len(set(ids))!=len(ids):raise PrivacyError(ErrorCode.GRAPH_INVALID)
    for edge in snapshot.edges:
        if edge.source_node_id not in nodes or edge.target_node_id not in nodes or not edge.source or not edge.evidence:
            raise PrivacyError(ErrorCode.GRAPH_INVALID)
    if snapshot.content_hash!=logical_hash(snapshot):raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)


class GraphBuilder:
    def __init__(self,store,ctx,*,version='graph-v1',inferred_confidence=None):
        self.store=store;self.ctx=ctx;self.version=version;self.inferred_confidence=inferred_confidence;self.nodes={};self.edges={};self.conflicts=[]
        self.edge_statuses = {}
        self.provenance=store.put_json(ctx,'PRIVATE',{'module':'M4','graph_version':version,'source_type':'DECLARED_METADATA_ONLY'})

    def node(self,kind,key,*,provisional=False):
        nid=stable_id(kind,key)
        self.nodes[nid]=GraphNode(node_id=nid,node_type=kind,canonical_key=key,source_refs=[self.provenance],provisional=provisional)
        return nid

    def edge(self,source,target,relation,*,status='DECLARED',provenance='TOOL_CONTRACT',confidence=1.0):
        key=f'{source}|{target}|{relation}'
        statuses = self.edge_statuses.setdefault((source, target, relation), set())
        if statuses - {status}:
            self.conflicts.append({'source':str(source),'target':str(target),'relation':relation,'statuses':sorted(statuses | {status})})
        statuses.add(status)
        eid=stable_id('EDGE',key+'|'+status+'|'+provenance)
        evidence=Evidence(evidence_id=stable_id('EVIDENCE',str(eid)),kind='DECLARED_RELATION' if status=='DECLARED' else 'CANDIDATE_RELATION',
            source_ref=self.provenance,field_ids=[],span=None,confidence=confidence)
        self.edges[eid]=GraphEdge(edge_id=eid,source_node_id=source,target_node_id=target,relation=relation,source=provenance,
            evidence=[evidence],confidence=confidence,status=status)
        return eid

    def build(self,snapshot,specs):
        specs=tuple(specs)
        source_digest=fingerprint({'rule_version':snapshot.manifest.version,
            'dictionary_rules':[r.model_dump(mode='json') for r in sorted(snapshot.dictionary_rules.values(),key=lambda r:r.dictionary_id)],
            'regex_rules':[r.model_dump(mode='json') for r in sorted(snapshot.regex_rules.values(),key=lambda r:r.rule_id)],
            'context_rules':[r.model_dump(mode='json') for r in sorted(snapshot.context_rules.values(),key=lambda r:r.rule_id)],
            'tools':[{'tool_id':str(s.identity.tool_id),'version':s.identity.version,'input':s.input_schema,'output':s.output_schema} for s in specs]})
        self.node('DataSource','PINNED_INPUT_DIGEST:'+source_digest)
        source=self.node('DataSource','M1_DICTIONARY:'+snapshot.manifest.version)
        entity=self.node('EntityType','DECLARED_RECORD')
        for category in snapshot.manifest.categories:
            cat=self.node('SensitiveCategory',category.category_id)
            self.edge(cat,source,'DERIVED_FROM',provenance='M1_MANIFEST')
            for sub in category.subcategories:
                child=self.node('SensitiveSubcategory',category.category_id+'.'+sub.subcategory_id)
                self.edge(cat,child,'PARENT_OF',provenance='M1_MANIFEST')
        for rule in snapshot.dictionary_rules.values():
            target=stable_id('SensitiveSubcategory',rule.category+'.'+rule.subcategory)
            for term in rule.terms:
                concept=self.node('SemanticConcept','LEXEME:'+term.casefold())
                self.edge(concept,target,'SENSITIVE_AS',status='INFERRED',provenance='M1_CANDIDATE:'+rule.dictionary_id,confidence=self.inferred_confidence)
        for rule in snapshot.regex_rules.values():
            concept=self.node('SemanticConcept','REGEX_RULE:'+rule.rule_id)
            target=stable_id('SensitiveSubcategory',rule.category+'.'+rule.subcategory)
            self.edge(concept,target,'SENSITIVE_AS',status='INFERRED',provenance='M1_FORMAT_CANDIDATE',confidence=self.inferred_confidence)
        for rule in snapshot.cross_rules.values():
            constraint=self.node('Constraint','LINKAGE_CANDIDATE_NOT_IDENTITY:'+rule.rule_id)
            for category in rule.categories:self.edge(stable_id('SensitiveCategory',category),constraint,'CONSTRAINED_BY',status='INFERRED',provenance='M1_CROSS_CATEGORY_CANDIDATE',confidence=self.inferred_confidence)
        representations=[self.node('Representation',kind) for kind in ('EXACT','DROP','MASKED','BOOLEAN','ENUM','RANGE','AGGREGATE','COARSE_TEXT','OPAQUE_HANDLE','WITHHELD')]
        for spec in specs:
            tool=self.node('Tool',str(spec.identity.tool_id));version=self.node('ToolVersion',str(spec.identity.tool_id)+'@'+spec.identity.version)
            self.edge(version,tool,'INSTANCE_OF')
            fields={}
            def walk(schema,path,direction,root=None,seen=()):
                if not isinstance(schema,dict):return
                root=schema if root is None else root
                if '$ref' in schema:
                    ref=schema['$ref']
                    if ref in seen:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
                    target=root
                    try:
                        for key in pointer_parts(ref[1:]):target=target[key]
                    except (KeyError,TypeError):raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED) from None
                    return walk(target,path,direction,root,(*seen,ref))
                if schema.get('type')=='object' or 'properties' in schema:
                    for key,child in schema.get('properties',{}).items():walk(child,child_pointer(path,key),direction,root,seen)
                elif 'items' in schema:walk(schema.get('items',{}),child_pointer(path,'*'),direction,root,seen)
                else:
                    canonical=schema.get('x-canonical-name',path.rsplit('/',1)[-1] if path else 'ROOT')
                    metadata={'tool_id':str(spec.identity.tool_id),'version':spec.identity.version,'direction':direction,'path':path,'type':schema.get('type','UNKNOWN'),'canonical':canonical}
                    field=self.node('SchemaField',wire(metadata).decode());fields[(direction,path)]=field
                    canon=self.node('CanonicalField',canonical)
                    self.edge(version,field,'HAS_INPUT_FIELD' if direction=='INPUT' else 'HAS_OUTPUT_FIELD')
                    self.edge(field,canon,'INSTANCE_OF',status='DECLARED' if 'x-canonical-name' in schema else 'INFERRED',provenance='FIELD_METADATA',confidence=1.0 if 'x-canonical-name' in schema else self.inferred_confidence)
                    self.edge(field,entity,'INSTANCE_OF')
                    for label in schema.get('x-sensitive-labels',[]):
                        sub=stable_id('SensitiveSubcategory',label)
                        if sub in self.nodes:self.edge(field,sub,'SENSITIVE_AS')
                    for rep in representations:self.edge(field,rep,'CAN_BE_REPRESENTED_AS',status='INFERRED',provenance='REPRESENTATION_CANDIDATE',confidence=None)
            walk(canonical_schema(spec.input_schema),'','INPUT')
            if spec.output_schema is not None:walk(canonical_schema(spec.output_schema),'','OUTPUT')
            for alias,canonical in spec.aliases:
                concept=self.node('SemanticConcept',alias);canon=self.node('CanonicalField',canonical)
                self.edge(concept,canon,'ALIAS_OF',provenance='CURATED_ALIAS')
            for i,group in enumerate(spec.groups):
                constraint=self.node('Constraint',str(spec.identity.tool_id)+f':GROUP:{i}')
                members=[fields[('OUTPUT',path)] for path in group if ('OUTPUT',path) in fields]
                for member in members:
                    self.edge(member,constraint,'CONSTRAINED_BY')
                    for other in members:
                        if other!=member:self.edge(member,other,'MUST_CO_OCCUR_WITH')
            action=self.node('TaskAction',spec.identity.name)
            for (direction,path),field in fields.items():
                if direction=='INPUT':self.edge(field,action,'USED_BY_ACTION')
        result=GraphSnapshot(**versions(graph=self.version),snapshot_id=stable_id('SNAPSHOT',self.version),
            nodes=sorted(self.nodes.values(),key=lambda n:str(n.node_id)),edges=sorted(self.edges.values(),key=lambda e:str(e.edge_id)),
            source_refs=[self.provenance],content_hash='0'*64,validation_status='VALIDATED',published_at=None)
        result=result.model_copy(update={'content_hash':logical_hash(result)})
        validate_graph(result);return result


class GraphRepository:
    def __init__(self,path: Path):self.path=path;path.mkdir(parents=True,exist_ok=True)

    @staticmethod
    def _name(version):
        import re
        if not isinstance(version,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+',version):raise PrivacyError(ErrorCode.GRAPH_INVALID)
        return version

    def publish(self,snapshot):
        validate_graph(snapshot)
        if snapshot.validation_status!='VALIDATED':raise PrivacyError(ErrorCode.GRAPH_INVALID)
        name=self._name(snapshot.graph_version);dest=self.path/(name+'.json')
        if dest.exists():
            old=self.load(name)
            if old.content_hash!=snapshot.content_hash:raise PrivacyError(ErrorCode.GRAPH_INVALID)
            return old
        snapshot=snapshot.model_copy(update={'published_at':datetime.now(timezone.utc)})
        body=snapshot.model_dump_json().encode()
        dest.write_bytes(body)
        (self.path/(name+'.manifest.json')).write_bytes(wire({'version':name,'file_sha256':hashlib.sha256(body).hexdigest(),'semantic_sha256':snapshot.content_hash}))
        return snapshot

    def load(self,version):
        name=self._name(version)
        try:
            raw=(self.path/(name+'.json')).read_bytes();manifest=json.loads((self.path/(name+'.manifest.json')).read_bytes())
            if hashlib.sha256(raw).hexdigest()!=manifest['file_sha256']:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            snapshot=validate_contract_json(GraphSnapshot,raw);validate_graph(snapshot)
            if snapshot.graph_version!=name or snapshot.content_hash!=manifest['semantic_sha256']:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            return snapshot
        except PrivacyError:raise
        except (OSError,ValueError,KeyError):raise PrivacyError(ErrorCode.GRAPH_INVALID) from None

    def rollback(self,version):return self.load(version)
