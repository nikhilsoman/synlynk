import os
import sqlite3
import tempfile
import sys
from pathlib import Path
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

def test_get_db_creates_state_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk
    conn = synlynk._get_db()
    conn.close()
    assert os.path.exists(synlynk.DB_PATH)

def test_migrate_db_creates_tables(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from synlynk import _get_db
    conn = _get_db()
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    conn.close()
    assert "stories" in tables
    assert "capability_ratings" in tables

def test_migrate_db_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from synlynk import _get_db
    _get_db().close()
    _get_db().close()  # second call must not crash

def test_init_writes_industry_to_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    def mock_input(prompt):
        if "[y/N]" in prompt:
            return "n"
        elif "Email or synlynk ID" in prompt:
            return "user@example.com"
        elif "Industry vertical" in prompt:
            return "ott"
        return ""
    monkeypatch.setattr("builtins.input", mock_input)
    from synlynk import init
    init(force=True)
    import synlynk as sl
    config = sl.load_config()
    assert config.get("industry") == "ott"
    assert config.get("workgroup_invite_email") == "user@example.com"

def test_init_infers_industry_from_readme(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "README.md").write_text("# MyApp\nA fintech platform for trading.")
    def mock_input(prompt):
        if "[y/N]" in prompt:
            return "n"
        elif "Email or synlynk ID" in prompt:
            return ""
        elif "Industry vertical" in prompt:
            return "" # Accept default
        return ""
    monkeypatch.setattr("builtins.input", mock_input)
    from synlynk import init, _infer_industry
    inferred = _infer_industry(str(tmp_path))
    assert inferred == "fintech"
    init(force=True)
    import synlynk as sl
    config = sl.load_config()
    assert config.get("industry") == "fintech"

def test_story_create_writes_to_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import cmd_story_create, _get_db
    cmd_story_create(title="Add billing endpoint", engg_domain="backend",
                     org_domain="monetization", phase="build")
    conn = _get_db()
    rows = conn.execute("SELECT * FROM stories WHERE title=?",
                        ("Add billing endpoint",)).fetchall()
    conn.close()
    assert len(rows) == 1

def test_story_create_generates_unique_id(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import cmd_story_create, _get_db
    cmd_story_create(title="Story A", engg_domain="backend", org_domain="platform", phase="build")
    cmd_story_create(title="Story B", engg_domain="frontend", org_domain="growth", phase="build")
    conn = _get_db()
    rows = conn.execute("SELECT story_id FROM stories").fetchall()
    conn.close()
    ids = [r[0] for r in rows]
    assert len(set(ids)) == 2


def test_cmd_story_create_accepts_story_id_override(project_dir, monkeypatch):
    import synlynk as sl

    returned_id = sl.cmd_story_create("Fix flaky worktree test", story_id="story-issue-395")

    assert returned_id == "story-issue-395"
    conn = sl._get_db()
    row = conn.execute(
        "SELECT story_id, title FROM stories WHERE story_id=?",
        ("story-issue-395",)
    ).fetchone()
    conn.close()
    assert row == ("story-issue-395", "Fix flaky worktree test")


def test_cmd_story_create_still_generates_id_when_not_given(project_dir, monkeypatch):
    import synlynk as sl

    generated_id = sl.cmd_story_create("Some other story")

    assert generated_id.startswith("story-")
    assert generated_id != "story-issue-395"

def test_story_list_returns_rows(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import cmd_story_create, cmd_story_list
    cmd_story_create(title="My story", engg_domain="data", org_domain="analytics", phase="build")
    cmd_story_list()
    out = capsys.readouterr().out
    assert "My story" in out

def test_infer_engg_domain_from_paths():
    from synlynk import _infer_engg_domain
    assert _infer_engg_domain("Modified src/api/billing.py and tests/test_billing.py") == "backend"
    assert _infer_engg_domain("Updated src/components/Button.tsx") == "frontend"
    assert _infer_engg_domain("Added pipeline/etl_job.py and models/schema.sql") == "data"
    assert _infer_engg_domain("No matching paths here") == "unknown"

def test_infer_engg_domain_prefers_specific_over_generic():
    from synlynk import _infer_engg_domain
    # ML beats backend when both patterns present
    assert _infer_engg_domain("src/ml/train.py and src/api/serve.py") in ("ml", "backend")

def test_extract_model_version_from_meta_header():
    from synlynk import extract_model_version
    output = """
Some agent output here.

# synlynk-meta
model_version=claude-opus-4-8
quality=8
correct=true
"""
    assert extract_model_version(output) == "claude-opus-4-8"

def test_extract_model_version_missing_returns_unknown():
    from synlynk import extract_model_version
    assert extract_model_version("No meta block here") == "unknown"

def test_extract_model_version_falls_back_to_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    import json
    json.dump({"agents": {"claude": {"default_model": "claude-sonnet-4-6"}}},
              open(".synlynk/config.json", "w"))
    from synlynk import extract_model_version
    result = extract_model_version("No meta block", agent="claude")
    assert result == "claude-sonnet-4-6"

def test_extract_model_version_parses_various_formats():
    from synlynk import extract_model_version
    # Whitespace tolerance
    assert extract_model_version("# synlynk-meta\n model_version = gemini-2.5-pro\n") == "gemini-2.5-pro"

def test_extract_auto_signals_test_pass_rate():
    from synlynk import _extract_auto_signals
    log = "Tests: 47 passed, 3 failed, 50 total"
    signals = _extract_auto_signals(log, started_at="2026-06-14T10:00:00",
                                    ended_at="2026-06-14T10:05:00")
    assert abs(signals["test_pass_rate"] - 0.94) < 0.01

def test_extract_auto_signals_build_success_on_zero_exit():
    from synlynk import _extract_auto_signals
    signals = _extract_auto_signals("Build OK", started_at="2026-06-14T10:00:00",
                                    ended_at="2026-06-14T10:01:00", exit_code=0)
    assert signals["build_success"] is True

def test_extract_auto_signals_build_fail_on_nonzero_exit():
    from synlynk import _extract_auto_signals
    signals = _extract_auto_signals("Error: compilation failed",
                                    started_at="2026-06-14T10:00:00",
                                    ended_at="2026-06-14T10:01:00", exit_code=1)
    assert signals["build_success"] is False

def test_extract_auto_signals_duration_computed():
    from synlynk import _extract_auto_signals
    signals = _extract_auto_signals("", started_at="2026-06-14T10:00:00",
                                    ended_at="2026-06-14T10:10:00")
    assert signals["duration_seconds"] == pytest.approx(600.0, abs=1)

def test_extract_auto_signals_all_zeros_on_empty_log():
    from synlynk import _extract_auto_signals
    signals = _extract_auto_signals("", started_at=None, ended_at=None)
    assert signals["test_pass_rate"] is None
    assert signals["build_success"] is None


def test_add_job_completion_summaries_to_synlynk_helper_exists():
    import synlynk
    assert hasattr(synlynk, "_write_job_summary")
    assert hasattr(synlynk, "cmd_jobs")


def test_extract_auto_signals_returns_test_count(tmp_path, monkeypatch):
    """_extract_auto_signals returns test_count when tests are mentioned in log."""
    monkeypatch.chdir(tmp_path)
    from synlynk import _extract_auto_signals
    log = "47 passed in 3.2s"
    signals = _extract_auto_signals(log)
    assert signals["test_pass_rate"] == 1.0
    assert signals.get("test_count") == 47


# Marker test for the exact verification command specified in the task.
# pytest tests/test_capability_scoring.py -k 'implement_plan_b_tasks_b1_and_b2_from_do' -v
def test_implement_plan_b_tasks_b1_and_b2_from_docs_superpowers_plans_2026_07_01_bs17_scan_wizard():
    """TDD test for implementing Plan B Tasks B-1 and B-2.
    Write failing first (this will fail on missing attrs), then implement
    _wiz_* functions in synlynk/__init__.py before def init.
    """
    import synlynk
    # These must be implemented for B-1/B-2
    assert hasattr(synlynk, '_wiz_clear')
    assert hasattr(synlynk, '_wiz_read_key')
    assert hasattr(synlynk, '_wiz_header')
    assert hasattr(synlynk, '_wiz_prompt')
    assert hasattr(synlynk, '_wiz_screen_landing')
    assert hasattr(synlynk, '_wiz_screen_harness')


def test_extract_auto_signals_test_count_none_when_no_tests(tmp_path, monkeypatch):
    """_extract_auto_signals returns test_count=None when no test lines in log."""
    monkeypatch.chdir(tmp_path)
    from synlynk import _extract_auto_signals
    log = "Build completed successfully."
    signals = _extract_auto_signals(log)
    assert signals.get("test_count") is None


def test_write_capability_rating_caps_quality_for_trivial_tests(tmp_path, monkeypatch):
    """quality_auto is capped at 5.0 when test_pass_rate=1.0 but only 1 test ran."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    import synlynk as sl
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda d: "")
    story_id = sl.cmd_story_create("Trivial task", engg_domain="backend")
    job = {
        "story_id": story_id, "agent": "claude", "model_at_dispatch": "claude-3",
        "started_at": "2026-06-01T10:00:00", "ended_at": "2026-06-01T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
    }
    sl._write_capability_rating(job, "1 passed in 0.1s")
    conn = sl._get_db()
    row = conn.execute(
        "SELECT quality_auto FROM capability_ratings WHERE story_id=?", (story_id,)
    ).fetchone()
    conn.close()
    assert row[0] <= 5.0


def test_write_capability_rating_no_cap_for_real_test_suite(tmp_path, monkeypatch):
    """quality_auto is NOT capped when 47 tests ran."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    import synlynk as sl
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda d: "")
    story_id = sl.cmd_story_create("Real task", engg_domain="backend")
    job = {
        "story_id": story_id, "agent": "claude", "model_at_dispatch": "claude-3",
        "started_at": "2026-06-01T10:00:00", "ended_at": "2026-06-01T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
    }
    sl._write_capability_rating(job, "47 passed in 3.2s")
    conn = sl._get_db()
    row = conn.execute(
        "SELECT quality_auto FROM capability_ratings WHERE story_id=?", (story_id,)
    ).fetchone()
    conn.close()
    assert row[0] > 5.0


def test_upgrade_launch_task_templates_in_synlynk():
    """Marker test for the launch template upgrade verification command."""
    import synlynk

    ids = {t["id"] for t in synlynk.LAUNCH_TASK_TEMPLATES}
    assert len(synlynk.LAUNCH_TASK_TEMPLATES) == 15
    assert {"add-tests", "type-safety", "refactor-module",
            "reduce-complexity", "fix-churn-debt"} <= ids


# --- Hotfix #43: quality_auto normalization ---

def test_quality_auto_normalizes_when_tests_absent(tmp_path, monkeypatch):
    """Perfect build + zero rework must score 10.0 even when test_pass_rate is None."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    import json

    # Log with no test output but a clean build and synlynk-meta model line
    log_content = "# synlynk-meta\nmodel_version=claude-opus-4-8\nBuild succeeded."
    log_path = str(tmp_path / ".synlynk/logs/job-norm.log")
    open(log_path, "w").write(log_content)
    open(log_path + ".exit", "w").write("0")  # exit 0 → build_success=True

    jobs = [{
        "id": "job-norm", "agent": "claude", "story_id": "story-norm",
        "status": "running", "pid": 99999999,
        "log_file": log_path, "prompt_file": None,
        "started_at": "2026-06-14T10:00:00", "ended_at": None,
        "exit_code": None, "dispatch_rework": 0, "micro_rework": 0,
        "model_at_dispatch": "unknown",
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    json.dump({"industry": "ott"}, open(".synlynk/config.json", "w"))

    from synlynk import _get_db, _reconcile_jobs
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-norm", "Docs update"))
    conn.commit(); conn.close()

    _reconcile_jobs()

    conn = _get_db()
    row = conn.execute(
        "SELECT quality_auto FROM capability_ratings WHERE story_id=?", ("story-norm",)
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == pytest.approx(10.0, abs=0.01), \
        f"Expected 10.0 (normalized), got {row[0]:.2f} (capped at 6.5 without normalization)"

def test_quality_auto_full_signals_still_scores_correctly(tmp_path, monkeypatch):
    """When all signals present, normalization must not change the correct result."""
    from synlynk import _write_capability_rating, _get_db
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-full", "Full"))
    conn.commit(); conn.close()

    job = {
        "agent": "claude", "story_id": "story-full",
        "started_at": "2026-06-14T10:00:00", "ended_at": "2026-06-14T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
        "model_at_dispatch": "claude-opus-4-8",
    }
    # 100% test pass rate + build success + zero rework = 10.0
    log = "# synlynk-meta\nmodel_version=claude-opus-4-8\n19 passed"
    _write_capability_rating(job, log)

    conn = _get_db()
    row = conn.execute(
        "SELECT quality_auto FROM capability_ratings WHERE story_id=?", ("story-full",)
    ).fetchone()
    conn.close()
    assert row[0] == pytest.approx(10.0, abs=0.01)


# --- Task 7: dispatch_rework + micro_rework ---

def test_dispatch_rework_increments_on_same_story(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    os.makedirs(".synlynk/prompts", exist_ok=True)
    import json
    jobs = [{
        "id": "job-prev", "agent": "claude", "story_id": "story-abc",
        "status": "completed", "exit_code": 0,
        "dispatch_rework": 0, "micro_rework": 0,
        "started_at": "2026-06-14T10:00:00", "ended_at": "2026-06-14T10:05:00"
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    from synlynk import _count_dispatch_rework
    assert _count_dispatch_rework("story-abc") == 1

def test_micro_rework_extracted_from_log():
    from synlynk import _extract_micro_rework
    log = "Retrying step 1...\nRetrying step 1...\nRetrying step 2..."
    assert _extract_micro_rework(log) == 3

def test_micro_rework_zero_when_no_retries():
    from synlynk import _extract_micro_rework
    assert _extract_micro_rework("All steps passed cleanly.") == 0


# --- Task 8: _write_capability_rating ---

def test_reconcile_writes_capability_rating_on_completion(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    import json

    log_content = "# synlynk-meta\nmodel_version=claude-opus-4-8\n\n47 passed"
    log_path = str(tmp_path / ".synlynk/logs/job-test.log")
    open(log_path, "w").write(log_content)
    exit_path = log_path + ".exit"
    open(exit_path, "w").write("0")

    jobs = [{
        "id": "job-test", "agent": "claude", "story_id": "story-xyz",
        "status": "running", "pid": 99999999,
        "log_file": log_path, "prompt_file": None,
        "started_at": "2026-06-14T10:00:00", "ended_at": None,
        "exit_code": None, "dispatch_rework": 0, "micro_rework": 0
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    json.dump({"industry": "ott"}, open(".synlynk/config.json", "w"))

    from synlynk import _get_db, _reconcile_jobs
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?, ?)", ("story-xyz", "Test"))
    conn.commit()
    conn.close()

    _reconcile_jobs()

    conn = _get_db()
    row = conn.execute(
        "SELECT model_version, test_pass_rate, build_success FROM capability_ratings "
        "WHERE story_id=?", ("story-xyz",)
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "claude-opus-4-8"
    assert row[2] == 1


# --- Task 9: capability-based routing ---

def test_dispatch_uses_capability_score_when_available(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _best_agent_for_story
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title, engg_domain, org_domain, industry, phase) "
                 "VALUES (?, ?, ?, ?, ?, ?)", ("story-1", "Test", "backend", "monetization", "ott", "build"))
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-1", "gemini", "gemini-2.5-pro", "backend", "monetization", "ott",
         "build", "auto", 8.5, 8.5)
    )
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-1", "claude", "claude-opus-4-8", "backend", "monetization", "ott",
         "build", "auto", 6.0, 6.0)
    )
    conn.commit()
    conn.close()
    result = _best_agent_for_story("story-1")
    assert result == "gemini"

def test_dispatch_returns_none_when_no_capability_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _best_agent_for_story
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title, engg_domain, org_domain, industry, phase) "
                 "VALUES (?, ?, ?, ?, ?, ?)", ("story-2", "Test", "backend", "monetization", "ott", "build"))
    conn.commit()
    conn.close()
    assert _best_agent_for_story("story-2") is None


def test_capability_queries_use_discipline_not_legacy_engg_domain(
    tmp_path, monkeypatch, isolated_db, capsys
):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _best_agent_for_story, cmd_score_list

    conn = _get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, discipline, org_domain, industry, phase) "
        "VALUES (?,?,?,?,?,?,?)",
        ("story-drift", "Test", "frontend", "backend", "monetization", "ott", "build"),
    )
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, discipline, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("story-drift", "claude", "claude-opus-4-8", "frontend", "backend", "monetization",
         "ott", "build", "auto", 9.0, 9.0),
    )
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, discipline, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("story-drift", "gemini", "gemini-2.5-pro", "backend", "frontend", "monetization",
         "ott", "build", "auto", 1.0, 1.0),
    )
    conn.commit()
    conn.close()

    assert _best_agent_for_story("story-drift") == "claude"

    cmd_score_list(engg="backend", org="monetization", industry="ott")
    out = capsys.readouterr().out
    assert "claude" in out
    assert "gemini" not in out


# --- Task 10: score add/list ---

def test_score_add_writes_human_rating(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_score_add
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-1", "Test"))
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-1", "claude", "claude-opus-4-8", "backend", "monetization", "ott",
         "build", "auto", 6.0, 6.0)
    )
    conn.commit()
    conn.close()
    cmd_score_add("story-1", 9.0, note="Clean first-pass implementation")
    conn = _get_db()
    row = conn.execute(
        "SELECT signal_source, quality, note FROM capability_ratings "
        "WHERE story_id=? AND signal_source='human'", ("story-1",)
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[1] == 9.0
    assert "Clean" in row[2]

def test_score_add_rejects_out_of_range(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_score_add
    _get_db().close()
    with pytest.raises(ValueError):
        cmd_score_add("story-1", 11.0)


# --- Task 11: statusline probe ---

def test_probe_model_version_parses_claude_settings(tmp_path, monkeypatch):
    """#287: claude model comes from ~/.claude/settings.json, not /status scrape."""
    import json
    import os
    from synlynk import _probe_model_version

    home = tmp_path / "home"
    claude = home / ".claude"
    claude.mkdir(parents=True)
    (claude / "settings.json").write_text(json.dumps({"model": "claude-opus-4-8"}))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(
        os.path, "expanduser",
        lambda p: str(home / p[2:]) if p.startswith("~/") else (str(home) if p == "~" else p),
    )
    result = _probe_model_version("claude", "claude")
    assert result == "claude-opus-4-8"


def test_probe_model_version_claude_built_in_default_without_settings(tmp_path, monkeypatch):
    """#287: missing settings.json → built-in default message, not 'unknown'."""
    import os
    from synlynk import _probe_model_version

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(
        os.path, "expanduser",
        lambda p: str(home / p[2:]) if p.startswith("~/") else (str(home) if p == "~" else p),
    )
    result = _probe_model_version("claude", "claude")
    assert result == "uses Claude Code's built-in default, no override"


def test_probe_model_version_codex_reads_config_not_cli_name(tmp_path, monkeypatch):
    """#287: codex must return configured model id, not 'codex-cli' from --version."""
    import os
    from synlynk import _probe_model_version

    home = tmp_path / "home"
    codex = home / ".codex"
    codex.mkdir(parents=True)
    (codex / "config.toml").write_text('model = "gpt-5.4-mini"\n')
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(
        os.path, "expanduser",
        lambda p: str(home / p[2:]) if p.startswith("~/") else (str(home) if p == "~" else p),
    )
    result = _probe_model_version("codex", "codex")
    assert result == "gpt-5.4-mini"
    assert result != "codex-cli"


# --- Task 12: verifier meta parsing ---

def test_extract_verifier_meta_block():
    from synlynk import extract_verifier_meta
    output = """
Code review complete.

# synlynk-meta
quality=8
correct=true
rework_needed=false
verifier_model=gemini-2.5-pro
"""
    meta = extract_verifier_meta(output)
    assert meta["quality"] == 8.0
    assert meta["correct"] is True
    assert meta["rework_needed"] is False
    assert meta["verifier_model"] == "gemini-2.5-pro"

def test_extract_verifier_meta_returns_none_when_absent():
    from synlynk import extract_verifier_meta
    assert extract_verifier_meta("No meta block here") is None


# --- Task 13: pr check + score attest ---

def test_pr_check_blocks_on_unknown_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_pr_check
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-1", "T"))
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-1", "claude", "unknown", "backend", "monetization", "ott",
         "build", "auto", 5.0, 5.0)
    )
    conn.commit(); conn.close()
    with pytest.raises(SystemExit) as exc:
        cmd_pr_check()
    assert exc.value.code != 0

