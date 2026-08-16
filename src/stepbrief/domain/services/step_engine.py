from dataclasses import replace

from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.interaction import InteractionResponse
from stepbrief.domain.models.interaction import ResponseStatus
from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.models.workflow import CanonicalPlan


class StepEngine:
    def select_ready_step(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
    ) -> str | None:
        if run.current_step_id is not None:
            return None
        for step in plan.steps:
            if run.step_states.get(step.step_id) != "PENDING":
                continue
            if all(
                run.step_states.get(dependency) == "COMPLETED"
                for dependency in step.dependencies
            ):
                return step.step_id
        return None

    def accept_validated_response(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
        response: InteractionResponse,
    ) -> RunSnapshot:
        if (
            response.run_id != run.run_id
            or response.step_id != run.current_step_id
            or response.attempt != run.current_attempt
            or response.request_id != run.current_request_id
        ):
            raise ValidationError("Response identity does not match the active request")

        step_states = dict(run.step_states)
        results = dict(run.validated_results)
        review_cycles = dict(run.review_cycles)
        pending_user_input = None
        run_status = "RUNNING"

        if response.status is ResponseStatus.COMPLETED:
            step_states[response.step_id] = "COMPLETED"
            results[response.step_id] = dict(response.result)
            step = next(
                item for item in plan.steps if item.step_id == response.step_id
            )
            policy = step.review_policy
            if (
                policy
                and response.result.get(str(policy["verdictField"]))
                == policy["retryValue"]
            ):
                cycle = review_cycles.get(step.step_id, 0) + 1
                review_cycles[step.step_id] = cycle
                if cycle > int(policy["maxRetries"]):
                    step_states[step.step_id] = "BLOCKED"
                    run_status = "BLOCKED"
                else:
                    step_states[step.step_id] = "PENDING"
                    step_states[str(policy["retryStep"])] = "PENDING"
        elif response.status is ResponseStatus.NEEDS_USER_INPUT:
            step_states[response.step_id] = "WAITING_USER"
            run_status = "WAITING_USER"
            pending_user_input = {"interactions": list(response.user_interactions)}
        elif response.status is ResponseStatus.BLOCKED:
            step_states[response.step_id] = "BLOCKED"
            run_status = "BLOCKED"
        elif response.status is ResponseStatus.FAILED:
            step_states[response.step_id] = "FAILED"
            run_status = "FAILED"
        else:
            step_states[response.step_id] = "CANCELLED"
            run_status = "CANCELLED"

        return replace(
            run,
            revision=run.revision + 1,
            run_status=run_status,
            current_step_id=None,
            current_attempt=None,
            current_request_id=None,
            step_states=step_states,
            review_cycles=review_cycles,
            validated_results=results,
            pending_user_input=pending_user_input,
        )

    def cancel(self, plan: CanonicalPlan, run: RunSnapshot) -> RunSnapshot:
        step_states = dict(run.step_states)
        if run.current_step_id is not None:
            step_states[run.current_step_id] = "CANCELLED"
        return replace(
            run,
            revision=run.revision + 1,
            run_status="CANCELLED",
            current_step_id=None,
            current_attempt=None,
            current_request_id=None,
            step_states=step_states,
        )
