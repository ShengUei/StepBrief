---
name: stepbrief-start-workflow
description: Start a configured StepBrief workflow with Claude and execute exactly its first Python-generated step. Use only when the user explicitly asks to begin, launch, or run a workflow and no active workflow run should already exist.
---

# Start StepBrief Workflow

1. Obtain the workflow identifier and preserve the user's natural-language request without interpreting it. Do not ask for workflow state fields or response paths.
2. Run `scripts/start_workflow.py <workflow> --request <verbatim-request>`. Use `--input <path>` only when the user explicitly supplied an already-structured input file. This Claude variant always passes `provider="claude"`; do not select a provider or model yourself.
3. Parse the single `SkillExecutionResult` JSON written to stdout. Durable project files, not conversation history, are authoritative.
4. Handle the returned status:
   - `PROMPT_READY`: Execute `promptPackage.prompt` immediately.
   - `WORKFLOW_BLOCKED` or `ERROR`: Report the returned reason and stop.
5. Write and finalize the structured response exactly at the paths in the generated prompt, then provide a concise human-readable summary.
6. Stop. Do not invoke the next-step Skill; another step requires a new explicit user request.

Never modify the workflow, choose a step, or persist run state in the conversation.
