from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stepbrief.adapters.persistence.run_state import LocalRunStateAdapter
from stepbrief.domain.errors import ConflictError
from stepbrief.domain.models.run import (
    ActiveRunPointer,
    InitialRunCommit,
    RunCommit,
    RunSnapshot,
    StoredOperation,
)
from stepbrief.domain.models.workflow import CanonicalPlan, StepDefinition


def _plan() -> CanonicalPlan:
    return CanonicalPlan(
        workflow_id="demo",
        version="1.0",
        definition_hash="sha256:workflow",
        resource_hashes={},
        steps=(
            StepDefinition(
                step_id="first",
                agent_ref="default@1.0",
                dependencies=(),
                input_bindings={},
                output_schema_ref="",
                skill_refs=(),
                memory_selectors=(),
                interaction_policy={},
            ),
        ),
        snapshots={},
    )


def _snapshot(revision: int = 0) -> RunSnapshot:
    return RunSnapshot(
        run_id="run-1",
        revision=revision,
        run_status="RUNNING",
        current_step_id=None,
        current_attempt=None,
        current_request_id=None,
        workflow_input={"topic": "test"},
        step_states={"first": "PENDING"},
        step_attempts={"first": 0},
        review_cycles={},
        validated_results={},
        pending_user_input=None,
    )


def _operation(operation_id: str) -> StoredOperation:
    return StoredOperation(operation_id, "command-hash", {"status": "ok"})


class LocalRunStateAdapterContractTests(unittest.TestCase):
    def test_create_can_be_loaded_by_a_fresh_adapter(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / ".stepbrief"
            first = LocalRunStateAdapter(root)
            first.create(InitialRunCommit(_plan(), _snapshot(), (), _operation("op-1")))
            pointer = ActiveRunPointer(
                "1.0",
                "run-1",
                ".stepbrief/runs/run-1/state.json",
                "demo",
                "sha256:workflow",
            )
            first.set_active(pointer)

            fresh = LocalRunStateAdapter(root)
            self.assertEqual(fresh.load_active(), pointer)
            self.assertEqual(fresh.load("run-1"), _snapshot())
            self.assertEqual(fresh.load_plan("run-1"), _plan())
            self.assertEqual(fresh.find_operation("op-1"), _operation("op-1"))

    def test_commit_rejects_stale_revision(self) -> None:
        with TemporaryDirectory() as directory:
            adapter = LocalRunStateAdapter(Path(directory) / ".stepbrief")
            adapter.create(InitialRunCommit(_plan(), _snapshot(), (), _operation("op-1")))

            with self.assertRaises(ConflictError):
                adapter.commit(
                    7,
                    RunCommit(_snapshot(1), (), _operation("op-2")),
                )


if __name__ == "__main__":
    unittest.main()
