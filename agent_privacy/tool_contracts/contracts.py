from __future__ import annotations

from dataclasses import dataclass
import copy
from uuid import UUID, uuid4

from jsonschema import Draft202012Validator, FormatChecker

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import pointer_parts, versions
from agent_privacy.schemas.models import (
    ToolIdentity,ToolContract,SchemaField,BehaviorContract,ContractBinding,ContractBindingItem,
    ContractValidationReport,ResolvedContract,Evidence,
)

SUPPORTED={'type','properties','required','items','enum','const','additionalProperties','nullable','oneOf','anyOf','allOf',
    'minimum','maximum','exclusiveMinimum','exclusiveMaximum','minLength','maxLength','pattern','format','minItems','maxItems',
    'uniqueItems','description','title','propertyNames','$defs','definitions','$schema','$id','$ref','default','examples',
    'x-personal','x-sensitive-labels','x-canonical-name','x-unit','x-precision'}


def canonical_schema(schema):
    if not isinstance(schema,dict):raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
    out=copy.deepcopy(schema)
    def visit(node):
        if not isinstance(node,dict):return
        if any(k not in SUPPORTED for k in node):raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
        if '$ref' in node and not node['$ref'].startswith('#/'):raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
        if node.pop('nullable',False):
            typ=node.get('type')
            if isinstance(typ,str):node['type']=[typ,'null']
            else:node['anyOf']=[{'type':'null'},*node.get('anyOf',[])]
        for k in ('properties','$defs','definitions'):
            for child in node.get(k,{}).values():visit(child)
        if isinstance(node.get('additionalProperties'),dict):visit(node['additionalProperties'])
        if 'propertyNames' in node:visit(node['propertyNames'])
        if 'items' in node:visit(node['items'])
        for k in ('anyOf','oneOf','allOf'):
            for child in node.get(k,[]):visit(child)
    visit(out)
    try:Draft202012Validator.check_schema(out)
    except Exception:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED) from None
    return out


def schema_at(schema,pointer):
    node=schema;required=False;canonical=[]
    def deref(n,seen=()):
        if '$ref' not in n:return n
        ref=n['$ref']
        if ref in seen:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
        target=schema
        for p in pointer_parts(ref[1:]):target=target[p]
        return deref(target,(*seen,ref))
    try:
        for part in pointer_parts(pointer):
            node=deref(node)
            if node.get('type')=='array' or 'items' in node:
                if not part.isdigit():return None,None,None
                node=node['items'];canonical.append('*');required=False
            elif part in node.get('properties',{}):
                required=part in node.get('required',[]);node=node['properties'][part];canonical.append(part)
            else:return None,None,None
        return deref(node),required,'' if not canonical else '/'+('/'.join(p.replace('~','~0').replace('/','~1') for p in canonical))
    except (KeyError,TypeError):return None,None,None


def infer_schema(value):
    from agent_privacy.runtime.support import data_type
    typ=data_type(value).lower()
    if typ=='object':return {'type':'object','properties':{k:infer_schema(v) for k,v in value.items()},'additionalProperties':False}
    if typ=='array':
        schemas=[]
        for item in value:
            candidate=infer_schema(item)
            if candidate not in schemas:schemas.append(candidate)
        return {'type':'array','items':schemas[0] if len(schemas)==1 else {'anyOf':schemas} if schemas else {}}
    return {'type':typ}


def safe_schema(schema):
    """Explicit projection contract: omission permitted, transform output typed.

    Parameter meanings and output paths still require registered M8 specs and
    Enforcer checks; a permissive JSON value is never treated as leak proof.
    """
    def expand(node,seen=()):
        if not isinstance(node,dict):return copy.deepcopy(node)
        if '$ref' in node:
            ref=node['$ref']
            if ref in seen:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
            target=schema
            for part in pointer_parts(ref[1:]):target=target[part]
            return expand(target,(*seen,ref))
        result=copy.deepcopy(node)
        for key in ('properties',):result[key]={k:expand(v,seen) for k,v in result[key].items()} if key in result else result.get(key)
        if result.get('properties') is None:result.pop('properties',None)
        if 'items' in result:result['items']=expand(result['items'],seen)
        for key in ('anyOf','oneOf','allOf'):
            if key in result:result[key]=[expand(v,seen) for v in result[key]]
        result.pop('$defs',None);result.pop('definitions',None)
        return result
    out=expand(schema)
    def visit(node):
        if not isinstance(node,dict):return node
        node.pop('required',None)
        if node.get('type')=='object' or 'properties' in node:
            node['additionalProperties']=False
            node['properties']={k:visit(v) for k,v in node.get('properties',{}).items()}
            return {'anyOf':[node,{'type':'integer'},{'type':'boolean'},{'type':'string'},
                {'type':'object','properties':{'handle':{'type':'string'}},'required':['handle'],'additionalProperties':False}]}
        if node.get('type')=='array':
            node['items']=visit(node.get('items',{}))
            return {'anyOf':[node,{'type':'integer'},{'type':'boolean'},{'type':'string'},
                {'type':'object','properties':{'handle':{'type':'string'}},'required':['handle'],'additionalProperties':False}]}
        original=copy.deepcopy(node)
        return {'anyOf':[original,{'type':'string'},{'type':'boolean'},
            {'type':'object','properties':{'lower':{'type':'number'},'upper':{'type':'number'}},'required':['lower','upper'],'additionalProperties':False},
            {'type':'object','properties':{'handle':{'type':'string'}},'required':['handle'],'additionalProperties':False}]}
    return visit(out)


