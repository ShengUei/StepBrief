from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping


class CollectionStatus(str, Enum):
    OUTPUT_NOT_READY = "OUTPUT_NOT_READY"
    OUTPUT_ACCEPTED = "OUTPUT_ACCEPTED"
    OUTPUT_REJECTED = "OUTPUT_REJECTED"


@dataclass(frozen=True)
class PromptPackagePaths:
    request_path: Path
    prompt_path: Path
    package_path: Path
    response_template_path: Path
    response_target_path: Path
    partial_response_path: Path
    final_response_path: Path


@dataclass(frozen=True)
class ResponseTarget:
    schema_version: str
    request_id: str
    partial_path: Path
    final_path: Path


@dataclass(frozen=True)
class OutputFileInspection:
    request_id: str
    ready: bool
    observed_path: Path | None


@dataclass(frozen=True)
class PromptPackage:
    schema_version: str
    package_id: str
    run_id: str
    revision: int
    request_id: str
    step_id: str
    attempt: int
    prompt: str
    prompt_hash: str
    paths: PromptPackagePaths


@dataclass(frozen=True)
class OutputSubmission:
    submission_id: str
    request_id: str
    run_id: str
    step_id: str
    attempt: int
    source_path: Path
    content_hash: str
    content: Mapping[str, Any]


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    field: str | None


@dataclass(frozen=True)
class OutputCollectionResult:
    schema_version: str
    operation_id: str
    run_id: str
    revision: int
    status: CollectionStatus
    request_id: str
    observed_response_path: Path | None
    accepted_response_path: Path | None
    rejected_response_path: Path | None
    validation_issues: tuple[ValidationIssue, ...]
    next_step_available: bool


@dataclass(frozen=True)
class RunView:
    run_id: str
    revision: int
    run_status: str
    current_step_id: str | None
    current_attempt: int | None
    current_request_id: str | None
    next_step_available: bool
