import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from stepbrief.constants import STATE_DIR_NAME
from stepbrief.domain.errors import NotFoundError, PersistenceError, ValidationError
from stepbrief.domain.models.handoff import (
    OutputFileInspection,
    OutputSubmission,
    PromptPackage,
    PromptPackagePaths,
    ResponseTarget,
    ValidationIssue,
)
from stepbrief.domain.models.interaction import (
    InteractionResponse,
    InteractionRequest,
    RenderedPrompt,
    ResolvedSubagentAssignment,
)
from stepbrief.domain.models.resources import ResolvedAgent


class FilesystemManualHandoffAdapter:
    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace.resolve()

    def save_prompt_package(
        self,
        request: InteractionRequest,
        prompt: RenderedPrompt,
        response_template: Mapping[str, Any],
        target: ResponseTarget,
    ) -> PromptPackage:
        attempt_root = self._attempt_root(
            request.run_id, request.step_id, request.attempt
        )
        paths = PromptPackagePaths(
            request_path=attempt_root / "request.json",
            prompt_path=attempt_root / "prompt.md",
            package_path=attempt_root / "prompt-package.json",
            response_template_path=attempt_root / "structured-output-template.json",
            response_target_path=attempt_root / "response-target.json",
            partial_response_path=target.partial_path,
            final_response_path=target.final_path,
        )
        package = PromptPackage(
            schema_version="1.0",
            package_id=f"package-{request.request_id}",
            run_id=request.run_id,
            revision=request.revision,
            request_id=request.request_id,
            step_id=request.step_id,
            attempt=request.attempt,
            prompt=prompt.content,
            prompt_hash=prompt.content_hash,
            paths=paths,
        )
        self._write_json(paths.request_path, self._request_to_data(request))
        self._write_text(paths.prompt_path, prompt.content)
        self._write_json(paths.response_template_path, dict(response_template))
        self._write_json(paths.response_target_path, self._target_to_data(target))
        self._write_json(paths.package_path, self._package_to_data(package))
        return package

    def inspect_output(self, target: ResponseTarget) -> OutputFileInspection:
        ready = target.final_path.is_file()
        return OutputFileInspection(
            request_id=target.request_id,
            ready=ready,
            observed_path=target.final_path if ready else None,
        )

    def load_request(
        self,
        run_id: str,
        step_id: str,
        attempt: int,
        request_id: str,
    ) -> InteractionRequest:
        path = self._attempt_root(run_id, step_id, attempt) / "request.json"
        data = self._read_json(path)
        agent_data = data["agent"]
        return InteractionRequest(
            schema_version=str(data["schemaVersion"]),
            request_id=str(data["requestId"]),
            run_id=str(data["runId"]),
            step_id=str(data["stepId"]),
            attempt=int(data["attempt"]),
            revision=int(data["revision"]),
            agent=ResolvedAgent(
                agent_id=str(agent_data["id"]),
                version=str(agent_data["version"]),
                host=str(agent_data.get("host", "")),
                native_agent_name=str(agent_data.get("nativeAgent", "")),
                model=str(agent_data.get("requestedModel", "inherit")),
                description=str(agent_data.get("description", "")),
                instructions=str(agent_data.get("instructions", "")),
                content_hash=str(agent_data.get("contentHash", "")),
            ),
            subagent_assignments=tuple(
                ResolvedSubagentAssignment(
                    assignment_id=str(item["assignmentId"]),
                    objective=str(item.get("objective", "")),
                    skill_ids=tuple(item.get("allowedSkills", [])),
                    agent=ResolvedAgent(
                        agent_id=str(item["agent"]["id"]),
                        version=str(item["agent"]["version"]),
                        host=str(item["agent"].get("host", "")),
                        native_agent_name=str(
                            item["agent"].get("nativeAgent", "")
                        ),
                        model=str(
                            item["agent"].get("requestedModel", "inherit")
                        ),
                        description=str(item["agent"].get("description", "")),
                        instructions=str(item["agent"].get("instructions", "")),
                        content_hash=str(item["agent"].get("contentHash", "")),
                    ),
                )
                for item in data.get("subagentAssignments", [])
            ),
            execution_policy=dict(data.get("executionPolicy", {})),
            objective=str(data.get("objective", "")),
            step_instructions=str(data.get("stepInstructions", "")),
            input=dict(data.get("input", {})),
            prior_results=tuple(data.get("priorResults", [])),
            memory=(),
            skills=(),
            interaction_policy=dict(data.get("interactionPolicy", {})),
            output_contract=dict(data.get("outputContract", {})),
        )

    def load_target(
        self,
        run_id: str,
        step_id: str,
        attempt: int,
        request_id: str,
    ) -> ResponseTarget:
        path = self._attempt_root(run_id, step_id, attempt) / "response-target.json"
        data = self._read_json(path)
        expected_parent = (
            self._workspace
            / STATE_DIR_NAME
            / "memory"
            / "inbox"
            / run_id
            / step_id
            / str(attempt)
        )
        expected = ResponseTarget(
            schema_version="1.0",
            request_id=request_id,
            partial_path=expected_parent / f"{request_id}.partial",
            final_path=expected_parent / f"{request_id}.response.json",
        )
        observed = ResponseTarget(
            schema_version=str(data["schemaVersion"]),
            request_id=str(data["requestId"]),
            partial_path=Path(data["partialPath"]),
            final_path=Path(data["finalPath"]),
        )
        if observed != expected:
            raise ValidationError("Stored response target does not match its identity")
        return expected

    def read_output(self, target: ResponseTarget) -> OutputSubmission:
        data = self._read_json(target.final_path)
        raw = target.final_path.read_bytes()
        return OutputSubmission(
            submission_id=f"submission-{hashlib.sha256(raw).hexdigest()[:16]}",
            request_id=str(data.get("requestId", "")),
            run_id=str(data.get("runId", "")),
            step_id=str(data.get("stepId", "")),
            attempt=int(data.get("attempt", 0)),
            source_path=target.final_path,
            content_hash=f"sha256:{hashlib.sha256(raw).hexdigest()}",
            content=data,
        )

    def save_accepted_response(self, response: InteractionResponse) -> Path:
        path = (
            self._workspace
            / STATE_DIR_NAME
            / "memory"
            / "accepted"
            / response.run_id
            / response.step_id
            / str(response.attempt)
            / f"{response.request_id}.response.json"
        )
        self._write_json(path, self._response_to_data(response))
        return path

    def save_rejected_response(
        self,
        submission: OutputSubmission,
        issues: tuple[ValidationIssue, ...],
    ) -> Path:
        path = (
            self._workspace
            / STATE_DIR_NAME
            / "memory"
            / "rejected"
            / submission.run_id
            / submission.step_id
            / str(submission.attempt)
            / f"{submission.request_id}-{submission.submission_id}.json"
        )
        self._write_json(
            path,
            {
                "submission": dict(submission.content),
                "issues": [
                    {"code": issue.code, "message": issue.message, "field": issue.field}
                    for issue in issues
                ],
            },
        )
        return path

    def _attempt_root(self, run_id: str, step_id: str, attempt: int) -> Path:
        return (
            self._workspace
            / STATE_DIR_NAME
            / "runs"
            / run_id
            / "steps"
            / step_id
            / "attempts"
            / str(attempt)
        )

    def _read_json(self, path: Path) -> Mapping[str, Any]:
        if not path.is_file():
            raise NotFoundError(f"Handoff file not found: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise PersistenceError(f"Invalid handoff JSON: {path}") from error
        if not isinstance(value, dict):
            raise PersistenceError(f"Handoff JSON must be an object: {path}")
        return value

    def _write_text(self, path: Path, value: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        temporary.write_text(value, encoding="utf-8")
        os.replace(temporary, path)

    def _write_json(self, path: Path, value: Mapping[str, Any]) -> None:
        self._write_text(
            path,
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        )

    @staticmethod
    def _target_to_data(target: ResponseTarget) -> Mapping[str, Any]:
        return {
            "schemaVersion": target.schema_version,
            "requestId": target.request_id,
            "partialPath": str(target.partial_path),
            "finalPath": str(target.final_path),
        }

    @staticmethod
    def _request_to_data(request: InteractionRequest) -> Mapping[str, Any]:
        return {
            "schemaVersion": request.schema_version,
            "requestId": request.request_id,
            "runId": request.run_id,
            "stepId": request.step_id,
            "attempt": request.attempt,
            "revision": request.revision,
            "agent": {
                "id": request.agent.agent_id,
                "version": request.agent.version,
                "host": request.agent.host,
                "nativeAgent": request.agent.native_agent_name,
                "requestedModel": request.agent.model,
                "description": request.agent.description,
                "instructions": request.agent.instructions,
                "contentHash": request.agent.content_hash,
            },
            "subagentAssignments": [
                {
                    "assignmentId": item.assignment_id,
                    "objective": item.objective,
                    "allowedSkills": list(item.skill_ids),
                    "agent": {
                        "id": item.agent.agent_id,
                        "version": item.agent.version,
                        "host": item.agent.host,
                        "nativeAgent": item.agent.native_agent_name,
                        "requestedModel": item.agent.model,
                        "description": item.agent.description,
                        "instructions": item.agent.instructions,
                        "contentHash": item.agent.content_hash,
                    },
                }
                for item in request.subagent_assignments
            ],
            "executionPolicy": dict(request.execution_policy),
            "objective": request.objective,
            "stepInstructions": request.step_instructions,
            "input": dict(request.input),
            "priorResults": list(request.prior_results),
            "interactionPolicy": dict(request.interaction_policy),
            "outputContract": dict(request.output_contract),
        }

    @staticmethod
    def _package_to_data(package: PromptPackage) -> Mapping[str, Any]:
        return {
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

    @staticmethod
    def _response_to_data(response: InteractionResponse) -> Mapping[str, Any]:
        return {
            "schemaVersion": response.schema_version,
            "requestId": response.request_id,
            "runId": response.run_id,
            "stepId": response.step_id,
            "attempt": response.attempt,
            "status": response.status.value,
            "result": dict(response.result),
            "subagentResults": list(response.subagent_results),
            "userInteractions": list(response.user_interactions),
            "artifacts": list(response.artifacts),
            "memoryProposals": list(response.memory_proposals),
            "errors": list(response.errors),
        }
