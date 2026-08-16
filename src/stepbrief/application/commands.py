from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class StartWorkflow:
    workflow: str
    input_path: Path | None
    input_data: Mapping[str, Any] | None
    operation_id: str


@dataclass(frozen=True)
class RunNextStep:
    operation_id: str


@dataclass(frozen=True)
class SubmitStepReview:
    operation_id: str
    decision: str
    feedback: Mapping[str, Any] | None
