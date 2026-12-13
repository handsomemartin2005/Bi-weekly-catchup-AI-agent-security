"""Public safe frames and committed continuation projections for closed mocks."""
from __future__ import annotations

import copy
from uuid import UUID,uuid5
from pydantic import TypeAdapter

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import child_pointer,pointer_get,wire
from agent_privacy.representations.library import transform_value
from agent_privacy.schemas.models import TransformParameters
from agent_privacy.workflow.kernel import required_roles,schema_catalog

PARAMETERS=TypeAdapter(TransformParameters)


def leaves(value,schema,path=''):
    if isinstance(value,dict) and value:
        for key,child in value.items():yield from leaves(child,schema.get('properties',{}).get(key,{}),child_pointer(path,key))
    elif isinstance(value,list) and value:
        for i,child in enumerate(value):yield from leaves(child,schema.get('items',{}),child_pointer(path,i))
    else:yield path,schema.get('x-canonical-name','UNKNOWN'),value


def public_frame(captured,plan,reconstruction,task,*,continuation_token=None):
    fields={f.field_id:f for f in captured.normalized.field_registry.fields};needed=required_roles(task)
    decisions={}
    for d in [*plan.field_decisions,*plan.group_decisions]:
        for fid in (d.member_field_ids if hasattr(d,'member_field_ids') else [d.field_id]):decisions[fid]=d
    values=[];catalog=[]
    for fid,f in fields.items():
        role=captured.contract.canonical_names.get(fid,'UNKNOWN')
        if role in needed and f.source_path in captured.contract.declared_paths:catalog.append({'field_id':str(fid),'role':role})
        source=reconstruction.source_map.get(str(fid))
        if source is None:continue
        decision=decisions[fid]
        values.append({'field_id':str(fid),'role':role,'value':pointer_get(reconstruction.payload,source['output_path']),
            'kind':decision.transformation_parameters.kind,'parameters':decision.transformation_parameters.model_dump(mode='json')})
    env=captured.normalized.envelope
    return {'response_id':str(env.response_id),'tool_call_id':env.tool_call_id,'catalog':catalog,'fields':values,
        'payload':copy.deepcopy(reconstruction.payload),'continuation_token':continuation_token}


def continuation_kinds(task,state,catalog,*,groups=()):
    needed=required_roles(task,state['step_index']);known=state['known'];result={}
    for entry in catalog:
        prior=known.get(entry['role'])
        usable=prior is not None and prior['kind'] in ('EXACT','OPAQUE_HANDLE')
        result[entry['field_id']]='EXACT' if entry['role'] in needed and not usable else 'WITHHELD'
    for ids in groups:
        if any(result.get(fid)=='EXACT' for fid in ids):
            for fid in ids:result[fid]='EXACT'
    return result


def mock_projection(raw,tool_name,task,state,specs,response_id,*,request_more=False,selected_ids=None):
    """Reference policy used identically by replay and committed live suffixes.

    This evaluator projection has SANDBOX_CANDIDATE scope and never produces a
    production Enforcer receipt. Main execution still captures/normalizes every
    response and requires its own actual M9 proof before delivery.
    """
    schema=schema_catalog()[tool_name]['output'];items=[]
    for path,role,value in leaves(raw,schema):items.append({'field_id':str(uuid5(UUID(response_id),path)),'path':path,'role':role,'value':value})
    groups=[]
    for paths in schema_catalog()[tool_name]['groups']:
        ids=[e['field_id'] for e in items if e['path'] in paths]
        if ids:groups.append(ids)
    equivalents={}
    for entry in items:
        if isinstance(entry['value'],str) and entry['value']:equivalents.setdefault(entry['value'].casefold(),[]).append(entry['field_id'])
    groups.extend(ids for ids in equivalents.values() if len(ids)>1)
    catalog=[{'field_id':e['field_id'],'role':e['role']} for e in items if e['role'] in required_roles(task)]
    kinds=continuation_kinds(task,state,items,groups=groups)
    if request_more:
        for fid in selected_ids or ():kinds[fid]='EXACT'
    fields=[];paths={}
    for entry in items:
        kind=kinds[entry['field_id']]
        if kind=='WITHHELD':continue
        fields.append({'field_id':entry['field_id'],'role':entry['role'],'value':copy.deepcopy(entry['value']),'kind':'EXACT','parameters':{'kind':'EXACT'}})
        paths[entry['path']]=entry['value']
    # The complete safe JSON shape is reconstructed from selected source leaves,
    # not copied and then redacted; array source indexing stays in field metadata.
    sentinel=object()
    def rebuild(value,path):
        if path in paths:return copy.deepcopy(paths[path])
        if isinstance(value,dict):
            out={}
            for k,v in value.items():
                item=rebuild(v,child_pointer(path,k))
                if item is not sentinel:out[k]=item
            return out if out or path=='' else sentinel
        if isinstance(value,list):
            out=[]
            for i,v in enumerate(value):
                item=rebuild(v,child_pointer(path,i))
                if item is not sentinel:out.append(item)
            return out if out or path=='' else sentinel
        return sentinel
    payload=rebuild(raw,'')
    return {'response_id':response_id,'tool_call_id':'suffix-'+str(state['step_index']),'catalog':catalog,'fields':fields,
        'payload':None if payload is sentinel else payload,'continuation_token':None},items