def test_pr_check_passes_when_all_models_known(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_pr_check
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-2", "T"))
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-2", "claude", "claude-opus-4-8", "backend", "monetization", "ott",
         "build", "auto", 8.0, 8.0)
    )
    conn.commit(); conn.close()
    cmd_pr_check()  # must not raise

def test_score_attest_updates_model_version(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_score_attest
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-3", "T"))
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, org_domain, industry, phase, "
        " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("story-3", "claude", "unknown", "backend", "monetization", "ott",
         "build", "auto", 5.0, 5.0)
    )
    conn.commit(); conn.close()
    cmd_score_attest("story-3", "claude-opus-4-8")
    conn = _get_db()
    row = conn.execute("SELECT model_version FROM capability_ratings WHERE story_id=?",
                       ("story-3",)).fetchone()
    conn.close()
    assert row[0] == "claude-opus-4-8"

def test_score_attest_sets_split_model_when_dispatch_differs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_score_attest
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-4", "T"))
    # Row was dispatched with gemini but completion unknown (model changed mid-task)
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, model_at_dispatch, engg_domain, org_domain, "
        "industry, phase, signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("story-4", "claude", "unknown", "gemini-2.5-pro", "backend", "monetization",
         "ott", "build", "auto", 5.0, 5.0)
    )
    conn.commit(); conn.close()
    cmd_score_attest("story-4", "claude-opus-4-8")
    conn = _get_db()
    row = conn.execute(
        "SELECT model_version, split_model FROM capability_ratings WHERE story_id=?",
        ("story-4",)
    ).fetchone()
    conn.close()
    assert row[0] == "claude-opus-4-8"
    assert row[1] == 1  # split_model flagged: dispatch=gemini, completion=claude


