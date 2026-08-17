---
name: design-stepbrief-workflow
description: Help a user who has a recurring need but is unsure how — or whether — to structure it as a StepBrief workflow. Discuss to clarify the need, judge whether a workflow is a good fit, and co-design the step graph (steps, output contracts, and control flow). Ends by handing an approved design to create-stepbrief-workflow, which scaffolds it. Use before authoring when the design is not yet clear.
---

# Design a StepBrief Workflow

This skill is the discussion-and-design front door. It does **not** write files or run
anything — it clarifies the need, decides fit, and produces an approved design that
`create-stepbrief-workflow` then scaffolds.

## 1. Understand the need (discuss, don't assume)

1. Ask what the recurring task is: its trigger/input, the concrete end deliverable, and the stages in between. Ask one focused question at a time and reflect your understanding back to the user.
2. Establish what makes it a *workflow* candidate: it is run repeatedly, the input varies per run, and it decomposes into ordered stages that each produce a checkable result.
3. Surface where human judgment, external evidence/verification, branching, or retrying matter — these drive the control-flow design in step 3.
4. Do not invent requirements, side effects, credentials, or model choices. When a missing decision would materially change the shape, ask.

## 2. Judge whether StepBrief fits (be honest)

StepBrief is a **good fit** when the task is a repeatable, multi-step process where each step has a well-defined structured output, the host AI does the work of each step, and the user drives it one human-gated step at a time.

It is a **poor fit** — say so plainly and recommend the simpler path instead — when the task:
- is a one-off or open-ended conversation with no repeatable step structure (just prompt the AI directly);
- needs the engine to call a model autonomously, run on a schedule, or react to events (StepBrief only runs when a Skill is invoked; it never calls a model itself);
- needs to fan out over a runtime-sized list, or high-throughput parallel execution (not supported today);
- does not decompose into steps with distinct, checkable outputs (it is really a single prompt).

If it does not fit, do not force a workflow — a clear "this does not need a workflow" is a valid, useful outcome.

## 3. Co-design the step graph (minimal, ordered, contract-first)

1. Decompose the task into the fewest ordered steps. For each step define: its objective, its structured **output contract** (the required result fields), its dependencies, its allowed interactions (e.g. read, web-search), and the agent role that performs it.
2. Use an `initialize-input` first step when the input is natural language that must become structured domain input.
3. Propose control-flow only where the stated need calls for it — keep it minimal:
   - `humanApproval: true` — a step the user must approve before it counts as done (a reject sends work back to an ancestor with feedback);
   - `when` — a conditional branch (run a step only when a prior result holds; model if/else as two steps with opposite conditions);
   - `reviewPolicy` — an AI verifier that returns work to an earlier step until a verdict passes;
   - `failurePolicy` — retry a step that can transiently fail;
   - `loopPolicy` — repeat a sub-chain while a data condition holds, up to a bound.
4. Present the proposed step graph as a short ordered list (`id → objective → required output → any policy`) and iterate with the user until they approve. Prefer the simplest graph that meets the need; every step and policy must trace to something the user said.

## 4. Hand off to build

Once the user approves the design, use `create-stepbrief-workflow` with the approved design
to scaffold the workflow YAML, provider-native agents, domain skills, and tests.

## Boundaries

- Discuss and design only; the scaffolding, resources, and tests are `create-stepbrief-workflow`'s job. Do not write workflow files, create runtime state, or run the workflow here.
- Keep the design minimal and the user in control.
- Recommend against a workflow when it would not help.
