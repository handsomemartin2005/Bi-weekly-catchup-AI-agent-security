from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
import time

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import ResponseEnvelope


@dataclass(frozen=True)
class CapturedResponse:
    normalized: object
    contract: object
    detections: object


class ResponseCapture:
    def __init__(self,store,ids,normalizer,contracts,detector):
        self.store=store;self.ids=ids;self.normalizer=normalizer;self.contracts=contracts;self.detector=detector;self.timings=[]

    def capture(self,mission: UUID,tool_call_id: str,spec,payload: bytes,*,source_format='JSON'):
        services=self.store.services
        started=time.perf_counter()
        if spec.identity.protection_status!='PROTECTED':raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
        ctx=services.context('broker',mission)
        raw,digest=self.store.capture(ctx,tool_call_id,payload,readers=[services.normalizer,services.enforcer,services.sandbox])
        response_id=self.ids.response_id(mission,tool_call_id)
        envelope=ResponseEnvelope(**versions(),response_id=response_id,mission_id=mission,tool_name=spec.identity.name,
            tool_call_id=tool_call_id,received_at=datetime.now(timezone.utc),source_format=source_format,raw_payload_ref=raw,
            normalization_status='QUARANTINED',content_hash=digest,tool_contract_ref=None)
        envelope_at=time.perf_counter()
        normalized=self.normalizer.normalize(services.context('normalizer',mission),envelope)
        normalized_at=time.perf_counter()
        # M3 binding and M1 are both downstream of M2. Declared context can be
        # used as evidence; inferred field names cannot silently confirm PII.
        from agent_privacy.broker.store import strict_json
        document=strict_json(payload) if source_format=='JSON' else self._document(normalized,services.context('normalizer',mission))
        resolved=self.contracts.resolve(services.context('contract',mission),spec,normalized,document)
        contract_at=time.perf_counter()
        detections=self.detector.detect(services.context('detector',mission),normalized.field_registry,
            personal_field_ids=resolved.personal_fields,semantic_labels=resolved.sensitive_labels)
        self.timings.append({'mission_id':str(mission),'capture_ms':(envelope_at-started)*1000,'M2_ms':(normalized_at-envelope_at)*1000,'M3_ms':(contract_at-normalized_at)*1000,'M1_ms':(time.perf_counter()-contract_at)*1000})
        return CapturedResponse(normalized,resolved,detections)

    def _document(self,normalized,ctx):
        # Used only for contract validation of decoded XML/TEXT, never delivered.
        fields={f.node_id:f for f in normalized.field_registry.fields};nodes={n.node_id:n for n in normalized.tree.nodes}
        def visit(nid):
            n=nodes[nid]
            if nid in fields:return self.store.value(ctx,fields[nid].value_ref)
            if n.node_type=='ARRAY':return [visit(c) for c in n.children]
            return {nodes[c].key:visit(c) for c in n.children}
        return visit(normalized.tree.root_node_id)
