from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stepbrief.application.services.response_target_builder import (
    ResponseTargetBuilder,
)
from stepbrief.domain.errors import ValidationError


class ResponseTargetBuilderTests(unittest.TestCase):
    def test_target_uses_full_identity_and_distinct_final_name(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            target = ResponseTargetBuilder(workspace).build(
                "run-1", "step-a", 2, "request-3"
            )

            expected_parent = (
                workspace
                / ".stepbrief"
                / "memory"
                / "inbox"
                / "run-1"
                / "step-a"
                / "2"
            )
            self.assertEqual(
                target.partial_path, expected_parent / "request-3.partial"
            )
            self.assertEqual(
                target.final_path, expected_parent / "request-3.response.json"
            )
            self.assertNotEqual(target.partial_path, target.final_path)

    def test_identity_cannot_escape_workspace(self) -> None:
        with TemporaryDirectory() as directory:
            builder = ResponseTargetBuilder(Path(directory))

            with self.assertRaises(ValidationError):
                builder.build("../outside", "step-a", 1, "request-1")


if __name__ == "__main__":
    unittest.main()
