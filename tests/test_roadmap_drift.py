from __future__ import annotations


def _fresh_db(tmp_path, monkeypatch):
    import synlynk

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    return synlynk._get_db()


def test_finds_decision_linked_to_unplaced_goal(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, placement_status) "
            "VALUES ('goal-unplaced-1', 'ship X', 'X ships', 'unplaced')"
        )
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES ('dec-test-1', 'topic', '2026-11-13', 'pm', 'approved', 'in', 'syn', 'text', 'goal-unplaced-1')"
        )
        conn.commit()

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    matches = [f for f in findings if f["kind"] == "DECISION_GOAL_UNPLACED"]
    assert len(matches) == 1
    assert matches[0]["decision_id"] == "dec-test-1"
    assert matches[0]["goal_id"] == "goal-unplaced-1"
    assert "goal-unplaced-1" in matches[0]["detail"]
    assert "unplaced" in matches[0]["detail"]


def test_decision_goal_placement_statuses(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        for goal_status, placement in (
            ("active", "placed"),
            ("active", "post_launch"),
            ("active", "unplaced"),
            ("active", "unresolved"),
            ("done", "unplaced"),
            ("historical", "unplaced"),
            ("shipped", "unplaced"),
            ("archived", "unplaced"),
            ("cancelled", "unplaced"),
        ):
            goal_id = f"goal-{goal_status}-{placement}"
            conn.execute(
                "INSERT INTO goals (goal_id, outcome, criterion, status, placement_status) "
                "VALUES (?, 'ship X', 'X ships', ?, ?)",
                (goal_id, goal_status, placement),
            )
            conn.execute(
                "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
                "VALUES (?, 'topic', '2026-11-13', 'pm', 'approved', 'in', 'syn', 'text', ?)",
                (f"dec-{goal_status}-{placement}", goal_id),
            )
        conn.commit()
        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert {f["goal_id"] for f in findings if f["kind"] == "DECISION_GOAL_UNPLACED"} == {
        "goal-active-unplaced", "goal-active-unresolved"
    }


def test_finds_arc_with_no_backing_decision(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, placement_status) "
            "VALUES ('goal-no-dec-1', 'ship Y', 'Y ships', 'placed')"
        )
        conn.execute(
            "INSERT INTO roadmap_arcs (version, goal_id) "
            "VALUES ('v9.9.0', 'goal-no-dec-1')"
        )
        conn.commit()

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    matches = [f for f in findings if f["kind"] == "ARC_NO_DECISION"]
    assert len(matches) == 1
    assert matches[0]["arc_version"] == "v9.9.0"
    assert matches[0]["goal_id"] == "goal-no-dec-1"


def test_shipped_arc_exempt_from_arc_no_decision(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO roadmap_arcs (version, goal_id, status) "
            "VALUES ('v9.9.0', 'goal-shipped-arc', 'shipped')"
        )
        conn.commit()

        assert conn.execute(
            "SELECT status FROM roadmap_arcs WHERE version='v9.9.0'"
        ).fetchone()[0] == "shipped"

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert [f for f in findings if f["kind"] == "ARC_NO_DECISION"] == []


def test_arc_with_done_goal_exempt_from_arc_no_decision(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        # The arc-level goal is done while a phase goal is still active, so
        # the arc's derived status is not 'shipped' -- the exemption has to
        # come from the claimed goal's own status.
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) "
            "VALUES ('goal-done-arc', 'ship Y', 'Y ships', 'done', 'v9.9.1', 'placed')"
        )
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, phase_title, placement_status) "
            "VALUES ('goal-active-phase', 'ship Y1', 'Y1 ships', 'active', 'v9.9.1', 'Phase 1', 'placed')"
        )
        conn.commit()

        arc_status, arc_goal_id = conn.execute(
            "SELECT status, goal_id FROM roadmap_arcs WHERE version='v9.9.1'"
        ).fetchone()
        assert arc_status != "shipped"
        assert arc_goal_id == "goal-done-arc"

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert [f for f in findings if f["kind"] == "ARC_NO_DECISION"] == []


def test_arc_with_historical_goal_exempt_from_arc_no_decision(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) "
            "VALUES ('goal-historical-arc', 'ship Z', 'Z ships', 'historical', 'v9.9.2', 'placed')"
        )
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, phase_title, placement_status) "
            "VALUES ('goal-active-phase-2', 'ship Z1', 'Z1 ships', 'active', 'v9.9.2', 'Phase 1', 'placed')"
        )
        conn.commit()

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert [f for f in findings if f["kind"] == "ARC_NO_DECISION"] == []


