"""Tests for gh:#6343: _reconcile_terminal_jobs_json skips settled, old, and non-settleable records."""

import json
from datetime import datetime, timedelta


def _iso_hours_ago(hours: float) -> str:
    return (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")


def test_terminal_row_with_stale_record_triggers_zero_gh_calls(project_dir, monkeypatch):
    """Early skip: already-terminal rows that cannot settle never invoke verifier/gh."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    recent = _iso_hours_ago(2)
    conn = sl._get_db()
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, terminal_evidence_strength) "
        "VALUES (?, 'codex', 'review pr', ?, NULL, ?, ?, 1, ?, ?)",
        [
            ("job-done-github", "done", recent, recent, "pr:101", "github"),
            ("job-done-local", "done", recent, recent, "pr:102", "local"),
            ("job-failed-github", "failed", recent, recent, "pr:103", "github"),
        ],
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-done-github",
            "status": "completed",
            "ended_at": recent,
            "requires_gh_write": True,
            "gh_write_target": "pr:101",
        },
        {
            "id": "job-done-local",
            "status": "failed",
            "ended_at": recent,
            "requires_gh_write": True,
            "gh_write_target": "pr:102",
        },
        {
            "id": "job-failed-github",
            "status": "completed",
            "ended_at": recent,
            "requires_gh_write": True,
            "gh_write_target": "pr:103",
        },
    ])

    verify_calls = []
    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "_verify_daemon_terminal_status",
        lambda *a, **k: verify_calls.append(a[1]) or (a[4], "unknown"),
    )
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda *a, **k: gh_calls.append(a[0]) or None,
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    rows = dict(
        conn.execute(
            "SELECT job_id, status FROM daemon_jobs WHERE job_id IN "
            "('job-done-github', 'job-done-local', 'job-failed-github')"
        ).fetchall()
    )
    conn.close()

    assert repaired == 0
    assert verify_calls == []
    assert gh_calls == []
    assert rows == {
        "job-done-github": "done",
        "job-done-local": "done",
        "job-failed-github": "failed",
    }


def test_pending_verification_row_is_still_verified(project_dir, monkeypatch):
    """Regression: pending_verification rows continue to run GitHub verification."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    old_ts = _iso_hours_ago(24 * 14)
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect) "
        "VALUES ('job-pending-verif', 'codex', 'review pr', ?, NULL, ?, ?, 1, 'pr:202', 'codex', 'review_posted')",
        (jobs_mod.STATUS_PENDING_VERIFICATION, old_ts, old_ts),
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-pending-verif",
            "status": "completed",
            "started_at": old_ts,
            "ended_at": old_ts,
            "exit_code": 0,
            "requires_gh_write": True,
            "gh_write_target": "pr:202",
        }
    ])

    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda target, **kw: gh_calls.append(target) or True,
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    row = conn.execute(
        "SELECT status, gh_write_verified, terminal_evidence_strength "
        "FROM daemon_jobs WHERE job_id='job-pending-verif'"
    ).fetchone()
    conn.close()

    assert repaired == 1
    assert gh_calls == ["pr:202"]
    assert row == ("done", "true", "github")


def test_age_cutoff_skips_old_record_and_processes_recent_record(project_dir, monkeypatch):
    """Age cutoff skips ended_at older than configured window and processes records inside it."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    old_ts = _iso_hours_ago(24 * 10)
    recent_ts = _iso_hours_ago(12)
    conn = sl._get_db()
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, terminal_evidence_strength) "
        "VALUES (?, 'codex', 'review pr', 'failed', NULL, ?, ?, 1, ?, 'local')",
        [
            ("job-old-terminal", old_ts, old_ts, "pr:301"),
            ("job-recent-terminal", recent_ts, recent_ts, "pr:302"),
        ],
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-old-terminal",
            "status": "done",
            "exit_code": 0,
            "started_at": old_ts,
            "ended_at": old_ts,
            "requires_gh_write": True,
            "gh_write_target": "pr:301",
        },
        {
            "id": "job-recent-terminal",
            "status": "done",
            "exit_code": 0,
            "started_at": recent_ts,
            "ended_at": recent_ts,
            "requires_gh_write": True,
            "gh_write_target": "pr:302",
        },
    ])

    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda target, **kw: gh_calls.append(target) or True,
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    rows_full = {
        row[0]: (row[1], row[2])
        for row in conn.execute(
            "SELECT job_id, status, terminal_evidence_strength FROM daemon_jobs "
            "WHERE job_id IN ('job-old-terminal', 'job-recent-terminal')"
        ).fetchall()
    }
    conn.close()

    assert repaired == 1
    assert gh_calls == ["pr:302"]
    assert rows_full["job-old-terminal"] == ("failed", "local")
    assert rows_full["job-recent-terminal"] == ("done", "github")


def test_age_cutoff_uses_configured_window(project_dir, monkeypatch):
    """Age cutoff honors config value rather than hardcoding 7 days."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    three_days_ago = _iso_hours_ago(24 * 3)
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, terminal_evidence_strength) "
        "VALUES ('job-3d', 'codex', 'review pr', 'failed', NULL, ?, ?, 1, 'pr:303', 'local')",
        (three_days_ago, three_days_ago),
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-3d",
            "status": "done",
            "exit_code": 0,
            "started_at": three_days_ago,
            "ended_at": three_days_ago,
            "requires_gh_write": True,
            "gh_write_target": "pr:303",
        }
    ])

    cfg_path = project_dir / ".synlynk" / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["reconcile_max_age_days"] = 2
    cfg_path.write_text(json.dumps(cfg))

    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda target, **kw: gh_calls.append(target) or True,
    )

    conn = sl._get_db()
    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 0
    conn.close()
    assert gh_calls == []

    # Increasing the configured window allows the 3-day-old record to process.
    cfg["reconcile_max_age_days"] = 5
    cfg_path.write_text(json.dumps(cfg))

    conn = sl._get_db()
    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 1
    row = conn.execute(
        "SELECT status, terminal_evidence_strength FROM daemon_jobs WHERE job_id='job-3d'"
    ).fetchone()
    conn.close()
    assert gh_calls == ["pr:303"]
    assert row == ("done", "github")


