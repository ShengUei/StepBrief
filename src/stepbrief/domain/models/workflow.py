from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class WorkflowRef:
    workflow_id: str
    version: str


@dataclass(frozen=True)
class SubagentAssignment:
    assignment_id: str
    agent_ref: str
    objective: str
    skill_refs: tuple[str, ...]


@dataclass(frozen=True)
class StepDefinition:
    step_id: str
    agent_ref: str
    dependencies: tuple[str, ...]
    input_bindings: Mapping[str, Any]
    output_schema_ref: str
    skill_refs: tuple[str, ...]
    memory_selectors: tuple[Mapping[str, Any], ...]
    interaction_policy: Mapping[str, Any]
    objective: str = ""
    instructions: str = ""
    output_schema: Mapping[str, Any] = field(default_factory=dict)
    failure_policy: Mapping[str, Any] = field(default_factory=dict)
    subagent_assignments: tuple[SubagentAssignment, ...] = ()
    execution_policy: Mapping[str, Any] = field(default_factory=dict)
    review_policy: Mapping[str, Any] = field(default_factory=dict)
    human_approval: bool = False
    when: Mapping[str, Any] = field(default_factory=dict)
    loop_policy: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkflowDocument:
    workflow_id: str
    version: str
    steps: tuple[StepDefinition, ...]
    metadata: Mapping[str, Any]
    input_schema: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CanonicalPlan:
    workflow_id: str
    version: str
    definition_hash: str
    resource_hashes: Mapping[str, str]
    steps: tuple[StepDefinition, ...]
    snapshots: Mapping[str, Any]
