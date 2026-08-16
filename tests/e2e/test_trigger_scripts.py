import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tests.e2e.test_skill_driven_workflow import _build_workspace


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TriggerScriptTests(unittest.TestCase):
    def test_start_script_accepts_raw_user_request_without_an_input_file(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            environment = dict(os.environ)
            environment["STEPBRIEF_WORKSPACE"] = str(workspace)
            environment["PYTHONPATH"] = str(PROJECT_ROOT / "src")

            completed = subprocess.run(
                [
                    os.fspath(Path(os.sys.executable)),
                    os.fspath(
                        PROJECT_ROOT
                        / "skills"
                        / "trigger-skills"
                        / "codex"
                        / "stepbrief-start-workflow"
                        / "scripts"
                        / "start_workflow.py"
                    ),
                    "demo",
                    "--request",
                    "analyze the portable workflow design",
                ],
                cwd=PROJECT_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertIn(
                '"request": "analyze the portable workflow design"',
                result["promptPackage"]["prompt"],
            )

    def test_start_script_prints_one_skill_execution_result(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            environment = dict(os.environ)
            environment["STEPBRIEF_WORKSPACE"] = str(workspace)
            environment["PYTHONPATH"] = str(PROJECT_ROOT / "src")

            completed = subprocess.run(
                [
                    os.fspath(Path(os.sys.executable)),
                    os.fspath(
                        PROJECT_ROOT
                        / "skills"
                        / "trigger-skills"
                        / "codex"
                        / "stepbrief-start-workflow"
                        / "scripts"
                        / "start_workflow.py"
                    ),
                    "demo",
                    "--input",
                    os.fspath(workspace / "input.json"),
                ],
                cwd=PROJECT_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertEqual(result["status"], "PROMPT_READY")
            self.assertEqual(result["promptPackage"]["stepId"], "research")
            self.assertEqual(completed.stdout.count("\n{"), 0)

    def test_claude_start_script_passes_claude_provider(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            environment = dict(os.environ)
            environment["STEPBRIEF_WORKSPACE"] = str(workspace)
            environment["PYTHONPATH"] = str(PROJECT_ROOT / "src")

            completed = subprocess.run(
                [
                    os.fspath(Path(os.sys.executable)),
                    os.fspath(
                        PROJECT_ROOT
                        / "skills"
                        / "trigger-skills"
                        / "claude"
                        / "stepbrief-start-workflow"
                        / "scripts"
                        / "start_workflow.py"
                    ),
                    "demo",
                    "--input",
                    os.fspath(workspace / "input.json"),
                ],
                cwd=PROJECT_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertIn('"host": "claude"', result["promptPackage"]["prompt"])


if __name__ == "__main__":
    unittest.main()
