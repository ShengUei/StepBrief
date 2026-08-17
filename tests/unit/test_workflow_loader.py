from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stepbrief.adapters.filesystem.workflow_repository import (
    ProjectWorkflowRepository,
)
from stepbrief.application.services.workflow_loader import WorkflowLoader
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.workflow import (
    StepDefinition,
    WorkflowDocument,
    WorkflowRef,
)


def _review_step(step_id, dependencies, retry_step):
    return StepDefinition(
        step_id=step_id,
        agent_ref="worker@1.0",
        dependencies=dependencies,
        input_bindings={},
        output_schema_ref="",
        skill_refs=(),
        memory_selectors=(),
        interaction_policy={},
        review_policy={"retryStep": retry_step, "maxRetries": 5},
        human_approval=True,
    )


def _plain_step(step_id, dependencies=()):
    return StepDefinition(
        step_id=step_id,
        agent_ref="worker@1.0",
        dependencies=dependencies,
        input_bindings={},
        output_schema_ref="",
        skill_refs=(),
        memory_selectors=(),
        interaction_policy={},
    )


def _loop_step(step_id, dependencies, loop_policy, **extra):
    return StepDefinition(
        step_id=step_id,
        agent_ref="worker@1.0",
        dependencies=dependencies,
        input_bindings={},
        output_schema_ref="",
        skill_refs=(),
        memory_selectors=(),
        interaction_policy={},
        loop_policy=loop_policy,
        **extra,
    )


def _document(steps):
    return WorkflowDocument(
        workflow_id="wf", version="1.0", steps=tuple(steps), metadata={}
    )


_LOOP_CONDITION = {"field": "results.check.done", "equals": False}


class WorkflowLoaderTests(unittest.TestCase):
    def test_loads_and_validates_yaml_workflow(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            path = workspace / "workflows" / "yaml-demo.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(
                """schemaVersion: '1.0'
id: yaml-demo
version: '1.0'
metadata: {}
steps:
  - id: first
    agent:
      id: worker
      version: '1.0'
    dependencies: []
    objective: Do one bounded task
    instructions: Stop after the response is finalized.
    inputBindings: {}
    outputSchema:
      type: object
    skills: []
    memorySelectors: []
    interactionPolicy: {}
""",
                encoding="utf-8",
            )

            workflow = WorkflowLoader(
                ProjectWorkflowRepository(workspace)
            ).load(WorkflowRef("yaml-demo", "1.0"))

            self.assertEqual(workflow.workflow_id, "yaml-demo")
            self.assertEqual(workflow.steps[0].step_id, "first")

    def test_review_retry_step_may_be_a_transitive_ancestor(self) -> None:
        document = _document(
            [
                _plain_step("develop"),
                _plain_step("verify", ("develop",)),
                _review_step("review", ("verify",), "develop"),
            ]
        )
        # develop is a transitive (not direct) dependency of review — allowed.
        WorkflowLoader(None).validate(document)

    def test_review_retry_step_must_be_an_ancestor(self) -> None:
        document = _document(
            [
                _plain_step("develop"),
                _plain_step("other"),
                _review_step("review", ("develop",), "other"),
            ]
        )
        with self.assertRaises(ValidationError):
            WorkflowLoader(None).validate(document)

    def test_valid_loop_policy_passes(self) -> None:
        document = _document(
            [
                _plain_step("refine"),
                _loop_step(
                    "check",
                    ("refine",),
                    {
                        "condition": _LOOP_CONDITION,
                        "retryStep": "refine",
                        "maxIterations": 3,
                    },
                ),
            ]
        )
        WorkflowLoader(None).validate(document)

    def test_loop_policy_rejects_bad_operator(self) -> None:
        document = _document(
            [
                _plain_step("refine"),
                _loop_step(
                    "check",
                    ("refine",),
                    {
                        "condition": {"field": "results.check.done", "bogus": 1},
                        "maxIterations": 3,
                    },
                ),
            ]
        )
        with self.assertRaises(ValidationError):
            WorkflowLoader(None).validate(document)

    def test_loop_policy_rejects_non_ancestor_retry_step(self) -> None:
        document = _document(
            [
                _plain_step("refine"),
                _plain_step("other"),
                _loop_step(
                    "check",
                    ("refine",),
                    {
                        "condition": _LOOP_CONDITION,
                        "retryStep": "other",
                        "maxIterations": 3,
                    },
                ),
            ]
        )
        with self.assertRaises(ValidationError):
            WorkflowLoader(None).validate(document)

    def test_loop_policy_conflicts_with_review_policy(self) -> None:
        document = _document(
            [
                _plain_step("refine"),
                _loop_step(
                    "check",
                    ("refine",),
                    {"condition": _LOOP_CONDITION, "maxIterations": 3},
                    review_policy={"retryStep": "refine", "maxRetries": 2},
                    human_approval=True,
                ),
            ]
        )
        with self.assertRaises(ValidationError):
            WorkflowLoader(None).validate(document)


if __name__ == "__main__":
    unittest.main()
