---
name: create-stepbrief-workflow
description: Create or revise an StepBrief workflow bundle from a user's recurring-task description, including portable workflow YAML, provider-native Codex and Claude agents, workflow-scoped Domain Skills, and regression tests. Use when adding a new workflow or changing its task graph, agent roles, capability boundaries, output contracts, review gates, or resources.
---

# Create StepBrief Workflow

## Establish the contract

1. Read `docs/stepbrief_requirements.md`, `docs/stepbrief_architecture.md`, `schemas/v1/workflow.schema.json`, and `templates/workflow.yaml` from the repository root before editing.
2. Inspect one existing workflow bundle for conventions, but do not copy domain instructions into Agent definitions.
3. Convert the user's description into explicit inputs, ordered outcomes, output contracts, allowed interactions, memory selectors, and any bounded review/rework gate.
4. Ask only when a missing decision would materially change the workflow. Do not invent external side effects, credentials, model routing, or write permissions.

## Design resources

1. Keep the workflow provider-neutral and authoritative. Agents and Skills must not add, remove, reorder, or choose steps.
2. Use an `initialize-input` first step when natural-language intent must become structured domain input.
3. Define reusable domain roles in provider-native Agent files. Keep concrete methods, source rules, field semantics, and task procedures in narrowly scoped Domain Skills.
4. Give each subagent assignment the minimum Skill set. Reuse one domain Agent for multiple assignments when only the capability differs.
5. Use a bounded `reviewPolicy` when a verifier must return work to an earlier step. Its `retryStep` may be any ancestor (direct or transitive); on retry that step and every step downstream of it re-run on the new output. Require an enum verdict and actionable issues; never create an unbounded loop. For a human sign-off, add `humanApproval: true` to a step and pair it with a `reviewPolicy` whose `retryStep` is the ancestor that receives a rejection's feedback; the user's approve/reject decides completion and Memory is written only after approval. On a retry/reject the reopened `retryStep` prompt carries a `reviewFeedback` (AI verdict) or `humanFeedback` (human reject) entry under Selected Prior Results — instruct that step to read and address it.
6. For branches, guard a step with a `when` condition — a `field` (a `results.<step>.<path>` or `input.<path>` binding to a direct dependency) plus exactly one operator (`equals`, `notEquals`, `in`, `exists`). A step whose condition is false is skipped; model if/else as two steps with opposite conditions on the same predecessor. Do not encode branching inside Agent or Skill logic.
7. For a step that can transiently fail, add `failurePolicy: { onFailure: retry, maxAttempts: N }` — a `status: failed` response re-runs the step (with the prior errors surfaced as a `failureContext` entry under Selected Prior Results, which the step should address) up to `N` attempts before the run stops. Omit it to end the run on the first failure.
8. For a bounded loop, put a `loopPolicy: { condition, retryStep, maxIterations }` on a controller step — while `condition` (a `when`-style predicate that may read the step's own output) holds, `retryStep` (an ancestor) and its downstream re-run, up to `maxIterations`, then the loop exits and the run continues. Mutually exclusive with `reviewPolicy`/`humanApproval` on the same step.
9. Keep canonical schemas, JSON keys, enum values, generated structured data, and Memory content in English. Let runtime locale policy control only direct human-facing messages.

## Create the bundle

Create only the resources required by the approved design:

- `workflows/<workflow-id>.yaml`
- `agents/codex/<workflow-id>/<agent-id>.toml`
- `agents/claude/<workflow-id>/<agent-id>.md`
- `skills/domain-skills/<workflow-id>/<skill-id>/SKILL.md`
- `skills/domain-skills/<workflow-id>/<skill-id>/agents/openai.yaml`
- focused tests under `tests/`

Start native Agent files from `templates/agents/codex-agent.toml` and `templates/agents/claude-agent.md`. Use `model = "inherit"` or `model: inherit` unless the user explicitly chooses supported provider models. Grant only tools and sandbox permissions required by the role.

Create each Domain Skill with concise imperative instructions and valid frontmatter. Do not repeat output schemas or generic Agent role text in Skill bodies. Do not create auxiliary README or changelog files inside Skill folders.

## Verify

1. Load the workflow through `WorkflowLoader` and resolve every referenced Agent and Skill for both supported providers.
2. Validate each new Skill with the available Skill validator.
3. Add tests for DAG order, resource resolution, per-assignment Skill scope, prompt content, output validation, and review routing when present.
4. Run the full automated test suite and Python compilation.
5. Report created resources, assumptions, test results, and any provider capability that remains guidance rather than enforceable behavior.

Never start the generated workflow, create runtime state, or fabricate a successful AI execution while authoring it.