def test_noop_message_not_printed_for_skipped_rows(project_dir, monkeypatch, capsys):
    """Skipped rows must not print the '[reconcile] no-op' line or bump noop counter."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_RECONCILE_NOOP_COUNTER", {"count": 0})
    recent_ts = _iso_hours_ago(1)
    old_ts = _iso_hours_ago(24 * 12)

    conn = sl._get_db()
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, terminal_evidence_strength) "
        "VALUES (?, 'claude', 'task', ?, NULL, ?, ?, ?, ?)",
        [
            ("job-skip-local", "done", recent_ts, recent_ts, 0, "local"),
            ("job-skip-old", "failed", old_ts, old_ts, 1, "local"),
        ],
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {"id": "job-skip-local", "status": "failed", "ended_at": recent_ts},
        {"id": "job-skip-old", "status": "done", "ended_at": old_ts, "requires_gh_write": True},
    ])

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    conn.close()

    captured = capsys.readouterr()
    assert repaired == 0
    assert "no-op" not in captured.err.lower()
    assert jobs_mod._RECONCILE_NOOP_COUNTER["count"] == 0


def test_once_per_record_db_memory_skips_second_run_across_restarts(project_dir, monkeypatch):
    """If an attempt fails to settle, DB memory prevents network calls on subsequent runs."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    recent_ts = _iso_hours_ago(1)
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, terminal_evidence_strength) "
        "VALUES ('job-unsettleable', 'codex', 'review pr', 'failed', NULL, ?, ?, 1, 'pr:404', 'local')",
        (recent_ts, recent_ts),
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-unsettleable",
            "status": "done",
            "exit_code": 0,
            "started_at": recent_ts,
            "ended_at": recent_ts,
            "requires_gh_write": True,
            "gh_write_target": "pr:404",
        }
    ])

    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda target, **kw: gh_calls.append(target) or None,
    )

    # First run: attempts verification, finds it cannot settle, persists DB skip memory.
    conn1 = sl._get_db()
    repaired1 = jobs_mod._reconcile_terminal_jobs_json(conn1)
    conn1.close()

    assert repaired1 == 0
    assert len(gh_calls) == 1

    # Second run on a fresh DB connection (survives restarts): zero network calls.
    gh_calls.clear()
    conn2 = sl._get_db()
    repaired2 = jobs_mod._reconcile_terminal_jobs_json(conn2)
    conn2.close()

    assert repaired2 == 0
    assert gh_calls == []


def test_running_and_queued_rows_keep_existing_reconciliation_behavior(project_dir, monkeypatch):
    """Requirement 4: running and queued rows are still verified and settled."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    old_ts = _iso_hours_ago(24 * 14)
    conn = sl._get_db()
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect) "
        "VALUES (?, 'codex', 'review pr', ?, NULL, ?, ?, 1, ?, 'codex', 'review_posted')",
        [
            ("job-running-keep", jobs_mod.STATUS_RUNNING, old_ts, old_ts, "pr:501"),
            ("job-queued-keep", "queued", old_ts, old_ts, "pr:502"),
        ],
    )
    conn.commit()
    conn.close()

    sl._save_jobs([
        {
            "id": "job-running-keep",
            "status": "completed",
            "started_at": old_ts,
            "ended_at": old_ts,
            "exit_code": 0,
            "requires_gh_write": True,
            "gh_write_target": "pr:501",
        },
        {
            "id": "job-queued-keep",
            "status": "completed",
            "started_at": old_ts,
            "ended_at": old_ts,
            "exit_code": 0,
            "requires_gh_write": True,
            "gh_write_target": "pr:502",
        },
    ])

    gh_calls = []
    monkeypatch.setattr(
        jobs_mod,
        "gh_write_verified",
        lambda target, **kw: gh_calls.append(target) or True,
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    rows = dict(
        conn.execute(
            "SELECT job_id, status FROM daemon_jobs "
            "WHERE job_id IN ('job-running-keep', 'job-queued-keep')"
        ).fetchall()
    )
    conn.close()

    assert repaired == 2
    assert set(gh_calls) == {"pr:501", "pr:502"}
    assert rows == {"job-running-keep": "done", "job-queued-keep": "done"}

