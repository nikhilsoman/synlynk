# Context-window management R1: Codex native-environment audit

**Date:** 2026-11-30  
**Harness under test:** Codex (this dispatched session)  
**Scope:** instruction reload timing, context scoping/lazy loading, and an
available context-budget signal.

## Result

Codex instruction reload behavior is **unconfirmed**. This session provides
no native API or telemetry field that proves whether `AGENTS.md` is reread on
each turn or cached for the lifetime of the session. The safe operating
assumption is therefore the worst case: instructions are session-scoped until
an explicit probe demonstrates otherwise.

The repository does provide wrapper-owned context controls. They are useful
for limiting payload size, but they are not evidence of Codex's internal
instruction cache or context-window implementation.

## Evidence

### Instruction loading

- `AGENTS.md` was supplied as the task's project instruction file and was
  available before the first repository action.
- `AI_INSTRUCTIONS.md` is present in the worktree and contains the managed
  `synlynk:start version="0.23.0-dev"` marker.
- The current session did not expose a reload event, instruction hash, or
  per-turn input-token counter.
- No controlled mid-session mutation of `AGENTS.md` was performed: doing so
  would alter the task's governing instructions and would not be a safe
  measurement. Consequently, this audit records **unconfirmed**, rather than
  inferring per-turn or per-session behavior from file presence alone.

### Context scoping and lazy loading

The following are confirmed from the repository implementation:

- `synlynk.context._generate_task_context()` writes task-scoped context to a
  caller-selected path, preventing concurrent jobs from overwriting the
  global `.synlynk/context.md`.
- `synlynk.context_compaction.pack()` and `inject()` provide a compact,
  task-boundary context-pack model.
- `synlynk.instructions` supports reload tiers. Session-tier targets retain
  full SOP bodies; per-turn targets receive a lean SOP index with load-on-
  demand links. Unknown targets default to the session tier.
- `synlynk._lazy.pkg()` is a Python import/load-on-demand primitive. It reduces
  eager module loading, but it is unrelated to native model-context caching.
- `synlynk.dispatch` supports `context_mode` and estimates prompt pressure
  before dispatch. These are wrapper controls, not native harness guarantees.

### Context-budget signal

Codex exposes no reliable native remaining-context or compaction-threshold
signal to this session. The available signal is wrapper-side only:

- `synlynk.status.TIER1_CAPACITY` declares a nominal Codex context window and
  read/write/tool budgets.
- `synlynk.status.estimate_dispatch_tokens()` estimates input, output, and
  tool pressure from the assembled prompt and task type.
- `synlynk.dispatch` emits a `CONTEXT_BUDGET_EXCEEDED` warning when the
  assembled dispatch prompt exceeds the configured 3,000-token pack budget.

These estimates support preemptive compaction at task boundaries, but they
must not be presented as a live percentage of Codex's remaining native
context window.

## Decision and follow-up

Keep Codex in the `unconfirmed` reload-confidence class. Use lean
index-and-link instruction content and wrapper-owned task-boundary context
packs as the degrade-safe default. A future empirical probe should use a
fixed multi-turn dispatch transcript, compare per-turn input-token telemetry,
and mutate a non-governing probe file rather than this task's live
`AGENTS.md`; promotion requires the project's five-sample evidence gate.

