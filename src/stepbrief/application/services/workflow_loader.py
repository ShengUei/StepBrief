from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.workflow import WorkflowDocument, WorkflowRef
from stepbrief.ports.workflow_repository import WorkflowRepositoryPort


class WorkflowLoader:
    def __init__(self, repository: WorkflowRepositoryPort) -> None:
        self._repository = repository

    def load(self, workflow_ref: WorkflowRef) -> WorkflowDocument:
        workflow = self._repository.load(workflow_ref)
        self.validate(workflow)
        return workflow

    def validate(self, workflow: WorkflowDocument) -> None:
        if not workflow.workflow_id or not workflow.version:
            raise ValidationError("Workflow id and version are required")
        if not workflow.steps:
            raise ValidationError("Workflow must contain at least one step")
        step_ids = [step.step_id for step in workflow.steps]
        if any(not step_id for step_id in step_ids) or len(set(step_ids)) != len(step_ids):
            raise ValidationError("Workflow step ids must be non-empty and unique")
        known = set(step_ids)
        for step in workflow.steps:
            if not step.agent_ref:
                raise ValidationError(f"Step {step.step_id} requires an agent")
            assignment_ids = [
                item.assignment_id for item in step.subagent_assignments
            ]
            if any(
                not item.assignment_id
                or not item.agent_ref
                or not item.objective
                or not item.skill_refs
                for item in step.subagent_assignments
            ):
                raise ValidationError(
                    f"Step {step.step_id} contains an incomplete subagent assignment"
                )
            if len(set(assignment_ids)) != len(assignment_ids):
                raise ValidationError(
                    f"Step {step.step_id} has duplicate subagent assignment ids"
                )
            if step.step_id in step.dependencies:
                raise ValidationError(f"Step {step.step_id} cannot depend on itself")
            unknown = set(step.dependencies) - known
            if unknown:
                raise ValidationError(
                    f"Step {step.step_id} has unknown dependencies: {sorted(unknown)}"
                )
            if step.human_approval and not step.review_policy:
                raise ValidationError(
                    f"Step {step.step_id} humanApproval requires a reviewPolicy "
                    "with retryStep and maxRetries"
                )
            if step.review_policy:
                self._validate_review_policy(step)
        visiting: set[str] = set()
        visited: set[str] = set()
        dependencies = {step.step_id: step.dependencies for step in workflow.steps}

        def visit(step_id: str) -> None:
            if step_id in visiting:
                raise ValidationError("Workflow dependencies contain a cycle")
            if step_id in visited:
                return
            visiting.add(step_id)
            for dependency in dependencies[step_id]:
                visit(dependency)
            visiting.remove(step_id)
            visited.add(step_id)

        for step_id in step_ids:
            visit(step_id)

    @staticmethod
    def _validate_review_policy(step) -> None:
        policy = step.review_policy
        # A human-approval step supplies the verdict itself, so only maxRetries is
        # required; its retryStep is optional (absent = a rejection re-runs this
        # same step, e.g. a first step with no predecessor). An AI-verdict review
        # step also declares the fields that carry pass/retry in its output.
        required = (
            ("maxRetries",)
            if step.human_approval
            else ("verdictField", "passValue", "retryValue", "retryStep", "maxRetries")
        )
        if any(key not in policy for key in required):
            raise ValidationError(
                f"Step {step.step_id} reviewPolicy is incomplete"
            )
        retry_step = policy.get("retryStep")
        if retry_step is not None and retry_step not in step.dependencies:
            raise ValidationError(
                f"Step {step.step_id} review retryStep must be a direct dependency"
            )
        max_retries = policy["maxRetries"]
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 1:
            raise ValidationError(
                f"Step {step.step_id} review maxRetries must be a positive integer"
            )
        if step.human_approval:
            return
        verdict_field = policy["verdictField"]
        required_fields = step.output_schema.get("required", [])
        properties = step.output_schema.get("properties", {})
        verdict_schema = properties.get(verdict_field, {}) if isinstance(properties, dict) else {}
        allowed = verdict_schema.get("enum", []) if isinstance(verdict_schema, dict) else []
        if verdict_field not in required_fields or not {
            policy["passValue"],
            policy["retryValue"],
        }.issubset(set(allowed)):
            raise ValidationError(
                f"Step {step.step_id} review verdict must be required and enumerate pass/retry values"
            )