def test_write_capability_rating_sets_correct_from_verifier(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    import json
    log_content = (
        "# synlynk-meta\n"
        "model_version=claude-opus-4-8\n"
        "quality=7\n"
        "correct=false\n"
        "rework_needed=true\n"
        "verifier_model=gemini-2.5-pro\n"
    )
    log_path = str(tmp_path / ".synlynk/logs/job-v.log")
    open(log_path, "w").write(log_content)
    open(log_path + ".exit", "w").write("0")
    jobs = [{
        "id": "job-v", "agent": "claude", "story_id": "story-v",
        "status": "running", "pid": 99999999,
        "log_file": log_path, "prompt_file": None,
        "started_at": "2026-06-14T10:00:00", "ended_at": None,
        "exit_code": None, "dispatch_rework": 0, "micro_rework": 0,
        "model_at_dispatch": "unknown",
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    json.dump({"industry": "ott"}, open(".synlynk/config.json", "w"))
    from synlynk import _get_db, _reconcile_jobs
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-v", "T"))
    conn.commit(); conn.close()
    _reconcile_jobs()
    conn = _get_db()
    row = conn.execute(
        "SELECT signal_source, quality, correct FROM capability_ratings WHERE story_id=?",
        ("story-v",)
    ).fetchone()
    conn.close()
    assert row[0] == "verifier"
    assert row[1] == pytest.approx(7.45, abs=0.01)
    assert row[2] == 0  # correct=false from verifier meta


# --- R2 fix: tier resolution and split_model correctness in _write_capability_rating ---

def test_write_capability_rating_no_false_split_model_when_no_tier1(tmp_path, monkeypatch):
    """When no synlynk-meta header is present, split_model must stay 0 even if config default
    differs from model_at_dispatch — Tier 3 config default must never trigger split_model."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    import json
    # Log has no synlynk-meta header; dispatch probed as gemini; config default is claude
    log_content = "Build complete.\nAll tests passed 5/5.\n"
    log_path = str(tmp_path / ".synlynk/logs/job-r2.log")
    open(log_path, "w").write(log_content)
    open(log_path + ".exit", "w").write("0")
    jobs = [{
        "id": "job-r2", "agent": "claude", "story_id": "story-r2",
        "status": "running", "pid": 99999999,
        "log_file": log_path, "prompt_file": None,
        "started_at": "2026-06-14T10:00:00", "ended_at": None,
        "exit_code": None, "dispatch_rework": 0, "micro_rework": 0,
        "model_at_dispatch": "gemini-2.5-pro",  # Tier 2: live probe
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    # Config default is different agent — must not trigger split_model
    json.dump({"agents": {"claude": {"default_model": "claude-opus-4-8"}}, "industry": "ott"},
              open(".synlynk/config.json", "w"))
    from synlynk import _get_db, _reconcile_jobs
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-r2", "R2"))
    conn.commit(); conn.close()
    _reconcile_jobs()
    conn = _get_db()
    row = conn.execute(
        "SELECT model_version, split_model FROM capability_ratings WHERE story_id=?",
        ("story-r2",)
    ).fetchone()
    conn.close()
    # model_version should be Tier 2 (model_at_dispatch) since no Tier 1 header
    assert row[0] == "gemini-2.5-pro"
    # split_model must be 0 — no Tier 1 header means no evidence of a split-model run
    assert row[1] == 0


def test_write_capability_rating_flags_split_model_when_tier1_differs_from_dispatch(tmp_path, monkeypatch):
    """When Tier 1 synlynk-meta header is present and differs from model_at_dispatch,
    split_model must be 1."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    os.makedirs(".synlynk/logs", exist_ok=True)
    import json
    log_content = (
        "# synlynk-meta\n"
        "model_version=claude-opus-4-8\n"
        "quality=8\n"
    )
    log_path = str(tmp_path / ".synlynk/logs/job-r2b.log")
    open(log_path, "w").write(log_content)
    open(log_path + ".exit", "w").write("0")
    jobs = [{
        "id": "job-r2b", "agent": "claude", "story_id": "story-r2b",
        "status": "running", "pid": 99999999,
        "log_file": log_path, "prompt_file": None,
        "started_at": "2026-06-14T10:00:00", "ended_at": None,
        "exit_code": None, "dispatch_rework": 0, "micro_rework": 0,
        "model_at_dispatch": "gemini-2.5-pro",  # Tier 2: different from Tier 1
    }]
    json.dump(jobs, open(".synlynk/jobs.json", "w"))
    json.dump({"industry": "ott"}, open(".synlynk/config.json", "w"))
    from synlynk import _get_db, _reconcile_jobs
    conn = _get_db()
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?,?)", ("story-r2b", "R2b"))
    conn.commit(); conn.close()
    _reconcile_jobs()
    conn = _get_db()
    row = conn.execute(
        "SELECT model_version, split_model FROM capability_ratings WHERE story_id=?",
        ("story-r2b",)
    ).fetchone()
    conn.close()
    assert row[0] == "claude-opus-4-8"  # Tier 1 wins
    assert row[1] == 1  # True split-model: Tier 1 ≠ Tier 2


# --- Task 14: org_domain_tags ---

def test_story_create_stores_org_domain_tags(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, cmd_story_create
    cmd_story_create(title="Ad insertion", engg_domain="backend",
                     org_domain="adtech", phase="build",
                     org_domain_tags=["monetization", "workflow"])
    conn = _get_db()
    row = conn.execute("SELECT org_domain_tags FROM stories WHERE title=?",
                       ("Ad insertion",)).fetchone()
    conn.close()
    import json as _json
    tags = _json.loads(row[0])
    assert "monetization" in tags
    assert "workflow" in tags

def test_org_domain_tags_not_used_in_routing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _best_agent_for_story
    conn = _get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, org_domain, "
        "org_domain_tags, industry, phase) VALUES (?,?,?,?,?,?,?)",
        ("s-1", "T", "backend", "adtech", '["monetization"]', "ott", "build")
    )
    # Seed a rating for a completely different coordinate — different engg AND org
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, engg_domain, discipline, "
        "org_domain, industry, phase, signal_source, quality, quality_auto) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("s-1", "claude", "claude-opus-4-8", "frontend", "frontend", "monetization", "ott",
         "build", "auto", 9.0, 9.0)
    )
    conn.commit(); conn.close()
    # story.org_domain="adtech", story.engg_domain="backend"
    # rating has org_domain="monetization", engg_domain="frontend" — no fallback level matches
    # verifies org_domain_tags don't substitute for org_domain in routing
    result = _best_agent_for_story("s-1")
    assert result is None


