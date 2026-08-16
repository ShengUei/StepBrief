from pathlib import Path
from typing import Any, Mapping, Protocol

from stepbrief.domain.models.handoff import (
    OutputFileInspection,
    OutputSubmission,
    PromptPackage,
    ResponseTarget,
    ValidationIssue,
)
from stepbrief.domain.models.interaction import (
    InteractionRequest,
    InteractionResponse,
    RenderedPrompt,
)


class ManualHandoffPort(Protocol):
    def save_prompt_package(
        self,
        request: InteractionRequest,
        prompt: RenderedPrompt,
        response_template: Mapping[str, Any],
        target: ResponseTarget,
    ) -> PromptPackage:
        ...

    def inspect_output(self, target: ResponseTarget) -> OutputFileInspection:
        ...

    def load_request(
        self,
        run_id: str,
        step_id: str,
        attempt: int,
        request_id: str,
    ) -> InteractionRequest:
        ...

    def load_target(
        self,
        run_id: str,
        step_id: str,
        attempt: int,
        request_id: str,
    ) -> ResponseTarget:
        ...

    def read_output(self, target: ResponseTarget) -> OutputSubmission:
        ...

    def save_accepted_response(self, response: InteractionResponse) -> Path:
        ...

    def save_rejected_response(
        self,
        submission: OutputSubmission,
        issues: tuple[ValidationIssue, ...],
    ) -> Path:
        ...
