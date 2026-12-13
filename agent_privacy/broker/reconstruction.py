from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID,uuid4
from datetime import datetime,timezone

from jsonschema import Draft202012Validator, FormatChecker

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import child_pointer, versions
from agent_privacy.schemas.models import ResponsePlan,SafeResponse,EnforcementReceipt
from agent_privacy.schemas.validation import validate_contract_json


@dataclass(frozen=True)
class Reconstruction:
    payload: object
    source_map: dict
    withheld_ids: tuple


class Reconstructor:
    """Internal candidate renderer. Rendering a trial is never release authority."""
    def __init__(self,store,transform=None):self.store=store;self.transform=transform

    def rebuild(self,ctx,captured,plan):
        plan=validate_contract_json(ResponsePlan,plan.model_dump_json())
        normalized=captured.normalized;envelope=normalized.envelope
        from agent_privacy.normalization.normalizer import validate_normalized
        validate_normalized(normalized)
        if (plan.mission_id,plan.response_id,plan.tool_call_id)!=(ctx.mission_id,envelope.response_id,envelope.tool_call_id):raise PrivacyError(ErrorCode.PLAN_INVALID)
        fields={f.field_id:f for f in normalized.field_registry.fields};decisions={};withheld=[]
        for d in [*plan.field_decisions,*plan.group_decisions]:
            ids=d.member_field_ids if hasattr(d,'member_field_ids') else [d.field_id]
            if d.field_id not in ids or len(set(ids))!=len(ids):raise PrivacyError(ErrorCode.PLAN_INVALID)
            for fid in ids:
                if fid not in fields or fid in decisions:raise PrivacyError(ErrorCode.PLAN_INVALID)
                decisions[fid]=d
            if d.source_path!=fields[d.field_id].source_path:raise PrivacyError(ErrorCode.PLAN_INVALID)
        if set(decisions)!=set(fields):raise PrivacyError(ErrorCode.PLAN_INVALID)
        nodes={n.node_id:n for n in normalized.tree.nodes};by_node={f.node_id:f for f in fields.values()};source_map={};missing=object()
        def visit(nid,out_path):
            n=nodes[nid]
            if nid in by_node:
                f=by_node[nid];d=decisions[f.field_id];kind=d.transformation_parameters.kind
                if d.decision in ('DROP','WITHHOLD'):
                    withheld.append(f.field_id);return missing
                if f.source_path not in captured.contract.declared_paths:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
                values=[self.store.value(ctx,fields[fid].value_ref) for fid in (d.member_field_ids if hasattr(d,'member_field_ids') else [f.field_id])]
                if hasattr(d,'member_field_ids') and kind not in ('EXACT','MASKED','COARSE_TEXT','OPAQUE_HANDLE') and f.field_id!=d.field_id:
                    return missing
                value=self.store.value(ctx,f.value_ref)
                if kind!='EXACT':
                    if self.transform is None:raise PrivacyError(ErrorCode.TRANSFORM_INVALID)
                    value=self.transform(kind,values if hasattr(d,'member_field_ids') and kind in ('BOOLEAN','ENUM','RANGE','AGGREGATE') else value,
                        d.transformation_parameters,field_id=f.field_id,group_field_ids=tuple(d.member_field_ids) if hasattr(d,'member_field_ids') else ())
                source_map[str(f.field_id)]={'source_path':f.source_path,'output_path':out_path,'representation_id':d.representation_id,
                    'group_source_field_ids':list(map(str,d.member_field_ids)) if hasattr(d,'member_field_ids') else [str(f.field_id)]}
                return value
            if n.node_type=='OBJECT':
                out={}
                for child in n.children:
                    key=nodes[child].key;value=visit(child,child_pointer(out_path,key))
                    if value is not missing:out[key]=value
                return out if out or nid==normalized.tree.root_node_id else missing
            out=[]
            for child in n.children:
                value=visit(child,child_pointer(out_path,len(out)))
                if value is not missing:out.append(value)
            return out if out or nid==normalized.tree.root_node_id else missing
        payload=visit(normalized.tree.root_node_id,'')
        if payload is missing:payload=None
        if not Draft202012Validator(captured.contract.projection_schema,format_checker=FormatChecker()).is_valid(payload):
            # A fully withheld scalar has a distinct transport status, not a fake
            # string inserted into the original scalar's schema.
            if payload is not None or len(withheld)!=len(fields):raise PrivacyError(ErrorCode.SCHEMA_INVALID)
        return Reconstruction(payload,source_map,tuple(withheld))


class Enforcer:
    def __init__(self,store,reconstructor,*,authority=None,policy=None,candidate_registry=None,ledger=None,continuation_token=None,recovery_frame=None):
        self.store=store;self.reconstructor=reconstructor;self.authority=authority;self.policy=policy;self.candidates=candidate_registry;self.ledger=ledger;self.continuation_token=continuation_token
        self.recovery_frame=recovery_frame

    def enforce(self,ctx,captured,plan):
        plan=validate_contract_json(ResponsePlan,plan.model_dump_json())
        if plan.plan_status!='READY_FOR_ENFORCEMENT' or plan.evidence_origin!='M9_SANDBOX' or plan.evidence_status!='M9_SUPPORTED':
            raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        if self.authority is None:raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)
        self.authority.validate(ctx,captured,plan)
        if self.policy is not None:self.policy.validate_plan(captured,plan)
        if self.candidates is not None:self.candidates.validate_plan(plan)
        result=self.reconstructor.rebuild(ctx,captured,plan)
        if self.policy is not None:self.policy.validate_output(captured,plan,result,store=self.store,ctx=ctx)
        safe=SafeResponse(**versions(graph=plan.graph_version),response_id=plan.response_id,plan_id=plan.plan_id,
            status='WITHHELD' if result.payload is None else 'SAFE',payload=result.payload,safe_contract_id=captured.contract.core.contract.contract_id,
            withheld_field_ids=list(result.withheld_ids),continuation_token=self.continuation_token,reason_codes=plan.reason_codes)
        smap=self.store.put_json(ctx,'PRIVATE',result.source_map)
        safe_ref=self.store.put_json(ctx,'PRIVATE',safe.model_dump(mode='json'),readers=[self.store.services.broker])
        # Neither the safe ref nor its receipt is visible to the agent until the
        # atomic budget commit succeeds. Failed private writes spend no budget.
        revision=plan.budget_revision+1 if self.ledger is not None else plan.budget_revision
        event_id=self.store.audit.record(ctx,'ENFORCER','SAFE_RESPONSE_PREPARED',field_ids=[UUID(k) for k in result.source_map])
        receipt=EnforcementReceipt(**versions(graph=plan.graph_version),receipt_id=uuid4(),plan_id=plan.plan_id,response_id=plan.response_id,
            safe_response_ref=safe_ref,source_map_ref=smap,audit_event_id=event_id,committed_budget_revision=revision,committed_at=datetime.now(timezone.utc))
        delivery_ref=None
        if self.recovery_frame is not None:
            delivery_ref=self.store.put_json(ctx,'PRIVATE',{'frame':self.recovery_frame,'receipt':receipt.model_dump(mode='json')},readers=[self.store.services.broker])
        if self.ledger is not None:
            committed=self.ledger.commit_plan(ctx,plan,result,delivery_ref=delivery_ref,receipt=receipt)
            if committed!=revision:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
        self.store.audit.record(ctx,'ENFORCER','SAFE_RESPONSE_COMMITTED',privacy_cost=plan.privacy_cost,recovery_cost=plan.recovery_cost)
        return safe,receipt
