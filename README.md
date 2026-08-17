# StepBrief

StepBrief turns a declarative **workflow** into a sequence of self-contained
**briefs** — one per step — that your AI app executes step by step. Each brief
bundles everything a step needs (agent role, sub-agents, domain skills, selected
memory, prior results, and an output contract) into a single prompt. StepBrief
never calls a model itself: the AI app you are already working in is the
executor, and it advances one human-gated step at a time.

## The three things you work with

- **Workflow** — a declarative, versioned step graph (YAML) kept in `workflows/`.
  Every step names its agent, any sub-agents, the domain skills it may use, the
  memory it may read, its dependencies, an objective, and an **output contract**
  (JSON Schema) that its result must satisfy. You reference a workflow by its
  **id** — the file name without extension, e.g. `workflows/my-workflow.yaml` →
  `my-workflow` — or by a path to the file.
- **Skill** — what you point your AI app at to drive a workflow. The Skills live
  in this project (under `skills/trigger-skills/`), **not** in your agent's global
  skill folder, so a run is launched by specifying the Skill's path — a start
  Skill and a next-step Skill, in Claude and Codex variants. A Skill resolves the
  current step, compiles its brief, and hands it to the host AI.
- **Requirement description** — the natural-language intent you give when you
  start a run — a plain-language description of what you want. The first step normalizes it
  into the workflow's structured input; from then on, each step's output
  contract *is* the requirement its brief must meet.

## Using StepBrief in an AI app

Because the Skills live in this project rather than in your agent's own skill
folder, you launch a run by pointing your AI app at the specific trigger Skill,
together with the workflow id and your requirement. Choose the variant that
matches your app — `.../claude/…` or `.../codex/…`.

1. **Start a run.** Point your app at the **start Skill**, and give it the
   workflow and requirement:

   > Use `skills/trigger-skills/claude/stepbrief-start-workflow` — workflow
   > `<workflow-id>`, requirement: "<describe what you want in plain language>".

   `<workflow-id>` is the file name (without extension) of a workflow in
   `workflows/`; you may also give a path to the file instead. The Skill compiles
   the first step's brief and returns it. The host AI executes that brief, writes
   its structured result to the exact response path the brief specifies, and stops.

2. **Advance one step.** When the current result is finalized, point your app at
   the **next-step Skill**:

   > Use `skills/trigger-skills/claude/stepbrief-run-next-step`.

   The Skill reads the durable files, compiles the next brief, and the host AI
   executes it.

3. **Approve a human-approval step.** When a step is marked `humanApproval: true`,
   its brief says so, and pointing the next-step Skill at it returns
   `AWAITING_APPROVAL` instead of advancing. Present the finalized result to the
   user, then submit their decision with the **review Skill**:

   > Use `skills/trigger-skills/claude/stepbrief-review-step` — approve, or reject
   > with feedback describing what to change.

   Approve completes the step, writes memory, and advances; reject returns the work
   to the step's `reviewPolicy.retryStep` predecessor (or re-runs the step) carrying
   the feedback, bounded by `maxRetries`.

4. **Repeat** until the workflow reports it is finished.

Each step is deliberately its own turn: StepBrief hands over exactly one brief,
the host AI produces exactly one contract-valid result, and control returns to
you before anything else happens. Nothing runs ahead on its own.

## What a brief contains

For the current step, StepBrief expands into one prompt: the resolved agent
instructions, any requested sub-agents, the selected memory, the step's domain
skills, the prior results it depends on, and the output contract. The host AI
does not call back into StepBrief while executing — it just fulfills the brief
and writes the result.

## Authoring a workflow

Use the authoring Skill to scaffold a compliant bundle — workflow definition,
native-agent files, domain skills, and contract-backed tests — instead of
writing them from scratch:

> Use `skills/authoring-skills/create-stepbrief-workflow` to create a workflow
> for <your task>.

You describe the task and the per-step requirements; the Skill produces a
workflow whose steps already declare their agents, skills, dependencies, and
output contracts.

If you are not yet sure how — or whether — to structure your task as a workflow,
start with the design Skill: it discusses the need with you, judges whether a
workflow even fits, and co-designs the steps before handing off to the builder above.

