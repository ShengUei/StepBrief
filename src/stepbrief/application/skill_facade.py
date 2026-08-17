from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from stepbrief.adapters.filesystem.structured_data import content_hash, load_mapping
from stepbrief.application.commands import RunNextStep, StartWorkflow, SubmitStepReview
from stepbrief.application.services.canonical_plan_compiler import CanonicalPlanCompiler
from stepbrief.application.services.audit_writer import AuditWriter
from stepbrief.application.services.context_builder import ContextBuilder
from stepbrief.application.services.memory_governance import MemoryGovernance
from stepbrief.application.services.resource_resolver import ResourceResolver
from stepbrief.application.services.response_target_builder import ResponseTargetBuilder
from stepbrief.application.services.response_validator import ResponseValidator
from stepbrief.application.services.workflow_loader import WorkflowLoader
from stepbrief.constants import STATE_DIR_NAME
from stepbrief.domain.errors import StepBriefError, ConflictError, ValidationError
from stepbrief.domain.models.handoff import PromptPackage
from stepbrief.domain.models.interaction import ResolvedSubagentAssignment
from stepbrief.domain.models.memory import MemoryQuery
from stepbrief.domain.models.resources import AgentRef, SkillRef
from stepbrief.domain.models.run import (
    ActiveRunPointer,
    InitialRunCommit,
    RunCommit,
    RunSnapshot,
    StoredOperation,
)
from stepbrief.domain.models.skill_execution import (
    SkillExecutionResult,
    SkillExecutionStatus,
)
from stepbrief.domain.models.workflow import CanonicalPlan, StepDefinition, WorkflowRef
from stepbrief.domain.services.step_engine import StepEngine
from stepbrief.ports.manual_handoff import ManualHandoffPort
from stepbrief.ports.run_state import RunStatePort


