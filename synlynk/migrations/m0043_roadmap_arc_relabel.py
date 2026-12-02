"""Migration 43: relabel roadmap arcs and preserve their release targets."""

import sqlite3

from synlynk.migrations import Migration


def _parse_semver_sort_key(value):
    """Sort key for an arc label. Every unparseable (non-semver) label collapses
    to (0,), so multiple legacy labels relabel in stable-sort order among
    themselves — deterministic per run, but not semantically ordered."""
    if not value:
        return (0,)
    clean = value.lstrip("v").strip().split("-")[0]
    parts = [int(part) for part in clean.split(".") if part.isdigit()]
    return tuple(parts) if parts else (0,)


def _up(conn: sqlite3.Connection) -> None:
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)").fetchall()}
    if not goal_cols:
        return

    if "arc_release_anchor" not in goal_cols:
        conn.execute("ALTER TABLE goals ADD COLUMN arc_release_anchor TEXT")

    conn.execute(
        "UPDATE goals SET arc_release_anchor = arc_version "
        "WHERE arc_version IS NOT NULL AND arc_release_anchor IS NULL"
    )

    distinct_versions = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT arc_version FROM goals WHERE arc_version IS NOT NULL"
        ).fetchall()
        if not row[0].startswith("arc-")
    ]
    distinct_versions.sort(key=_parse_semver_sort_key)

    # Derive the next index from MAX(N), not COUNT(*): existing arc-N labels can
    # have gaps (arc-1, arc-3) and a count-based index would collide with one.
    existing_indexes = []
    for row in conn.execute(
        "SELECT DISTINCT arc_version FROM goals WHERE arc_version LIKE 'arc-%'"
    ).fetchall():
        suffix = (row[0] or "").split("arc-", 1)[-1]
        if suffix.isdigit():
            existing_indexes.append(int(suffix))
    next_index = (max(existing_indexes) + 1) if existing_indexes else 1

    for old_version in distinct_versions:
        conn.execute(
            "UPDATE goals SET arc_version = ? WHERE arc_version = ?",
            (f"arc-{next_index}", old_version),
        )
        next_index += 1

    conn.commit()


MIGRATION = Migration(version=43, name="roadmap_arc_relabel", up=_up)
