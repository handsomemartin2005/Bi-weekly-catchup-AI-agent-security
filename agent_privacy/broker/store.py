"""Authenticated private storage. Opaque references are scoped locators, not authority."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
from threading import RLock
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent_privacy.broker.audit import AuditTrail
from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import Services, pointer_get, wire


def strict_json(payload: bytes):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise PrivacyError(ErrorCode.NORMALIZATION_FAILED)
            result[k]=v
        return result
    try:
        result=json.loads(payload.decode('utf-8'),object_pairs_hook=pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        json.dumps(result,allow_nan=False)
        return result
    except PrivacyError:raise
    except (ValueError,UnicodeError,RecursionError):raise PrivacyError(ErrorCode.NORMALIZATION_FAILED) from None


@dataclass(frozen=True)
class StoredMetadata:
    object_id: UUID
    mission_id: UUID
    kind: str
    producer: UUID
    expires_at: float


class SecureStore:
    """AES-GCM records; raw captures are immutable and idempotent per mission/call.

    Key provisioning and OS access controls belong to the deployment. A default
    ephemeral key is suitable for synthetic episodes; supply the same external
    key and Services identities to reopen a durable store. Keys never enter agent
    environments, audit events or serialized references.
    """
    def __init__(self,path: Path,services: Services,*,key: bytes|None=None,audit=None,clock=None,ttl_seconds=3600):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.services=services;self.audit=audit or AuditTrail();self.clock=clock or (lambda:datetime.now(timezone.utc).timestamp())
        self._key=key or AESGCM.generate_key(bit_length=256)
        if len(self._key)!=32:raise PrivacyError(ErrorCode.POLICY_DENIED)
        self._cipher=AESGCM(self._key);self.ttl=ttl_seconds;self._lock=RLock()
        self._principals={getattr(services,k) for k in services.__dataclass_fields__}
        self._writers={
            'RAW':{services.broker},'DOCUMENT':{services.normalizer},'ALIAS':{services.normalizer},
            'NORMALIZED':{services.detector,services.normalizer},'EVIDENCE':{services.sandbox},
            'CHECKPOINT':{services.sandbox},'CANARY_MAP':{services.canary},'PRIVATE':self._principals,
        }
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS objects (ref TEXT PRIMARY KEY,id TEXT UNIQUE,mission TEXT,kind TEXT,producer TEXT,readers TEXT,purposes TEXT,expires REAL,nonce BLOB,payload BLOB)')
            db.execute('CREATE TABLE IF NOT EXISTS captures (scope TEXT PRIMARY KEY,ref TEXT,hash TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS revoked (ref TEXT PRIMARY KEY)')
        try:os.chmod(self.path,0o600)
        except OSError:pass

    @property
    def metadata_key(self):return hmac.new(self._key,b'ID_METADATA_V1',hashlib.sha256).digest()

    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path)
        try:
            with db:yield db
        finally:db.close()

    def _check(self,ctx):
        if ctx.principal_id not in self._principals:raise PrivacyError(ErrorCode.REF_DENIED)
        if ctx.deadline.timestamp()<=self.clock():raise PrivacyError(ErrorCode.REF_EXPIRED)

    @staticmethod
    def _aad(row):return wire(list(row[:8]))

    def _insert(self,db,ctx,kind,payload,readers,purposes,ttl):
        if kind not in self._writers or ctx.principal_id not in self._writers[kind]:
            raise PrivacyError(ErrorCode.REF_DENIED)
        ref='sr_'+secrets.token_urlsafe(32);oid=uuid4()
        readers=set(readers or ())|{ctx.principal_id,self.services.root}
        if not readers<=self._principals:raise PrivacyError(ErrorCode.REF_DENIED)
        metadata=(ref,str(oid),str(ctx.mission_id),kind,str(ctx.principal_id),
            json.dumps(sorted(map(str,readers))),json.dumps(sorted(set(purposes or ('RUNTIME',)))),self.clock()+(self.ttl if ttl is None else ttl))
        nonce=os.urandom(12)
        encrypted=self._cipher.encrypt(nonce,payload,self._aad(metadata))
        db.execute('INSERT INTO objects VALUES (?,?,?,?,?,?,?,?,?,?)',(*metadata,nonce,encrypted))
        self.audit.record(ctx,'STORE','WRITE',field_ids=[oid])
        return ref

    def put_bytes(self,ctx,kind,payload: bytes,*,readers=(),purposes=('RUNTIME',),ttl=None):
        self._check(ctx)
        if not isinstance(payload,bytes):raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID)
        with self._lock,self._db() as db:return self._insert(db,ctx,kind,payload,readers,purposes,ttl)

    def put_json(self,ctx,kind,value,**kwargs):return self.put_bytes(ctx,kind,wire(value),**kwargs)

    def capture(self,ctx,tool_call_id: str,payload: bytes,*,readers=()):
        self._check(ctx)
        if ctx.principal_id!=self.services.broker:raise PrivacyError(ErrorCode.REF_DENIED)
        scope=hmac.new(self._key,wire([str(ctx.mission_id),tool_call_id]),hashlib.sha256).hexdigest()
        digest=hashlib.sha256(payload).hexdigest()
        private_digest=hmac.new(self._key,payload,hashlib.sha256).hexdigest()
        with self._lock,self._db() as db:
            row=db.execute('SELECT ref,hash FROM captures WHERE scope=?',(scope,)).fetchone()
            if row:
                if row[1]!=private_digest:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
                self._get(db,ctx,row[0]);return row[0],digest
            ref=self._insert(db,ctx,'RAW',payload,readers,('RUNTIME',),None)
            db.execute('INSERT INTO captures VALUES (?,?,?)',(scope,ref,private_digest))
            return ref,digest

    def _get(self,db,ctx,ref,*,delegated=False):
        row=db.execute('SELECT * FROM objects WHERE ref=?',(ref,)).fetchone()
        if row is None or row[2]!=str(ctx.mission_id):raise PrivacyError(ErrorCode.REF_DENIED)
        if db.execute('SELECT 1 FROM revoked WHERE ref=?',(ref,)).fetchone():raise PrivacyError(ErrorCode.REF_DENIED)
        if row[7]<=self.clock():raise PrivacyError(ErrorCode.REF_EXPIRED)
        if not delegated and (str(ctx.principal_id) not in json.loads(row[5]) or ctx.purpose_code not in json.loads(row[6])):
            raise PrivacyError(ErrorCode.REF_DENIED)
        try:payload=self._cipher.decrypt(row[8],row[9],self._aad(row))
        except Exception:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH) from None
        return row,payload

    def metadata(self,ctx,ref):
        self._check(ctx)
        with self._db() as db:row,_=self._get(db,ctx,ref)
        return StoredMetadata(UUID(row[1]),UUID(row[2]),row[3],UUID(row[4]),row[7])

    def read_bytes(self,ctx,ref,*,expected_kind=None):
        self._check(ctx)
        try:
            with self._lock,self._db() as db:
                row,payload=self._get(db,ctx,ref)
                if expected_kind is not None and row[3]!=expected_kind:raise PrivacyError(ErrorCode.REF_DENIED)
            self.audit.record(ctx,'STORE','READ',field_ids=[UUID(row[1])]);return payload
        except PrivacyError:
            self.audit.record(ctx,'STORE','READ_DENIED',status='DENIED');raise

    def get_json(self,ctx,ref,*,expected_kind=None):return strict_json(self.read_bytes(ctx,ref,expected_kind=expected_kind))

    def alias(self,ctx,parent_ref,pointer,*,codec='JSON',readers=()):
        self._check(ctx)
        # The normalizer must possess authority over the parent, not a guessed ref.
        self.metadata(ctx,parent_ref)
        return self.put_json(ctx,'ALIAS',{'parent':parent_ref,'pointer':pointer,'codec':codec},readers=readers)

    def value(self,ctx,ref):
        self._check(ctx)
        with self._lock,self._db() as db:
            row,payload=self._get(db,ctx,ref)
            if row[3]!='ALIAS':raise PrivacyError(ErrorCode.REF_DENIED)
            alias=strict_json(payload);parent,body=self._get(db,ctx,alias['parent'],delegated=True)
            if alias['codec']=='JSON' and parent[3]=='RAW':document=strict_json(body)
            elif alias['codec']=='TEXT' and parent[3]=='RAW':document=body.decode('utf-8')
            elif alias['codec']=='DOCUMENT' and parent[3]=='DOCUMENT':document=strict_json(body)['document']
            else:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            value=pointer_get(document,alias['pointer'])
        self.audit.record(ctx,'STORE','VALUE_READ',field_ids=[UUID(row[1])]);return value

    def revoke(self,ctx,ref):
        self._check(ctx)
        if ctx.principal_id!=self.services.root:raise PrivacyError(ErrorCode.REF_DENIED)
        with self._lock,self._db() as db:
            self._get(db,ctx,ref);db.execute('INSERT OR IGNORE INTO revoked VALUES (?)',(ref,))
        self.audit.record(ctx,'STORE','REVOKE')

    def object_count(self,ctx,kind):
        self._check(ctx)
        if ctx.principal_id!=self.services.root:raise PrivacyError(ErrorCode.REF_DENIED)
        with self._db() as db:return db.execute('SELECT COUNT(*) FROM objects WHERE mission=? AND kind=?',(str(ctx.mission_id),kind)).fetchone()[0]
