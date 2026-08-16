from dataclasses import dataclass
from enum import Enum

from stepbrief.domain.models.handoff import PromptPackage


class SkillExecutionStatus(str, Enum):
    PROMPT_READY = "PROMPT_READY"
    WAITING_FOR_OUTPUT = "WAITING_FOR_OUTPUT"
    OUTPUT_REJECTED = "OUTPUT_REJECTED"
    WORKFLOW_FINISHED = "WORKFLOW_FINISHED"
    WORKFLOW_BLOCKED = "WORKFLOW_BLOCKED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    ERROR = "ERROR"


@dataclass(frozen=True)
class SkillExecutionResult:
    schema_version: str
    status: SkillExecutionStatus
    run_id: str | None
    revision: int | None
    prompt_package: PromptPackage | None
    reason_code: str
    message: str
