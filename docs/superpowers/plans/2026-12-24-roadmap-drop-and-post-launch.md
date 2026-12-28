---
status: implemented
---

# Roadmap drop and goal post-launch placement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** proposed (assigned to nikhilsoman). Implementation is not authorized until the spec is approved by the owner. Stories are created for review; approval gates dispatch.

**Goal:** Add `synlynk roadmap drop --arc` and `synlynk goal place --post-launch` so arcs can leave the roadmap and goals can be placed post-launch without hand-editing `state.db`.

**Architecture:** An arc is a view (`roadmap_arcs`) over `goals` filtered to `placement_status='placed'`. Both commands change goal `placement_status` and `placement_reason` in one transaction, guarded by `check_authority("roadmap_edit")`, and append an event through `flow_control.record_event_in(conn, "roadmap", ...)` (new, Task 0). No schema change.

**Tech Stack:** Python 3 stdlib, sqlite3, pytest. Spec: `docs/superpowers/specs/2026-12-24-roadmap-drop-and-post-launch-design.md`. Parent: gh:#6127.

---

### Task 0: Transaction-aware audit helper in `synlynk/flow_control.py`

`record_event` (flow_control.py:49) opens and commits its own connection and swallows errors, so it cannot be part of the caller's transaction. Add a sibling that uses the caller's connection and raises.

**Files:**
- Modify: `synlynk/flow_control.py` (add `record_event_in`)
- Test: `tests/test_flow_control_record_event_in.py`

