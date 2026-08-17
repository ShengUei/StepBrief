import unittest

from stepbrief.domain.models.interaction import InteractionResponse, ResponseStatus
from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.models.workflow import CanonicalPlan, StepDefinition
from stepbrief.domain.services.step_engine import StepEngine


def _step(
    step_id: str,
    dependencies: tuple[str, ...] = (),
    review_policy: dict | None = None,
    when: dict | None = None,
    failure_policy: dict | None = None,
    loop_policy: dict | None = None,
) -> StepDefinition:
    return StepDefinition(
        step_id=step_id,
        agent_ref="default@1.0",
        dependencies=dependencies,
        input_bindings={},
        output_schema_ref="",
        skill_refs=(),
        memory_selectors=(),
        interaction_policy={},
        review_policy=review_policy or {},
        when=when or {},
        failure_policy=failure_policy or {},
        loop_policy=loop_policy or {},
    )


def _completed_response(step_id: str, attempt: int, result: dict) -> InteractionResponse:
    return InteractionResponse(
        schema_version="1.0",
        request_id="request-1",
        run_id="run-1",
        step_id=step_id,
        attempt=attempt,
        status=ResponseStatus.COMPLETED,
        result=result,
        subagent_results=(),
        user_interactions=(),
        artifacts=(),
        memory_proposals=(),
        errors=(),
    )


def _failed_response(step_id: str, attempt: int, errors=()) -> InteractionResponse:
    return InteractionResponse(
        schema_version="1.0",
        request_id="request-1",
        run_id="run-1",
        step_id=step_id,
        attempt=attempt,
        status=ResponseStatus.FAILED,
        result={},
        subagent_results=(),
        user_interactions=(),
        artifacts=(),
        memory_proposals=(),
        errors=tuple(errors),
    )


def _run(**changes: object) -> RunSnapshot:
    values = {
        "run_id": "run-1",
        "revision": 1,
        "run_status": "RUNNING",
        "current_step_id": None,
        "current_attempt": None,
        "current_request_id": None,
        "workflow_input": {},
        "step_states": {"a": "PENDING", "b": "PENDING"},
        "step_attempts": {"a": 0, "b": 0},
        "review_cycles": {},
        "validated_results": {},
        "pending_user_input": None,
    }
    values.update(changes)
    return RunSnapshot(**values)  # type: ignore[arg-type]


class StepEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(_step("a"), _step("b", ("a",))),
            snapshots={},
        )
        self.engine = StepEngine()

    def test_selects_only_step_whose_dependencies_are_completed(self) -> None:
        self.assertEqual(self.engine.select_ready_step(self.plan, _run()), "a")
        self.assertEqual(
            self.engine.select_ready_step(
                self.plan,
                _run(step_states={"a": "COMPLETED", "b": "PENDING"}),
            ),
            "b",
        )

    def test_response_cannot_choose_the_next_workflow_step(self) -> None:
        running = _run(
            current_step_id="a",
            current_attempt=1,
            current_request_id="request-1",
            step_states={"a": "RUNNING", "b": "PENDING"},
        )
        response = InteractionResponse(
            schema_version="1.0",
            request_id="request-1",
            run_id="run-1",
            step_id="a",
            attempt=1,
            status=ResponseStatus.COMPLETED,
            result={"nextStep": "untrusted-step", "value": 42},
            subagent_results=(),
            user_interactions=(),
            artifacts=(),
            memory_proposals=(),
            errors=(),
        )

        updated = self.engine.accept_validated_response(self.plan, running, response)

        self.assertEqual(updated.step_states, {"a": "COMPLETED", "b": "PENDING"})
        self.assertEqual(updated.validated_results["a"], response.result)
        self.assertIsNone(updated.current_step_id)
        self.assertEqual(self.engine.select_ready_step(self.plan, updated), "b")

    def test_skipped_dependency_counts_as_satisfied(self) -> None:
        self.assertEqual(
            self.engine.select_ready_step(
                self.plan, _run(step_states={"a": "SKIPPED", "b": "PENDING"})
            ),
            "b",
        )

    def test_advance_skips_step_whose_condition_is_unmet(self) -> None:
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("a"),
                _step("b", ("a",), when={"field": "results.a.verdict", "equals": "pass"}),
            ),
            snapshots={},
        )
        run = _run(
            step_states={"a": "COMPLETED", "b": "PENDING"},
            validated_results={"a": {"verdict": "fail"}},
        )
        updated, step_id = self.engine.advance_to_runnable(plan, run)
        self.assertIsNone(step_id)
        self.assertEqual(updated.step_states["b"], "SKIPPED")

    def test_advance_runs_step_whose_condition_is_met(self) -> None:
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("a"),
                _step("b", ("a",), when={"field": "results.a.verdict", "equals": "pass"}),
            ),
            snapshots={},
        )
        run = _run(
            step_states={"a": "COMPLETED", "b": "PENDING"},
            validated_results={"a": {"verdict": "pass"}},
        )
        updated, step_id = self.engine.advance_to_runnable(plan, run)
        self.assertEqual(step_id, "b")
        self.assertEqual(updated.step_states["b"], "PENDING")

    def test_reject_cascade_reopens_all_steps_downstream_of_retry_step(self) -> None:
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("develop"),
                _step("verify", ("develop",)),
                _step(
                    "review",
                    ("verify",),
                    review_policy={"retryStep": "develop", "maxRetries": 2},
                ),
                _step("sidecar", ("develop",)),
            ),
            snapshots={},
        )
        run = _run(
            current_step_id="review",
            current_attempt=1,
            current_request_id="request-1",
            step_states={
                "develop": "COMPLETED",
                "verify": "COMPLETED",
                "review": "RUNNING",
                "sidecar": "COMPLETED",
            },
            step_attempts={"develop": 1, "verify": 1, "review": 1, "sidecar": 1},
            validated_results={"develop": {"x": 1}, "verify": {"y": 2}},
        )

        updated = self.engine.reject(plan, run, "review", {"comment": "redo"})

        # retryStep and every step downstream of it (the intermediate verify, the
        # review itself, and the parallel sidecar branch) are all reopened.
        self.assertEqual(updated.step_states["develop"], "PENDING")
        self.assertEqual(updated.step_states["verify"], "PENDING")
        self.assertEqual(updated.step_states["review"], "PENDING")
        self.assertEqual(updated.step_states["sidecar"], "PENDING")
        self.assertIn("develop", updated.human_feedback)
        self.assertEqual(updated.review_cycles["review"], 1)

    def _loop_plan(self) -> CanonicalPlan:
        return CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("refine"),
                _step(
                    "check",
                    ("refine",),
                    loop_policy={
                        "condition": {"field": "results.check.done", "equals": False},
                        "retryStep": "refine",
                        "maxIterations": 2,
                    },
                ),
            ),
            snapshots={},
        )

    def test_loop_iterates_while_condition_holds(self) -> None:
        running = _run(
            current_step_id="check",
            current_attempt=1,
            current_request_id="request-1",
            step_states={"refine": "COMPLETED", "check": "RUNNING"},
        )

        updated = self.engine.accept_validated_response(
            self._loop_plan(), running, _completed_response("check", 1, {"done": False})
        )

        self.assertEqual(updated.step_states["refine"], "PENDING")
        self.assertEqual(updated.step_states["check"], "PENDING")
        self.assertEqual(updated.loop_cycles["check"], 1)
        self.assertEqual(updated.run_status, "RUNNING")

    def test_loop_exits_when_condition_becomes_false(self) -> None:
        running = _run(
            current_step_id="check",
            current_attempt=2,
            current_request_id="request-1",
            step_states={"refine": "COMPLETED", "check": "RUNNING"},
            loop_cycles={"check": 1},
        )

        updated = self.engine.accept_validated_response(
            self._loop_plan(), running, _completed_response("check", 2, {"done": True})
        )

        self.assertEqual(updated.step_states["check"], "COMPLETED")
        self.assertNotIn("check", updated.loop_cycles)

    def test_loop_exits_and_proceeds_when_cap_reached(self) -> None:
        running = _run(
            current_step_id="check",
            current_attempt=3,
            current_request_id="request-1",
            step_states={"refine": "COMPLETED", "check": "RUNNING"},
            loop_cycles={"check": 2},
        )

        updated = self.engine.accept_validated_response(
            self._loop_plan(), running, _completed_response("check", 3, {"done": False})
        )

        # Condition still true but the cap is reached: exit and proceed (not blocked).
        self.assertEqual(updated.step_states["check"], "COMPLETED")
        self.assertNotIn("check", updated.loop_cycles)
        self.assertEqual(updated.run_status, "RUNNING")

    def test_failed_step_retries_under_failure_policy(self) -> None:
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("a", failure_policy={"onFailure": "retry", "maxAttempts": 2}),
            ),
            snapshots={},
        )
        running = _run(
            current_step_id="a",
            current_attempt=1,
            current_request_id="request-1",
            step_states={"a": "RUNNING", "b": "PENDING"},
        )

        updated = self.engine.accept_validated_response(
            plan, running, _failed_response("a", 1, ({"code": "BOOM"},))
        )

        self.assertEqual(updated.step_states["a"], "PENDING")
        self.assertEqual(updated.run_status, "RUNNING")
        self.assertEqual(updated.failure_cycles["a"], 1)
        self.assertEqual(updated.failure_feedback["a"]["errors"][0]["code"], "BOOM")

    def test_failed_step_blocks_after_max_attempts(self) -> None:
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(
                _step("a", failure_policy={"onFailure": "retry", "maxAttempts": 2}),
            ),
            snapshots={},
        )
        running = _run(
            current_step_id="a",
            current_attempt=2,
            current_request_id="request-1",
            step_states={"a": "RUNNING", "b": "PENDING"},
            failure_cycles={"a": 1},
        )

        updated = self.engine.accept_validated_response(
            plan, running, _failed_response("a", 2)
        )

        self.assertEqual(updated.step_states["a"], "FAILED")
        self.assertEqual(updated.run_status, "FAILED")

    def test_failed_step_without_policy_is_terminal(self) -> None:
        running = _run(
            current_step_id="a",
            current_attempt=1,
            current_request_id="request-1",
            step_states={"a": "RUNNING", "b": "PENDING"},
        )

        updated = self.engine.accept_validated_response(
            self.plan, running, _failed_response("a", 1)
        )

        self.assertEqual(updated.step_states["a"], "FAILED")
        self.assertEqual(updated.run_status, "FAILED")

    def test_review_retry_blocks_after_configured_limit(self) -> None:
        policy = {
            "verdictField": "verdict",
            "passValue": "pass",
            "retryValue": "retry",
            "retryStep": "a",
            "maxRetries": 1,
        }
        plan = CanonicalPlan(
            workflow_id="workflow-1",
            version="1.0",
            definition_hash="hash",
            resource_hashes={},
            steps=(_step("a"), _step("review", ("a",), policy)),
            snapshots={},
        )
        running = _run(
            current_step_id="review",
            current_attempt=2,
            current_request_id="request-2",
            step_states={"a": "COMPLETED", "review": "RUNNING"},
            step_attempts={"a": 2, "review": 2},
            review_cycles={"review": 1},
        )
        response = InteractionResponse(
            schema_version="1.0",
            request_id="request-2",
            run_id="run-1",
            step_id="review",
            attempt=2,
            status=ResponseStatus.COMPLETED,
            result={"verdict": "retry"},
            subagent_results=(),
            user_interactions=(),
            artifacts=(),
            memory_proposals=(),
            errors=(),
        )

        updated = self.engine.accept_validated_response(plan, running, response)

        self.assertEqual(updated.run_status, "BLOCKED")
        self.assertEqual(updated.step_states["review"], "BLOCKED")
        self.assertEqual(updated.step_states["a"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
