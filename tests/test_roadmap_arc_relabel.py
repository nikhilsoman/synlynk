import sqlite3


def _goals_db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, goal_id TEXT, outcome TEXT, "
        "arc_version TEXT, placement_status TEXT)"
    )
    return conn


def test_m0043_relabels_arcs_and_preserves_release_anchor():
    from synlynk.migrations.m0043_roadmap_arc_relabel import _up

    conn = _goals_db()
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES (?, ?, ?, 'placed')",
        [("goal-1", "first", "0.26.9"), ("goal-2", "second", "0.40.0"), ("goal-3", "third", "0.33.0")],
    )
    _up(conn)

    rows = conn.execute(
        "SELECT goal_id, arc_version, arc_release_anchor FROM goals ORDER BY goal_id"
    ).fetchall()
    assert rows == [
        ("goal-1", "arc-1", "0.26.9"),
        ("goal-2", "arc-3", "0.40.0"),
        ("goal-3", "arc-2", "0.33.0"),
    ]


def test_m0043_is_idempotent_and_skips_unplaced_null_arcs():
    from synlynk.migrations.m0043_roadmap_arc_relabel import _up

    conn = _goals_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES ('goal-1', 'x', '0.26.9', 'placed')"
    )
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES ('goal-2', 'y', NULL, 'unplaced')"
    )
    _up(conn)
    _up(conn)

    assert conn.execute(
        "SELECT arc_version, arc_release_anchor FROM goals WHERE goal_id='goal-1'"
    ).fetchone() == ("arc-1", "0.26.9")
    assert conn.execute(
        "SELECT arc_version, arc_release_anchor FROM goals WHERE goal_id='goal-2'"
    ).fetchone() == (None, None)
