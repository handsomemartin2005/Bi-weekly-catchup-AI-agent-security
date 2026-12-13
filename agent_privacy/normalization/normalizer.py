from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from uuid import uuid4

from defusedxml import ElementTree

from agent_privacy.broker.store import strict_json
from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.common.ids import IdRegistry
from agent_privacy.runtime.support import child_pointer, data_type, versions, wire
from agent_privacy.schemas.models import (
    ResponseEnvelope,StructureTree,StructureNode,FieldRecord,FieldRegistry,NormalizedResponse,NormalizedCopyRecord,
)


@dataclass(frozen=True)
class NormalizationLimits:
    max_bytes: int
    max_depth: int
    max_nodes: int


class Normalizer:
    def __init__(self,store,ids: IdRegistry,limits: NormalizationLimits):
        self.store=store;self.ids=ids;self.limits=limits

    def normalize(self,ctx,envelope: ResponseEnvelope) -> NormalizedResponse:
        if envelope.mission_id!=ctx.mission_id:raise PrivacyError(ErrorCode.REF_DENIED)
        payload=self.store.read_bytes(ctx,envelope.raw_payload_ref,expected_kind='RAW')
        if hashlib.sha256(payload).hexdigest()!=envelope.content_hash:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
        if len(payload)>self.limits.max_bytes:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        source_map={};copies=[];parent_ref=envelope.raw_payload_ref;codec=envelope.source_format
        try:
            if codec=='JSON':document=strict_json(payload)
            elif codec=='TEXT':document=payload.decode('utf-8')
            elif codec=='XML':
                root=ElementTree.fromstring(payload)
                def xml(node,path,xpath='/*[1]',depth=0):
                    if depth>self.limits.max_depth:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
                    out={'tag':node.tag,'attributes':dict(node.attrib),'text':node.text or '',
                        'children':[xml(c,child_pointer(child_pointer(path,'children'),i),xpath+f'/*[{i+1}]',depth+1) for i,c in enumerate(node)],'tail':node.tail or ''}
                    source_map[path]={'xpath':xpath,'kind':'ELEMENT'}
                    for part,location in [('tag',xpath),('text',xpath+'/text()'),('tail',xpath+'/following-sibling::text()[1]'),('children',xpath+'/*'),('attributes',xpath+'/@*')]:
                        source_map[child_pointer(path,part)]={'xpath':location,'kind':part.upper()}
                    for attr in node.attrib:
                        source_map[child_pointer(child_pointer(path,'attributes'),attr)]={'xpath':xpath+'/@'+attr,'kind':'ATTRIBUTE'}
                    return out
                document=xml(root,'')
                readers=[getattr(self.store.services,r) for r in ('enforcer','sandbox')]
                parent_ref=self.store.put_json(ctx,'DOCUMENT',{'document':document,'raw_ref':envelope.raw_payload_ref,'rule_version':'XML_TO_JSON_V1','source_map':source_map},readers=readers)
                codec='DOCUMENT'
            else:raise PrivacyError(ErrorCode.FORMAT_UNSUPPORTED)
        except PrivacyError:raise
        except Exception:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED) from None
        nodes=[];fields=[]
        readers=[getattr(self.store.services,r) for r in ('detector','contract','necessity','representation','sandbox','enforcer')]
        def visit(value,path,parent,key,index,depth):
            if depth>self.limits.max_depth or len(nodes)>=self.limits.max_nodes:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            node_id=self.ids.identity(ctx.mission_id,envelope.response_id,path,kind='NODE')
            kind='OBJECT' if isinstance(value,dict) else 'ARRAY' if isinstance(value,list) else 'FIELD'
            empty=kind!='FIELD' and not value
            field_id=self.ids.identity(ctx.mission_id,envelope.response_id,path,kind='FIELD') if kind=='FIELD' or empty else None
            node=StructureNode(node_id=node_id,response_id=envelope.response_id,parent_node_id=parent,node_type=kind,
                key=key,field_id=field_id,children=[],array_index=index)
            position=len(nodes);nodes.append(node)
            if field_id:
                ref=self.store.alias(ctx,parent_ref,path,codec=codec,readers=readers)
                fields.append(FieldRecord(field_id=field_id,response_id=envelope.response_id,node_id=node_id,
                    source_path=path,parent_path=path.rsplit('/',1)[0] if path else None,original_name=key,canonical_name='UNKNOWN',
                    value_ref=ref,data_type=data_type(value),language=None,region=None,normalization_status='NORMALIZED' if codec=='DOCUMENT' else 'ORIGINAL',
                    schema_binding_ref=None,contract_binding_ref=None))
                if codec=='DOCUMENT':
                    item=NormalizedCopyRecord(**versions(),copy_id=uuid4(),field_id=field_id,original_value_ref=envelope.raw_payload_ref,
                        normalized_value_ref=ref,transformation_rule_version='XML_TO_JSON_V1',content_hash=hashlib.sha256(wire(value)).hexdigest(),offset_map_ref=parent_ref)
                    copies.append(self.store.put_json(ctx,'NORMALIZED',item.model_dump(mode='json'),readers=readers))
            children=[]
            if isinstance(value,dict):
                for k,v in value.items():children.append(visit(v,child_pointer(path,k),node_id,k,None,depth+1))
            elif isinstance(value,list):
                for i,v in enumerate(value):children.append(visit(v,child_pointer(path,i),node_id,None,i,depth+1))
            nodes[position]=node.model_copy(update={'children':children})
            return node_id
        root_id=visit(document,'',None,None,None,0)
        result=NormalizedResponse(**versions(),envelope=envelope.model_copy(update={'normalization_status':'NORMALIZED'}),
            tree=StructureTree(**versions(),response_id=envelope.response_id,root_node_id=root_id,nodes=nodes),
            field_registry=FieldRegistry(**versions(),response_id=envelope.response_id,fields=fields),normalized_copy_refs=copies)
        validate_normalized(result)
        return result


def validate_normalized(result: NormalizedResponse):
    rid=result.envelope.response_id;nodes={n.node_id:n for n in result.tree.nodes};fields={f.field_id:f for f in result.field_registry.fields}
    if result.tree.response_id!=rid or result.field_registry.response_id!=rid or len(nodes)!=len(result.tree.nodes) or len(fields)!=len(result.field_registry.fields) or result.tree.root_node_id not in nodes:
        raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
    seen=set()
    paths=set()
    def walk(nid,parent,path):
        if nid in seen or nid not in nodes:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
        seen.add(nid);n=nodes[nid]
        if n.parent_node_id!=parent or n.response_id!=rid:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
        if n.field_id is not None:
            f=fields.get(n.field_id)
            if f is None or f.node_id!=nid or f.response_id!=rid or f.source_path!=path or path in paths or f.original_name!=n.key or f.parent_path!=(path.rsplit('/',1)[0] if path else None):raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
            paths.add(path)
        elif n.node_type=='FIELD':raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
        keys=set()
        for index,child in enumerate(n.children):
            if child not in nodes:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
            c=nodes[child]
            if n.node_type=='ARRAY':
                if c.array_index!=index or c.key is not None:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
                key=index
            else:
                if c.key is None or c.key in keys or c.array_index is not None:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
                keys.add(c.key);key=c.key
            walk(child,nid,child_pointer(path,key))
    walk(result.tree.root_node_id,None,'')
    if seen!=set(nodes) or {n.field_id for n in nodes.values() if n.field_id is not None}!=set(fields):
        raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
