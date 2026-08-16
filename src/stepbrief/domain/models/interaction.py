from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from stepbrief.domain.models.memory import MemoryDocument
from stepbrief.domain.models.resources import ResolvedAgent, SkillDocument


class ResponseStatus(str, Enum):
    COMPLETED = "completed"
    NEEDS_USER_INPUT = "needs_user_input"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class RenderedPrompt:
    content: str
    content_hash: str


@dataclass(frozen=True)
class ResolvedSubagentAssignment:
    assignment_id: str
    objective: str
    agent: ResolvedAgent
    skill_ids: tuple[str, ...]


@dataclass(frozen=True)
class InteractionRequest:
    schema_version: str
    request_id: str
    run_id: str
    step_id: str
    attempt: int
    revision: int
    agent: ResolvedAgent
    subagent_assignments: tuple[ResolvedSubagentAssignment, ...]
    execution_policy: Mapping[str, Any]
    objective: str
    step_instructions: str
    input: Mapping[str, Any]
    prior_results: tuple[Mapping[str, Any], ...]
    memory: tuple[MemoryDocument, ...]
    skills: tuple[SkillDocument, ...]
    interaction_policy: Mapping[str, Any]
    output_contract: Mapping[str, Any]
    human_approval: bool = False


@dataclass(frozen=True)
class InteractionResponse:
    schema_version: str
    request_id: str
    run_id: str
    step_id: str
    attempt: int
    status: ResponseStatus
    result: Mapping[str, Any]
    subagent_results: tuple[Mapping[str, Any], ...]
    user_interactions: tuple[Mapping[str, Any], ...]
    artifacts: tuple[Mapping[str, Any], ...]
    memory_proposals: tuple[Mapping[str, Any], ...]
    errors: tuple[Mapping[str, Any], ...]