- [ ] **Step 1: Write failing tests**: `record_event_in(conn, "roadmap", "drop", {"a": 1})` inserts exactly one `flow_control_events` row with `item`, `kind` and sorted-key JSON `detail` on the given connection and does not commit; rolling the connection back removes the row; a closed connection raises (the error is not swallowed).
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_flow_control_record_event_in.py`; expect failure.
- [ ] **Step 3: Implement**:

```python
def record_event_in(conn, item: str, kind: str, detail: dict) -> None:
    """Append an event on the caller's connection/transaction. Raises on failure; never commits."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS flow_control_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT DEFAULT CURRENT_TIMESTAMP, "
        "item TEXT, kind TEXT, detail TEXT)"
    )
    conn.execute(
        "INSERT INTO flow_control_events (item, kind, detail) VALUES (?, ?, ?)",
        (item, kind, json.dumps(detail, sort_keys=True)),
    )
```

- [ ] **Step 4: Run** the test file; expect pass.
- [ ] **Step 5: Commit** `feat: transaction-aware flow_control.record_event_in (gh:#6127)`.

### Task 1: `cmd_roadmap_drop` in `synlynk/db.py`

**Files:**
- Modify: `synlynk/db.py` (add `cmd_roadmap_drop` after `cmd_roadmap_update`)
- Test: `tests/test_roadmap_drop.py`

- [ ] **Step 1: Write failing tests** covering: (a) drop moves the arc out of `roadmap_arcs` and the arc's `ARC_NO_DECISION` finding from `roadmap_drift` is gone; (b) `arc_version`, goal status, stories and decisions are unchanged; (c) `dry_run=True` changes nothing; (d) unknown or already-dropped arc raises `ValueError`; (e) an `active` goal with an `in_progress` story is refused with an error that lists the story IDs, no goal changes, and no event row is written; (f) empty `reason` raises `ValueError`; (g) role `dev` raises `RuntimeError`, and so does a pm call while `SYNLYNK_COMPANION=1` (Companion-originated); (i) the dry-run output lists each goal's ID, outcome and status; (j) the audit failure path: monkeypatch `record_event_in` to raise, assert the goal UPDATE is rolled back and the error propagates; (k) a successful drop writes exactly one `flow_control_events` row with item `roadmap`, kind `drop` and `detail` JSON containing `arc`, `goals`, `reason`, `role`; (h) restore through `cmd_roadmap_add` brings the arc back. Build fixtures the way `tests/test_roadmap_commands.py` does.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_roadmap_drop.py` and confirm failure (`cmd_roadmap_drop` undefined).
- [ ] **Step 3: Implement** `cmd_roadmap_drop(arc: str, reason: str, dry_run: bool = False, role: str = "pm") -> int`: authority check as in `cmd_roadmap_update`; select placed goals for the arc; run the live-story guard outside the transaction; print the affected goals; return on dry run; then in one transaction `UPDATE goals SET placement_status='unplaced', placement_reason=? WHERE goal_id IN (...)`; call `record_event_in(conn, "roadmap", "drop", {"arc": arc, "goals": goal_ids, "reason": reason, "role": role})` inside the same transaction so any audit failure rolls back the UPDATE and propagates; refuse first when `synlynk.companion.is_companion_enabled()` is true; regenerate projections as `cmd_roadmap_update` does.
- [ ] **Step 4: Run** the same test file; expect all pass.
- [ ] **Step 5: Commit** `feat: roadmap drop command (gh:#6127)`.

### Task 2: `cmd_goal_place_post_launch` in `synlynk/db.py`

**Files:**
- Modify: `synlynk/db.py` (next to `cmd_goal_update`)
- Test: `tests/test_goal_place_post_launch.py`

- [ ] **Step 1: Write failing tests**: sets `placement_status='post_launch'` and `placement_reason`; leaves `arc_version` untouched; the goal is exempt from `DECISION_GOAL_UNPLACED` (run `roadmap_drift` before and after); empty reason raises; unknown goal raises; wrong role refused; a Companion-originated call (`SYNLYNK_COMPANION=1`) is refused; exactly one `flow_control_events` row is written with item `roadmap`, kind `place_post_launch` and `detail` JSON containing `goal_id`, `reason`, `role`, `previous_placement_status`; a monkeypatched audit failure rolls back the placement and propagates.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_goal_place_post_launch.py`; expect failure.
- [ ] **Step 3: Implement** `cmd_goal_place_post_launch(goal_id, reason, role="pm") -> int` with the same authority check, the Companion refusal, one transaction, and `record_event_in(conn, "roadmap", "place_post_launch", {"goal_id": goal_id, "reason": reason, "role": role, "previous_placement_status": prev})`.
- [ ] **Step 4: Run** the test file; expect pass.
- [ ] **Step 5: Commit** `feat: goal place --post-launch (gh:#6127)`.

### Task 3: CLI wiring, help and docs

**Files:**
- Modify: `synlynk/cli.py` (`roadmap drop` subparser near line 2000, handler near line 3918; `goal place` subparser under `goal_sub` near line 668, handler near line 4261)
- Modify: `COMMAND_TAXONOMY` and the generated commands block if a new top-level command is introduced (none expected; both are subcommands)
- Test: `tests/test_cli_roadmap_drop.py`

- [ ] **Step 1: Write failing CLI tests**: `roadmap drop --arc v --reason r --dry-run` exits 0 and mutates nothing; missing `--reason` exits non-zero; `goal place --post-launch G --reason r` exits 0; both commands exit non-zero for role `dev` (role-token path) and for `SYNLYNK_COMPANION=1`; for EACH of the two commands separately, a `pm` role-token call succeeds and an `architect` role-token call succeeds (four passing cases in total).
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_cli_roadmap_drop.py`; expect failure.
- [ ] **Step 3: Implement** the two subparsers (`roadmap drop`: `--arc`, `--reason` required, `--dry-run`; `goal place`: positional `goal_id`, `--post-launch` flag, `--reason` required) and their handlers.
- [ ] **Step 4: Run** `python3 -m pytest -q tests/test_cli_roadmap_drop.py tests/test_roadmap_commands.py tests/test_roadmap_drift.py`; expect pass. Then run `python3 bin/synlynk.py release --check-docs` and fix any commands-block drift.
- [ ] **Step 5: Commit** `feat: wire roadmap drop and goal place CLI (gh:#6127)`.

### Task 4: First use (PM action, not a dispatch)

After Tasks 0-3 merge (the owner approved the spec on 2026-12-24), under gh:#6114. The arc versions are the literal `arc_version` values in `goals`: `arc-22` (3 goals), `arc-24` (1 goal) and `v0.15.0` (3 goals). First read the owner's recorded reason for each of the three drops and for the `goal-20bb3987` post-launch placement from the #6114 comments and decision records. If any of the four has no recorded reason, ask the owner for it before running that command. Then, as role pm, with each reason stored in a quoted shell variable:

```bash
export SYNLYNK_GH_ROLE=pm
REASON_ARC22="<owner reason for arc-22, gh:#6114>"
REASON_ARC24="<owner reason for arc-24, gh:#6114>"
REASON_V0150="<owner reason for v0.15.0, gh:#6114>"
REASON_GOAL20="<owner reason for goal-20bb3987, gh:#6114>"

python3 bin/synlynk.py roadmap drop --arc arc-22 --reason "$REASON_ARC22" --dry-run
python3 bin/synlynk.py roadmap drop --arc arc-22 --reason "$REASON_ARC22"
python3 bin/synlynk.py roadmap drop --arc arc-24 --reason "$REASON_ARC24" --dry-run
python3 bin/synlynk.py roadmap drop --arc arc-24 --reason "$REASON_ARC24"
python3 bin/synlynk.py roadmap drop --arc v0.15.0 --reason "$REASON_V0150" --dry-run
python3 bin/synlynk.py roadmap drop --arc v0.15.0 --reason "$REASON_V0150"
python3 bin/synlynk.py goal place goal-20bb3987 --post-launch --reason "$REASON_GOAL20"
```

Then re-run `synlynk roadmap check`, post the result, and close only after the owner's tick.

## Self-review

- Spec section 4.1 (drop, absolute guard before the transaction): Task 1. Section 4.2: Task 2. Section 4.3 (restore via `roadmap add`): Task 1 test (h). Section 5 (authority): Tasks 1 and 2 tests. Section 8 (event log, in-transaction audit): Tasks 0, 1 and 2. Section 9: Task 4.
- No placeholders; names are consistent across tasks (`cmd_roadmap_drop`, `cmd_goal_place_post_launch`, `record_event`).
