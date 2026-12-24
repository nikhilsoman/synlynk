# Roadmap drop and goal post-launch placement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** proposed (assigned to nikhilsoman). Implementation is not authorized until the spec is approved by the owner. Stories are created for review; approval gates dispatch.

**Goal:** Add `synlynk roadmap drop --arc` and `synlynk goal place --post-launch` so arcs can leave the roadmap and goals can be placed post-launch without hand-editing `state.db`.

**Architecture:** An arc is a view (`roadmap_arcs`) over `goals` filtered to `placement_status='placed'`. Both commands change goal `placement_status` and `placement_reason` in one transaction, guarded by `check_authority("roadmap_edit")`, and append an event through `flow_control.record_event(item="roadmap", ...)`. No schema change.

**Tech Stack:** Python 3 stdlib, sqlite3, pytest. Spec: `docs/superpowers/specs/2026-12-24-roadmap-drop-and-post-launch-design.md`. Parent: gh:#6127.

---

### Task 1: `cmd_roadmap_drop` in `synlynk/db.py`

**Files:**
- Modify: `synlynk/db.py` (add `cmd_roadmap_drop` after `cmd_roadmap_update`)
- Test: `tests/test_roadmap_drop.py`

- [ ] **Step 1: Write failing tests** covering: (a) drop moves the arc out of `roadmap_arcs`; (b) `arc_version`, goal status, stories and decisions are unchanged; (c) `dry_run=True` changes nothing; (d) unknown or already-dropped arc raises `ValueError`; (e) an `active` goal with an `in_progress` story is refused, no goal changes, and no event row is written; (f) empty `reason` raises `ValueError`; (g) role `dev` raises `RuntimeError`; (h) restore through `cmd_roadmap_add` brings the arc back. Build fixtures the way `tests/test_roadmap_commands.py` does.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_roadmap_drop.py` and confirm failure (`cmd_roadmap_drop` undefined).
- [ ] **Step 3: Implement** `cmd_roadmap_drop(arc: str, reason: str, dry_run: bool = False, role: str = "pm") -> int`: authority check as in `cmd_roadmap_update`; select placed goals for the arc; run the live-story guard outside the transaction; print the affected goals; return on dry run; then in one transaction `UPDATE goals SET placement_status='unplaced', placement_reason=? WHERE goal_id IN (...)`; call `record_event("roadmap", "drop", {"arc":..., "goals":[...], "reason":..., "role":...})`; regenerate projections as `cmd_roadmap_update` does.
- [ ] **Step 4: Run** the same test file; expect all pass.
- [ ] **Step 5: Commit** `feat: roadmap drop command (gh:#6127)`.

### Task 2: `cmd_goal_place_post_launch` in `synlynk/db.py`

**Files:**
- Modify: `synlynk/db.py` (next to `cmd_goal_update`)
- Test: `tests/test_goal_place_post_launch.py`

- [ ] **Step 1: Write failing tests**: sets `placement_status='post_launch'` and `placement_reason`; leaves `arc_version` untouched; the goal is exempt from `DECISION_GOAL_UNPLACED` (run `roadmap_drift` before and after); empty reason raises; unknown goal raises; wrong role refused; an event row is written.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_goal_place_post_launch.py`; expect failure.
- [ ] **Step 3: Implement** `cmd_goal_place_post_launch(goal_id, reason, role="pm") -> int` with the same authority check, one transaction and `record_event("roadmap", "place_post_launch", {...})`.
- [ ] **Step 4: Run** the test file; expect pass.
- [ ] **Step 5: Commit** `feat: goal place --post-launch (gh:#6127)`.

### Task 3: CLI wiring, help and docs

**Files:**
- Modify: `synlynk/cli.py` (`roadmap drop` subparser near line 2000, handler near line 3918; `goal place` subparser under `goal_sub` near line 668, handler near line 4261)
- Modify: `COMMAND_TAXONOMY` and the generated commands block if a new top-level command is introduced (none expected; both are subcommands)
- Test: `tests/test_cli_roadmap_drop.py`

- [ ] **Step 1: Write failing CLI tests**: `roadmap drop --arc v --reason r --dry-run` exits 0 and mutates nothing; missing `--reason` exits non-zero; `goal place --post-launch G --reason r` exits 0.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_cli_roadmap_drop.py`; expect failure.
- [ ] **Step 3: Implement** the two subparsers (`roadmap drop`: `--arc`, `--reason` required, `--dry-run`; `goal place`: positional `goal_id`, `--post-launch` flag, `--reason` required) and their handlers.
- [ ] **Step 4: Run** `python3 -m pytest -q tests/test_cli_roadmap_drop.py tests/test_roadmap_commands.py tests/test_roadmap_drift.py`; expect pass. Then run `python3 bin/synlynk.py release --check-docs` and fix any commands-block drift.
- [ ] **Step 5: Commit** `feat: wire roadmap drop and goal place CLI (gh:#6127)`.

### Task 4: First use (PM action, not a dispatch)

After Tasks 1-3 merge and the owner approves, under gh:#6114: run `synlynk roadmap drop` for arc-22, arc-24 and v0.15.0, run `synlynk goal place --post-launch goal-20bb3987`, re-run `synlynk roadmap check`, post the result, and close only after the owner's tick.

## Self-review

- Spec section 4.1 (drop, guard before transaction, no `--force`): Task 1. Section 4.2: Task 2. Section 4.3 (restore via `roadmap add`): Task 1 test (h). Section 5 (authority): Tasks 1 and 2 tests. Section 8 (event log): Tasks 1 and 2. Section 9: Task 4.
- No placeholders; names are consistent across tasks (`cmd_roadmap_drop`, `cmd_goal_place_post_launch`, `record_event`).
