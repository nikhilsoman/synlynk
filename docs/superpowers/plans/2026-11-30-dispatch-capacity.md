---
status: implemented
---

# Dispatch Capacity Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Gate dispatch on the actual assembled prompt instead of an unrelated global snapshot.

**Architecture:** Keep authorization and harness preflight early; evaluate capacity after prompt assembly and before launch. Count the prompt once and retain expected read, output, and tool allowances; remove only resources owned by a rejected attempt.

**Tech Stack:** Python, pytest, git worktrees.

**Spec:** `docs/superpowers/specs/2026-11-30-dispatch-capacity-design.md`

## Global Constraints

- Preserve existing capacity budgets and non-capacity preflight checks.
- Never remove pre-existing or user-owned worktrees on rejection.
- Keep the estimator heuristic; do not infer historical incident cause.

## Review Focus

- An oversized stale global snapshot must not reject a small assembled prompt.
- An oversized injected pack or charter must cause rejection.
- Context profile truncation must be reflected in the actual prompt.
- A genuinely oversized prompt must fail before launch and clean up only its own worktree.
- Missing budgets, output limits, and tool warnings retain their existing semantics.

### Task: Capacity gate and integration

**Files:** Modify `synlynk/dispatch.py`, `synlynk/status.py` if needed, and dispatch/preflight tests in `tests/`.

**Interfaces:** Extract a capacity check consuming the assembled prompt, original task classification, harness and database connection; return the existing preflight result shape. Call it before process launch and remove the global-snapshot capacity check from early preflight.

- [ ] Add regression tests for the five review-focus cases, mode `none`, task and full contexts, no double counting, and rejection cleanup.
- [ ] Run the new tests and confirm they fail for the missing behavior.
- [ ] Implement the capacity check and safe cleanup; expose prompt and read allowance in rejection diagnostics.
- [ ] Run focused tests and dispatch integration tests; run the project test command if feasible and report any limitations or failures.
- [ ] Review the final diff, verify the branch, and commit with the required Codex trailer.
