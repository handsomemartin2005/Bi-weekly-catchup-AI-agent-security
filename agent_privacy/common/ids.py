"""Persist stable random identities; no IDs are derived from sensitive values."""
from __future__ import annotations

from pathlib import Path
from contextlib import contextmanager
import sqlite3
import hashlib
import hmac
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.schemas.models import JsonPointer

_POINTER = TypeAdapter(JsonPointer)


class IdRegistry:
    """Trusted metadata only. Not Secure Storage or a raw-payload resolver.

    Paths are internal metadata and may themselves be sensitive. Phase 1 must put
    this database behind the Broker's private storage boundary, never in logs.
    """

    def __init__(self,path: Path,*,path_key: bytes|None=None):
        self.path = path
        self._path_key=path_key
        if path_key is not None and (not isinstance(path_key,bytes) or len(path_key)<32):
            raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            with self._connection() as db:
                db.execute('CREATE TABLE IF NOT EXISTS responses (mission TEXT NOT NULL, call_id TEXT NOT NULL, response TEXT NOT NULL UNIQUE, PRIMARY KEY(mission,call_id))')
                db.execute('CREATE TABLE IF NOT EXISTS identities (response TEXT NOT NULL, kind TEXT NOT NULL, path TEXT NOT NULL, identity TEXT NOT NULL UNIQUE, PRIMARY KEY(response,kind,path))')
                db.execute('CREATE TABLE IF NOT EXISTS identity_mode (mode TEXT NOT NULL)')
                expected='PLAIN_V1' if path_key is None else hmac.new(path_key,b'ID_MODE_V1',hashlib.sha256).hexdigest()
                mode=db.execute('SELECT mode FROM identity_mode').fetchone()
                if mode is None:db.execute('INSERT INTO identity_mode VALUES (?)',(expected,))
                elif not hmac.compare_digest(mode[0],expected):raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
        except (OSError,sqlite3.Error):
            raise PrivacyError(ErrorCode.ID_STORE_UNAVAILABLE) from None

    @contextmanager
    def _connection(self):
        connection=sqlite3.connect(self.path)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def response_id(self,mission_id: UUID,tool_call_id: str) -> UUID:
        if not isinstance(mission_id,UUID) or not isinstance(tool_call_id,str) or not tool_call_id:
            raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
        if self._path_key is not None:tool_call_id=hmac.new(self._path_key,tool_call_id.encode(),hashlib.sha256).hexdigest()
        try:
            with self._connection() as db:
                db.execute('INSERT OR IGNORE INTO responses VALUES (?,?,?)',(str(mission_id),tool_call_id,str(uuid4())))
                row=db.execute('SELECT response FROM responses WHERE mission=? AND call_id=?',(str(mission_id),tool_call_id)).fetchone()
                if row is None:raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
                return UUID(row[0])
        except (sqlite3.Error,ValueError):
            raise PrivacyError(ErrorCode.ID_STORE_UNAVAILABLE) from None

    def identity(self,mission_id: UUID,response_id: UUID,source_path: str,*,kind: str) -> UUID:
        try:
            _POINTER.validate_python(source_path,strict=True)
        except (ValueError,TypeError):
            raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT) from None
        if not isinstance(mission_id,UUID) or not isinstance(response_id,UUID) or kind not in ('FIELD','NODE'):
            raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
        if self._path_key is not None:source_path=hmac.new(self._path_key,source_path.encode(),hashlib.sha256).hexdigest()
        try:
            with self._connection() as db:
                owner=db.execute('SELECT mission FROM responses WHERE response=?',(str(response_id),)).fetchone()
                if owner is None or owner[0]!=str(mission_id):raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
                db.execute('INSERT OR IGNORE INTO identities VALUES (?,?,?,?)',(str(response_id),kind,source_path,str(uuid4())))
                row=db.execute('SELECT identity FROM identities WHERE response=? AND kind=? AND path=?',(str(response_id),kind,source_path)).fetchone()
                if row is None:raise PrivacyError(ErrorCode.ID_SCOPE_CONFLICT)
                return UUID(row[0])
        except (sqlite3.Error,ValueError):
            raise PrivacyError(ErrorCode.ID_STORE_UNAVAILABLE) from None
