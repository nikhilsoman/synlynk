"""gh:#6304 option A: arc shipped state survives goals moving (roadmap_arcs is a view)."""

import pytest


def test_closeout_records_shipped_surviving_goal_move(project_dir, monkeypatch):
    import synlynk.release_publish as rp

    monkeypatch.setattr(rp, "_try_sync_arc_by_version", lambda *a: None)
    conn = rp._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) VALUES "
        "('g-1', 'Arc One', 'c', 'shipped', 'arc-9', 'v9.9.9', 'placed')"
    )
    conn.commit()
    conn.close()

    assert rp._mark_roadmap_arc_shipped("9.9.9") is True

    conn = rp._get_db()
    # All goals move out (the v0.41.6 scenario): arc row must survive via shipped state.
    conn.execute("UPDATE goals SET arc_version='arc-10' WHERE goal_id='g-1'")
    conn.commit()
    row = conn.execute(
        "SELECT status, computed_status FROM roadmap_arcs WHERE version='arc-9'"
    ).fetchone()
    conn.close()
    assert row is not None, "shipped arc vanished from roadmap_arcs view after goals moved"
    assert row == ("shipped", "shipped")


def test_closeout_view_no_match_still_records_release(project_dir, monkeypatch):
    import synlynk.release_publish as rp

    monkeypatch.setattr(rp, "_try_sync_arc_by_version", lambda *a: None)
    # No goals at all: the arc exists only as (absent from) the view.
    # Closeout must still record it and report success so the caller
    # never prints the misleading "No roadmap arc matched" line.
    assert rp._mark_roadmap_arc_shipped("v0.41.6") is True

    conn = rp._get_db()
    row = conn.execute(
        "SELECT status FROM roadmap_arcs WHERE version='v0.41.6'"
    ).fetchone()
    conn.close()
    assert row is not None and row[0] == "shipped"


def test_closeout_refuses_incomplete_and_writes_nothing(project_dir, monkeypatch):
    import synlynk.release_publish as rp

    monkeypatch.setattr(rp, "_try_sync_arc_by_version", lambda *a: None)
    conn = rp._get_db()
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) VALUES (?, ?, 'c', ?, 'arc-11', 'v1.1.1', 'placed')",
        [("g-a", "A", "active"), ("g-b", "B", "planned")],
    )
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="incomplete"):
        rp._mark_roadmap_arc_shipped("1.1.1")
    conn = rp._get_db()
    shipped = conn.execute(
        "SELECT COUNT(*) FROM roadmap_arc_releases WHERE arc_version='arc-11'"
    ).fetchone()[0]
    conn.close()
    assert shipped == 0
