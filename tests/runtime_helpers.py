from datetime import datetime,timezone
import json
from pathlib import Path
from uuid import uuid4

from agent_privacy.broker.audit import AuditTrail
from agent_privacy.broker.store import SecureStore
from agent_privacy.broker.capture import ResponseCapture
from agent_privacy.common.ids import IdRegistry
from agent_privacy.detection.detector import SensitiveDetector
from agent_privacy.dictionary.loader import load_dictionary
from agent_privacy.normalization.normalizer import Normalizer,NormalizationLimits
from agent_privacy.runtime.support import Services,versions
from agent_privacy.schemas.models import ToolIdentity,BehaviorContract,ResponsePlan,FieldDecision,RecoveryPolicy
from agent_privacy.tool_contracts.contracts import ToolSpec,ContractResolver

ROOT=Path(__file__).resolve().parents[1]


def harness(path,*,snapshot=None,clock=None):
    services=Services.create();audit=AuditTrail();store=SecureStore(path/'store.sqlite3',services,audit=audit,clock=clock)
    ids=IdRegistry(path/'ids.sqlite3',path_key=store.metadata_key)
    snapshot=snapshot or load_dictionary(ROOT)
    cfg=json.loads((ROOT/'configs/runtime.json').read_text())
    detector=SensitiveDetector(store,snapshot,ROOT/'configs/disambiguation.json',cfg['detection'])
    normalizer=Normalizer(store,ids,NormalizationLimits(**cfg['normalization']))
    capture=ResponseCapture(store,ids,normalizer,ContractResolver(store),detector)
    return services,store,ids,normalizer,detector,capture


def tool_spec(store,mission,schema,*,name='mock.read',groups=(),behavior='READ_ONLY'):
    ctx=store.services.context('contract',mission)
    ref=store.put_json(ctx,'PRIVATE',{'approved_mock':True})
    identity=ToolIdentity(tool_id=uuid4(),name=name,provider='SYNTHETIC_MOCK',protocol='LOCAL_MOCK',version='1.0.0',trust_metadata_ref=ref,protection_status='PROTECTED')
    return ToolSpec(identity,{'type':'object'},schema,BehaviorContract(idempotency='IDEMPOTENT',side_effect=behavior,retry_semantics='SAFE',pagination_ref=None,error_schema_ref=None,freshness_ref=None),tuple(groups))


def draft_plan(store,captured,*,drop=(),transform=None):
    env=captured.normalized.envelope;ctx=store.services.context('enforcer',env.mission_id)
    evidence=store.put_json(ctx,'PRIVATE',{'scope':'ENGINEERING_CANDIDATE_ONLY'})
    decisions=[]
    for f in captured.normalized.field_registry.fields:
        kind='WITHHELD' if f.source_path in drop else 'EXACT'
        decisions.append(FieldDecision(field_id=f.field_id,source_path=f.source_path,candidate_id=uuid4(),representation_id=kind+'_V1',
            decision='WITHHOLD' if kind=='WITHHELD' else 'ALLOW',transformation_parameters={'kind':kind},necessity_score=None,
            sensitivity_labels=[],confidence=None,reason_codes=['ENGINEERING_CANDIDATE_ONLY'],evidence_refs=[evidence]))
    return ResponsePlan(**versions(),plan_id=uuid4(),plan_status='CANDIDATE_ONLY',evidence_origin='NONE',evidence_status='EVIDENCE_UNAVAILABLE',
        response_id=env.response_id,mission_id=env.mission_id,tool_call_id=env.tool_call_id,plan_version='0.1.0',field_decisions=decisions,group_decisions=[],
        withheld_paths=list(drop),confidence=None,assurance='INCONCLUSIVE',reason_codes=['EVIDENCE_UNAVAILABLE'],
        recovery_policy=RecoveryPolicy(enabled=False,policy_ref=evidence,budget_ref=evidence,permitted_field_ids=[],permitted_representations=[],purpose_codes=[]),
        continuation_token_ref=None,source_map_ref=evidence,privacy_cost=0.0,recovery_cost=0.0,sufficiency_evidence_ref=None,combination_id=uuid4(),context_fingerprint='0'*64,budget_revision=0)
