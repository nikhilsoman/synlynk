"""Roadmap migration and foreign-key backfill mechanics.

Retargets cost_entries.phase_id/epic_id to goals.id per
docs/superpowers/specs/2026-11-13-fully-derived-roadmap-approach-c-design.md.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from synlynk.db import repoint_cost_entries_phase_id

_PHASE_TABLE_CANDIDATES: Tuple[str, ...] = ("roadmap_phases_legacy", "roadmap_phases")


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT type FROM sqlite_master WHERE name = ?", (name,)
    ).fetchone()
    return bool(row and row[0] == "table")


def _find_existing_table(
    conn: sqlite3.Connection, candidates: Sequence[str]
) -> Optional[str]:
    """Return the first candidate that exists as a table, else None."""
    for candidate in candidates:
        if _table_exists(conn, candidate):
            return candidate
    return None


def _matching_goal_ids(
    conn: sqlite3.Connection, arc: Any, title: Any
) -> List[int]:
    rows = conn.execute(
        "SELECT id FROM goals WHERE arc_version = ? AND phase_title = ? ORDER BY id ASC",
        (arc, title),
    ).fetchall()
    return [r[0] for r in rows]


def _resolve_phase_mapping(
    conn: sqlite3.Connection, legacy_phases: Sequence[Sequence[Any]]
) -> Tuple[Dict[int, int], List[Dict[str, Any]]]:
    """Map legacy phase id -> lowest matching goal id, collecting ambiguities."""
    phase_to_goal_map: Dict[int, int] = {}
    ambiguous_phases: List[Dict[str, Any]] = []
    for p_id, arc, title in legacy_phases:
        goal_ids = _matching_goal_ids(conn, arc, title)
        if not goal_ids:
            continue
        phase_to_goal_map[p_id] = goal_ids[0]
        if len(goal_ids) > 1:
            ambiguous_phases.append(
                {
                    "legacy_phase_id": p_id,
                    "arc_version": arc,
                    "phase_title": title,
                    "selected_goal_id": goal_ids[0],
                    "candidate_goal_ids": goal_ids,
                }
            )
    return phase_to_goal_map, ambiguous_phases


def _repoint_phases(
    conn: sqlite3.Connection, phase_to_goal_map: Dict[int, int]
) -> int:
    migrated_count = 0
    for old_pid, new_gid in phase_to_goal_map.items():
        migrated_count += repoint_cost_entries_phase_id(conn, old_pid, new_gid)
    return migrated_count


def backfill_cost_entries_goals(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Backfill cost_entries.phase_id from legacy phase IDs to corresponding goals.id.

    Returns:
        Dict with keys:
          - migrated_count: int
          - ambiguous_phases: List[Dict[str, Any]]
    """
    phase_table = _find_existing_table(conn, _PHASE_TABLE_CANDIDATES)
    if not phase_table:
        return {"migrated_count": 0, "ambiguous_phases": []}

    legacy_phases = conn.execute(
        f"SELECT id, arc_version, phase_title FROM {phase_table}"
    ).fetchall()

    phase_to_goal_map, ambiguous_phases = _resolve_phase_mapping(conn, legacy_phases)
    migrated_count = _repoint_phases(conn, phase_to_goal_map)

    conn.commit()

    return {
        "migrated_count": migrated_count,
        "ambiguous_phases": ambiguous_phases,
    }
