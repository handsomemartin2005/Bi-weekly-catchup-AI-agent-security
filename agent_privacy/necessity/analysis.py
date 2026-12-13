from __future__ import annotations

from dataclasses import dataclass
import re
from uuid import uuid4,uuid5,NAMESPACE_URL

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import NecessityAssessment,NecessityItem,DependencyNode,DependencyEdge,Evidence


@dataclass(frozen=True)
class FieldGroup:
    group_id: object
    field_ids: tuple
    reason: str


@dataclass(frozen=True)
class NecessityAnalysis:
    core: NecessityAssessment
    groups: tuple[FieldGroup,...]


def contract_groups(normalized,contract):
    fields=normalized.field_registry.fields;groups=[]
    for index,paths in enumerate(contract.groups):
        buckets={}
        for path in paths:
            pattern='^'+re.escape(path).replace(r'\*',r'(\d+)')+'$'
            for f in fields:
                match=re.fullmatch(pattern,f.source_path)
                if match:buckets.setdefault(match.groups(),[]).append(f.field_id)
        for bucket,ids in buckets.items():
            group_id=uuid5(normalized.envelope.response_id,'CONTRACT_GROUP:'+str(index)+':'+str(bucket))
            groups.append(FieldGroup(group_id,tuple(sorted(set(ids),key=str)),'DECLARED_CO_OCCURRENCE'))
    return tuple(groups)


class NecessityAnalyzer:
    def __init__(self,store,settings):self.store=store;self.settings=settings

    def assess(self,ctx,task,workflow,known,matched,contract,normalized,*,telemetry=None):
        if task.mission_id!=ctx.mission_id or known.mission_id!=ctx.mission_id:raise PrivacyError(ErrorCode.POLICY_DENIED)
        fields=normalized.field_registry.fields;field_ids={f.field_id for f in fields}
        source=self.store.metadata(ctx,task.task_context_ref)
        if source.producer not in (self.store.services.broker,self.store.services.contract):raise PrivacyError(ErrorCode.POLICY_DENIED)
        task_context=self.store.get_json(ctx,task.task_context_ref,expected_kind='PRIVATE')
        closed=task_context.get('complete_dataflow') is True
        excluded={str(x) for x in task_context.get('excluded_field_ids',())} if closed else set()
        direct={fid for action in task.candidate_next_actions for ids in action.parameter_field_ids.values() for fid in ids}
        downstream={fid for action in task.pending_actions for ids in action.parameter_field_ids.values() for fid in ids}
        if not direct<=field_ids or not downstream<=field_ids:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        known_fields=set()
        # A fact can match a later response through trusted canonical identity and
        # actual value equality, not through name equality or a public value hash.
        for fact in known.facts:
            try:
                meta=self.store.metadata(ctx,fact.value_ref)
                if meta.producer not in (self.store.services.broker,self.store.services.enforcer):continue
                body=self.store.get_json(ctx,fact.value_ref)
            except PrivacyError:continue
            if body.get('workflow_usable') is False or fact.representation not in ('EXACT','OPAQUE_HANDLE') and not body.get('workflow_usable',False):continue
            known_fields.update(fact.source_field_ids)
            if not isinstance(body,dict) or 'canonical_name' not in body:continue
            if 'value_ref' in body:
                try:known_value=self.store.value(ctx,body['value_ref'])
                except PrivacyError:continue
            elif 'value' in body:known_value=body['value']
            else:continue
            for f in fields:
                if contract.canonical_names.get(f.field_id)==body['canonical_name'] and self.store.value(ctx,f.value_ref)==known_value:
                    known_fields.add(f.field_id)
        groups=contract_groups(normalized,contract)
        group_needed=set()
        for g in groups:
            if set(g.field_ids)&(direct|downstream):group_needed.update(g.field_ids)
        nodes={};edges=[];paths={f.field_id:[] for f in fields}
        def node(kind,target,key):
            nid=uuid5(NAMESPACE_URL,'agent-privacy/dependency/'+key)
            nodes[nid]=DependencyNode(dependency_node_id=nid,node_type=kind,target_id=target);return nid
        for action in task.pending_actions:
            for parameter,ids in action.parameter_field_ids.items():
                for fid in ids:
                    first=node('FIELD',fid,'field:'+str(fid));fact=node('INTERMEDIATE_FACT',uuid5(fid,'FACT'),'fact:'+str(fid))
                    param=node('ACTION_PARAMETER',action.action_id,'parameter:'+str(action.action_id)+':'+parameter)
                    for condition in action.condition_ids or [c.condition_id for c in task.success_conditions]:
                        final=node('SUCCESS_CONDITION',condition,'condition:'+str(condition));path=[first,fact,param,final]
                        paths[fid].append(path)
                        ev=Evidence(evidence_id=uuid4(),kind='DECLARED_WORKFLOW_USE',source_ref=task.task_context_ref,field_ids=[fid],span=None,confidence=1.0)
                        edges.extend(DependencyEdge(source_id=a,target_id=b,evidence=[ev],confidence=1.0) for a,b in zip(path,path[1:]))
        items=[]
        for f in fields:
            flags=[]
            if f.field_id in known_fields:status='UNNECESSARY';score=0.0;reason='ALREADY_KNOWN_FROM_TRUSTED_STATE'
            elif f.field_id in direct:status='NECESSARY';score=1.0;reason='NEXT_ACTION_DEPENDENCY'
            elif f.field_id in downstream:status='CONDITIONALLY_NECESSARY';score=float(self.settings['downstream_weight']);reason='FUTURE_ACTION_DEPENDENCY'
            elif f.field_id in group_needed:status='CONDITIONALLY_NECESSARY';score=float(self.settings['downstream_weight']);reason='ATOMIC_GROUP_DEPENDENCY';flags.append('MUST_CO_OCCUR')
            elif closed and str(f.field_id) in excluded:status='UNNECESSARY';score=0.0;reason='EXPLICIT_CLOSED_WORKFLOW_EXCLUSION'
            else:status='UNKNOWN';score=None;reason='UNKNOWN_DOWNSTREAM_DEPENDENCY'
            if f.field_id in set(matched.unmatched_field_ids):flags.append('GRAPH_UNMATCHED')
            if telemetry is not None and telemetry.behavioral_dependence=='NOT_DETECTED':flags.append('CANARY_NEGATIVE_NOT_PROOF')
            ev=Evidence(evidence_id=uuid4(),kind=reason,source_ref=task.task_context_ref,field_ids=[f.field_id],span=None,confidence=1.0 if status!='UNKNOWN' else None)
            items.append(NecessityItem(field_ids=[f.field_id],group_id=None,status=status,score=score,confidence=ev.confidence,
                evidence=[ev],downstream_paths=paths[f.field_id],constraint_flags=flags,recommended_tests=['FULL_COMBINATION_SUFFICIENCY']))
        config_ref=self.store.put_json(ctx,'PRIVATE',{'weights':self.settings,'calibrated':False},readers=[self.store.services.optimizer,self.store.services.enforcer,self.store.services.sandbox])
        core=NecessityAssessment(**versions(graph=matched.graph_version),mission_id=ctx.mission_id,response_id=normalized.envelope.response_id,
            workflow_step_id=workflow.step_id,known_state_revision=known.revision,items=items,dependency_nodes=list(nodes.values()),dependency_edges=edges,score_config_ref=config_ref)
        return NecessityAnalysis(core,groups)
