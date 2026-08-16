import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stepbrief.domain.models.skill_execution import SkillExecutionStatus
from stepbrief.skill_api import run_next_step, start_workflow, submit_step_review


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _build_workspace(root: Path) -> None:
    _write_json(
        root / "workflows" / "demo.json",
        {
            "schemaVersion": "1.0",
            "id": "demo",
            "version": "1.0",
            "metadata": {},
            "steps": [
                {
                    "id": "research",
                    "agent": {"id": "worker", "version": "1.0"},
                    "dependencies": [],
                    "objective": "Research the supplied topic",
                    "instructions": "Return one concise finding.",
                    "inputBindings": {},
                    "outputSchema": {
                        "type": "object",
                        "required": ["finding"],
                    },
                    "skills": [{"id": "research-guide", "version": "1.0"}],
                    "memorySelectors": [],
                    "interactionPolicy": {"allowedActions": ["read"]},
                },
                {
                    "id": "summarize",
                    "agent": {"id": "worker", "version": "1.0"},
                    "dependencies": ["research"],
                    "objective": "Summarize the validated finding",
                    "instructions": "Use only the prior result.",
                    "inputBindings": {},
                    "outputSchema": {
                        "type": "object",
                        "required": ["summary"],
                    },
                    "skills": [],
                    "memorySelectors": [],
                    "interactionPolicy": {"allowedActions": []},
                },
            ],
        },
    )
    native_agent = root / "agents" / "codex" / "demo" / "worker.toml"
    native_agent.parent.mkdir(parents=True, exist_ok=True)
    native_agent.write_text(
        'name = "worker"\n'
        'description = "A bounded research worker"\n'
        'model = "gpt-5.6-luna"\n'
        'sandbox_mode = "read-only"\n'
        'developer_instructions = "Do exactly the current step."\n',
        encoding="utf-8",
    )
    claude_agent = root / "agents" / "claude" / "demo" / "worker.md"
    claude_agent.parent.mkdir(parents=True, exist_ok=True)
    claude_agent.write_text(
        "---\n"
        "name: worker\n"
        "description: A bounded research worker\n"
        "model: sonnet\n"
        "---\n\n"
        "Do exactly the current step.\n",
        encoding="utf-8",
    )
    skill = (
        root
        / "skills"
        / "domain-skills"
        / "demo"
        / "research-guide"
        / "SKILL.md"
    )
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(
        "---\nname: research-guide\ndescription: Research safely\n"
        "version: 1.0\n---\n\n# Instructions\nUse primary supplied facts.\n",
        encoding="utf-8",
    )
    _write_json(root / "input.json", {"topic": "portable workflows"})


def _finalize_response(
    package,
    result: object,
    memory_proposals: list[dict] | None = None,
) -> None:
    value = {
        "schemaVersion": "1.0",
        "requestId": package.request_id,
        "runId": package.run_id,
        "stepId": package.step_id,
        "attempt": package.attempt,
        "status": "completed",
        "result": result,
        "subagentResults": [],
        "userInteractions": [],
        "artifacts": [],
        "memoryProposals": memory_proposals or [],
        "errors": [],
    }
    _write_json(package.paths.partial_response_path, value)
    package.paths.partial_response_path.replace(package.paths.final_response_path)


def _build_approval_workspace(root: Path, max_retries: int = 5) -> None:
    """A develop -> verify workflow where verify pauses for human approval and a
    rejection routes back to develop (its direct-dependency predecessor)."""
    _build_workspace(root)
    workflow_path = root / "workflows" / "demo.json"
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    workflow["steps"] = [
        {
            "id": "develop",
            "agent": {"id": "worker", "version": "1.0"},
            "dependencies": [],
            "objective": "Develop the change",
            "instructions": "Produce the work.",
            "inputBindings": {},
            "outputSchema": {"type": "object", "required": ["finding"]},
            "skills": [{"id": "research-guide", "version": "1.0"}],
            "memorySelectors": [],
            "interactionPolicy": {"allowedActions": ["read"]},
        },
        {
            "id": "verify",
            "agent": {"id": "worker", "version": "1.0"},
            "dependencies": ["develop"],
            "objective": "Verify the change against the requirement",
            "instructions": "Return the verification result.",
            "inputBindings": {},
            "outputSchema": {"type": "object", "required": ["ok"]},
            "skills": [],
            "memorySelectors": [],
            "interactionPolicy": {"allowedActions": ["read"]},
            "humanApproval": True,
            "reviewPolicy": {"retryStep": "develop", "maxRetries": max_retries},
        },
    ]
    _write_json(workflow_path, workflow)


