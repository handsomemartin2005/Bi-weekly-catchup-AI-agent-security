from __future__ import annotations

from dataclasses import dataclass
import hashlib,hmac,json,math,secrets,time
from uuid import UUID,uuid4,uuid5
from jsonschema import Draft202012Validator

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.necessity.analysis import FieldGroup
from agent_privacy.runtime.support import versions,wire
from agent_privacy.schemas.models import RepresentationCandidate,CandidateSet,CandidateCombination,RepresentationSpec

KINDS=('EXACT','DROP','MASKED','BOOLEAN','ENUM','RANGE','AGGREGATE','COARSE_TEXT','OPAQUE_HANDLE','WITHHELD')


def transform_value(kind,value,parameters,*,handle=None,specs=None):
    specs=specs or {}
    if kind=='EXACT':return value
    if kind in ('DROP','WITHHELD'):return None
    if kind=='MASKED':
        if parameters.template_id!=specs.get('mask_template_id'):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        if isinstance(value,(dict,list,bool)) or value is None:raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        text=str(value);p=parameters.prefix_count;s=parameters.suffix_count
        if p+s>=len(text):return '*'*max(1,len(text))
        return text[:p]+'*'*(len(text)-p-s)+(text[-s:] if s else '')
    if kind=='BOOLEAN':
        if parameters.predicate_id=='NONEMPTY':return value is not None and value!='' and value!=[] and value!={}
        if parameters.predicate_id=='ALL_PRESENT' and isinstance(value,list):return all(v is not None for v in value)
        if parameters.predicate_id=='IS_TRUE' and isinstance(value,bool):return value
        if parameters.predicate_id in specs.get('predicate_equals',{}):return value==specs['predicate_equals'][parameters.predicate_id]
        raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
    if kind=='ENUM':
        if parameters.mapping_id=='PRESENCE_V1':return 'PRESENT' if value is not None and value!='' else 'ABSENT'
        if parameters.mapping_id in specs.get('enum_maps',{}):return specs['enum_maps'][parameters.mapping_id].get(str(value),'OTHER')
        raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
    if kind=='RANGE':
        if parameters.binning_spec_id not in specs.get('binning_specs',{}):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        values=value if isinstance(value,list) else [value]
        if not values or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        step=specs['binning_specs'][parameters.binning_spec_id]
        if not isinstance(step,(int,float)) or step<=0:raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        return {'lower':math.floor(min(values)/step)*step,'upper':math.floor(max(values)/step)*step+step}
    if kind=='AGGREGATE':
        if not isinstance(value,(list,dict)):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        values=list(value.values()) if isinstance(value,dict) else value
        if parameters.operation=='COUNT':return len(values)
        if len(values)<2 or any(isinstance(v,bool) or not isinstance(v,(int,float)) for v in values):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        return {'SUM':sum,'MIN':min,'MAX':max}[parameters.operation](values)
    if kind=='COARSE_TEXT':
        if parameters.template_id!='TOPIC_V1' or parameters.vocabulary_id!='TOPICS_V1':raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        text=str(value).casefold()
        for topic,words in specs.get('topics',{}).items():
            if any(word in text for word in words):return topic
        return specs.get('topic_default','other')
    if kind=='OPAQUE_HANDLE':
        if handle is None:raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        return {'handle':handle}
    raise PrivacyError(ErrorCode.TRANSFORM_INVALID)


class CapabilityVault:
    def __init__(self,store,ctx,*,ttl_seconds=600,clock=None):
        self.store=store;self.ctx=ctx;self.ttl=ttl_seconds;self.clock=clock or time.time;self._entries={}
    def issue(self,field,targets):
        token='h_'+secrets.token_urlsafe(32)
        self._entries[token]={'mission_id':self.ctx.mission_id,'field_id':field.field_id,'value_ref':field.value_ref,'targets':tuple(targets),'expires':self.clock()+self.ttl}
        return token
    def resolve(self,mission,token,tool_name,parameter):
        entry=self._entries.get(token)
        if entry is None or entry['mission_id']!=mission or entry['expires']<=self.clock() or (tool_name,parameter) not in entry['targets']:
            raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
        return self.store.value(self.ctx,entry['value_ref'])
    def private_export(self):
        return {token:{'field_id':str(e['field_id']),'mission_id':str(e['mission_id']),'value':self.store.value(self.ctx,e['value_ref']),'targets':[list(t) for t in e['targets']],'expires':e['expires']} for token,e in self._entries.items()}


