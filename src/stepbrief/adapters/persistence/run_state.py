from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Iterator, Mapping
from uuid import uuid4

from stepbrief.domain.errors import ConflictError, NotFoundError, PersistenceError
from stepbrief.domain.models.audit import AuditEvent
from stepbrief.domain.models.run import (
    ActiveRunPointer,
    InitialRunCommit,
    RunCommit,
    RunSnapshot,
    StoredOperation,
)
from stepbrief.domain.models.workflow import (
    CanonicalPlan,
    StepDefinition,
    SubagentAssignment,
)


class LocalRunStateAdapter:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    def __init__(self, state_root: Path) -> None:
        self._root = state_root.resolve()

    @contextmanager
    def locked(self) -> Iterator[None]:
        self._root.mkdir(parents=True, exist_ok=True)
        lock_path = self._root / "locks" / "active-run.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + 10
        descriptor: int | None = None
        while descriptor is None:
            try:
                descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise ConflictError("Timed out waiting for the workflow state lock")
                time.sleep(0.05)
        try:
            os.write(descriptor, str(os.getpid()).encode("ascii"))
            yield
        finally:
            os.close(descriptor)
            lock_path.unlink(missing_ok=True)

    def load_active(self) -> ActiveRunPointer | None:
        path = self._root / "active-run.json"
        if not path.exists():
            return None
        data = self._read_json(path)
        return ActiveRunPointer(
            schema_version=str(data["schemaVersion"]),
            run_id=str(data["runId"]),
            state_path=str(data["statePath"]),
            workflow_id=str(data["workflowId"]),
            workflow_hash=str(data["workflowHash"]),
        )

    def set_active(self, pointer: ActiveRunPointer) -> None:
        self._validate_id(pointer.run_id, "run_id")
        self._write_json(
            self._root / "active-run.json",
            {
                "schemaVersion": pointer.schema_version,
                "runId": pointer.run_id,
                "statePath": pointer.state_path,
                "workflowId": pointer.workflow_id,
                "workflowHash": pointer.workflow_hash,
            },
        )

    def clear_active(self, run_id: str) -> None:
        pointer = self.load_active()
        if pointer is not None and pointer.run_id == run_id:
            (self._root / "active-run.json").unlink(missing_ok=True)

    def create(self, commit: InitialRunCommit) -> RunSnapshot:
        run_id = commit.snapshot.run_id
        run_root = self._run_root(run_id)
        if (run_root / "plan.json").exists() or (run_root / "state.json").exists():
            raise ConflictError(f"Run already exists: {run_id}")
        run_root.mkdir(parents=True, exist_ok=True)
        self._write_json(run_root / "plan.json", self._plan_to_data(commit.plan))
        self._write_json(run_root / "state.json", self._snapshot_to_data(commit.snapshot))
        self._save_operation(run_root, commit.operation)
        self._append_events(run_root, commit.events)
        return commit.snapshot

    def load(self, run_id: str) -> RunSnapshot:
        path = self._run_root(run_id) / "state.json"
        if not path.exists():
            raise NotFoundError(f"Run not found: {run_id}")
        data = self._read_json(path)
        step_states = dict(data.get("stepStates", {}))
        step_attempts = {
            str(key): int(value)
            for key, value in data.get("stepAttempts", {}).items()
        }
        for step_id, state in step_states.items():
            step_attempts.setdefault(step_id, 0 if state == "PENDING" else 1)
        current_step_id = data.get("currentStepId")
        current_attempt = data.get("currentAttempt")
        if current_step_id is not None and current_attempt is not None:
            step_attempts[str(current_step_id)] = max(
                step_attempts.get(str(current_step_id), 0),
                int(current_attempt),
            )
        return RunSnapshot(
            run_id=str(data["runId"]),
            revision=int(data["revision"]),
            run_status=str(data["runStatus"]),
            current_step_id=current_step_id,
            current_attempt=current_attempt,
            current_request_id=data.get("currentRequestId"),
            workflow_input=dict(data.get("workflowInput", {})),
            step_states=step_states,
            step_attempts=step_attempts,
            review_cycles={
                str(key): int(value)
                for key, value in data.get("reviewCycles", {}).items()
            },
            validated_results=dict(data.get("validatedResults", {})),
            pending_user_input=data.get("pendingUserInput"),
            human_feedback=dict(data.get("humanFeedback", {})),
            failure_cycles={
                str(key): int(value)
                for key, value in data.get("failureCycles", {}).items()
            },
            failure_feedback=dict(data.get("failureFeedback", {})),
            loop_cycles={
                str(key): int(value)
                for key, value in data.get("loopCycles", {}).items()
            },
        )

    def load_plan(self, run_id: str) -> CanonicalPlan:
        path = self._run_root(run_id) / "plan.json"
        if not path.exists():
            raise NotFoundError(f"Plan not found for run: {run_id}")
        data = self._read_json(path)
        return CanonicalPlan(
            workflow_id=str(data["workflowId"]),
            version=str(data["version"]),
            definition_hash=str(data["definitionHash"]),
            resource_hashes=dict(data.get("resourceHashes", {})),
            steps=tuple(self._step_from_data(item) for item in data["steps"]),
            snapshots=dict(data.get("snapshots", {})),
        )

    def find_operation(self, operation_id: str) -> StoredOperation | None:
        self._validate_id(operation_id, "operation_id")
        runs_root = self._root / "runs"
        if not runs_root.exists():
            return None
        matches = list(runs_root.glob(f"*/operations/{operation_id}.json"))
        if not matches:
            return None
        data = self._read_json(matches[0])
        return StoredOperation(
            operation_id=str(data["operationId"]),
            command_hash=str(data["commandHash"]),
            result=dict(data["result"]),
        )

    def commit(self, previous_revision: int, commit: RunCommit) -> RunSnapshot:
        current = self.load(commit.snapshot.run_id)
        if current.revision != previous_revision:
            raise ConflictError(
                f"Expected revision {previous_revision}, found {current.revision}"
            )
        if commit.snapshot.revision != previous_revision + 1:
            raise ConflictError("A commit must increment the revision exactly once")
        run_root = self._run_root(commit.snapshot.run_id)
        self._save_operation(run_root, commit.operation)
        self._append_events(run_root, commit.events)
        self._write_json(run_root / "state.json", self._snapshot_to_data(commit.snapshot))
        return commit.snapshot

    def _run_root(self, run_id: str) -> Path:
        self._validate_id(run_id, "run_id")
        return self._root / "runs" / run_id

    def _validate_id(self, value: str, field: str) -> None:
        if not self._SAFE_ID.fullmatch(value):
            raise PersistenceError(f"Invalid {field}: {value!r}")

    def _read_json(self, path: Path) -> Mapping[str, Any]:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise PersistenceError(f"Cannot read state file: {path}") from error
        if not isinstance(value, dict):
            raise PersistenceError(f"Expected a JSON object: {path}")
        return value

    def _write_json(self, path: Path, value: Mapping[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_text(
                json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, path)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise PersistenceError(f"Cannot write state file: {path}") from error

    def _save_operation(self, run_root: Path, operation: StoredOperation) -> None:
        self._validate_id(operation.operation_id, "operation_id")
        path = run_root / "operations" / f"{operation.operation_id}.json"
        if path.exists():
            existing = self._read_json(path)
            if existing.get("commandHash") != operation.command_hash:
                raise ConflictError("Operation id was reused for another command")
            return
        self._write_json(
            path,
            {
                "operationId": operation.operation_id,
                "commandHash": operation.command_hash,
                "result": dict(operation.result),
            },
        )

    def _append_events(self, run_root: Path, events: tuple[AuditEvent, ...]) -> None:
        if not events:
            return
        path = run_root / "audit" / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            for event in events:
                stream.write(json.dumps({
                    "eventId": event.event_id,
                    "runId": event.run_id,
                    "sequence": event.sequence,
                    "eventType": event.event_type,
                    "previousState": event.previous_state,
                    "newState": event.new_state,
                    "payload": dict(event.payload),
                    "timestamp": event.timestamp,
                    "eventHash": event.event_hash,
                }, ensure_ascii=False) + "\n")

    @staticmethod
    def _snapshot_to_data(snapshot: RunSnapshot) -> Mapping[str, Any]:
        return {
            "runId": snapshot.run_id,
            "revision": snapshot.revision,
            "runStatus": snapshot.run_status,
            "currentStepId": snapshot.current_step_id,
            "currentAttempt": snapshot.current_attempt,
            "currentRequestId": snapshot.current_request_id,
            "workflowInput": dict(snapshot.workflow_input),
            "stepStates": dict(snapshot.step_states),
            "stepAttempts": dict(snapshot.step_attempts),
            "reviewCycles": dict(snapshot.review_cycles),
            "validatedResults": dict(snapshot.validated_results),
            "pendingUserInput": snapshot.pending_user_input,
            "humanFeedback": dict(snapshot.human_feedback),
            "failureCycles": dict(snapshot.failure_cycles),
            "failureFeedback": dict(snapshot.failure_feedback),
            "loopCycles": dict(snapshot.loop_cycles),
        }

    @staticmethod
    def _step_to_data(step: StepDefinition) -> Mapping[str, Any]:
        return {
            "id": step.step_id,
            "agentRef": step.agent_ref,
            "dependencies": list(step.dependencies),
            "inputBindings": dict(step.input_bindings),
            "outputSchemaRef": step.output_schema_ref,
            "skillRefs": list(step.skill_refs),
            "memorySelectors": list(step.memory_selectors),
            "interactionPolicy": dict(step.interaction_policy),
            "objective": step.objective,
            "instructions": step.instructions,
            "outputSchema": dict(step.output_schema),
            "failurePolicy": dict(step.failure_policy),
            "subagentAssignments": [
                {
                    "assignmentId": item.assignment_id,
                    "agentRef": item.agent_ref,
                    "objective": item.objective,
                    "skillRefs": list(item.skill_refs),
                }
                for item in step.subagent_assignments
            ],
            "executionPolicy": dict(step.execution_policy),
            "reviewPolicy": dict(step.review_policy),
            "humanApproval": step.human_approval,
            "when": dict(step.when),
            "loopPolicy": dict(step.loop_policy),
        }

    @classmethod
    def _plan_to_data(cls, plan: CanonicalPlan) -> Mapping[str, Any]:
        return {
            "workflowId": plan.workflow_id,
            "version": plan.version,
            "definitionHash": plan.definition_hash,
            "resourceHashes": dict(plan.resource_hashes),
            "steps": [cls._step_to_data(step) for step in plan.steps],
            "snapshots": dict(plan.snapshots),
        }

    @staticmethod
    def _step_from_data(data: Mapping[str, Any]) -> StepDefinition:
        return StepDefinition(
            step_id=str(data["id"]),
            agent_ref=str(data["agentRef"]),
            dependencies=tuple(data.get("dependencies", [])),
            input_bindings=dict(data.get("inputBindings", {})),
            output_schema_ref=str(data.get("outputSchemaRef", "")),
            skill_refs=tuple(data.get("skillRefs", [])),
            memory_selectors=tuple(data.get("memorySelectors", [])),
            interaction_policy=dict(data.get("interactionPolicy", {})),
            objective=str(data.get("objective", "")),
            instructions=str(data.get("instructions", "")),
            output_schema=dict(data.get("outputSchema", {})),
            failure_policy=dict(data.get("failurePolicy", {})),
            subagent_assignments=tuple(
                SubagentAssignment(
                    assignment_id=str(item["assignmentId"]),
                    agent_ref=str(item["agentRef"]),
                    objective=str(item["objective"]),
                    skill_refs=tuple(item.get("skillRefs", [])),
                )
                for item in data.get("subagentAssignments", [])
            ),
            execution_policy=dict(data.get("executionPolicy", {})),
            review_policy=dict(data.get("reviewPolicy", {})),
            human_approval=bool(data.get("humanApproval", False)),
            when=dict(data.get("when", {})),
            loop_policy=dict(data.get("loopPolicy", {})),
        )
