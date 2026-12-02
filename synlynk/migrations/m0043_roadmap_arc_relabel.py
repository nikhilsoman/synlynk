"""Migration 43: separate roadmap arc labels from release-version anchors."""
import sqlite3
from synlynk.migrations import Migration

def _parse_semver_sort_key(value):
    if not value:
        return (0,)
    clean = value.lstrip("v").strip().split("-")[0]
    parts = [int(part) for part in clean.split(".") if part.isdigit()]
    return tuple(parts) if parts else (0,)

def _up(conn: sqlite3.Connection) -> None:
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    if not goal_cols:
        return
    if "arc_release_anchor" not in goal_cols:
        conn.execute("ALTER TABLE goals ADD COLUMN arc_release_anchor TEXT")
    conn.execute("UPDATE goals SET arc_release_anchor=arc_version WHERE arc_version IS NOT NULL AND arc_release_anchor IS NULL")
    versions = [row[0] for row in conn.execute("SELECT DISTINCT arc_version FROM goals WHERE arc_version IS NOT NULL") if not row[0].startswith("arc-")]
    versions.sort(key=_parse_semver_sort_key)
    existing = conn.execute("SELECT COUNT(DISTINCT arc_version) FROM goals WHERE arc_version LIKE 'arc-%'").fetchone()[0]
    for index, old_version in enumerate(versions, start=existing + 1):
        conn.execute("UPDATE goals SET arc_version=? WHERE arc_version=?", (f"arc-{index}", old_version))
    conn.commit()

MIGRATION = Migration(version=43, name="roadmap_arc_relabel", up=_up)
