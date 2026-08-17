from dataclasses import dataclass, field
from typing import Any, Mapping

from stepbrief.domain.models.audit import AuditEvent
from stepbrief.domain.models.workflow import CanonicalPlan


@dataclass(frozen=True)
class ActiveRunPointer:
    schema_version: str
    run_id: str
    state_path: str
    workflow_id: str
    workflow_hash: str


@dataclass(frozen=True)
class RunSnapshot:
    run_id: str
    revision: int
    run_status: str
    current_step_id: str | None
    current_attempt: int | None
    current_request_id: str | None
    workflow_input: Mapping[str, Any]
    step_states: Mapping[str, str]
    step_attempts: Mapping[str, int]
    review_cycles: Mapping[str, int]
    validated_results: Mapping[str, Any]
    pending_user_input: Mapping[str, Any] | None
    human_feedback: Mapping[str, Any] = field(default_factory=dict)
    failure_cycles: Mapping[str, int] = field(default_factory=dict)
    failure_feedback: Mapping[str, Any] = field(default_factory=dict)
    loop_cycles: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class StoredOperation:
    operation_id: str
    command_hash: str
    result: Mapping[str, Any]


@dataclass(frozen=True)
class InitialRunCommit:
    plan: CanonicalPlan
    snapshot: RunSnapshot
    events: tuple[AuditEvent, ...]
    operation: StoredOperation


@dataclass(frozen=True)
class RunCommit:
    snapshot: RunSnapshot
    events: tuple[AuditEvent, ...]
    operation: StoredOperation