> Use `skills/authoring-skills/design-stepbrief-workflow` to work out whether and
> how to turn <your task> into a workflow.

## How execution is decided

- **Human-gated.** One step runs per explicit invocation; there is no automatic
  progression between steps.
- **Contract-first.** A step passes only when every required output satisfies its
  contract. A bounded `reviewPolicy` can return a failed verification to an earlier
  step (`retryStep`, any ancestor) with actionable feedback; that step **and every
  step downstream of it** re-run on the new output, and only a `pass` releases the
  steps that depend on it.
- **Human approval (opt-in).** A step marked `humanApproval: true` requires the
  user's sign-off: its prompt says so, and after finishing it you submit the user's
  decision with the `stepbrief-review-step` Skill (instead of run-next-step). On
  **approve** the step completes, memory is written, and the workflow advances; on
  **reject with feedback** the work returns to the step's `reviewPolicy.retryStep`
  (any ancestor) — re-running it and every step downstream of it — carrying the
  feedback, or re-runs the step itself when no `retryStep` is set, capped at
  `maxRetries`. Memory is written only after approval.
- **Conditional branching.** A step may carry a `when` condition —
  `when: { field: results.<step>.<path>, equals: <value> }` with exactly one operator
  (`equals` / `notEquals` / `in` / `exists`). When the step's dependencies are settled
  the engine evaluates it; if it fails the step is **skipped** (no AI turn) and the run
  continues. Skips propagate and independent branches re-merge — express if/else as two
  steps carrying opposite conditions on the same predecessor.
- **Failure retry.** A step may declare `failurePolicy: { onFailure: retry, maxAttempts: N }`.
  When it returns `status: "failed"` it re-runs — with the previous attempt's errors surfaced
  in the prompt — up to `N` attempts, then the run stops (`WORKFLOW_BLOCKED`). Without the
  policy a failed step ends the run immediately.
- **Bounded loop (`while`).** A step may declare `loopPolicy: { condition, retryStep, maxIterations }`.
  After it completes, the engine evaluates `condition` (a `when`-style predicate, which can read the
  step's own fresh output); **while** it holds, it reopens `retryStep` and everything downstream — the
  loop body — for another pass, up to `maxIterations`, after which the loop exits and the run continues.
- **Outcome-based.** Sub-agent delegation and parallel execution are *requested*
  strategies, not acceptance criteria — a step passes on its output contract
  however the host AI produced it.
- **Provider-portable.** A run is driven by a Claude or Codex Skill; the selected
  native-agent file declares the actual model. StepBrief does not pick a model.
- **File-backed.** Durable files are authoritative. State is rebuilt from them on
  every invocation, so a run survives across separate app turns.

## Language

Set the human-facing language in `.env`:

```dotenv
STEPBRIEF_USER_LOCALE=zh-TW
```

StepBrief does not inspect the operating-system locale. This setting affects only
direct human-facing text in generated briefs; structured responses and persisted
canonical data remain English.

## Project layout

- `schemas/v1/`: portable JSON contracts
- `workflows/`: portable workflow definitions
- `skills/trigger-skills/claude/`, `skills/trigger-skills/codex/`: provider-specific start, next-step, and review-step Skills
- `skills/domain-skills/<workflow>/`: workflow-domain Skills; each sub-agent assignment receives only its declared Skills
- `skills/authoring-skills/design-stepbrief-workflow/`: discusses a need, judges fit, and co-designs the step graph before building
- `skills/authoring-skills/create-stepbrief-workflow/`: scaffolds compliant workflow, native-agent, domain-skill, and test bundles
- `agents/claude/<workflow>/*.md`, `agents/codex/<workflow>/*.toml`: project-managed native agents
- `templates/`: generic project and protocol scaffolds only; not runtime workflow resources
- `src/stepbrief/`: workflow resolution, native-agent selection, brief compilation, validation, and file-state runtime
- `.stepbrief/memory/inbox/`: response handoff files
- `.stepbrief/memory/accepted/`, `.stepbrief/memory/rejected/`: validated handoff outcomes
- `.stepbrief/memory/long-term/`: governed cross-run memory
- `tests/`: unit, contract, and end-to-end tests
