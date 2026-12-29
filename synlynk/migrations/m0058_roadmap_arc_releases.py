"""Migration 58: durable roadmap arc shipped state (gh:#6304 option A).

`roadmap_arcs` is a view derived from placed goals, so an arc whose goals
all shipped under it — or were moved out before closeout — has no row for
release closeout to mark. This table records what closeout wrote so the
view can keep reporting the arc as shipped after its goals move on.
"""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS roadmap_arc_releases (
            arc_version    TEXT PRIMARY KEY,
            release_version TEXT NOT NULL,
            title          TEXT,
            shipped_at     TEXT NOT NULL DEFAULT (datetime('now'))
        )"""
    )


MIGRATION = Migration(version=58, name="roadmap_arc_releases", up=_up)