@dataclass(frozen=True)
class CandidateRegistry:
    core: CandidateSet
    units: tuple
    by_id: dict
    features: dict
    fields: dict
    response_id: object
    recovery_ref: str

    def combination(self,candidate_ids):
        ids=tuple(sorted(candidate_ids,key=str));covered=[]
        for cid in ids:
            if cid not in self.by_id:raise PrivacyError(ErrorCode.PLAN_INVALID)
            covered.extend(self.by_id[cid].field_ids)
        if len(set(covered))!=len(covered) or set(covered)!=set(self.fields):raise PrivacyError(ErrorCode.PLAN_INVALID)
        signature=[self.by_id[cid].model_dump(mode='json',exclude={'preview_ref','evidence'}) for cid in ids]
        return CandidateCombination(**versions(graph=self.core.graph_version),combination_id=uuid5(self.response_id,'|'.join(map(str,ids))),response_id=self.response_id,
            candidate_ids=list(ids),content_hash=hashlib.sha256(wire(signature)).hexdigest(),recovery_policy_ref=self.recovery_ref)

    def validate_plan(self,plan):
        ids=[]
        for decision in [*plan.field_decisions,*plan.group_decisions]:
            candidate=self.by_id.get(decision.candidate_id)
            if candidate is None or candidate.representation_id!=decision.representation_id or candidate.transformation_parameters!=decision.transformation_parameters:
                raise PrivacyError(ErrorCode.PLAN_INVALID)
            if decision.field_id not in candidate.field_ids or (getattr(decision,'group_id',None)!=candidate.group_id):raise PrivacyError(ErrorCode.PLAN_INVALID)
            expected=list(decision.member_field_ids) if hasattr(decision,'member_field_ids') else [decision.field_id]
            if set(candidate.field_ids)!=set(expected):raise PrivacyError(ErrorCode.PLAN_INVALID)
            if decision.source_path!=self.fields[decision.field_id].source_path:raise PrivacyError(ErrorCode.PLAN_INVALID)
            ids.append(candidate.candidate_id)
        combination=self.combination(ids)
        if combination.combination_id!=plan.combination_id:raise PrivacyError(ErrorCode.PLAN_INVALID)
        return combination


