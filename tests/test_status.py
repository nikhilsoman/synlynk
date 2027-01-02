import json
import os
import sys
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from synlynk.db import _migrate_db
from synlynk.status import cmd_status


def _utc_iso(hours_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_cmd_status_platform_no_harnesses(project_dir, monkeypatch, capsys):
    import synlynk

    monkeypatch.setattr(synlynk.shutil, "which", lambda name: None)

    with pytest.raises(SystemExit) as exc:
        synlynk.cmd_status(platform=True)

    out = capsys.readouterr().out
    assert "synlynk platform health" in out
    assert "HARNESSES" in out
    assert out.count("not probed") >= 5
    assert "SENTINELS" in out
    assert exc.value.code == 0


def test_cmd_status_platform_with_harness_record(project_dir, monkeypatch, capsys):
    import synlynk

    conn = synlynk._get_db()
    conn.execute(
        """
        INSERT INTO harness_records (
            harness_name, harness_name, installed_version, compliance_status,
            active_contract, active_flags, last_probe_at, capability_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "claude",
            "claude-cli",
            "1.2.3",
            "ok",
            "{}",
            "{}",
            _utc_iso(2),
            "hash-123",
        ),
    )
    conn.commit()
    conn.close()

    with pytest.raises(SystemExit):
        synlynk.cmd_status(platform=True)

    out = capsys.readouterr().out
    assert "claude" in out
    assert "1.2.3" in out
    assert "2h ago" in out
    assert "✓ OK" in out


def test_cmd_status_platform_drift_detected(project_dir, capsys):
    import synlynk

    # Build the alert timestamp from "now" so the alert stays inside the
    # sentinel active-TTL window. A hard-coded date silently expires once the
    # TTL elapses, after which "DRIFT" never renders and this test fails for
    # reasons unrelated to status rendering.
    alert_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    (project_dir / ".synlynk" / "sentinel.md").write_text(
        "# Sentinel Alerts\n"
        f"- [WARNING] [{alert_ts}] HARNESS_VERSION_DRIFT: Agent 'claude' version drift detected\n"
    )

    with pytest.raises(SystemExit):
        synlynk.cmd_status(platform=True)

    out = capsys.readouterr().out
    assert "DRIFT" in out
    assert "HARNESS_VERSION_DRIFT" in out
    assert "claude" in out


def test_cmd_status_platform_budget_pulse(project_dir, capsys):
    import synlynk

    events = [
        {"type": "cost", "timestamp": _utc_iso(1), "cost_usd": 1.25},
        {"type": "cost", "timestamp": _utc_iso(12), "cost_usd": 2.75},
        {"type": "cost", "timestamp": _utc_iso(48), "cost_usd": 3.50},
        {"type": "cost", "timestamp": _utc_iso(200), "cost_usd": 5.00},
    ]
    (project_dir / ".synlynk" / "telemetry.json").write_text(json.dumps(events))

    with pytest.raises(SystemExit):
        synlynk.cmd_status(platform=True)

    out = capsys.readouterr().out
    assert "today: $4.00" in out
    assert "week: $7.50" in out
    assert "remaining: $2.50 / $10.00" in out
    assert "75% used" in out


def test_cmd_status_platform_budget_pulse_reads_cost_entries(project_dir, capsys):
    import synlynk

    conn = synlynk._get_db()
    conn.executemany(
        "INSERT INTO cost_entries "
        "(session_date, total_cost_usd, actual_usd, cost_source, recorded_at) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (_utc_iso(1), 1.25, 1.25, "actual", _utc_iso(1)),
            (_utc_iso(12), 2.75, 2.75, "actual", _utc_iso(12)),
            (_utc_iso(48), 3.50, 3.50, "actual", _utc_iso(48)),
        ],
    )
    conn.commit()
    conn.close()

    with pytest.raises(SystemExit):
        synlynk.cmd_status(platform=True)

    out = capsys.readouterr().out
    assert "today: $4.00" in out
    assert "week: $7.50" in out


def test_cmd_status_platform_flag_wired(project_dir, monkeypatch):
    import synlynk

    captured = {}

    def fake_status(*, json_output=False, platform=False):
        captured["json_output"] = json_output
        captured["platform"] = platform
        raise SystemExit(0)

    monkeypatch.setattr(synlynk, "_reconcile_jobs", lambda: None)
    monkeypatch.setattr(synlynk, "cmd_status", fake_status)
    monkeypatch.setattr(sys, "argv", ["synlynk", "status", "--platform"])

    with pytest.raises(SystemExit) as exc:
        synlynk.main()

    assert exc.value.code == 0
    assert captured == {"json_output": False, "platform": True}


def test_status_does_not_open_reconciliation_lock(tmp_path, monkeypatch):
    import synlynk
    import synlynk.cli as cli_mod
    import synlynk.jobs as jobs_mod

    jobs_file = str(tmp_path / "jobs.json")
    lock_path = f"{jobs_file}.reconcile.lock"
    called = []
    real_open = open

    def deny_lock(path, mode="r", *args, **kwargs):
        if path == lock_path:
            pytest.fail("status opened the reconciliation lock")
        return real_open(path, mode, *args, **kwargs)

    def fake_status(**kwargs):
        called.append(kwargs)
        raise SystemExit(0)

    monkeypatch.setattr(synlynk, "JOBS_FILE", jobs_file)
    monkeypatch.setattr(synlynk, "_reconcile_jobs", jobs_mod._reconcile_jobs)
    monkeypatch.setattr(synlynk, "cmd_status", fake_status)
    monkeypatch.setattr("builtins.open", deny_lock)

    with pytest.raises(SystemExit) as exc:
        cli_mod.main(["status", "--platform"])

    assert exc.value.code == 0
    assert called == [{"json_output": False, "platform": True}]


@pytest.mark.parametrize("planned", [False, True])
@pytest.mark.parametrize("initialized", [False, True])
def test_zero_job_status_leads_with_onboarding(tmp_path, monkeypatch, planned, initialized):
    from synlynk.taxonomy import CAPABILITY_INTRODUCTIONS

    monkeypatch.chdir(tmp_path)
    if initialized:
        (tmp_path / ".synlynk").mkdir()
        (tmp_path / ".synlynk" / "config.json").write_text("{}")
    with sqlite3.connect(":memory:") as conn:
        _migrate_db(conn)
        if planned:
            conn.execute(
                "INSERT INTO goals (goal_id, outcome, criterion) "
                "VALUES ('goal-first', 'Ship a prototype', 'Demo runs')"
            )
            conn.execute(
                "INSERT INTO stories (story_id, title) VALUES ('story-first', 'Build the demo')"
            )
        output = cmd_status(db_conn=conn)

    lead = output.split("HEADLESS EFFICIENCY")[0]
    assert "Goals" in lead
    assert "Stories" in lead
    next_action = next(line for line in lead.splitlines() if line.startswith("Next action:"))
    if initialized:
        action, readme_sequence = next_action.split("README sequence:", 1)
        assert action.startswith("Next action: `synlynk scan`")
        assert "`synlynk init --wizard`" not in action
        assert "`synlynk init --wizard`" in readme_sequence
        assert "`synlynk scan`" in readme_sequence
        assert 'synlynk dispatch auto --task "..." --dry-run' in readme_sequence
        assert "synlynk quickstart" in action
    else:
        assert next_action == "Next action: run `synlynk init`."
    assert "Capabilities:" in lead
    for cap in CAPABILITY_INTRODUCTIONS:
        assert cap["name"] in lead
        assert cap["what"] in lead
        assert cap["when"] in lead
        assert cap["first_command"] in lead
    if planned:
        assert "Ship a prototype" in lead
        assert "Build the demo" in lead
    assert "Sweep health:" not in output
    assert "capability sweep overdue" not in output
    assert "smoke test overdue" not in output
    assert "quota calibration overdue" not in output


def test_status_flags_overdue_smoke_test(tmp_path, capsys):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    _migrate_db(conn)
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, enqueued_at) "
        "VALUES ('job-first', 'codex', 'Test', datetime('now'))"
    )
    old_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 8 * 86400))
    conn.execute(
        "UPDATE capability_watch SET last_smoke_test_at = ? WHERE id = 1", (old_ts,)
    )
    conn.commit()

    output = cmd_status(db_conn=conn, json_output=False)
    printed = capsys.readouterr().out
    assert "smoke test overdue" in output.lower()
    assert "smoke test overdue" in printed.lower()
    assert "Sweep health:" in output
    assert "Next action" not in output


def test_status_surfaces_recent_regression_incidents(tmp_path, capsys):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    _migrate_db(conn)
    conn.execute(
        "INSERT INTO capability_incidents (harness, failing_path, classification, evidence, detected_at) "
        "VALUES ('codex', 'synlynk/jobs.py', 'regression', 'test evidence', datetime('now'))"
    )
    conn.commit()

    output = cmd_status(db_conn=conn, json_output=False)
    printed = capsys.readouterr().out
    assert "regression" in output.lower()
    assert "codex" in output.lower()
    assert "regression" in printed.lower()
    assert "codex" in printed.lower()


def test_status_warns_when_quota_calibration_overdue(tmp_path, monkeypatch, capsys):
    import synlynk as sl
    from synlynk.status import cmd_status

    db_file = tmp_path / "state.db"
    conn = sl._get_db(str(db_file))
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, enqueued_at) "
        "VALUES ('job-first', 'codex', 'Test', datetime('now'))"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_file))
    monkeypatch.chdir(tmp_path)

    cmd_status(json_output=False)
    captured = capsys.readouterr()
    assert "quota calibration overdue" in captured.out

