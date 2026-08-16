from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    run_id: str
    sequence: int
    event_type: str
    previous_state: str | None
    new_state: str | None
    payload: Mapping[str, Any]
    timestamp: str
    event_hash: str

