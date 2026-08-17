import unittest

from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.services import condition_evaluator


def _run(results: dict | None = None, workflow_input: dict | None = None) -> RunSnapshot:
    return RunSnapshot(
        run_id="run-1",
        revision=1,
        run_status="RUNNING",
        current_step_id=None,
        current_attempt=None,
        current_request_id=None,
        workflow_input=workflow_input or {},
        step_states={},
        step_attempts={},
        review_cycles={},
        validated_results=results or {},
        pending_user_input=None,
    )


class ConditionEvaluatorTests(unittest.TestCase):
    def test_absent_when_is_always_satisfied(self) -> None:
        self.assertTrue(condition_evaluator.is_satisfied({}, _run()))

    def test_equals_and_not_equals(self) -> None:
        run = _run(results={"review": {"verdict": "pass"}})
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "equals": "pass"}, run
            )
        )
        self.assertFalse(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "equals": "fail"}, run
            )
        )
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "notEquals": "fail"}, run
            )
        )

    def test_in(self) -> None:
        run = _run(results={"review": {"verdict": "retry"}})
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "in": ["retry", "fail"]}, run
            )
        )
        self.assertFalse(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "in": ["pass"]}, run
            )
        )

    def test_exists(self) -> None:
        run = _run(results={"review": {"verdict": "pass"}})
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "exists": True}, run
            )
        )
        self.assertFalse(
            condition_evaluator.is_satisfied(
                {"field": "results.review.missing", "exists": True}, run
            )
        )
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "results.review.missing", "exists": False}, run
            )
        )

    def test_unresolved_field_is_false(self) -> None:
        self.assertFalse(
            condition_evaluator.is_satisfied(
                {"field": "results.review.verdict", "equals": "pass"}, _run()
            )
        )

    def test_input_field(self) -> None:
        run = _run(workflow_input={"mode": "fast"})
        self.assertTrue(
            condition_evaluator.is_satisfied(
                {"field": "input.mode", "equals": "fast"}, run
            )
        )


if __name__ == "__main__":
    unittest.main()
