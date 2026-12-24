# Roadmap drop and goal post-launch placement

**Date:** 2026-12-24
**Status:** proposed (assigned to nikhilsoman). Not approved; no implementation authorized.
**Parent:** gh:#6127 (found while triaging gh:#6114)
**Related:** `synlynk/roadmap_drift.py`, `cmd_roadmap_add` / `cmd_roadmap_update` in `synlynk/db.py`, `cmd_governs_reconcile_unplaced` in `synlynk/governs_cli.py`

## 1. Problem

Triage of the roadmap drift findings (gh:#6114) produced owner decisions to drop three arcs
(arc-22 Fly Dev Boost, arc-24, v0.15.0) and to place goal-20bb3987 as `post_launch`. No
supported command does either:

- `synlynk roadmap` has `add`, `update`, `reassign`, `render`, `check`. None removes an arc.
- `goal update --status` accepts only `active`, `done`, `superseded`.
- `post_launch` has no CLI setter.
- `governs reconcile-unplaced` sets `placement_status='unplaced'` for every done or
  superseded goal. It is workspace-wide, so it is too broad for a single drop.

Hand-editing the canonical `state.db` is not acceptable (no audit, no reversal).

## 2. Key fact: an arc is a view, not a record

`roadmap_arcs` is a SQL view over `goals`. It groups by `arc_version` and keeps only rows with
`placement_status='placed'`. There is no arc row to delete. An arc leaves the roadmap only when
its goals' placement changes. The drift gate (`ARC_NO_DECISION`) is computed from the same view,
so an arc whose goals are unplaced stops being reported.

## 3. Owner decisions this spec implements (gh:#6114, gh:#6127)

- **D1:** `roadmap drop` sets `placement_status='unplaced'` on the arc's goals. It keeps
  `arc_version`, status, stories and decisions. It does not change goal status.
- **D2:** the change is audit-logged (existing event log) with a required reason and is reversible by re-placing.
- **D3:** wait for these commands rather than editing `state.db` directly.

## 4. Commands

### 4.1 `synlynk roadmap drop --arc <version> --reason <text> [--dry-run]`

1. Resolve goals where `arc_version = <version>` and `placement_status = 'placed'`. Refuse with a
   clear error if none match (already dropped or unknown version).
2. Print the goals that would change (id, outcome, status). `--dry-run` stops here.
3. In one transaction: set `placement_status='unplaced'`, `placement_reason=<text>` on those goals
   and append one audit row (arc, goal ids, reason, actor role, timestamp).
4. Guard (runs before step 3, outside the transaction): if any goal has status `active` with
   in-progress stories, refuse and list the story ids. A refused drop mutates no goal and writes
   no audit row. There is no override path: the guard is absolute (owner decision, section 8).

### 4.2 `synlynk goal place --post-launch <goal_id> --reason <text>`

Sets `placement_status='post_launch'` (already exempt in `roadmap_drift.py`) and
`placement_reason`. Audit-logged the same way. It does not touch `arc_version`.

### 4.3 Restore

`synlynk roadmap add` on the same arc and goal already re-places a goal. This spec adds a
regression test proving a dropped arc can be restored that way. No new restore command.

## 5. Authority

Both commands are mutating roadmap operations. They require role `pm` or `architect` through the
existing role-token gates and refuse a Companion-originated call. They are not available to a
dispatched dev role.

## 6. Tests

- Drop moves the arc out of `roadmap_arcs` and clears its `ARC_NO_DECISION` finding.
- Drop leaves `arc_version`, goal status, stories and decisions unchanged.
- Dry-run changes nothing. Unknown or already-dropped arc errors.
- Active goal with in-progress stories is refused, and the refusal changes no goal and writes no audit row.
- `--reason` is required; an audit row is written.
- Wrong role is refused. A Companion-originated call (`synlynk.companion.is_companion_enabled()` true) is refused.
- `goal place --post-launch` makes the goal exempt from `DECISION_GOAL_UNPLACED`.
- Restore through `roadmap add` brings the arc back.

## 7. Out of scope

- Bulk drop, or changing `reconcile-unplaced`.
- A `historical` status setter (separate decision if wanted).
- Rendering dropped arcs in `roadmap.md` (they simply do not appear).

## 8. Resolved questions (owner, 2026-12-24, gh:#6127)

1. **Audit row:** written to the existing event log (`flow_control.record_event`, item `roadmap`,
   kinds `drop` and `place_post_launch`). No new table and no migration.
2. **Override flag:** none exists. The live-story guard is absolute; finish or reassign the
   stories first.

## 9. First use

After the code ships: drop arc-22, arc-24 and v0.15.0, and place goal-20bb3987 as `post_launch`,
all under gh:#6114, then re-run `synlynk roadmap check`.