_GOVERNED_PROPOSAL = [
    {
        "scope": "workflow",
        "scopeId": "demo",
        "type": "fact",
        "content": {"note": "verified detail"},
        "tags": [],
    }
]


class SkillDrivenWorkflowTests(unittest.TestCase):
    def test_review_retry_reopens_target_with_feedback_before_final_step(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            workflow_path = workspace / "workflows" / "demo.json"
            workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
            workflow["steps"] = [
                workflow["steps"][0],
                {
                    "id": "review",
                    "agent": {"id": "worker", "version": "1.0"},
                    "dependencies": ["research"],
                    "objective": "Verify the research result",
                    "instructions": "Return pass or retry with actionable issues.",
                    "inputBindings": {},
                    "outputSchema": {
                        "type": "object",
                        "required": ["verdict", "issues", "verifiedDataset"],
                        "properties": {
                            "verdict": {
                                "type": "string",
                                "enum": ["pass", "retry"],
                            },
                            "issues": {"type": "array"},
                            "verifiedDataset": {"type": "object"},
                        },
                    },
                    "skills": [],
                    "memorySelectors": [],
                    "interactionPolicy": {"allowedActions": ["read"]},
                    "reviewPolicy": {
                        "verdictField": "verdict",
                        "passValue": "pass",
                        "retryValue": "retry",
                        "retryStep": "research",
                        "maxRetries": 2,
                    },
                },
                {
                    "id": "publish",
                    "agent": {"id": "worker", "version": "1.0"},
                    "dependencies": ["review"],
                    "objective": "Publish only verified research",
                    "instructions": "Use the verified dataset.",
                    "inputBindings": {},
                    "outputSchema": {
                        "type": "object",
                        "required": ["summary"],
                    },
                    "skills": [],
                    "memorySelectors": [],
                    "interactionPolicy": {"allowedActions": []},
                },
            ]
            _write_json(workflow_path, workflow)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(
                    started.prompt_package,
                    {"finding": "Saturday was reported as a trading day."},
                )
                review = run_next_step(provider="codex")
                assert review.prompt_package is not None
                self.assertEqual(review.prompt_package.step_id, "review")
                _finalize_response(
                    review.prompt_package,
                    {
                        "verdict": "retry",
                        "issues": [
                            {
                                "code": "NON_TRADING_DAY",
                                "message": "Use the latest completed trading session.",
                            }
                        ],
                        "verifiedDataset": {},
                    },
                )

                rework = run_next_step(provider="codex")

                self.assertEqual(rework.status, SkillExecutionStatus.PROMPT_READY)
                assert rework.prompt_package is not None
                self.assertEqual(rework.prompt_package.step_id, "research")
                self.assertEqual(rework.prompt_package.attempt, 2)
                self.assertIn("NON_TRADING_DAY", rework.prompt_package.prompt)
                self.assertIn(
                    "Use the latest completed trading session.",
                    rework.prompt_package.prompt,
                )
                self.assertNotIn(
                    "Publish only verified research",
                    rework.prompt_package.prompt,
                )

                _finalize_response(
                    rework.prompt_package,
                    {"finding": "Friday was the latest completed trading session."},
                )
                second_review = run_next_step(provider="codex")
                assert second_review.prompt_package is not None
                self.assertEqual(second_review.prompt_package.step_id, "review")
                self.assertEqual(second_review.prompt_package.attempt, 2)
                _finalize_response(
                    second_review.prompt_package,
                    {
                        "verdict": "pass",
                        "issues": [],
                        "verifiedDataset": {"finding": "Friday was valid."},
                    },
                )
                publish = run_next_step(provider="codex")

            self.assertEqual(publish.status, SkillExecutionStatus.PROMPT_READY)
            assert publish.prompt_package is not None
            self.assertEqual(publish.prompt_package.step_id, "publish")

    def test_start_creates_only_the_first_step_prompt_and_durable_state(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)

            with patch.dict(
                os.environ,
                {
                    "STEPBRIEF_WORKSPACE": str(workspace),
                    "STEPBRIEF_USER_LOCALE": "zh_TW",
                },
                clear=False,
            ):
                result = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )

            self.assertEqual(result.status, SkillExecutionStatus.PROMPT_READY)
            self.assertIsNotNone(result.prompt_package)
            package = result.prompt_package
            assert package is not None
            self.assertEqual(package.step_id, "research")
            self.assertIn("A bounded research worker", package.prompt)
            self.assertIn('"host": "codex"', package.prompt)
            self.assertIn('"nativeAgent": "worker"', package.prompt)
            self.assertIn('"requestedModel": "gpt-5.6-luna"', package.prompt)
            self.assertIn(
                "Acceptance depends on completing the required task and output contract",
                package.prompt,
            )
            self.assertIn("Use primary supplied facts", package.prompt)
            self.assertIn("portable workflows", package.prompt)
            self.assertNotIn("# Input Template", package.prompt)
            self.assertNotIn("# Output Template", package.prompt)
            self.assertIn("# Output Contract", package.prompt)
            self.assertIn("# Language Policy", package.prompt)
            self.assertIn('"userLocale": "zh-TW"', package.prompt)
            self.assertIn(
                "Use the user's locale only for direct human-facing messages",
                package.prompt,
            )
            self.assertIn(
                "Keep the structured response, stored data, JSON keys, enum values, "
                "and generated data text in English",
                package.prompt,
            )
            self.assertIn('"finding"', package.prompt)
            self.assertIn(
                "Every field defined by Output Contract must be nested inside "
                "the envelope's result object",
                package.prompt,
            )
            self.assertIn("Stop After This Step", package.prompt)
            self.assertNotIn("Summarize the validated finding", package.prompt)
            self.assertTrue(package.paths.prompt_path.is_file())
            self.assertTrue(
                (workspace / ".stepbrief" / "active-run.json").is_file()
            )
            audit = (
                workspace
                / ".stepbrief"
                / "runs"
                / result.run_id
                / "audit"
                / "events.jsonl"
            )
            self.assertTrue(audit.is_file())
            self.assertIn("RUN_STARTED", audit.read_text(encoding="utf-8"))

    def test_each_next_invocation_advances_at_most_one_step(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            environment = {"STEPBRIEF_WORKSPACE": str(workspace)}
            with patch.dict(os.environ, environment, clear=False):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(
                    started.prompt_package,
                    {"finding": "Workflows can persist state in files."},
                )

                next_result = run_next_step(provider="codex")

                self.assertEqual(
                    next_result.status, SkillExecutionStatus.PROMPT_READY
                )
                assert next_result.prompt_package is not None
                self.assertEqual(next_result.prompt_package.step_id, "summarize")
                self.assertIn(
                    "Workflows can persist state in files.",
                    next_result.prompt_package.prompt,
                )
                self.assertIn(
                    "Stop After This Step", next_result.prompt_package.prompt
                )
                accepted = (
                    workspace
                    / ".stepbrief"
                    / "memory"
                    / "accepted"
                    / started.run_id
                    / "research"
                    / "1"
                    / f"{started.prompt_package.request_id}.response.json"
                )
                self.assertTrue(accepted.is_file())

                _finalize_response(
                    next_result.prompt_package,
                    {"summary": "File state makes workflow sessions portable."},
                )
                finished = run_next_step(provider="codex")

            self.assertEqual(finished.status, SkillExecutionStatus.WORKFLOW_FINISHED)
            self.assertFalse(
                (workspace / ".stepbrief" / "active-run.json").exists()
            )

    def test_waiting_and_rejected_output_do_not_advance_state(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None

                waiting = run_next_step(provider="codex")
                self.assertEqual(
                    waiting.status, SkillExecutionStatus.WAITING_FOR_OUTPUT
                )
                self.assertEqual(waiting.revision, started.revision)

                _finalize_response(started.prompt_package, {"wrong": "field"})
                rejected = run_next_step(provider="codex")
                self.assertEqual(
                    rejected.status, SkillExecutionStatus.OUTPUT_REJECTED
                )
                self.assertEqual(rejected.revision, started.revision)

                _write_json(
                    started.prompt_package.paths.final_response_path,
                    {
                        "schemaVersion": "1.0",
                        "requestId": started.prompt_package.request_id,
                        "runId": started.prompt_package.run_id,
                        "stepId": started.prompt_package.step_id,
                        "attempt": started.prompt_package.attempt,
                        "status": "completed",
                        "result": {"finding": "corrected"},
                        "subagentResults": [],
                        "userInteractions": [],
                        "artifacts": [],
                        "memoryProposals": [],
                        "errors": [],
                    },
                )
                recovered = run_next_step(provider="codex")

            self.assertEqual(recovered.status, SkillExecutionStatus.PROMPT_READY)
            assert recovered.prompt_package is not None
            self.assertEqual(recovered.prompt_package.step_id, "summarize")

    def test_next_rejects_resource_changed_after_run_started(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(
                    started.prompt_package,
                    {"finding": "validated before resource mutation"},
                )
                agent_path = workspace / "agents" / "codex" / "demo" / "worker.toml"
                agent_path.write_text(
                    agent_path.read_text(encoding="utf-8").replace(
                        "Do exactly the current step.",
                        "Changed after the canonical plan was created.",
                    ),
                    encoding="utf-8",
                )

                result = run_next_step(provider="codex")

            self.assertEqual(result.status, SkillExecutionStatus.ERROR)
            state = json.loads(
                (
                    workspace
                    / ".stepbrief"
                    / "runs"
                    / started.run_id
                    / "state.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(state["revision"], started.revision)
            self.assertFalse(
                (
                    workspace
                    / ".stepbrief"
                    / "memory"
                    / "accepted"
                    / started.run_id
                    / "research"
                    / "1"
                    / f"{started.prompt_package.request_id}.response.json"
                ).exists()
            )

    def test_next_rejects_tampered_response_target(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                target_path = started.prompt_package.paths.response_target_path
                target = json.loads(target_path.read_text(encoding="utf-8"))
                target["finalPath"] = str(workspace / "untrusted.response.json")
                _write_json(target_path, target)

                result = run_next_step(provider="codex")

            self.assertEqual(result.status, SkillExecutionStatus.ERROR)
            self.assertIn("target", result.message.lower())

    def test_validated_memory_proposal_can_be_selected_by_later_step(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            workflow_path = workspace / "workflows" / "demo.json"
            workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
            workflow["steps"][1]["memorySelectors"] = [
                {
                    "scope": "workflow",
                    "scopeId": "demo",
                    "type": "fact",
                    "keys": ["note"],
                }
            ]
            _write_json(workflow_path, workflow)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(
                    started.prompt_package,
                    {"finding": "validated"},
                    [
                        {
                            "scope": "workflow",
                            "scopeId": "demo",
                            "type": "fact",
                            "content": {"note": "governed memory content"},
                            "tags": ["portable"],
                        }
                    ],
                )

                result = run_next_step(provider="codex")

            self.assertEqual(result.status, SkillExecutionStatus.PROMPT_READY)
            assert result.prompt_package is not None
            self.assertIn("governed memory content", result.prompt_package.prompt)
            self.assertTrue(
                any(
                    (
                        workspace
                        / ".stepbrief"
                        / "memory"
                        / "long-term"
                    ).rglob("*.json")
                )
            )

    def test_second_start_is_rejected_while_run_is_active(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                first = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                second = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )

            self.assertEqual(first.status, SkillExecutionStatus.PROMPT_READY)
            self.assertEqual(second.status, SkillExecutionStatus.ERROR)
            pointer = json.loads(
                (workspace / ".stepbrief" / "active-run.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(pointer["runId"], first.run_id)

    def test_human_approval_writes_memory_only_after_approve(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_approval_workspace(workspace)
            longterm = workspace / ".stepbrief" / "memory" / "long-term"
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(started.prompt_package, {"finding": "built"})

                verify = run_next_step(provider="codex")
                assert verify.prompt_package is not None
                self.assertEqual(verify.prompt_package.step_id, "verify")
                # The prompt tells the AI this step needs approval (use review-step).
                self.assertIn(
                    "Human Approval Required", verify.prompt_package.prompt
                )
                _finalize_response(
                    verify.prompt_package, {"ok": True}, _GOVERNED_PROPOSAL
                )
                # Go straight to review-step (no run-next-step bounce). Memory is
                # not written until the user approves.
                self.assertFalse(
                    longterm.exists() and any(longterm.rglob("*.json"))
                )

                approved = submit_step_review(provider="codex", decision="approve")

            self.assertEqual(
                approved.status, SkillExecutionStatus.WORKFLOW_FINISHED
            )
            self.assertTrue(any(longterm.rglob("*.json")))

    def test_human_reject_reopens_previous_step_with_feedback(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_approval_workspace(workspace)
            longterm = workspace / ".stepbrief" / "memory" / "long-term"
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(started.prompt_package, {"finding": "v1"})

                verify = run_next_step(provider="codex")
                assert verify.prompt_package is not None
                _finalize_response(
                    verify.prompt_package, {"ok": False}, _GOVERNED_PROPOSAL
                )
                rejected = submit_step_review(
                    provider="codex",
                    decision="reject",
                    feedback={"comment": "requirement B is unmet"},
                )

            self.assertEqual(rejected.status, SkillExecutionStatus.PROMPT_READY)
            assert rejected.prompt_package is not None
            self.assertEqual(rejected.prompt_package.step_id, "develop")
            self.assertEqual(rejected.prompt_package.attempt, 2)
            self.assertIn("requirement B is unmet", rejected.prompt_package.prompt)
            self.assertIn("humanFeedback", rejected.prompt_package.prompt)
            # The rejected step's memory proposal was discarded, not written.
            self.assertFalse(
                longterm.exists() and any(longterm.rglob("*.json"))
            )

    def test_human_reject_cap_blocks_the_run(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_approval_workspace(workspace, max_retries=2)
            outcome = None
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(started.prompt_package, {"finding": "v1"})

                for cycle in range(3):
                    verify = run_next_step(provider="codex")
                    assert verify.prompt_package is not None
                    self.assertEqual(verify.prompt_package.step_id, "verify")
                    _finalize_response(verify.prompt_package, {"ok": False})

                    outcome = submit_step_review(
                        provider="codex",
                        decision="reject",
                        feedback={"comment": f"try {cycle}"},
                    )
                    if outcome.status is SkillExecutionStatus.WORKFLOW_BLOCKED:
                        break
                    assert outcome.prompt_package is not None
                    self.assertEqual(outcome.prompt_package.step_id, "develop")
                    _finalize_response(
                        outcome.prompt_package, {"finding": f"v{cycle + 2}"}
                    )

            assert outcome is not None
            self.assertEqual(outcome.status, SkillExecutionStatus.WORKFLOW_BLOCKED)

    def test_human_reject_reruns_same_step_when_no_retry_step(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_workspace(workspace)
            workflow_path = workspace / "workflows" / "demo.json"
            workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
            workflow["steps"] = [
                {
                    "id": "intake",
                    "agent": {"id": "worker", "version": "1.0"},
                    "dependencies": [],
                    "objective": "Normalize the input",
                    "instructions": "Return the normalized value.",
                    "inputBindings": {},
                    "outputSchema": {"type": "object", "required": ["value"]},
                    "skills": [{"id": "research-guide", "version": "1.0"}],
                    "memorySelectors": [],
                    "interactionPolicy": {"allowedActions": ["read"]},
                    "humanApproval": True,
                    "reviewPolicy": {"maxRetries": 5},
                }
            ]
            _write_json(workflow_path, workflow)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                self.assertEqual(started.prompt_package.step_id, "intake")
                _finalize_response(started.prompt_package, {"value": "first"})

                rejected = submit_step_review(
                    provider="codex",
                    decision="reject",
                    feedback={"comment": "use the official name"},
                )

            self.assertEqual(rejected.status, SkillExecutionStatus.PROMPT_READY)
            assert rejected.prompt_package is not None
            # No predecessor exists, so the same step re-runs with the feedback.
            self.assertEqual(rejected.prompt_package.step_id, "intake")
            self.assertEqual(rejected.prompt_package.attempt, 2)
            self.assertIn("use the official name", rejected.prompt_package.prompt)

    def test_run_next_step_on_approval_step_redirects_to_review(self) -> None:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            _build_approval_workspace(workspace)
            with patch.dict(
                os.environ,
                {"STEPBRIEF_WORKSPACE": str(workspace)},
                clear=False,
            ):
                started = start_workflow(
                    "demo", workspace / "input.json", provider="codex"
                )
                assert started.prompt_package is not None
                _finalize_response(started.prompt_package, {"finding": "built"})
                verify = run_next_step(provider="codex")
                assert verify.prompt_package is not None
                self.assertEqual(verify.prompt_package.step_id, "verify")
                _finalize_response(verify.prompt_package, {"ok": True})

                # Calling run-next-step on an approval step redirects to review-step
                # and does not advance state.
                redirect = run_next_step(provider="codex")

            self.assertEqual(
                redirect.status, SkillExecutionStatus.AWAITING_APPROVAL
            )
            self.assertEqual(redirect.reason_code, "USE_REVIEW_STEP")
            self.assertEqual(redirect.revision, verify.revision)


if __name__ == "__main__":
    unittest.main()