class WorkflowSkillFacade:
    def __init__(
        self,
        workspace: Path,
        workflow_loader: WorkflowLoader,
        plan_compiler: CanonicalPlanCompiler,
        audit_writer: AuditWriter,
        resources: ResourceResolver,
        memory: MemoryGovernance,
        context_builder: ContextBuilder,
        target_builder: ResponseTargetBuilder,
        response_validator: ResponseValidator,
        handoff: ManualHandoffPort,
        run_state: RunStatePort,
        step_engine: StepEngine,
    ) -> None:
        self._workspace = workspace.resolve()
        self._workflow_loader = workflow_loader
        self._plan_compiler = plan_compiler
        self._audit_writer = audit_writer
        self._resources = resources
        self._memory = memory
        self._context_builder = context_builder
        self._target_builder = target_builder
        self._response_validator = response_validator
        self._handoff = handoff
        self._run_state = run_state
        self._step_engine = step_engine

    def start_workflow(self, command: StartWorkflow) -> SkillExecutionResult:
        try:
            with self._run_state.locked():
                if self._run_state.load_active() is not None:
                    raise ConflictError("A non-terminal workflow run is already active")
                workflow = self._workflow_loader.load(WorkflowRef(command.workflow, ""))
                plan = self._bind_resource_hashes(
                    self._plan_compiler.compile(workflow)
                )
                workflow_input = self._load_input(
                    command.input_path,
                    command.input_data,
                )
                run_id = f"run-{uuid4().hex}"
                base = RunSnapshot(
                    run_id=run_id,
                    revision=0,
                    run_status="RUNNING",
                    current_step_id=None,
                    current_attempt=None,
                    current_request_id=None,
                    workflow_input=workflow_input,
                    step_states={step.step_id: "PENDING" for step in plan.steps},
                    step_attempts={step.step_id: 0 for step in plan.steps},
                    review_cycles={},
                    validated_results={},
                    pending_user_input=None,
                )
                base, step_id = self._step_engine.advance_to_runnable(plan, base)
                if step_id is None:
                    raise ValidationError("Workflow has no executable first step")
                request_id = f"request-{uuid4().hex}"
                step_states = dict(base.step_states)
                step_states[step_id] = "RUNNING"
                step_attempts = dict(base.step_attempts)
                step_attempts[step_id] += 1
                active = replace(
                    base,
                    revision=1,
                    current_step_id=step_id,
                    current_attempt=step_attempts[step_id],
                    current_request_id=request_id,
                    step_states=step_states,
                    step_attempts=step_attempts,
                )
                package = self._prepare_prompt(plan, active, step_id)
                operation = StoredOperation(
                    operation_id=command.operation_id,
                    command_hash=content_hash(
                        {
                            "workflow": command.workflow,
                            "inputPath": str(command.input_path) if command.input_path else None,
                            "inputData": dict(command.input_data) if command.input_data else None,
                        }
                    ),
                    result={
                        "status": SkillExecutionStatus.PROMPT_READY.value,
                        "runId": run_id,
                        "requestId": request_id,
                    },
                )
                event = self._audit_writer.build_event(
                    run_id,
                    1,
                    "RUN_STARTED",
                    {"workflowId": plan.workflow_id, "stepId": step_id},
                    None,
                    "RUNNING",
                )
                self._run_state.create(
                    InitialRunCommit(plan, active, (event,), operation)
                )
                self._run_state.set_active(
                    ActiveRunPointer(
                        schema_version="1.0",
                        run_id=run_id,
                        state_path=f"{STATE_DIR_NAME}/runs/{run_id}/state.json",
                        workflow_id=plan.workflow_id,
                        workflow_hash=plan.definition_hash,
                    )
                )
                return self._result(
                    SkillExecutionStatus.PROMPT_READY,
                    run_id,
                    active.revision,
                    package,
                    "STEP_READY",
                )
        except (StepBriefError, OSError, KeyError, TypeError, ValueError) as error:
            return self._result(
                SkillExecutionStatus.ERROR,
                None,
                None,
                None,
                type(error).__name__.upper(),
                str(error),
            )

    def run_next_step(self, command: RunNextStep) -> SkillExecutionResult:
        try:
            with self._run_state.locked():
                pointer = self._run_state.load_active()
                if pointer is None:
                    return self._result(
                        SkillExecutionStatus.ERROR,
                        None,
                        None,
                        None,
                        "NO_ACTIVE_RUN",
                        "No active workflow run exists",
                    )
                plan = self._run_state.load_plan(pointer.run_id)
                run = self._run_state.load(pointer.run_id)
                if (
                    pointer.workflow_hash != plan.definition_hash
                    or pointer.workflow_id != plan.workflow_id
                    or run.run_id != pointer.run_id
                ):
                    raise ValidationError("Active pointer, plan, and run state disagree")
                if (
                    run.current_step_id is None
                    or run.current_attempt is None
                    or run.current_request_id is None
                ):
                    raise ValidationError("Active run has no current request")
                if self._step(plan, run.current_step_id).human_approval:
                    return self._result(
                        SkillExecutionStatus.AWAITING_APPROVAL,
                        run.run_id,
                        run.revision,
                        None,
                        "USE_REVIEW_STEP",
                        "This step requires the user's approval; submit the decision "
                        "with the stepbrief-review-step Skill, not run-next-step.",
                    )
                response, proposals, early = self._collect_and_validate(plan, run)
                if early is not None:
                    return early
                self._handoff.save_accepted_response(response)
                for proposal in proposals:
                    self._memory.promote(
                        proposal,
                        f"{response.request_id}-{proposal.proposal_index}",
                    )
                updated = self._step_engine.accept_validated_response(
                    plan, run, response
                )
                return self._finalize_transition(
                    command.operation_id,
                    plan,
                    run,
                    updated,
                    response.step_id,
                    response.request_id,
                    "STEP_OUTPUT_ACCEPTED",
                )
        except (StepBriefError, OSError, KeyError, TypeError, ValueError) as error:
            return self._result(
                SkillExecutionStatus.ERROR,
                None,
                None,
                None,
                type(error).__name__.upper(),
                str(error),
            )

    def submit_step_review(self, command: SubmitStepReview) -> SkillExecutionResult:
        try:
            with self._run_state.locked():
                pointer = self._run_state.load_active()
                if pointer is None:
                    return self._result(
                        SkillExecutionStatus.ERROR,
                        None,
                        None,
                        None,
                        "NO_ACTIVE_RUN",
                        "No active workflow run exists",
                    )
                plan = self._run_state.load_plan(pointer.run_id)
                run = self._run_state.load(pointer.run_id)
                if (
                    pointer.workflow_hash != plan.definition_hash
                    or pointer.workflow_id != plan.workflow_id
                    or run.run_id != pointer.run_id
                ):
                    raise ValidationError("Active pointer, plan, and run state disagree")
                if (
                    run.current_step_id is None
                    or run.current_attempt is None
                    or run.current_request_id is None
                ):
                    raise ValidationError("Active run has no current request")
                if not self._step(plan, run.current_step_id).human_approval:
                    return self._result(
                        SkillExecutionStatus.ERROR,
                        run.run_id,
                        run.revision,
                        None,
                        "STEP_NOT_UNDER_REVIEW",
                        "The current step does not require approval; use run-next-step.",
                    )
                if command.decision not in {"approve", "reject"}:
                    raise ValidationError("decision must be 'approve' or 'reject'")
                response, proposals, early = self._collect_and_validate(plan, run)
                if early is not None:
                    return early
                if command.decision == "reject":
                    updated = self._step_engine.reject(
                        plan, run, run.current_step_id, command.feedback or {}
                    )
                    return self._finalize_transition(
                        command.operation_id,
                        plan,
                        run,
                        updated,
                        response.step_id,
                        response.request_id,
                        "STEP_REJECTED",
                    )
                self._handoff.save_accepted_response(response)
                for proposal in proposals:
                    self._memory.promote(
                        proposal,
                        f"{response.request_id}-{proposal.proposal_index}",
                    )
                updated = self._step_engine.accept_validated_response(
                    plan, run, response
                )
                return self._finalize_transition(
                    command.operation_id,
                    plan,
                    run,
                    updated,
                    response.step_id,
                    response.request_id,
                    "STEP_APPROVED",
                )
        except (StepBriefError, OSError, KeyError, TypeError, ValueError) as error:
            return self._result(
                SkillExecutionStatus.ERROR,
                None,
                None,
                None,
                type(error).__name__.upper(),
                str(error),
            )

    def _collect_and_validate(self, plan, run):
        """Load and validate the current step's finalized response. Returns
        (response, proposals, None) on success, or (None, None, result) when the
        output is not ready or fails its contract."""
        self._verify_step_resources(plan, run.current_step_id)
        request = self._handoff.load_request(
            run.run_id,
            run.current_step_id,
            run.current_attempt,
            run.current_request_id,
        )
        target = self._handoff.load_target(
            run.run_id,
            run.current_step_id,
            run.current_attempt,
            run.current_request_id,
        )
        inspection = self._handoff.inspect_output(target)
        if not inspection.ready:
            return None, None, self._result(
                SkillExecutionStatus.WAITING_FOR_OUTPUT,
                run.run_id,
                run.revision,
                None,
                "EXPECTED_OUTPUT_NOT_READY",
                f"Expected response is not finalized: {target.final_path}",
            )
        submission = self._handoff.read_output(target)
        safe_submission = replace(
            submission,
            request_id=run.current_request_id,
            run_id=run.run_id,
            step_id=run.current_step_id,
            attempt=run.current_attempt,
        )
        try:
            response = self._response_validator.validate_envelope(request, submission)
            issues = self._response_validator.validate_result(request, response)
            proposals = self._memory.validate_proposals(response)
        except ValidationError as error:
            self._handoff.save_rejected_response(
                safe_submission,
                (self._validation_issue("INVALID_RESPONSE", str(error)),),
            )
            return None, None, self._result(
                SkillExecutionStatus.OUTPUT_REJECTED,
                run.run_id,
                run.revision,
                None,
                "OUTPUT_VALIDATION_FAILED",
                str(error),
            )
        if issues:
            self._handoff.save_rejected_response(safe_submission, issues)
            return None, None, self._result(
                SkillExecutionStatus.OUTPUT_REJECTED,
                run.run_id,
                run.revision,
                None,
                "RESULT_SCHEMA_FAILED",
                "; ".join(issue.message for issue in issues),
            )
        return response, proposals, None

    def _finalize_transition(
        self,
        operation_id: str,
        plan: CanonicalPlan,
        previous_run: RunSnapshot,
        updated: RunSnapshot,
        completed_step_id: str,
        completed_request_id: str,
        event_type: str,
    ) -> SkillExecutionResult:
        updated, next_step = self._step_engine.advance_to_runnable(plan, updated)
        package = None
        status = SkillExecutionStatus.WORKFLOW_BLOCKED
        reason = "WORKFLOW_STOPPED"
        message = ""
        if next_step is not None:
            request_id = f"request-{uuid4().hex}"
            step_states = dict(updated.step_states)
            step_states[next_step] = "RUNNING"
            step_attempts = dict(updated.step_attempts)
            step_attempts[next_step] = step_attempts.get(next_step, 0) + 1
            updated = replace(
                updated,
                current_step_id=next_step,
                current_attempt=step_attempts[next_step],
                current_request_id=request_id,
                step_states=step_states,
                step_attempts=step_attempts,
            )
            package = self._prepare_prompt(plan, updated, next_step)
            status = SkillExecutionStatus.PROMPT_READY
            reason = "STEP_READY"
        elif all(
            value in {"COMPLETED", "SKIPPED"}
            for value in updated.step_states.values()
        ):
            updated = replace(updated, run_status="COMPLETED")
            status = SkillExecutionStatus.WORKFLOW_FINISHED
            reason = "ALL_STEPS_COMPLETED"
        else:
            message = f"Workflow stopped with status {updated.run_status}"

        operation = StoredOperation(
            operation_id=operation_id,
            command_hash=content_hash(
                {"runId": previous_run.run_id, "revision": previous_run.revision}
            ),
            result={
                "status": status.value,
                "runId": previous_run.run_id,
                "revision": updated.revision,
            },
        )
        event = self._audit_writer.build_event(
            previous_run.run_id,
            updated.revision,
            "WORKFLOW_FINISHED"
            if status is SkillExecutionStatus.WORKFLOW_FINISHED
            else event_type,
            {
                "completedStepId": completed_step_id,
                "nextStepId": updated.current_step_id,
                "requestId": completed_request_id,
            },
            previous_run.run_status,
            updated.run_status,
        )
        self._run_state.commit(
            previous_run.revision,
            RunCommit(updated, (event,), operation),
        )
        if status in {
            SkillExecutionStatus.WORKFLOW_FINISHED,
            SkillExecutionStatus.WORKFLOW_BLOCKED,
        }:
            self._run_state.clear_active(previous_run.run_id)
        return self._result(
            status,
            previous_run.run_id,
            updated.revision,
            package,
            reason,
            message,
        )

    def _prepare_prompt(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
        step_id: str,
    ) -> PromptPackage:
        step = self._step(plan, step_id)
        agent, assignments, skills = self._resolve_resources(plan.workflow_id, step)
        self._verify_resource_hashes(
            plan,
            self._resource_hash_entries(agent, assignments, skills),
        )
        memory = []
        for selector in step.memory_selectors:
            memory.extend(
                self._memory.select(
                    MemoryQuery(
                        scope=str(selector.get("scope", "workflow")),
                        scope_id=str(selector.get("scopeId", plan.workflow_id)),
                        memory_type=selector.get("type"),
                        keys=tuple(str(key) for key in selector.get("keys", [])),
                    )
                )
            )
        request = self._context_builder.build_request(
            plan,
            run,
            step_id,
            agent,
            assignments,
            tuple(memory),
            skills,
        )
        target = self._target_builder.build(
            run.run_id,
            step_id,
            run.current_attempt or 1,
            run.current_request_id or "",
        )
        prompt = self._context_builder.render_prompt(request, target)
        return self._handoff.save_prompt_package(
            request,
            prompt,
            self._response_template(request),
            target,
        )

    def _verify_step_resources(self, plan: CanonicalPlan, step_id: str) -> None:
        step = self._step(plan, step_id)
        agent, assignments, skills = self._resolve_resources(plan.workflow_id, step)
        self._verify_resource_hashes(
            plan,
            self._resource_hash_entries(agent, assignments, skills),
        )

    def _bind_resource_hashes(self, plan: CanonicalPlan) -> CanonicalPlan:
        hashes: dict[str, str] = {}
        for step in plan.steps:
            agent, assignments, skills = self._resolve_resources(
                plan.workflow_id, step
            )
            hashes.update(
                self._resource_hash_entries(agent, assignments, skills)
            )
            assignment_agent_refs = tuple(
                item.agent_ref for item in step.subagent_assignments
            )
            for value in (step.agent_ref, *assignment_agent_refs):
                for variant in self._resources.resolve_agent_variants(
                    self._agent_ref(value), plan.workflow_id
                ):
                    hashes.update(
                        self._resource_hash_entries(variant, (), ())
                    )
        return replace(plan, resource_hashes=hashes)

    def _resolve_resources(self, workflow_id: str, step: StepDefinition):
        agent = self._resources.resolve_agent(
            self._agent_ref(step.agent_ref), workflow_id
        )
        skills = self._resources.resolve_skills(
            tuple(self._skill_ref(value) for value in step.skill_refs),
            workflow_id,
        )
        selected_skills = {item.skill_id for item in skills}
        assignments = tuple(
            ResolvedSubagentAssignment(
                assignment_id=item.assignment_id,
                objective=item.objective,
                agent=self._resources.resolve_agent(
                    self._agent_ref(item.agent_ref), workflow_id
                ),
                skill_ids=tuple(
                    self._skill_ref(value).skill_id
                    for value in item.skill_refs
                ),
            )
            for item in step.subagent_assignments
        )
        if any(item.agent.host != agent.host for item in assignments):
            raise ValidationError(
                f"Step {step.step_id} cannot request subagents from another host"
            )
        if any(
            skill_id not in selected_skills
            for assignment in assignments
            for skill_id in assignment.skill_ids
        ):
            raise ValidationError(
                f"Step {step.step_id} assigns a skill outside its selected skills"
            )
        return agent, assignments, skills

    @staticmethod
    def _resource_hash_entries(
        agent,
        assignments,
        skills,
    ) -> Mapping[str, str]:
        hashes = {
            f"agent:{agent.host}:{agent.agent_id}@{agent.version}": agent.content_hash,
        }
        for assignment in assignments:
            subagent = assignment.agent
            hashes[
                f"agent:{subagent.host}:{subagent.agent_id}@{subagent.version}"
            ] = subagent.content_hash
        for skill in skills:
            hashes[f"skill:{skill.skill_id}@{skill.version}"] = skill.content_hash
        return hashes

    @staticmethod
    def _verify_resource_hashes(
        plan: CanonicalPlan,
        observed: Mapping[str, str],
    ) -> None:
        for identity, value in observed.items():
            if plan.resource_hashes.get(identity) != value:
                raise ValidationError(
                    f"Resource changed after run start: {identity}"
                )

    def _load_input(
        self,
        path: Path | None,
        data: Mapping[str, Any] | None,
    ) -> Mapping[str, Any]:
        if path is not None and data is not None:
            raise ValidationError("Workflow input path and inline data are mutually exclusive")
        if data is not None:
            return dict(data)
        if path is None:
            return {}
        resolved = path.resolve()
        if not resolved.is_relative_to(self._workspace):
            raise ValidationError("Workflow input must stay inside the workspace")
        return load_mapping(resolved)

    @staticmethod
    def _split_ref(value: str) -> tuple[str, str]:
        if "@" not in value:
            return value, ""
        return tuple(value.rsplit("@", 1))  # type: ignore[return-value]

    @classmethod
    def _agent_ref(cls, value: str) -> AgentRef:
        identity, version = cls._split_ref(value)
        return AgentRef(identity, version)

    @classmethod
    def _skill_ref(cls, value: str) -> SkillRef:
        identity, version = cls._split_ref(value)
        return SkillRef(identity, version)

    @staticmethod
    def _step(plan: CanonicalPlan, step_id: str) -> StepDefinition:
        for step in plan.steps:
            if step.step_id == step_id:
                return step
        raise ValidationError(f"Step not found: {step_id}")

    @staticmethod
    def _response_template(request) -> Mapping[str, Any]:
        return {
            "schemaVersion": request.schema_version,
            "requestId": request.request_id,
            "runId": request.run_id,
            "stepId": request.step_id,
            "attempt": request.attempt,
            "status": "completed",
            "result": {},
            "subagentResults": [],
            "userInteractions": [],
            "artifacts": [],
            "memoryProposals": [],
            "errors": [],
        }

    @staticmethod
    def _result(
        status: SkillExecutionStatus,
        run_id: str | None,
        revision: int | None,
        prompt_package: PromptPackage | None,
        reason_code: str,
        message: str = "",
    ) -> SkillExecutionResult:
        return SkillExecutionResult(
            schema_version="1.0",
            status=status,
            run_id=run_id,
            revision=revision,
            prompt_package=prompt_package,
            reason_code=reason_code,
            message=message,
        )

    @staticmethod
    def _validation_issue(code: str, message: str):
        from stepbrief.domain.models.handoff import ValidationIssue

        return ValidationIssue(code=code, message=message, field=None)
