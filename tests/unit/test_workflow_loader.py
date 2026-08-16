from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stepbrief.adapters.filesystem.workflow_repository import (
    ProjectWorkflowRepository,
)
from stepbrief.application.services.workflow_loader import WorkflowLoader
from stepbrief.domain.models.workflow import WorkflowRef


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


if __name__ == "__main__":
    unittest.main()
