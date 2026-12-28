"""Tests for governed roadmap phase update and reassignment (gh:#2535)."""

from __future__ import annotations

import pytest


def test_cmd_roadmap_update_by_phase_id(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    regenerated = []
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: regenerated.append(True))
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status, priority, notes) "
            "VALUES ('v0.25.6', 'Phase 1', 'planned', 'P1', 'initial notes')"
        )
        conn.commit()
        phase_id = conn.execute("SELECT id FROM roadmap_phases WHERE phase_title='Phase 1'").fetchone()[0]
    finally:
        conn.close()

    db.cmd_roadmap_update(
        phase_id=phase_id,
        status="in_progress",
        priority="P0",
        notes="updated notes",
    )

    conn = synlynk._get_db()
    try:
        row = conn.execute("SELECT status, priority, notes FROM roadmap_phases WHERE id=?", (phase_id,)).fetchone()
        assert row == ("in_progress", "P0", "updated notes")
    finally:
        conn.close()

    assert regenerated == [True]


def test_cmd_roadmap_update_by_arc_and_title(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status) VALUES ('v0.25.6', 'Old Title', 'planned')"
        )
        conn.commit()
    finally:
        conn.close()

    db.cmd_roadmap_update(
        arc="v0.25.6",
        phase_title="Old Title",
        title="New Title",
        status="done",
    )

    conn = synlynk._get_db()
    try:
        row = conn.execute("SELECT phase_title, status FROM roadmap_phases WHERE arc_version='v0.25.6'").fetchone()
        assert row == ("New Title", "done")
    finally:
        conn.close()


def test_cmd_roadmap_update_sets_arc_release_anchor_and_preserves_goal_link(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr(
        "synlynk.policy.check_authority",
        lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"),
    )

    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO roadmap_arcs (goal_id, version, title, status, release_anchor) "
            "VALUES ('goal-release', 'arc-7', 'Release framework', 'planned', '0.41.0')"
        )
        conn.commit()
    finally:
        conn.close()

    db.cmd_roadmap_update(arc="arc-7", release_anchor="0.42.0")

    conn = synlynk._get_db()
    try:
        row = conn.execute(
            "SELECT goal_id, version, release_anchor FROM roadmap_arcs WHERE version='arc-7'"
        ).fetchone()
        assert row == ("goal-release", "arc-7", "0.42.0")
    finally:
        conn.close()


def test_cmd_roadmap_reassign_to_new_arc(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    regenerated = []
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: regenerated.append(True))
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.26.0', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status) VALUES ('v0.25.6', 'Defer Me', 'planned')"
        )
        conn.commit()
        phase_id = conn.execute("SELECT id FROM roadmap_phases WHERE phase_title='Defer Me'").fetchone()[0]
    finally:
        conn.close()

    db.cmd_roadmap_update(
        phase_id=phase_id,
        target_arc="v0.26.0",
        status="deferred",
        notes="Deferred to next release",
    )

    conn = synlynk._get_db()
    try:
        row = conn.execute("SELECT arc_version, status, notes FROM roadmap_phases WHERE id=?", (phase_id,)).fetchone()
        assert row == ("v0.26.0", "deferred", "Deferred to next release")
    finally:
        conn.close()

    assert regenerated == [True]


def test_cmd_roadmap_reassign_to_nonexistent_arc_fails(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status) VALUES ('v0.25.6', 'Stay Here', 'planned')"
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError, match="Target arc version 'v9.9.9' does not exist"):
        db.cmd_roadmap_update(
            arc="v0.25.6",
            phase_title="Stay Here",
            target_arc="v9.9.9",
        )


def test_cmd_roadmap_update_policy_rejected(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "synlynk.policy.check_authority",
        lambda *a, **kw: AuthorityResult(allowed=False, reason="role unauthorized"),
    )

    with pytest.raises(RuntimeError, match="Roadmap edit refused"):
        db.cmd_roadmap_update(
            phase_id=1,
            status="done",
            role="guest",
        )


def test_cmd_roadmap_update_invalid_status_fails(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status) VALUES ('v0.25.6', 'Phase X', 'planned')"
        )
        conn.commit()
        phase_id = conn.execute("SELECT id FROM roadmap_phases WHERE phase_title='Phase X'").fetchone()[0]
    finally:
        conn.close()

    with pytest.raises(ValueError, match="Invalid phase status: 'bogus'"):
        db.cmd_roadmap_update(
            phase_id=phase_id,
            status="bogus",
        )


