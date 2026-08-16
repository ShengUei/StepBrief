from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stepbrief.adapters.filesystem.memory import JsonMemoryAdapter
from stepbrief.application.services.memory_governance import MemoryGovernance
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.interaction import InteractionResponse, ResponseStatus


def _response(scope_id: str) -> InteractionResponse:
    return InteractionResponse(
        schema_version="1.0",
        request_id="request-1",
        run_id="run-1",
        step_id="step-1",
        attempt=1,
        status=ResponseStatus.COMPLETED,
        result={},
        subagent_results=(),
        user_interactions=(),
        artifacts=(),
        memory_proposals=(
            {
                "scope": "workflow",
                "scopeId": scope_id,
                "type": "fact",
                "content": {"note": "bounded"},
                "tags": [],
            },
        ),
        errors=(),
    )


class MemoryGovernanceTests(unittest.TestCase):
    def test_rejects_path_segments_in_memory_identity(self) -> None:
        with TemporaryDirectory() as directory:
            governance = MemoryGovernance(JsonMemoryAdapter(Path(directory)))

            with self.assertRaises(ValidationError):
                governance.validate_proposals(_response("../../outside"))


if __name__ == "__main__":
    unittest.main()