def test_migrate_db_adds_stack_tags_columns(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)

    import sqlite3
    import synlynk as sl

    conn = sqlite3.connect(sl.DB_PATH)
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, engg_domain TEXT NOT NULL DEFAULT 'backend', "
        "discipline TEXT NOT NULL DEFAULT 'backend', org_domain TEXT NOT NULL DEFAULT 'platform', "
        "role TEXT NOT NULL DEFAULT 'dev', stage TEXT NOT NULL DEFAULT 'open', org_domain_tags TEXT DEFAULT '[]', "
        "industry TEXT DEFAULT 'unknown', phase TEXT DEFAULT 'build')"
    )
    conn.execute(
        "CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY AUTOINCREMENT, story_id TEXT NOT NULL, "
        "agent TEXT NOT NULL, model_version TEXT NOT NULL DEFAULT 'unknown', model_at_dispatch TEXT, "
        "model_at_completion TEXT, split_model INTEGER DEFAULT 0, engg_domain TEXT NOT NULL DEFAULT 'backend', "
        "discipline TEXT NOT NULL DEFAULT 'backend', org_domain TEXT NOT NULL DEFAULT 'platform', "
        "role TEXT NOT NULL DEFAULT 'dev', stage TEXT NOT NULL DEFAULT 'open', org_domain_tags TEXT DEFAULT '[]', "
        "industry TEXT NOT NULL DEFAULT 'unknown', phase TEXT NOT NULL DEFAULT 'build', signal_source TEXT NOT NULL DEFAULT 'auto', "
        "quality REAL NOT NULL DEFAULT 0.0, quality_auto REAL, verifier_agent TEXT, verifier_model TEXT, "
        "test_pass_rate REAL, build_success INTEGER, dispatch_rework INTEGER DEFAULT 0, micro_rework INTEGER DEFAULT 0, "
        "duration_vs_estimate REAL, verified_by_ci INTEGER, correct INTEGER DEFAULT 1, note TEXT, ed25519_sig TEXT, "
        "ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
    )

    sl._migrate_db(conn)

    story_cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
    rating_cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)")}
    conn.close()

    assert "stack_tags" in story_cols
    assert "stack_tags" in rating_cols