class RepresentationLibrary:
    VERSION='representations-0.1.0'
    def __init__(self,store,ctx,settings,*,spec_config,targets=None):
        self.store=store;self.ctx=ctx;self.settings=settings;self.spec_config=spec_config;self.targets=targets or {};self.vault=CapabilityVault(store,ctx,ttl_seconds=spec_config['handle_ttl_seconds'])
        self._fields={};self._handles={};self._policies={}
        if spec_config['version']!=self.VERSION or {p['kind'] for p in spec_config['templates']}!=set(KINDS):raise PrivacyError(ErrorCode.VERSION_INCOMPATIBLE)
        schemas={
            'EXACT':{},'DROP':{'type':'null'},'WITHHELD':{'type':'null'},'MASKED':{'type':'string'},'BOOLEAN':{'type':'boolean'},
            'ENUM':{'enum':sorted({'PRESENT','ABSENT','OTHER'}|{v for mapping in spec_config['enum_maps'].values() for v in mapping.values()})},'RANGE':{'type':'object','properties':{'lower':{'type':'number'},'upper':{'type':'number'}},'required':['lower','upper'],'additionalProperties':False},
            'AGGREGATE':{'type':'number'},'COARSE_TEXT':{'enum':[*spec_config['topics'],spec_config['topic_default']]},
            'OPAQUE_HANDLE':{'type':'object','properties':{'handle':{'type':'string','pattern':'^h_[A-Za-z0-9_-]{43}$'}},'required':['handle'],'additionalProperties':False},
        }
        self.output_schemas=schemas;self.specs={}
        for kind in KINDS:
            output_ref=store.put_json(ctx,'PRIVATE',schemas[kind],readers=[store.services.enforcer,store.services.sandbox])
            features_ref=store.put_json(ctx,'PRIVATE',{'precision':settings['precision'][kind],'calibrated':False,'spec_version':self.VERSION})
            self.specs[kind]=RepresentationSpec(**versions(),representation_id=kind+'_V1',kind=kind,
                supported_types=['STRING','INTEGER','NUMBER'] if kind=='MASKED' else ['INTEGER','NUMBER'] if kind=='RANGE' else ['OBJECT','ARRAY','INTEGER','NUMBER'] if kind=='AGGREGATE' else ['OBJECT','ARRAY','STRING','INTEGER','NUMBER','BOOLEAN','NULL'],transformer_id=kind+'_TRANSFORM_V1',
                output_schema_ref=output_ref,precision_level=float(settings['precision'][kind]),
                reversibility='EXACT' if kind=='EXACT' else 'CAPABILITY_SCOPED' if kind=='OPAQUE_HANDLE' else 'NONE',
                privacy_features_ref=features_ref,validation_rules=['REGISTERED_PARAMETERS','OUTPUT_SCHEMA_CHECK','NO_RAW_FALLBACK'])
    def transform(self,kind,value,params,*,field_id=None,group_field_ids=()):
        handle=None
        if kind=='OPAQUE_HANDLE':
            if field_id not in self._fields or params.capability_policy_id not in self._policies or field_id not in self._policies[params.capability_policy_id]:
                raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
            key=(params.capability_policy_id,field_id)
            if key not in self._handles:self._handles[key]=self.vault.issue(self._fields[field_id],self.targets.get(field_id,()))
            handle=self._handles[key]
        result=transform_value(kind,value,params,handle=handle,specs=self.spec_config)
        if not Draft202012Validator(self.output_schemas[kind]).is_valid(result):raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
        return result

    def generate(self,normalized,analysis,contract,detections):
        fields={f.field_id:f for f in normalized.field_registry.fields};self._fields=fields
        # Union declared semantic groups and repeated sensitive-value equivalence;
        # value equality is never treated as proof of common personal identity.
        parent={fid:fid for fid in fields}
        def find(x):
            while parent[x]!=x:x=parent[x]
            return x
        def union(ids):
            ids=list(ids)
            for fid in ids[1:]:parent[find(fid)]=find(ids[0])
        for group in analysis.groups:union(group.field_ids)
        sensitive={d.field_id for d in detections.detections if d.confirmation_status!='REJECTED'}|set(contract.personal_fields);equal={};protected_values=set()
        for fid in sensitive:
            value=self.store.value(self.ctx,fields[fid].value_ref)
            if isinstance(value,str) and value:protected_values.add(hmac.new(self.store.metadata_key,value.casefold().encode(),hashlib.sha256).digest())
        for fid in fields:
            value=self.store.value(self.ctx,fields[fid].value_ref)
            if isinstance(value,str) and value:
                key=hmac.new(self.store.metadata_key,value.casefold().encode(),hashlib.sha256).digest()
                if key in protected_values:equal.setdefault(key,[]).append(fid)
        for ids in equal.values():union(ids)
        partitions={}
        for fid in fields:partitions.setdefault(find(fid),[]).append(fid)
        units=[];candidates=[];features={};recovery=self.store.put_json(self.ctx,'PRIVATE',{'version':'recovery-v1','bounded':True},readers=[self.store.services.optimizer,self.store.services.sandbox,self.store.services.enforcer])
        from agent_privacy.schemas.models import RepresentationCandidate
        for ids in partitions.values():
            ids=tuple(sorted(ids,key=lambda fid:fields[fid].source_path));gid=uuid5(normalized.envelope.response_id,'GROUP:'+'|'.join(map(str,ids))) if len(ids)>1 else None
            units.append(FieldGroup(gid,ids,'ATOMIC_SEMANTIC_OR_VALUE_EQUIVALENCE'))
            policy_id='POLICY_'+str(gid or ids[0]);self._policies[policy_id]=set(ids)
            parameter_sets=[dict(p) for p in self.spec_config['templates']]
            for p in parameter_sets:
                if p['kind']=='OPAQUE_HANDLE':p['capability_policy_id']=policy_id
                if len(ids)>1 and p['kind']=='BOOLEAN':p['predicate_id']='ALL_PRESENT'
                if len(ids)>1 and p['kind']=='AGGREGATE':p['operation']='SUM'
            values=[self.store.value(self.ctx,fields[fid].value_ref) for fid in ids]
            seen_parameters=set()
            for params in parameter_sets:
                signature=wire(params)
                if signature in seen_parameters:continue
                seen_parameters.add(signature)
                kind=params['kind']
                candidate=RepresentationCandidate(candidate_id=uuid4(),representation_id=kind+'_V1',kind=kind,field_ids=list(ids),group_id=gid,
                    transformation_parameters=params,safe_contract_ref=contract.core.contract.safe_response_contract_ref,preview_ref=None,evidence=[])
                try:
                    group_transform=len(ids)>1 and kind in ('BOOLEAN','ENUM','RANGE','AGGREGATE')
                    if group_transform:preview=self.transform(kind,values,candidate.transformation_parameters,field_id=ids[0],group_field_ids=ids)
                    else:preview=[self.transform(kind,value,candidate.transformation_parameters,field_id=fid,group_field_ids=ids) for fid,value in zip(ids,values)]
                    if kind in ('MASKED','COARSE_TEXT') and any(str(a)==str(b) for a,b in zip(values,preview)):continue
                except (PrivacyError,ValueError,TypeError):continue
                preview_ref=self.store.put_json(self.ctx,'PRIVATE',{'candidate_id':str(candidate.candidate_id),
                    'source_value_refs':[fields[fid].value_ref for fid in ids],'representation':kind,
                    'output_hash':hashlib.sha256(wire(preview)).hexdigest(),'rule_version':self.VERSION},readers=[self.store.services.sandbox,self.store.services.enforcer])
                candidate=candidate.model_copy(update={'preview_ref':preview_ref});candidates.append(candidate)
                precision=float(self.settings['precision'][kind])
                if kind=='BOOLEAN' and params['predicate_id']=='IS_TRUE':precision=1.0
                if kind=='MASKED':precision=max(precision,max(min(1.0,(params['prefix_count']+params['suffix_count'])/max(1,len(str(v)))) for v in values))
                features[candidate.candidate_id]={'precision':precision,'linkability':1.0+self.settings['group_linkability']*(len(ids)-1),'field_count':len(ids)}
        return CandidateRegistry(CandidateSet(**versions(graph=analysis.core.graph_version),response_id=normalized.envelope.response_id,candidates=candidates),tuple(units),{c.candidate_id:c for c in candidates},features,fields,normalized.envelope.response_id,recovery)