def test_arc_with_shipped_archived_cancelled_goal_exempt_from_arc_no_decision(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        for status in ("shipped", "archived", "cancelled"):
            goal_id = f"goal-{status}-arc"
            arc_version = f"v9.9.{status}"
            conn.execute(
                "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) "
                "VALUES (?, 'ship Z', 'Z ships', ?, ?, 'placed')",
                (goal_id, status, arc_version),
            )
            conn.execute(
                "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, phase_title, placement_status) "
                "VALUES (?, 'ship Z1', 'Z1 ships', 'active', ?, 'Phase 1', 'placed')",
                (f"goal-active-phase-{status}", arc_version),
            )
        conn.commit()

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert [f for f in findings if f["kind"] == "ARC_NO_DECISION"] == []


def test_planned_arc_with_active_goal_still_flagged(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import find_roadmap_drift

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO roadmap_arcs (version, goal_id, status) "
            "VALUES ('v9.9.3', 'goal-planned-arc', 'planned')"
        )
        conn.execute(
            "INSERT INTO roadmap_arcs (version, goal_id, status) "
            "VALUES ('v9.9.4', 'goal-active-arc', 'active')"
        )
        conn.commit()

        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    assert {f["goal_id"] for f in findings if f["kind"] == "ARC_NO_DECISION"} == {
        "goal-planned-arc",
        "goal-active-arc",
    }


def test_finds_decision_with_dangling_goal_id(tmp_path, monkeypatch):
    import sqlite3

    import synlynk
    from synlynk.roadmap_drift import find_roadmap_drift

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.close()

    raw = sqlite3.connect(str(db_path))
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES ('dec-dangling-1', 'topic', '2026-11-13', 'pm', 'approved', 'in', 'syn', 'text', 'goal-does-not-exist')"
        )
        raw.commit()
    finally:
        raw.close()

    conn = synlynk._get_db()
    try:
        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    matches = [f for f in findings if f["kind"] == "DECISION_GOAL_MISSING"]
    assert len(matches) == 1
    assert matches[0]["decision_id"] == "dec-dangling-1"
    assert matches[0]["goal_id"] == "goal-does-not-exist"


def test_classify_roadmap_drift_pass_when_empty():
    from synlynk.roadmap_drift import classify_roadmap_drift

    status, detail = classify_roadmap_drift([])
    assert status == "pass"
    assert "no roadmap drift" in detail


def test_classify_roadmap_drift_warn_when_findings_present():
    from synlynk.roadmap_drift import classify_roadmap_drift

    status, detail = classify_roadmap_drift(
        [
            {
                "kind": "DECISION_GOAL_UNPLACED",
                "decision_id": "dec-1",
                "goal_id": "goal-1",
                "detail": (
                    "decision dec-1 links goal goal-1, but that goal's "
                    "placement_status is 'unplaced'"
                ),
            }
        ]
    )
    assert status == "warn"
    assert "dec-1" in detail


def test_backlog_disposition_report_accounts_for_active_ungoverned_stories(tmp_path, monkeypatch):
    from synlynk.roadmap_drift import backlog_disposition_report

    conn = _fresh_db(tmp_path, monkeypatch)
    try:
        conn.execute(
            "INSERT INTO stories (story_id, title, status, goal_id, gh_issue) "
            "VALUES ('story-ungoverned', 'Needs a home', 'open', NULL, NULL)"
        )
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion) "
            "VALUES ('goal-1', 'Place governed work', 'Work is linked')"
        )
        conn.execute(
            "INSERT INTO stories (story_id, title, status, goal_id, gh_issue) "
            "VALUES ('story-governed', 'Already placed', 'open', 'goal-1', '42')"
        )
        conn.execute(
            "INSERT INTO stories (story_id, title, status, superseded_by) "
            "VALUES ('story-superseded', 'Old work', 'open', 'story-governed')"
        )
        conn.execute(
            "INSERT INTO stories (story_id, title, status) "
            "VALUES ('story-done', 'Finished', 'done')"
        )
        conn.commit()

        report = backlog_disposition_report(conn)
    finally:
        conn.close()

    assert [row["story_id"] for row in report] == ["story-superseded", "story-ungoverned"]
    assert report[0]["disposition"] == "superseded"
    assert report[0]["successor_id"] == "story-governed"
    assert report[1]["disposition"] == "needs_goal_and_issue"