def test_cmd_roadmap_add_keeps_multiple_goals_in_one_arc(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult
    from synlynk.roadmap_drift import find_roadmap_drift

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.executemany(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) "
            "VALUES (?, ?, 'criterion', 'active', ?, 'placed')",
            [("goal-one", "First goal", "arc-shared"), ("goal-two", "Second goal", "arc-shared")],
        )
        conn.executemany(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES (?, ?, '2026-12-19', 'pm', 'approved', '', '', '', ?)",
            [("decision-one", "First", "goal-one"), ("decision-two", "Second", "goal-two")],
        )
        conn.execute(
            "INSERT INTO roadmap_arcs (version, title, status, goal_id) VALUES ('arc-shared', 'Shared arc', 'planned', 'goal-one')"
        )
        conn.commit()
    finally:
        conn.close()

    db.cmd_roadmap_add(version="arc-shared", goal_id="goal-two", role="pm")

    conn = synlynk._get_db()
    try:
        goals = conn.execute(
            "SELECT goal_id, arc_version, placement_status FROM goals WHERE arc_version='arc-shared' ORDER BY goal_id"
        ).fetchall()
        arc = conn.execute(
            "SELECT version, goal_id FROM roadmap_arcs WHERE version='arc-shared'"
        ).fetchone()
        assert goals == [
            ("goal-one", "arc-shared", "placed"),
            ("goal-two", "arc-shared", "placed"),
        ]
        assert arc == ("arc-shared", "goal-one")
        # The drift checker scans specs relative to the working directory.
        # Keep checkout specs out of this temporary database check.
        monkeypatch.chdir(tmp_path)
        assert [f for f in find_roadmap_drift(conn) if f['kind'] == 'DECISION_GOAL_UNPLACED'] == []
    finally:
        conn.close()


def test_cmd_roadmap_add_places_existing_goal_without_duplicate(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult
    from synlynk.roadmap_drift import find_roadmap_drift

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))
    monkeypatch.chdir(tmp_path)

    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, placement_status) "
            "VALUES ('goal-place', 'Outcome', 'Criterion', 'unresolved')"
        )
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES ('decision-place', 'Topic', '2026-12-22', 'pm', 'approved', '', '', '', 'goal-place')"
        )
        conn.execute(
            "INSERT INTO roadmap_arcs (version, status) VALUES ('arc-place', 'planned')"
        )
        conn.commit()
    finally:
        conn.close()

    db.cmd_roadmap_add(version="arc-place", phase_title="Phase 1", goal_id="goal-place", role="pm")

    conn = synlynk._get_db()
    try:
        goal = conn.execute(
            "SELECT arc_version, phase_title, placement_status FROM goals WHERE goal_id='goal-place'"
        ).fetchone()
        assert goal == ("arc-place", "Phase 1", "placed")
        assert conn.execute("SELECT COUNT(*) FROM goals WHERE goal_id='goal-place'").fetchone()[0] == 1
        assert [f for f in find_roadmap_drift(conn) if f['kind'] == 'DECISION_GOAL_UNPLACED'] == []
    finally:
        conn.close()


def test_cmd_roadmap_add_rejects_unknown_goal_when_placing(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('arc-place', 'planned')")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError, match="No goal found with goal_id='missing-goal'"):
        db.cmd_roadmap_add(version="arc-place", phase_title="Phase 1", goal_id="missing-goal", role="pm")


def test_cmd_roadmap_update_missing_identifier(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.policy import AuthorityResult

    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    with pytest.raises(ValueError, match="Must specify either --phase-id or both --arc and --phase-title"):
        db.cmd_roadmap_update(status="done")


def test_cmd_roadmap_cli_dispatch(tmp_path, monkeypatch):
    import synlynk
    import synlynk.cli as cli
    from synlynk.policy import AuthorityResult

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr("synlynk.db._generate_roadmap_md", lambda: None)
    monkeypatch.setattr("synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.25.6', 'planned')")
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v0.26.0', 'planned')")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status) VALUES ('v0.25.6', 'CLI Phase', 'planned')"
        )
        conn.commit()
        phase_id = conn.execute("SELECT id FROM roadmap_phases WHERE phase_title='CLI Phase'").fetchone()[0]
    finally:
        conn.close()

    parser = cli.build_parser()
    args = parser.parse_args([
        "roadmap", "reassign",
        "--phase-id", str(phase_id),
        "--target-arc", "v0.26.0",
        "--status", "deferred",
    ])
    assert args.roadmap_action == "reassign"
    assert args.target_arc == "v0.26.0"
    assert args.status == "deferred"

    assert cli.main([
        "roadmap", "reassign", "--phase-id", str(phase_id),
        "--target-arc", "v0.26.0", "--status", "deferred",
    ]) == 0
    conn = synlynk._get_db()
    try:
        assert conn.execute(
            "SELECT arc_version, status FROM roadmap_phases WHERE id=?", (phase_id,)
        ).fetchone() == ("v0.26.0", "deferred")
    finally:
        conn.close()

    add_args = parser.parse_args([
        "roadmap", "add", "--version", "arc-7", "--release-anchor", "0.41.0",
    ])
    assert add_args.release_anchor == "0.41.0"

    update_args = parser.parse_args([
        "roadmap", "update", "--arc", "arc-7", "--release-anchor", "0.42.0",
    ])
    assert update_args.release_anchor == "0.42.0"
