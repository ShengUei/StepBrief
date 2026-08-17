# Request Identity

# Language Policy

# Agent Assignment

# Requested Subagent Assignments

# Execution Policy

# Current Step

# Input

# Selected Prior Results

Dependency results, plus — when the step is being re-run by a gate — one of:
`reviewFeedback` (reviewPolicy verdict retry), `humanFeedback` (humanApproval reject),
or `failureContext` (failurePolicy retry, carrying the prior errors).

# Selected Memory

# Selected Domain Skills

# Allowed Interactions

# Output Contract

# Response Target

# Outcome-Based Acceptance

# Atomic File Finalization

# Structured Output Instructions

# Stop After This Step

For a `humanApproval: true` step this final section is replaced by
`# Human Approval Required`, directing the user's approve/reject decision to the
`stepbrief-review-step` Skill instead of run-next-step.