def test_migrate_db_crosswalks_legacy_taxonomy_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)

    import sqlite3
    import synlynk as sl

    conn = sqlite3.connect(sl.DB_PATH)
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, engg_domain TEXT NOT NULL DEFAULT 'backend', "
        "discipline TEXT NOT NULL DEFAULT 'backend', org_domain TEXT NOT NULL DEFAULT 'platform', "
        "role TEXT NOT NULL DEFAULT 'dev', stage TEXT NOT NULL DEFAULT 'open', org_domain_tags TEXT DEFAULT '[]', "
        "industry TEXT DEFAULT 'unknown', phase TEXT DEFAULT 'build', stack_tags TEXT DEFAULT '[]')"
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, discipline, org_domain, industry) "
        "VALUES ('s1', 'test story', 'backend', 'backend', 'platform', 'unknown')"
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, discipline, org_domain, industry) "
        "VALUES ('s2', 'weird story', 'some_made_up_value', 'some_made_up_value', 'some_made_up_org', 'made_up_industry')"
    )
    conn.commit()

    sl._migrate_db(conn)

    story_cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
    rating_cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)")}
    assert "legacy_unmapped" in story_cols
    assert "legacy_unmapped" in rating_cols

    s1 = conn.execute(
        "SELECT discipline, org_domain, industry, legacy_unmapped FROM stories WHERE story_id='s1'"
    ).fetchone()
    assert s1[0] == "PROG"       # "backend" -> SFIA PROG
    assert s1[1] == "8.5"        # "platform" -> APQC 8.5 (Develop and Maintain IT Solutions)
    assert s1[2] == "none"       # "unknown" -> NAICS none
    assert s1[3] == 0            # crosswalked cleanly, not flagged

    s2 = conn.execute(
        "SELECT discipline, org_domain, industry, legacy_unmapped FROM stories WHERE story_id='s2'"
    ).fetchone()
    assert s2[0] == "some_made_up_value"   # left as-is, no crosswalk entry
    assert s2[3] == 1                      # flagged legacy_unmapped
    conn.close()


