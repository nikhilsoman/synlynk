# Dispatch capacity checks against the assembled prompt

## Intent

Prevent dispatch preflight from rejecting a small job because an unrelated
global context snapshot is oversized, while preserving capacity protection for
the content actually sent to the harness. Addresses #5599.

## Evidence

The current gate reads `.synlynk/context.md` before resolving context mode and
before assembling the prompt. The estimator counts that snapshot and the task;
it does not walk the repository. An isolated existing preflight test reproduces
the rejection with a large synthetic snapshot and no worktrees. The source of
the incident's original 112-million-token estimate remains unconfirmed.

## Design

- Keep non-capacity preflight checks early. Move the capacity decision to after
  the final prompt is assembled and before a harness process is launched.
- Estimate the assembled prompt exactly once, plus existing fixed overhead and
  expected repository-read allowance. Preserve output and tool checks and
  configured harness budgets. Do not count generated context twice.
- The prompt must reflect the selected context mode, profile byte limit,
  synthesized pack, role charter, receipts, verification and file sections,
  and other additions. `none` does not imply that the entire prompt is empty.
- Report prompt contribution and expected-read allowance separately on an
  input capacity rejection. Keep the existing sentinel and fail-closed behavior.
- On rejection, clean up resources created for that attempt without removing
  pre-existing or user-owned work. Keep early checks ahead of worktree setup.

## Verification

Exercise stale oversized global snapshots with `none` and scoped context,
profile truncation, injected prompt material, genuine over-budget prompts,
output and tool checks, and cleanup on rejection. Verify the dispatch
integration path and run focused existing preflight and dispatch tests.

## Scope

No worktree cleanup campaign or historical incident attribution is included.
The estimate remains a heuristic rather than an exact tokenizer.