@dataclass(frozen=True)
class ToolSpec:
    identity: ToolIdentity
    input_schema: dict
    output_schema: dict|None
    behavior: BehaviorContract
    groups: tuple[tuple[str,...],...]=()
    aliases: tuple[tuple[str,str],...]=()


@dataclass(frozen=True)
class ContractResolution:
    core: ResolvedContract
    original_schema: dict
    projection_schema: dict
    personal_fields: frozenset
    sensitive_labels: dict
    canonical_names: dict
    declared_paths: frozenset
    groups: tuple


class ContractResolver:
    def __init__(self,store):self.store=store

    def resolve(self,ctx,spec: ToolSpec,normalized,document) -> ContractResolution:
        source='DECLARED' if spec.output_schema is not None else 'INFERRED';status='VALID';issues=[]
        try:schema=canonical_schema(spec.output_schema) if source=='DECLARED' else infer_schema(document)
        except PrivacyError:
            schema=infer_schema(document);status='UNSUPPORTED';issues=['CONTRACT_UNSUPPORTED']
        if status=='VALID' and source=='DECLARED' and not Draft202012Validator(schema,format_checker=FormatChecker()).is_valid(document):
            status='MISMATCH';issues.append('CONTRACT_MISMATCH')
        if source=='INFERRED':issues.append('INFERRED_STRUCTURE_ONLY')
        projection=safe_schema(schema)
        readers=[getattr(self.store.services,r) for r in ('enforcer','sandbox','graph','necessity','representation','optimizer','detector')]
        source_ref=self.store.put_json(ctx,'PRIVATE',{'tool':spec.identity.model_dump(mode='json'),'schema':schema,'source':source},readers=readers)
        input_ref=self.store.put_json(ctx,'PRIVATE',spec.input_schema,readers=readers)
        output_ref=self.store.put_json(ctx,'PRIVATE',schema,readers=readers)
        safe_ref=self.store.put_json(ctx,'PRIVATE',projection,readers=readers)
        contract_id=uuid4();fields=[];bindings=[];personal=set();labels={};names={};declared=set()
        for f in normalized.field_registry.fields:
            part,required,path=schema_at(schema,f.source_path)
            if part is None:
                binding='UNDECLARED_FIELD';issues.append('UNDECLARED_FIELD')
                bindings.append(ContractBindingItem(field_id=f.field_id,schema_field_path=None,schema_required=None,status=binding,evidence=[]));continue
            evidence=Evidence(evidence_id=uuid4(),kind='DECLARED_SCHEMA' if source=='DECLARED' else 'INFERRED_STRUCTURE',source_ref=source_ref,
                field_ids=[f.field_id],span=None,confidence=1.0 if source=='DECLARED' else None)
            bindings.append(ContractBindingItem(field_id=f.field_id,schema_field_path=path,schema_required=required,
                status='BOUND' if source=='DECLARED' else 'INFERRED',evidence=[evidence]))
            hint=list(part.get('x-sensitive-labels',[]));names[f.field_id]=part.get('x-canonical-name',f.original_name or 'UNKNOWN')
            if source=='DECLARED':
                declared.add(f.source_path)
                if part.get('x-personal'):personal.add(f.field_id)
                labels[f.field_id]=hint
            description_ref=self.store.put_json(ctx,'PRIVATE',{'description':part.get('description',''),'path':path,'source':source},readers=readers)
            fields.append(SchemaField(tool_id=spec.identity.tool_id,field_path=path,data_type=f.data_type,schema_required=bool(required),
                nullable=part.get('type')=='null' or 'null' in (part.get('type') if isinstance(part.get('type'),list) else []),
                enum=part.get('enum'),semantic_description_ref=description_ref,unit=part.get('x-unit'),precision=part.get('x-precision'),
                sensitivity_hint=[s.split('.')[0] for s in hint],dependency_constraint_refs=[],source=source,
                confidence=1.0 if source=='DECLARED' else None,observed_at=normalized.envelope.received_at))
        # Behavior is never guessed from an observed successful response.
        behavior=spec.behavior if source=='DECLARED' else BehaviorContract(idempotency='UNKNOWN',side_effect='UNKNOWN',retry_semantics='UNKNOWN',pagination_ref=None,error_schema_ref=None,freshness_ref=None)
        contract=ToolContract(**versions(),contract_id=contract_id,tool=spec.identity,input_schema_ref=input_ref,output_schema_ref=output_ref,
            safe_response_contract_ref=safe_ref,fields=fields,behavior=behavior,source=source,confidence=1.0 if source=='DECLARED' else None,source_refs=[source_ref])
        core=ResolvedContract(**versions(),contract=contract,binding=ContractBinding(**versions(),response_id=normalized.envelope.response_id,contract_id=contract_id,items=bindings),
            validation=ContractValidationReport(**versions(),response_id=normalized.envelope.response_id,contract_id=contract_id,status=status,
                binding_coverage=len([b for b in bindings if b.schema_field_path is not None])/len(bindings) if bindings else None,
                reason_codes=sorted(set(issues)),issue_refs=[]))
        return ContractResolution(core,schema,projection,frozenset(personal),labels,names,frozenset(declared),spec.groups)
