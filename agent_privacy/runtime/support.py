from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import UUID, uuid4

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.common.versions import CONTRACT_SCHEMA_VERSION, RULE_VERSION
from agent_privacy.schemas.models import AccessContext


def wire(value) -> bytes:
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def fingerprint(value) -> str:
    return hashlib.sha256(wire(value)).hexdigest()


def versions(*,graph=None,contract='contracts-v1',policy='policy-v1',model=None) -> dict:
    return dict(schema_version=CONTRACT_SCHEMA_VERSION,rule_version=RULE_VERSION,
                contract_version=contract,graph_version=graph,model_version=model,policy_version=policy)


def pointer_parts(pointer: str) -> list[str]:
    if pointer=='': return []
    if not pointer.startswith('/'):
        raise PrivacyError(ErrorCode.PLAN_INVALID)
    parts=pointer[1:].split('/')
    if any('~' in p.replace('~1','').replace('~0','') for p in parts):
        raise PrivacyError(ErrorCode.PLAN_INVALID)
    return [p.replace('~1','/').replace('~0','~') for p in parts]


def pointer_get(document,pointer: str):
    value=document
    try:
        for part in pointer_parts(pointer):
            if isinstance(value,list):
                if not part.isdigit() or (part!='0' and part.startswith('0')):
                    raise KeyError()
                value=value[int(part)]
            elif isinstance(value,dict):value=value[part]
            else:raise KeyError()
        return value
    except (KeyError,IndexError,ValueError,TypeError):
        raise PrivacyError(ErrorCode.PLAN_INVALID) from None


def child_pointer(parent: str,key: str|int) -> str:
    return parent+'/'+str(key).replace('~','~0').replace('/','~1')


def data_type(value) -> str:
    if value is None:return 'NULL'
    if isinstance(value,bool):return 'BOOLEAN'
    if isinstance(value,int):return 'INTEGER'
    if isinstance(value,float):return 'NUMBER'
    if isinstance(value,str):return 'STRING'
    if isinstance(value,list):return 'ARRAY'
    if isinstance(value,dict):return 'OBJECT'
    raise PrivacyError(ErrorCode.FORMAT_UNSUPPORTED)


@dataclass(frozen=True)
class Services:
    root: UUID
    broker: UUID
    normalizer: UUID
    detector: UUID
    contract: UUID
    graph: UUID
    necessity: UUID
    representation: UUID
    sandbox: UUID
    optimizer: UUID
    enforcer: UUID
    canary: UUID

    @classmethod
    def create(cls):return cls(**{k:uuid4() for k in cls.__dataclass_fields__})

    def context(self,role: str,mission: UUID,*,purpose='RUNTIME',now=None,revision=0):
        now=now or datetime.now(timezone.utc)
        return AccessContext(principal_id=getattr(self,role),mission_id=mission,purpose_code=purpose,
            trace_id=uuid4(),deadline=now+timedelta(hours=1),budget_revision=revision)
