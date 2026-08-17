import hashlib
import json
from typing import Any, Mapping

from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.interaction import (
    InteractionRequest,
    RenderedPrompt,
    ResolvedSubagentAssignment,
)
from stepbrief.domain.models.handoff import ResponseTarget
from stepbrief.domain.models.memory import MemoryDocument
from stepbrief.domain.models.resources import ResolvedAgent, SkillDocument
from stepbrief.domain.models.run import RunSnapshot
from stepbrief.domain.models.workflow import CanonicalPlan


class ContextBuilder:
    def __init__(self, user_locale: str = "en-US") -> None:
        self._user_locale = user_locale

    def build_request(
        self,
        plan: CanonicalPlan,
        run: RunSnapshot,
        step_id: str,
        agent: ResolvedAgent,
        subagent_assignments: tuple[ResolvedSubagentAssignment, ...],
        memory: tuple[MemoryDocument, ...],
        skills: tuple[SkillDocument, ...],
    ) -> InteractionRequest:
        step = next((item for item in plan.steps if item.step_id == step_id), None)
        if step is None:
            raise ValidationError(f"Step not found in canonical plan: {step_id}")
        if run.current_request_id is None or run.current_attempt is None:
            raise ValidationError("Run has no active request identity")
        resolved_input = dict(run.workflow_input)
        for key, binding in step.input_bindings.items():
            resolved_input[key] = self._resolve_binding(binding, run)
        prior_results = [
            {
                "stepId": dependency,
                "result": run.validated_results[dependency],
            }
            for dependency in step.dependencies
            if dependency in run.validated_results
        ]
        for reviewer in plan.steps:
            policy = reviewer.review_policy
            result = run.validated_results.get(reviewer.step_id)
            if (
                policy.get("retryStep") == step_id
                and isinstance(result, Mapping)
                and result.get(str(policy.get("verdictField")))
                == policy.get("retryValue")
            ):
                prior_results.append(
                    {
                        "stepId": reviewer.step_id,
                        "kind": "reviewFeedback",
                        "result": result,
                    }
                )
        human_feedback = run.human_feedback.get(step_id)
        if isinstance(human_feedback, Mapping):
            prior_results.append(
                {
                    "stepId": str(human_feedback.get("fromStep", "")),
                    "kind": "humanFeedback",
                    "result": human_feedback.get("feedback", {}),
                }
            )
        failure_context = run.failure_feedback.get(step_id)
        if isinstance(failure_context, Mapping):
            prior_results.append(
                {
                    "stepId": step_id,
                    "kind": "failureContext",
                    "result": failure_context,
                }
            )
        return InteractionRequest(
            schema_version="1.0",
            request_id=run.current_request_id,
            run_id=run.run_id,
            step_id=step_id,
            attempt=run.current_attempt,
            revision=run.revision,
            agent=agent,
            subagent_assignments=subagent_assignments,
            execution_policy=step.execution_policy,
            objective=step.objective,
            step_instructions=step.instructions,
            input=resolved_input,
            prior_results=tuple(prior_results),
            memory=memory,
            skills=skills,
            interaction_policy=step.interaction_policy,
            output_contract=step.output_schema,
            human_approval=step.human_approval,
        )

    def render_prompt(
        self,
        request: InteractionRequest,
        target: ResponseTarget,
    ) -> RenderedPrompt:
        response_template = {
            "schemaVersion": request.schema_version,
            "requestId": request.request_id,
            "runId": request.run_id,
            "stepId": request.step_id,
            "attempt": request.attempt,
            "status": "completed",
            "result": {},
            "subagentResults": [],
            "userInteractions": [],
            "artifacts": [],
            "memoryProposals": [],
            "errors": [],
        }
        sections = [
            ("Request Identity", {
                "requestId": request.request_id,
                "runId": request.run_id,
                "stepId": request.step_id,
                "attempt": request.attempt,
            }),
            ("Language Policy", {
                "userLocale": self._user_locale,
                "humanFacingRule": (
                    "Use the user's locale only for direct human-facing messages "
                    "after the structured response is finalized."
                ),
                "canonicalDataRule": (
                    "Keep the structured response, stored data, JSON keys, enum values, "
                    "and generated data text in English. Preserve source text, proper "
                    "nouns, URLs, identifiers, and the user's original input verbatim."
                ),
            }),
            ("Agent Assignment", {
                "id": request.agent.agent_id,
                "version": request.agent.version,
                "host": request.agent.host,
                "nativeAgent": request.agent.native_agent_name,
                "requestedModel": request.agent.model,
                "allowedSkills": [
                    item.skill_id for item in request.skills
                ],
                "description": request.agent.description,
                "instructions": request.agent.instructions,
            }),
            ("Requested Subagent Assignments", {
                "agents": self._unique_subagent_agents(
                    request.subagent_assignments
                ),
                "assignments": [
                    {
                        "assignmentId": item.assignment_id,
                        "objective": item.objective,
                        "agentId": item.agent.agent_id,
                        "agentVersion": item.agent.version,
                        "allowedSkills": list(item.skill_ids),
                    }
                    for item in request.subagent_assignments
                ],
            }),
            ("Execution Policy", dict(request.execution_policy)),
            ("Current Step", {
                "objective": request.objective,
                "instructions": request.step_instructions,
            }),
            ("Input", dict(request.input)),
            ("Selected Prior Results", list(request.prior_results)),
            ("Selected Memory", [
                {
                    "memoryId": item.memory_id,
                    "type": item.memory_type,
                    "content": dict(item.content),
                    "provenance": dict(item.provenance),
                }
                for item in request.memory
            ]),
            ("Selected Domain Skills", [
                {
                    "id": item.skill_id,
                    "version": item.version,
                    "instructions": item.instructions,
                }
                for item in request.skills
            ]),
            ("Allowed Interactions", dict(request.interaction_policy)),
            ("Output Contract", dict(request.output_contract)),
            ("Response Target", {
                "partialPath": str(target.partial_path),
                "finalPath": str(target.final_path),
            }),
        ]
        if request.human_approval:
            closing = (
                "# Human Approval Required\n\n"
                "After finalizing the response file, this step requires the user's "
                "approval before it counts as complete. Present your result to the "
                "user, then submit their decision with the stepbrief-review-step "
                "Skill (approve, or reject with feedback). Do not invoke the "
                "run-next-step Skill for this step."
            )
        else:
            closing = (
                "# Stop After This Step\n\n"
                "After finalizing the response file, stop. Do not invoke any workflow "
                "Trigger Skill. A later step requires a new explicit user request."
            )
        parts = []
        for title, value in sections:
            parts.append(f"# {title}\n\n{self._json(value)}")
        parts.extend(
            [
                "# Outcome-Based Acceptance\n\n"
                "Acceptance depends on completing the required task and output contract, "
                "not on whether a particular internal agent strategy was used. Follow any "
                "requested Skill or subagent guidance when available. If the host cannot or "
                "does not delegate, complete every required task directly and still return "
                "all required outputs.",
                "# Atomic File Finalization\n\n"
                "Write the complete JSON response to partialPath, then atomically "
                "rename it to finalPath. Never write directly to finalPath.",
                "# Structured Output Instructions\n\n"
                "Every field defined by Output Contract must be nested inside "
                "the envelope's result object. Do not place contract fields at "
                "the envelope root. The final file must be one JSON object "
                "matching this envelope:\n\n"
                f"{self._json(response_template)}",
                closing,
            ]
        )
        content = "\n\n".join(parts) + "\n"
        return RenderedPrompt(
            content=content,
            content_hash=f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}",
        )

    @staticmethod
    def _unique_subagent_agents(
        assignments: tuple[ResolvedSubagentAssignment, ...],
    ) -> list[Mapping[str, Any]]:
        unique: dict[tuple[str, str, str], ResolvedAgent] = {}
        for assignment in assignments:
            agent = assignment.agent
            unique[(agent.agent_id, agent.version, agent.host)] = agent
        return [
            {
                "id": agent.agent_id,
                "version": agent.version,
                "host": agent.host,
                "nativeAgent": agent.native_agent_name,
                "requestedModel": agent.model,
                "description": agent.description,
                "instructions": agent.instructions,
            }
            for agent in unique.values()
        ]

    @staticmethod
    def _json(value: Any) -> str:
        return "```json\n" + json.dumps(value, ensure_ascii=False, indent=2) + "\n```"

    @staticmethod
    def _lookup(value: Mapping[str, Any], path: str) -> Any:
        current: Any = value
        for part in path.split("."):
            if not isinstance(current, Mapping) or part not in current:
                raise ValidationError(f"Context key not found: {path}")
            current = current[part]
        return current

    def _resolve_binding(self, binding: Any, run: RunSnapshot) -> Any:
        if not isinstance(binding, str):
            return binding
        if binding.startswith("input."):
            return self._lookup(run.workflow_input, binding.removeprefix("input."))
        if binding.startswith("results."):
            return self._lookup(run.validated_results, binding.removeprefix("results."))
        return binding