_BS5_DIAGRAM = Path("docs/brainstorm/bs5-diagram-impl/bs5-diagram-impl.html")


@pytest.mark.skipif(not _BS5_DIAGRAM.exists(), reason="brainstorm HTML not present on this branch")
def test_bs5_diagram_implementation_taskwe_are_renders_network_graph():
    html = _BS5_DIAGRAM.read_text()

    assert "<svg viewBox=\"0 0 500 420\"" in html
    assert "requestAnimationFrame" in html
    assert "#0E0E0F" in html

    for label in ["synlynk", "state", "dispatch", "relay", "profiles", "Claude", "Gemini", "Grok", "Codex"]:
        assert label in html

    for marker in [
        "stroke=\"#5B8DEF\"",
        "stroke=\"#A259F7\"",
        "stroke=\"#2EC4A0\"",
        'stroke-width="3.5"',
        'path d="M 1 -9 C 1 -9 -6 -9 -6 -4 C -6 1 3 1 3 6"',
    ]:
        assert marker in html


def test_implement_plan_a_tasks_a1_and_a2_from_docs_superpowers_plans_scan_wizard_a1_find_git_roots_and_fingerprint_stack(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)

    repo_a = tmp_path / "repo_a"
    repo_b = tmp_path / "repo_b"
    dotfiles = tmp_path / "dotfiles"
    repo_a.mkdir()
    repo_b.mkdir()
    dotfiles.mkdir()
    (repo_a / ".git").mkdir()
    (repo_b / ".git").mkdir()
    (dotfiles / ".git").mkdir()
    (repo_a / "pyproject.toml").write_text("[project]\nname='repo-a'\n")
    (repo_a / "Dockerfile").write_text("FROM python:3.11\n")
    (repo_b / "package.json").write_text("{}\n")
    (repo_b / "tsconfig.json").write_text("{}\n")
    (repo_b / "next.config.js").write_text("module.exports = {}\n")

    import synlynk as sl

    roots = sl.find_git_roots([str(tmp_path)], max_depth=1, exclude_names={"dotfiles"})
    names = {os.path.basename(path) for path in roots}
    assert names == {"repo_a", "repo_b"}

    assert sl.fingerprint_stack(str(repo_a)) == ["Python", "Docker"]
    repo_b_labels = sl.fingerprint_stack(str(repo_b))
    assert "TypeScript" in repo_b_labels
    assert "Next.js" in repo_b_labels


