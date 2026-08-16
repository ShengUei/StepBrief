---
name: stepbrief-run-next-step
description: Execute exactly one next step of the active StepBrief run with Claude by collecting the previous response and following the next Python-generated prompt. Use only when the user explicitly asks to continue or resume the workflow.
---

# Run Next StepBrief Step

1. Run `scripts/run_next_step.py` without workflow state arguments. This Claude variant always passes `provider="claude"`; do not select a provider or model yourself.
2. Parse the single `SkillExecutionResult` JSON written to stdout. Durable project files, not conversation history, are authoritative.
3. Handle the returned status:
   - `PROMPT_READY`: Execute `promptPackage.prompt`, write the response to its partial path, and finalize it at its final path.
   - `AWAITING_APPROVAL`: This step requires the user's approval — do not advance it with run-next-step. Use the `stepbrief-review-step` Skill to submit approve or reject instead.
   - `WAITING_FOR_OUTPUT`, `OUTPUT_REJECTED`, `WORKFLOW_FINISHED`, `WORKFLOW_BLOCKED`, or `ERROR`: Report the returned status and reason, then stop.
4. If this invocation finalized a response, provide a concise human-readable summary.
5. Stop after this single result. Another step requires another explicit user request.

Never choose the next step or infer state from chat history.
