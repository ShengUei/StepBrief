import unittest

from stepbrief.domain.models.interaction import InteractionResponse, ResponseStatus
from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.models.workflow import CanonicalPlan, StepDefinition
from stepbrief.domain.services.step_engine import StepEngine


def _step(
    step_id: str,
    dependencies: tuple[str, ...] = (),
    review_policy: dict | None = None,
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
