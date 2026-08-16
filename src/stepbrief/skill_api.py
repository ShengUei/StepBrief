from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from stepbrief.application.commands import RunNextStep, StartWorkflow, SubmitStepReview
from stepbrief.bootstrap import build_application
from stepbrief.config import load_environment
from stepbrief.domain.models.skill_execution import SkillExecutionResult


def start_workflow(
    workflow: str,
    input_path: Path | None = None,
    *,
    provider: str,
    input_data: Mapping[str, Any] | None = None,
) -> SkillExecutionResult:
    application = build_application(load_environment(), provider)
    return application.start_workflow(
        StartWorkflow(
            workflow=workflow,
            input_path=input_path,
            input_data=input_data,
            operation_id=f"operation-{uuid4().hex}",
        )
    )


def run_next_step(*, provider: str) -> SkillExecutionResult:
    application = build_application(load_environment(), provider)
    return application.run_next_step(
        RunNextStep(operation_id=f"operation-{uuid4().hex}")
    )


def submit_step_review(
    *,
    provider: str,
    decision: str,
    feedback: Mapping[str, Any] | None = None,
) -> SkillExecutionResult:
    application = build_application(load_environment(), provider)
    return application.submit_step_review(
        SubmitStepReview(
            operation_id=f"operation-{uuid4().hex}",
            decision=decision,
            feedback=feedback,
        )
    )


def skill_execution_result_to_dict(
    result: SkillExecutionResult,
) -> Mapping[str, Any]:
    package = result.prompt_package
    package_data = None
    if package is not None:
        package_data = {
            "schemaVersion": package.schema_version,
            "packageId": package.package_id,
            "runId": package.run_id,
            "revision": package.revision,
            "requestId": package.request_id,
            "stepId": package.step_id,
            "attempt": package.attempt,
            "prompt": package.prompt,
            "promptHash": package.prompt_hash,
            "paths": {
                "requestPath": str(package.paths.request_path),
                "promptPath": str(package.paths.prompt_path),
                "packagePath": str(package.paths.package_path),
                "responseTemplatePath": str(package.paths.response_template_path),
                "responseTargetPath": str(package.paths.response_target_path),
                "partialResponse": str(package.paths.partial_response_path),
                "finalResponse": str(package.paths.final_response_path),
            },
        }
    return {
        "schemaVersion": result.schema_version,
        "status": result.status.value,
        "runId": result.run_id,
        "revision": result.revision,
        "promptPackage": package_data,
        "reasonCode": result.reason_code,
        "message": result.message,
    }
