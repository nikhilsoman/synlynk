"""Characterization tests for synlynk.roadmap_migration (no behavior change guard)."""

import sqlite3

from synlynk.roadmap_migration import backfill_cost_entries_goals


def _connect():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


def _schema(conn, phase_table="roadmap_phases_legacy"):
    conn.executescript(
        f"""
    CREATE TABLE goals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        goal_id TEXT NOT NULL UNIQUE,
        arc_version TEXT,
        phase_title TEXT
    );
    CREATE TABLE {phase_table} (
        id INTEGER PRIMARY KEY,
        arc_version TEXT,
        phase_title TEXT
    );
    CREATE TABLE cost_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        phase_id INTEGER
    );
    """
    )


def test_no_phase_table_returns_empty_report():
    conn = _connect()
    conn.execute("CREATE TABLE goals (id INTEGER PRIMARY KEY)")
    conn.execute("CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, phase_id INTEGER)")
    assert backfill_cost_entries_goals(conn) == {"migrated_count": 0, "ambiguous_phases": []}
    conn.close()


def test_prefers_legacy_table_over_roadmap_phases():
    conn = _connect()
    _schema(conn, "roadmap_phases_legacy")
    conn.execute(
        "CREATE TABLE roadmap_phases (id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT)"
    )
    conn.execute(
        "INSERT INTO roadmap_phases_legacy (id, arc_version, phase_title) VALUES (1, 'v1', 'A')"
    )
    conn.execute("INSERT INTO roadmap_phases (id, arc_version, phase_title) VALUES (9, 'vX', 'Other')")
    conn.execute("INSERT INTO goals (id, goal_id, arc_version, phase_title) VALUES (7, 'g', 'v1', 'A')")
    conn.execute("INSERT INTO cost_entries (id, phase_id) VALUES (1, 1)")
    report = backfill_cost_entries_goals(conn)
    assert report["migrated_count"] == 1
    assert conn.execute("SELECT phase_id FROM cost_entries WHERE id = 1").fetchone()[0] == 7
    conn.close()


def test_falls_back_to_roadmap_phases_table():
    conn = _connect()
    _schema(conn, "roadmap_phases")
    conn.execute("INSERT INTO roadmap_phases (id, arc_version, phase_title) VALUES (3, 'v2', 'B')")
    conn.execute("INSERT INTO goals (id, goal_id, arc_version, phase_title) VALUES (8, 'g', 'v2', 'B')")
    conn.execute("INSERT INTO cost_entries (id, phase_id) VALUES (1, 3)")
    report = backfill_cost_entries_goals(conn)
    assert report["migrated_count"] == 1
    assert conn.execute("SELECT phase_id FROM cost_entries WHERE id = 1").fetchone()[0] == 8
    conn.close()


def test_unmatched_phase_is_skipped():
    conn = _connect()
    _schema(conn)
    conn.execute("INSERT INTO roadmap_phases_legacy (id, arc_version, phase_title) VALUES (1, 'v1', 'Nope')")
    conn.execute("INSERT INTO goals (id, goal_id, arc_version, phase_title) VALUES (5, 'g', 'v1', 'Other')")
    conn.execute("INSERT INTO cost_entries (id, phase_id) VALUES (1, 1)")
    report = backfill_cost_entries_goals(conn)
    assert report == {"migrated_count": 0, "ambiguous_phases": []}
    assert conn.execute("SELECT phase_id FROM cost_entries WHERE id = 1").fetchone()[0] == 1
    conn.close()


def test_ambiguous_selects_lowest_goal_id():
    conn = _connect()
    _schema(conn)
    conn.execute("INSERT INTO roadmap_phases_legacy (id, arc_version, phase_title) VALUES (2, 'v1', 'A')")
    conn.execute("INSERT INTO goals (id, goal_id, arc_version, phase_title) VALUES (21, 'g2', 'v1', 'A')")
    conn.execute("INSERT INTO goals (id, goal_id, arc_version, phase_title) VALUES (20, 'g1', 'v1', 'A')")
    conn.execute("INSERT INTO cost_entries (id, phase_id) VALUES (1, 2)")
    conn.execute("INSERT INTO cost_entries (id, phase_id) VALUES (2, 2)")
    report = backfill_cost_entries_goals(conn)
    assert report["migrated_count"] == 2
    assert len(report["ambiguous_phases"]) == 1
    ambig = report["ambiguous_phases"][0]
    assert ambig == {
        "legacy_phase_id": 2,
        "arc_version": "v1",
        "phase_title": "A",
        "selected_goal_id": 20,
        "candidate_goal_ids": [20, 21],
    }
    rows = conn.execute("SELECT phase_id FROM cost_entries ORDER BY id").fetchall()
    assert [r[0] for r in rows] == [20, 20]
    conn.close()
