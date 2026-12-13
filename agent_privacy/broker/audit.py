from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock
from uuid import UUID, uuid4

from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import AuditEvent


class AuditTrail:
    """Metadata whitelist: no free text, refs, paths, hashes or raw exception objects."""
    def __init__(self):self._events=[];self._lock=RLock()

    def record(self,ctx,module: str,decision: str,*,field_ids=(),reason_codes=(),status='OK',privacy_cost=None,recovery_cost=None):
        event=AuditEvent(**versions(),event_id=uuid4(),timestamp=datetime.now(timezone.utc),
            trace_id=ctx.trace_id,mission_id=ctx.mission_id,module=module,field_ids=list(field_ids),
            rule_ids=[],representation_ids=[],decision_code=decision,reason_codes=list(reason_codes),
            confidence=None,privacy_cost=privacy_cost,recovery_cost=recovery_cost,status=status)
        with self._lock:self._events.append(event)
        return event.event_id

    def events(self):
        with self._lock:return tuple(e.model_copy(deep=True) for e in self._events)