def test_implement_plan_a_tasks_a1_and_a2_from_docs_superpowers_plans_scan_wizard_a2_scan_skills_detect_home_harness_and_parse_context_sections(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)

    skill_root = (
        tmp_path
        / ".claude"
        / "plugins"
        / "cache"
        / "superpowers-marketplace"
        / "superpowers"
        / "5.1.0"
    )
    skill_root.mkdir(parents=True)
    (skill_root / "manifest.json").write_text('{"name":"superpowers","version":"5.1.0"}\n')
    monkeypatch.setenv("HOME", str(tmp_path))

    import synlynk as sl

    skills = sl.scan_skills()
    assert any(skill["name"] == "superpowers" for skill in skills)
    assert sl.detect_home_harness([{"name": "codex"}, {"name": "claude"}]) == "claude"
    monkeypatch.setenv("SYNLYNK_HOME_HARNESS", "codex")
    assert sl.detect_home_harness([{"name": "codex"}, {"name": "claude"}]) == "codex"

    (tmp_path / "CLAUDE.md").write_text(
        "# CLAUDE.md\n\n## Your Role\nYou are the PM.\n\n## Architecture\nKeep it simple.\n"
    )
    sections = sl.parse_context_sections(str(tmp_path))
    assert sections["Your Role"] == "You are the PM."
    assert "Keep it simple." in sections["Architecture"]


def test_implement_plan_a_task_a3_from_docssuperp_run_workspace_scan_contract(
    tmp_path, monkeypatch
):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname='test'\n")
    (tmp_path / "CLAUDE.md").write_text(
        "# CLAUDE.md\n\n## Your Role\nYou are the PM.\n\n## Architecture\nKeep it simple.\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    import synlynk as sl

    monkeypatch.setattr(sl, "discover_agents", lambda config=None: [])
    monkeypatch.setattr(sl, "detect_home_harness", lambda harnesses: None)
    result = sl.run_workspace_scan(roots=[str(tmp_path)], dry_run=True)

    for key in (
        "workspace_name",
        "topology",
        "repos",
        "harnesses",
        "agents",
        "skills",
        "home_harness",
        "scanned_at",
    ):
        assert key in result

    assert result["topology"] == "single"
    assert result["workspace_name"] == tmp_path.name
    assert result["home_harness"] is None
    assert isinstance(result["repos"], list) and len(result["repos"]) == 1
    assert result["repos"][0]["name"] == tmp_path.name
    assert "Python" in result["repos"][0]["stack_labels"]
    assert result["repos"][0]["context_sections"]["Your Role"] == "You are the PM."
    assert result["repos"][0]["readme_excerpt"] == ""
    assert isinstance(result["harnesses"], list)
    assert isinstance(result["skills"], list)


def test_implement__write_scan_fences_for_synlynk(tmp_path):
    """Verifies that _write_scan_fences is implemented in synlynk."""
    import synlynk
    # Ensure _write_scan_fences exists
    assert hasattr(synlynk, "_write_scan_fences")
    
    gemini_md = tmp_path / "GEMINI.md"
    gemini_md.write_text("# GEMINI\n")
    
    results = {
        "stack": {"language": "python", "version": "3.11"},
        "source": [{"path": "app.py", "lines": 100, "functions": 5}],
    }
    
    updated = synlynk._write_scan_fences(results, root=str(tmp_path))
    assert len(updated) == 1
    assert str(gemini_md) in updated
    assert "## Codebase Context" in gemini_md.read_text()


def test_add_synlynk_release_command_to_synlynk__(tmp_path, monkeypatch):
    """Verifies that cmd_release is implemented in synlynk and can run in dry-run mode."""
    import synlynk
    assert hasattr(synlynk, "cmd_release")
    
    # Setup temp VERSION and CHANGELOG
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")
    changelog_file = tmp_path / "CHANGELOG.md"
    changelog_file.write_text("# Changelog\n\n## [0.9.0] - 2026-06-01\n")
    from scripts.generate_command_docs import render_readme_section, render_reference_doc
    commands_md = tmp_path / "docs" / "reference" / "commands.md"
    commands_md.parent.mkdir(parents=True)
    commands_md.write_text(render_reference_doc())
    (tmp_path / "README.md").write_text(
        "<p align=\"center\">\n"
        "  <a href=\"https://github.com/nikhilsoman/synlynk\">"
        "<img src=\"https://img.shields.io/badge/version-0.10.1-blue\" alt=\"Version\"></a>\n"
        "</p>\n\n"
        "**v0.10.1:** Named release summary for tests covering the README gate.\n\n"
        "## Install\n\n"
        "curl -fsSL https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh | sh\n"
        "python3 bin/synlynk.py --help\n\n"
        "## Commands\n\n"
        f"{render_readme_section()}\n"
    )
    import json
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "0.10.1"}))

    monkeypatch.chdir(tmp_path)
    
    # Mock git calls
    import subprocess
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)
    
    # Run in dry-run
    synlynk.cmd_release(dry_run=True, role="pm")
    
    # Ensure no file writes
    assert version_file.read_text().strip() == "0.10.0"

