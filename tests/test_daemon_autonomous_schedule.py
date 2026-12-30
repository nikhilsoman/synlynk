import json
import os
import sqlite3

import pytest


@pytest.fixture
def scheduler_db(monkeypatch, tmp_path):
    from synlynk import _DB_SCHEMA
    from synlynk.db import _migrate_db

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    monkeypatch.chdir(project_dir)
    os.makedirs(".synlynk", exist_ok=True)
    db_path = ".synlynk/state.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(_DB_SCHEMA)
    _migrate_db(conn)
    conn.commit()
    conn.close()

    monkeypatch.setattr("synlynk._get_db", lambda: sqlite3.connect(db_path))
    return db_path


def _seed_schedulable_story(db_path, story_id):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, org_domain, industry, "
        "phase, priority, readiness, estimated_tokens, goal_id) "
        "VALUES (?, ?, 'backend', 'platform', 'unknown', 'build', 5, 'ready', "
        "1000, 'goal-test')",
        (story_id, story_id),
    )
    capability_story_id = f"_capability-{story_id}"
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, org_domain, industry, "
        "phase, readiness, goal_id) VALUES (?, ?, 'backend', 'platform', "
        "'unknown', 'build', 'draft', 'goal-test')",
        (capability_story_id, capability_story_id),
    )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, engg_domain, "
        "org_domain, industry, phase, signal_source, quality) VALUES "
        "(?, 'codex', 'unknown', 'backend', 'platform', 'unknown', 'build', 'human', 0.9)",
        (capability_story_id,),
    )
    conn.execute(
        "INSERT INTO harness_quotas (harness, model, quota_type, unit, limit_tokens, "
        "used_tokens) VALUES ('codex', 'unknown', '5h', 'tokens', 100000, 0)"
    )
    conn.commit()
    conn.close()


def _set_mode(mode):
    with open(".synlynk/config.json", "w", encoding="utf-8") as config_file:
        json.dump({"autonomy_mode": mode}, config_file)


def _disable_backlog_stages(monkeypatch, scheduler_mod):
    monkeypatch.setattr(scheduler_mod, "ingest_backlog", lambda *args, **kwargs: None)
    monkeypatch.setattr(scheduler_mod, "triage_backlog", lambda *args, **kwargs: None)
    monkeypatch.setattr(scheduler_mod, "auto_promote_backlog", lambda *args, **kwargs: [])
    monkeypatch.setattr(scheduler_mod, "_run_maintainer_triage_pass", lambda: None)


def test_autonomy_pass_supervised_computes_plan_without_dispatch(
    scheduler_db, monkeypatch, capsys
):
    from synlynk import scheduler as scheduler_mod

    _set_mode("supervised")
    _seed_schedulable_story(scheduler_db, "story-supervised")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    dispatched = []
    monkeypatch.setattr(
        "synlynk._dispatch_ready_jobs",
        lambda *args, **kwargs: dispatched.append(True),
    )

    scheduler_mod._autonomy_pass()

    assert "story-supervised" in capsys.readouterr().out
    assert dispatched == []
    conn = sqlite3.connect(scheduler_db)
    count = conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0]
    conn.close()
    assert count == 0


def test_autonomy_pass_autonomous_dispatches(scheduler_db, monkeypatch):
    from synlynk import scheduler as scheduler_mod

    _set_mode("autonomous")
    _seed_schedulable_story(scheduler_db, "story-autonomous")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    dispatched = []
    monkeypatch.setattr(
        "synlynk._dispatch_ready_jobs",
        lambda *args, **kwargs: dispatched.append(True) or 1,
    )

    scheduler_mod._autonomy_pass()

    assert dispatched == [True]
    conn = sqlite3.connect(scheduler_db)
    row = conn.execute(
        "SELECT status FROM daemon_jobs WHERE story_id='story-autonomous'"
    ).fetchone()
    conn.close()
    assert row == ("queued",)


def test_autonomy_pass_manual_skips_scheduling(scheduler_db, monkeypatch):
    from synlynk import scheduler as scheduler_mod

    _set_mode("manual")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    scheduled = []
    monkeypatch.setattr(
        scheduler_mod,
        "cmd_schedule",
        lambda *args, **kwargs: scheduled.append(True),
    )

    scheduler_mod._autonomy_pass()

    assert scheduled == []


