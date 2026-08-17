from pathlib import Path
from typing import Any, Mapping

from stepbrief.adapters.filesystem.structured_data import find_resource, load_mapping
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.workflow import (
    StepDefinition,
    SubagentAssignment,
    WorkflowDocument,
    WorkflowRef,
)


class ProjectWorkflowRepository:
    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root.resolve()

    def load(self, ref: WorkflowRef) -> WorkflowDocument:
        supplied = Path(ref.workflow_id)
        if supplied.suffix.lower() in {".json", ".yaml", ".yml"}:
            path = supplied if supplied.is_absolute() else self._project_root / supplied
            path = path.resolve()
            if not path.is_relative_to(self._project_root):
                raise ValidationError("Workflow path must stay inside the workspace")
        else:
            path = find_resource(self._project_root / "workflows", ref.workflow_id)
        data = load_mapping(path)
        version = str(data.get("version", ""))
        if ref.version and version != ref.version:
            raise ValidationError(
                f"Workflow version mismatch: expected {ref.version}, found {version}"
            )
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            raise ValidationError("Workflow steps must be a list")
        return WorkflowDocument(
            workflow_id=str(data.get("id", "")),
            version=version,
            metadata=self._mapping(data.get("metadata")),
            input_schema=self._mapping(data.get("inputSchema")),
            steps=tuple(self._step(item) for item in raw_steps),
        )

    def _step(self, value: Any) -> StepDefinition:
        if not isinstance(value, dict):
            raise ValidationError("Each workflow step must be an object")
        agent = self._mapping(value.get("agent"))
        agent_id = str(agent.get("id", ""))
        agent_version = str(agent.get("version", ""))
        return StepDefinition(
            step_id=str(value.get("id", "")),
            agent_ref=self._join_ref(agent_id, agent_version),
            dependencies=tuple(str(item) for item in value.get("dependencies", [])),
            input_bindings=self._mapping(value.get("inputBindings")),
            output_schema_ref=str(value.get("outputSchemaRef", "")),
            skill_refs=tuple(
                self._join_ref(str(item.get("id", "")), str(item.get("version", "")))
                if isinstance(item, dict)
                else str(item)
                for item in value.get("skills", [])
            ),
            memory_selectors=tuple(
                self._mapping(item) for item in value.get("memorySelectors", [])
            ),
            interaction_policy=self._mapping(value.get("interactionPolicy")),
            objective=str(value.get("objective", "")),
            instructions=str(value.get("instructions", "")),
            output_schema=self._mapping(value.get("outputSchema")),
            failure_policy=self._mapping(value.get("failurePolicy")),
            subagent_assignments=tuple(
                self._subagent(item) for item in value.get("subagents", [])
            ),
            execution_policy=self._mapping(value.get("executionPolicy")),
            review_policy=self._mapping(value.get("reviewPolicy")),
            human_approval=bool(value.get("humanApproval", False)),
            when=self._mapping(value.get("when")),
            loop_policy=self._mapping(value.get("loopPolicy")),
        )

    def _subagent(self, value: Any) -> SubagentAssignment:
        if not isinstance(value, dict):
            raise ValidationError("Each subagent assignment must be an object")
        agent = self._mapping(value.get("agent"))
        return SubagentAssignment(
            assignment_id=str(value.get("id", "")),
            agent_ref=self._join_ref(
                str(agent.get("id", "")),
                str(agent.get("version", "")),
            ),
            objective=str(value.get("objective", "")),
            skill_refs=tuple(
                self._join_ref(str(item.get("id", "")), str(item.get("version", "")))
                if isinstance(item, dict)
                else str(item)
                for item in value.get("skills", [])
            ),
        )

    @staticmethod
    def _mapping(value: Any) -> Mapping[str, Any]:
        return dict(value) if isinstance(value, dict) else {}

    @staticmethod
    def _join_ref(identity: str, version: str) -> str:
        return f"{identity}@{version}" if version else identity