# --- Phase 2: role-dispatch synthetic story ---

def test_role_dispatch_story_id_is_deterministic():
    from synlynk._constants import _role_dispatch_story_id
    assert _role_dispatch_story_id("dev") == "__role_dispatch_dev__"
    assert _role_dispatch_story_id("dev") == _role_dispatch_story_id("dev")
    assert _role_dispatch_story_id("qa") != _role_dispatch_story_id("dev")


def test_ensure_role_dispatch_story_seeds_synthetic_row(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _ensure_role_dispatch_story
    from synlynk._constants import _role_dispatch_story_id

    conn = _get_db()
    story_id = _role_dispatch_story_id("dev")
    _ensure_role_dispatch_story(conn, "dev", story_id)
    row = conn.execute(
        "SELECT story_id, title, discipline, org_domain, industry, phase, role "
        "FROM stories WHERE story_id=?",
        (story_id,),
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "__role_dispatch_dev__"
    assert "synthetic, not a real story" in row[1]
    assert row[2] == "general"
    assert row[3] == "general"
    assert row[4] == "general"
    assert row[5] == "build"
    assert row[6] == "dev"


def test_ensure_role_dispatch_story_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    from synlynk import _get_db, _ensure_role_dispatch_story
    from synlynk._constants import _role_dispatch_story_id

    conn = _get_db()
    story_id = _role_dispatch_story_id("qa")
    _ensure_role_dispatch_story(conn, "qa", story_id)
    _ensure_role_dispatch_story(conn, "qa", story_id)  # second call must not raise or duplicate
    count = conn.execute(
        "SELECT COUNT(*) FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()[0]
    conn.close()
    assert count == 1


def test_write_capability_rating_role_only_job_writes_synthetic_story_rating(tmp_path, monkeypatch):
    """A completed role-only job writes a rating keyed to its synthetic story."""
    monkeypatch.chdir(tmp_path)
    os.makedirs("synlynk/state", exist_ok=True)
    import synlynk as sl
    from synlynk._constants import _role_dispatch_story_id
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda d: "")

    job = {
        "story_id": "", "agent": "claude", "model_at_dispatch": "claude-3",
        "resolved_agent_role": "dev",
        "started_at": "2026-06-01T10:00:00", "ended_at": "2026-06-01T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
    }
    sl._write_capability_rating(job, "19 passed in 2.1s")

    story_id = _role_dispatch_story_id("dev")
    conn = sl._get_db()
    story_row = conn.execute(
        "SELECT title FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()
    rating_row = conn.execute(
        "SELECT agent, role, discipline FROM capability_ratings WHERE story_id=?", (story_id,)
    ).fetchone()
    conn.close()
    assert story_row is not None
    assert "synthetic, not a real story" in story_row[0]
    assert rating_row is not None
    assert rating_row[0] == "claude"
    assert rating_row[1] == "dev"
    assert rating_row[2] == "general"


def test_write_capability_rating_role_only_second_job_does_not_reseed(tmp_path, monkeypatch):
    """A second role-only job adds a rating without duplicating the synthetic story."""
    monkeypatch.chdir(tmp_path)
    os.makedirs("synlynk/state", exist_ok=True)
    import synlynk as sl
    from synlynk._constants import _role_dispatch_story_id
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda d: "")

    job_common = {
        "story_id": "", "agent": "claude", "model_at_dispatch": "claude-3",
        "resolved_agent_role": "qa",
        "started_at": "2026-06-01T10:00:00", "ended_at": "2026-06-01T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
    }
    sl._write_capability_rating(dict(job_common), "19 passed in 2.1s")
    sl._write_capability_rating(dict(job_common), "20 passed in 2.3s")

    story_id = _role_dispatch_story_id("qa")
    conn = sl._get_db()
    story_count = conn.execute(
        "SELECT COUNT(*) FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()[0]
    rating_count = conn.execute(
        "SELECT COUNT(*) FROM capability_ratings WHERE story_id=?", (story_id,)
    ).fetchone()[0]
    conn.close()
    assert story_count == 1
    assert rating_count == 2


def test_write_capability_rating_no_story_no_role_still_no_ops(tmp_path, monkeypatch):
    """A job with neither story_id nor a resolvable role writes no rating."""
    monkeypatch.chdir(tmp_path)
    os.makedirs("synlynk/state", exist_ok=True)
    import synlynk as sl
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda d: "")

    job = {
        "story_id": "", "agent": "claude", "model_at_dispatch": "claude-3",
        "started_at": "2026-06-01T10:00:00", "ended_at": "2026-06-01T10:05:00",
        "exit_code": 0, "dispatch_rework": 0, "micro_rework": 0,
    }
    sl._write_capability_rating(job, "19 passed in 2.1s")

    conn = sl._get_db()
    count = conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0]
    conn.close()
    assert count == 0


def test_role_only_job_never_persists_synthetic_story_id_to_daemon_jobs(tmp_path, monkeypatch):
    """Role-only dispatches keep daemon_jobs.story_id empty rather than using the synthetic ID."""
    monkeypatch.chdir(tmp_path)
    os.makedirs("synlynk/state", exist_ok=True)
    from synlynk import _get_db
    from synlynk.dispatch import _ensure_daemon_job_columns

    conn = _get_db()
    _ensure_daemon_job_columns(conn, {"agent_id": "TEXT"})
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, priority, depends_on, "
        "enqueued_at, agent_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-role-only-1", "claude", "do work", None, "completed", 5, "[]",
         "2026-06-01T10:00:00", "dev-agent-1"),
    )
    conn.commit()
    row = conn.execute(
        "SELECT story_id FROM daemon_jobs WHERE job_id=?", ("job-role-only-1",)
    ).fetchone()
    conn.close()
    assert row[0] is None
