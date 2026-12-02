"""Migration 43: decouple roadmap arc labels from package versions."""

import sqlite3

from synlynk.migrations import Migration


def _parse_semver_sort_key(value: str) -> tuple[int, ...]:
    clean = value.lstrip("v").strip().split("-", 1)[0]
    parts = [int(part) for part in clean.split(".") if part.isdigit()]
    return tuple(parts) or (0,)


def _up(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    if not columns:
        return
    if "arc_release_anchor" not in columns:
        conn.execute("ALTER TABLE goals ADD COLUMN arc_release_anchor TEXT")

    conn.execute(
        "UPDATE goals SET arc_release_anchor = arc_version "
        "WHERE arc_version IS NOT NULL AND arc_release_anchor IS NULL"
    )
    versions = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT arc_version FROM goals "
            "WHERE arc_version IS NOT NULL AND arc_version NOT LIKE 'arc-%'"
        )
    ]
    versions.sort(key=_parse_semver_sort_key)
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT arc_version FROM goals WHERE arc_version LIKE 'arc-%'"
        )
    }
    next_index = len(existing) + 1
    for version in versions:
        conn.execute(
            "UPDATE goals SET arc_version = ? WHERE arc_version = ?",
            (f"arc-{next_index}", version),
        )
        next_index += 1
    conn.commit()


MIGRATION = Migration(version=43, name="roadmap_arc_relabel", up=_up)
