from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping
from uuid import uuid4

from stepbrief.domain.models.audit import AuditEvent


class AuditWriter:
    def build_event(
        self,
        run_id: str,
        sequence: int,
        event_type: str,
        payload: Mapping[str, Any],
        previous_state: str | None = None,
        new_state: str | None = None,
    ) -> AuditEvent:
        event_id = f"event-{uuid4().hex}"
        timestamp = datetime.now(timezone.utc).isoformat()
        unsigned = {
            "eventId": event_id,
            "runId": run_id,
            "sequence": sequence,
            "eventType": event_type,
            "previousState": previous_state,
            "newState": new_state,
            "payload": dict(payload),
            "timestamp": timestamp,
        }
        encoded = json.dumps(
            unsigned,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return AuditEvent(
            event_id=event_id,
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            previous_state=previous_state,
            new_state=new_state,
            payload=dict(payload),
            timestamp=timestamp,
            event_hash=f"sha256:{hashlib.sha256(encoded).hexdigest()}",
        )