# --- daily label-eval stage (gh:#6171 Phase 1 step 3) -------------------------


def _today():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _seed_terminal_job(db_path, job_id, status="completed_without_changes"):
    """A terminal job with no branch: every probe is unknown, so no `gh` read."""
    conn = sqlite3.connect(db_path)
    conn.execute(
        """INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at,
                                    completed_at, process_state)
           VALUES (?, 'worker', 'task', ?, ?, ?, 'stopped_verified')""",
        (job_id, status, _today(), _today()),
    )
    conn.commit()
    conn.close()


def _forbid_subprocess(monkeypatch):
    """Fail loudly if the stage shells out -- the daemon tick must stay local."""
    import synlynk.label_eval as label_eval_mod

    class _Banned:
        @staticmethod
        def run(*args, **kwargs):
            raise AssertionError(f"daily label-eval stage shelled out: {args}")

    monkeypatch.setattr(label_eval_mod, "subprocess", _Banned)


def _label_eval_runs(db_path):
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT id, status, evidence_json FROM eval_finding "
        "WHERE kind = 'label_eval_run' ORDER BY id"
    ).fetchall()
    conn.close()
    return rows


def test_autonomy_pass_records_the_daily_label_eval_run(scheduler_db, monkeypatch):
    """The daily run is wired into the daemon tick, not just callable by hand."""
    from synlynk import scheduler as scheduler_mod

    _set_mode("manual")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    _seed_terminal_job(scheduler_db, "job-term")
    _forbid_subprocess(monkeypatch)

    scheduler_mod._autonomy_pass()

    runs = _label_eval_runs(scheduler_db)
    assert len(runs) == 1
    run_id, status, evidence = runs[0]
    assert run_id == f"label-eval-run-7d-{_today()}"
    assert status == "acknowledged"
    assert json.loads(evidence)["samples"] == 1


def test_autonomy_pass_label_eval_changes_no_job_status(scheduler_db, monkeypatch):
    """Phase 1 is observe-only: the stage may append records, never relabel."""
    from synlynk import scheduler as scheduler_mod

    _set_mode("manual")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    _seed_terminal_job(scheduler_db, "job-term", "completed_without_changes")
    _seed_terminal_job(scheduler_db, "job-other", "failed")
    _forbid_subprocess(monkeypatch)

    scheduler_mod._autonomy_pass()

    conn = sqlite3.connect(scheduler_db)
    statuses = dict(conn.execute("SELECT job_id, status FROM daemon_jobs"))
    conn.close()
    assert statuses == {
        "job-term": "completed_without_changes",
        "job-other": "failed",
    }


def test_autonomy_pass_records_the_label_eval_run_once_per_day(
    scheduler_db, monkeypatch
):
    """A second tick the same day re-uses the record instead of duplicating it."""
    from synlynk import scheduler as scheduler_mod

    _set_mode("manual")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    _seed_terminal_job(scheduler_db, "job-term")
    _forbid_subprocess(monkeypatch)

    scheduler_mod._autonomy_pass()
    scheduler_mod._autonomy_pass()

    assert len(_label_eval_runs(scheduler_db)) == 1


def test_daily_label_eval_stage_skips_measuring_when_already_recorded(
    scheduler_db, monkeypatch
):
    """The guard is read-first: an already-recorded day costs no measurement."""
    from synlynk import scheduler as scheduler_mod

    _seed_terminal_job(scheduler_db, "job-term")
    _forbid_subprocess(monkeypatch)
    scheduler_mod._run_daily_label_eval_pass()

    measured = []
    monkeypatch.setattr(
        "synlynk.label_eval.run_daily_label_eval",
        lambda *args, **kwargs: measured.append(True),
    )
    scheduler_mod._run_daily_label_eval_pass()

    assert measured == []


def test_daily_label_eval_stage_failure_does_not_break_the_tick(
    scheduler_db, monkeypatch, capsys
):
    """A broken stage is reported, never silent, and never aborts the pass."""
    from synlynk import scheduler as scheduler_mod

    _set_mode("manual")
    _disable_backlog_stages(monkeypatch, scheduler_mod)
    monkeypatch.setattr(
        scheduler_mod,
        "_run_daily_label_eval_pass",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    scheduler_mod._autonomy_pass()

    assert "daily_label_eval" in capsys.readouterr().out
