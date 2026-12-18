import sqlite3

from synlynk.db import _migrate_db
from synlynk import governs_cli


def _connection(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "state.db"))
    _migrate_db(conn)
    return conn


def _seed_goal(conn, goal_id, kind, story_count):
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, kind) "
        "VALUES (?, ?, ?, 'active', ?)",
        (goal_id, goal_id, "measurable criterion", kind),
    )
    conn.executemany(
        "INSERT INTO stories (story_id, title, goal_id, status) VALUES (?, ?, ?, 'open')",
        [(f"{goal_id}-story-{index}", "Work", goal_id) for index in range(story_count)],
    )


def test_detect_goal_bucket_drift_flags_goals_over_ceiling(tmp_path):
    conn = _connection(tmp_path)
    _seed_goal(conn, "goal-drift", "feature", 31)
    _seed_goal(conn, "goal-at-limit", "feature", 30)
    _seed_goal(conn, "goal-loop", "loop", 31)

    assert hasattr(governs_cli, "detect_goal_bucket_drift")
    findings = governs_cli.detect_goal_bucket_drift(conn, ceiling=30)
    report = governs_cli.cmd_governs_audit(conn=conn)

    assert findings == [{"goal_id": "goal-drift", "count": 31}]
    assert report["goal_bucket_drift"] == findings
    assert report["warnings"] == [
        "WARN GOAL_BUCKET_DRIFT goal-drift has 31 active stories (ceiling: 30)"
    ]


def test_doctor_emits_goal_bucket_drift_warning(tmp_path, capsys):
    from synlynk import doctor

    conn = _connection(tmp_path)
    _seed_goal(conn, "goal-drift", "feature", 31)

    assert hasattr(doctor, "emit_goal_bucket_drift_warnings")
    doctor.emit_goal_bucket_drift_warnings(conn, ceiling=30)

    assert "WARN GOAL_BUCKET_DRIFT goal-drift has 31 active stories" in capsys.readouterr().out


def test_story_create_override_plumbs_allow_terminal(monkeypatch):
    from synlynk import cli

    captured = {}
    monkeypatch.setattr("synlynk.cmd_story_create", lambda *a, **kw: captured.update(kw) or "story-1")
    cli.main(["story", "create", "--title", "Test override", "--override"])
    assert captured["allow_terminal"] is True

    captured.clear()
    cli.main(["story", "create", "--title", "Test no override"])
    assert captured["allow_terminal"] is False
