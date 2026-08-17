from dataclasses import replace
from typing import Any, Mapping

from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.interaction import InteractionResponse
from stepbrief.domain.models.interaction import ResponseStatus
from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.models.workflow import CanonicalPlan
from stepbrief.domain.services import condition_evaluator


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
                run.step_states.get(dependency) in {"COMPLETED", "SKIPPED"}
                for dependency in step.dependencies
            ):
                return step.step_id
        return None

    def advance_to_runnable(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
    ) -> tuple[RunSnapshot, str | None]:
        """Select the next runnable step, marking any step whose `when` condition
        is unmet as SKIPPED along the way (skips need no AI round-trip). Returns
        (run_with_skips_applied, step_id) or (run_with_skips_applied, None) when
        nothing runnable remains."""
        working = run
        while True:
            step_id = self.select_ready_step(plan, working)
            if step_id is None:
                return working, None
            step = next(
                item for item in plan.steps if item.step_id == step_id
            )
            if condition_evaluator.is_satisfied(step.when, working):
                return working, step_id
            step_states = dict(working.step_states)
            step_states[step_id] = "SKIPPED"
            working = replace(working, step_states=step_states)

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
        failure_cycles = dict(run.failure_cycles)
        failure_feedback = dict(run.failure_feedback)
        loop_cycles = dict(run.loop_cycles)
        pending_user_input = None
        run_status = "RUNNING"

        if response.status is ResponseStatus.COMPLETED:
            step_states[response.step_id] = "COMPLETED"
            results[response.step_id] = dict(response.result)
            human_feedback.pop(response.step_id, None)
            failure_cycles.pop(response.step_id, None)
            failure_feedback.pop(response.step_id, None)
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
                    plan, step, step_states, review_cycles, policy.get("retryStep")
                )
            loop = step.loop_policy
            if loop:
                if condition_evaluator.is_satisfied(
                    loop.get("condition", {}),
                    replace(run, validated_results=results),
                ):
                    cycle = loop_cycles.get(step.step_id, 0) + 1
                    if cycle <= int(loop.get("maxIterations", 1)):
                        loop_cycles[step.step_id] = cycle
                        self._reopen_chain(
                            plan, step_states, step.step_id, loop.get("retryStep")
                        )
                        run_status = "RUNNING"
                    else:
                        loop_cycles.pop(step.step_id, None)
                else:
                    loop_cycles.pop(step.step_id, None)
        elif response.status is ResponseStatus.NEEDS_USER_INPUT:
            step_states[response.step_id] = "WAITING_USER"
            run_status = "WAITING_USER"
            pending_user_input = {"interactions": list(response.user_interactions)}
        elif response.status is ResponseStatus.BLOCKED:
            step_states[response.step_id] = "BLOCKED"
            run_status = "BLOCKED"
        elif response.status is ResponseStatus.FAILED:
            failing = next(
                item for item in plan.steps if item.step_id == response.step_id
            )
            policy = failing.failure_policy
            attempt = failure_cycles.get(response.step_id, 0) + 1
            if (
                policy.get("onFailure") == "retry"
                and attempt < int(policy.get("maxAttempts", 1))
            ):
                failure_cycles[response.step_id] = attempt
                failure_feedback[response.step_id] = {
                    "errors": list(response.errors)
                }
                step_states[response.step_id] = "PENDING"
            else:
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
            failure_cycles=failure_cycles,
            failure_feedback=failure_feedback,
            loop_cycles=loop_cycles,
        )

    def _reopen_for_retry(
        self,
        plan: CanonicalPlan,
        step,
        step_states: dict[str, str],
        review_cycles: dict[str, int],
        retry_step: str | None,
    ) -> str:
        """Reopen the review/approval step, honoring maxRetries. When a retryStep
        is given it is reopened together with every step downstream of it (all
        transitive dependents that already ran), so the whole sub-chain recomputes
        on the new output; otherwise only this step reopens (a rejection re-runs
        it). Prior results are left in place — reopened steps overwrite their own on
        re-run, and the review step's result must survive to carry its feedback into
        the reopened predecessor's prompt. Returns the run status."""
        policy = step.review_policy
        cycle = review_cycles.get(step.step_id, 0) + 1
        review_cycles[step.step_id] = cycle
        if cycle > int(policy["maxRetries"]):
            step_states[step.step_id] = "BLOCKED"
            return "BLOCKED"
        self._reopen_chain(plan, step_states, step.step_id, retry_step)
        return "RUNNING"

    def _reopen_chain(
        self,
        plan: CanonicalPlan,
        step_states: dict[str, str],
        controller_id: str,
        retry_step: str | None,
    ) -> None:
        """Reopen the controller step and, when a retryStep is given, that step
        plus every already-run step downstream of it (the loop/retry body)."""
        step_states[controller_id] = "PENDING"
        if retry_step:
            retry_step = str(retry_step)
            step_states[retry_step] = "PENDING"
            for descendant in self._descendants(plan, retry_step):
                if step_states.get(descendant) in {"COMPLETED", "SKIPPED"}:
                    step_states[descendant] = "PENDING"

    @staticmethod
    def _descendants(plan: CanonicalPlan, target: str) -> set[str]:
        """Every step that transitively depends on `target`."""
        dependents: dict[str, list[str]] = {}
        for item in plan.steps:
            for dependency in item.dependencies:
                dependents.setdefault(dependency, []).append(item.step_id)
        result: set[str] = set()
        stack = [target]
        while stack:
            current = stack.pop()
            for child in dependents.get(current, []):
                if child not in result:
                    result.add(child)
                    stack.append(child)
        return result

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
            plan, step, step_states, review_cycles, retry_step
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
