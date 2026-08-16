from dataclasses import replace
from typing import Any, Mapping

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
        human_feedback = dict(run.human_feedback)
        pending_user_input = None
        run_status = "RUNNING"

        if response.status is ResponseStatus.COMPLETED:
            step_states[response.step_id] = "COMPLETED"
            results[response.step_id] = dict(response.result)
            human_feedback.pop(response.step_id, None)
            step = next(
                item for item in plan.steps if item.step_id == response.step_id
            )
            policy = step.review_policy
            if (
                policy
                and not step.human_approval
                and policy.get("verdictField")
                and response.result.get(str(policy["verdictField"]))
                == policy.get("retryValue")
            ):
                run_status = self._reopen_for_retry(
                    step, step_states, review_cycles, policy.get("retryStep")
                )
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
            human_feedback=human_feedback,
        )

    def _reopen_for_retry(
        self,
        step,
        step_states: dict[str, str],
        review_cycles: dict[str, int],
        retry_step: str | None,
    ) -> str:
        """Reopen the review/approval step, honoring maxRetries. When a retryStep
        is given it is reopened too (the work returns to that predecessor);
        otherwise only this step reopens (a rejection re-runs it). Returns the
        resulting run status."""
        policy = step.review_policy
        cycle = review_cycles.get(step.step_id, 0) + 1
        review_cycles[step.step_id] = cycle
        if cycle > int(policy["maxRetries"]):
            step_states[step.step_id] = "BLOCKED"
            return "BLOCKED"
        step_states[step.step_id] = "PENDING"
        if retry_step:
            step_states[str(retry_step)] = "PENDING"
        return "RUNNING"

    def reject(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
        step_id: str,
        feedback: Mapping[str, Any],
    ) -> RunSnapshot:
        """Human rejected the step: reopen its retryStep predecessor carrying the
        feedback, bounded by maxRetries; block the run when the cap is exceeded."""
        step = next(item for item in plan.steps if item.step_id == step_id)
        step_states = dict(run.step_states)
        review_cycles = dict(run.review_cycles)
        human_feedback = dict(run.human_feedback)
        retry_step = step.review_policy.get("retryStep")
        run_status = self._reopen_for_retry(
            step, step_states, review_cycles, retry_step
        )
        if run_status == "RUNNING":
            target = str(retry_step) if retry_step else step_id
            human_feedback[target] = {
                "fromStep": step_id,
                "feedback": dict(feedback),
            }
        return replace(
            run,
            revision=run.revision + 1,
            run_status=run_status,
            current_step_id=None,
            current_attempt=None,
            current_request_id=None,
            step_states=step_states,
            review_cycles=review_cycles,
            human_feedback=human_feedback,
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
