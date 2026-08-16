---
name: stepbrief-review-step
description: Submit the user's approve-or-reject decision for the StepBrief step you just finished, when that step's prompt said it requires human approval. It collects and validates the finalized response, then applies the decision. Use instead of run-next-step for an approval step.
---

# Review StepBrief Step

Use this right after you finalize a step whose prompt included a
`# Human Approval Required` section — use it **instead of** run-next-step for that
step. This Claude variant always passes `provider="claude"`; do not select a
provider or model yourself.

1. Present your finalized result to the user and let them decide. Discuss it with
   them if they want to refine what should change, but never decide on their behalf.
2. Run the decision the user gave:
   - Approve: `scripts/review_step.py approve`
   - Reject: `scripts/review_step.py reject --feedback "<a clear, actionable statement of what the user wants changed — the conclusion you reached together, faithful to their decision and not your own opinion>"`
3. Parse the single `SkillExecutionResult` JSON written to stdout. Durable project
   files, not conversation history, are authoritative.
4. Handle the returned status:
   - `PROMPT_READY`: a step was (re)opened — execute `promptPackage.prompt`, write
     the response to its partial path, and finalize it at its final path. On reject
     this is the predecessor step (or the same step) carrying the feedback; on
     approve it is the next step.
   - `WORKFLOW_FINISHED` or `WORKFLOW_BLOCKED`: report the status and reason, then stop.
   - `WAITING_FOR_OUTPUT`: finalize this step's response first, then submit again.
   - `OUTPUT_REJECTED` or `ERROR`: report the reason; for a rejected output, fix and
     re-finalize the response, then submit the decision again.
5. Stop after this single result. Another step requires another explicit user request.

Never approve on the user's behalf, and never infer the decision from chat history.
