import io
import json
import os
import sqlite3
import sys
import time
from contextlib import redirect_stdout

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def db(tmp_path):
    from synlynk.db import _migrate_db

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    _migrate_db(conn)
    yield conn
    conn.close()


def _write_config(tmp_path, dispatch_mode="daily-grind"):
    os.makedirs(tmp_path / ".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "config.json").write_text(
        json.dumps({"budget": {"limit_usd": 10, "limit_requests": 100}, "dispatch_mode": dispatch_mode})
    )


def _seed_probe_row(db, harness_name):
    import synlynk

    baseline = synlynk.HARNESS_CAPABILITY_BASELINES[harness_name]
    db.execute(
        """
        INSERT OR REPLACE INTO harness_records (
            harness_name, installed_version, compliance_status,
            active_contract, active_flags, capability_hash, last_probe_at
        ) VALUES (?, ?, 'ok', ?, ?, ?, ?)
        """,
        (harness_name, "1.0.0",
            json.dumps(baseline["headless_contract"]),
            json.dumps(baseline["dispatch_flags"]),
            "seeded-probe",
            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.localtime()),
        ),
    )
    db.commit()


def test_harness_status_table_exists(db):
    row = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='harness_status'"
    ).fetchone()
    assert row is not None


def test_cycle_capability_table_exists(db):
    row = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='cycle_capability'"
    ).fetchone()
    assert row is not None


def test_harness_status_columns(db):
    cols = {r[1] for r in db.execute("PRAGMA table_info(harness_status)")}
    required = {
        "harness_name", "attach_rate_24h", "attach_point_in_time", "adherence_score",
        "completion_rate_24h", "rescue_count_24h", "output_velocity_p50",
        "installed_version", "latest_version", "plan_tier", "plan_type",
        "ctx_window_tokens", "read_budget_tokens", "write_budget_tokens",
        "tool_budget_count", "tc1_status", "tc2_status", "tc3_status", "tc4_status",
        "harness_compat_score", "last_probe_at", "last_telemetry_at",
    }
    assert required <= cols


def test_cycle_capability_columns(db):
    cols = {r[1] for r in db.execute("PRAGMA table_info(cycle_capability)")}
    required = {"harness_name", "cycle", "support", "notes", "verb_count", "full_count", "partial_count", "updated_at"}
    assert required <= cols


def test_load_config_defaults_dispatch_mode(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from synlynk import load_config

    config = load_config()
    assert config["dispatch_mode"] == "daily-grind"


def test_config_set_dispatch_mode(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "config.json").write_text(json.dumps({"budget": {"limit_usd": 10, "limit_requests": 100}}))
    from synlynk import cmd_config_set

    cmd_config_set("dispatch_mode", "eco")
    config = json.loads((tmp_path / ".synlynk" / "workspace.json").read_text())
    assert config["dispatch_mode"] == "eco"


def test_classify_task_type():
    from synlynk.status import _classify_task_type

    assert _classify_task_type("implement the new dispatch system") == "implement"
    assert _classify_task_type("review this PR and check for bugs") == "review"
    assert _classify_task_type("do some random thing") == "default"


def test_estimate_dispatch_tokens():
    from synlynk.status import estimate_dispatch_tokens

    small = estimate_dispatch_tokens("fix bug", "short context", "claude")
    assert small["input"] < 10_000
    assert small["output"] > 0
    assert small["tools"] >= 0

    big_context = "word " * 400_000
    large = estimate_dispatch_tokens("implement feature", big_context, "claude")
    assert large["input"] > 400_000


def test_review_estimate_includes_expected_repository_reads():
    from synlynk.status import estimate_dispatch_tokens

    prompt_only = estimate_dispatch_tokens("review this small function", "", "codex")
    two_file = estimate_dispatch_tokens(
        "review PR #1818", "", "codex", task_type="review", target_diff_size=2
    )

    assert two_file["task_type"] == "review"
    assert two_file["target_diff_size"] == 2
    assert two_file["read_allowance"] > 0
    assert two_file["input"] > prompt_only["input"]
    assert two_file["input"] >= two_file["read_allowance"]


def test_review_estimate_does_not_count_digit_attached_to_file_text():
    from synlynk.status import estimate_dispatch_tokens

    attached = estimate_dispatch_tokens("review the 2file marker", "", "codex")
    separated = estimate_dispatch_tokens("review scope to 2 files", "", "codex")

    assert attached["target_diff_size"] == 1
    assert separated["target_diff_size"] == 2


def test_problem_file_count_prose_does_not_inflate_diff_estimate():
    """gh:#2218 — digits+'file' that describe a bug are not a scope marker."""
    from synlynk.status import estimate_dispatch_tokens

    prose = estimate_dispatch_tokens(
        "review why the diff touched 14 files when it should have touched 2",
        "",
        "codex",
        task_type="review",
    )
    scoped = estimate_dispatch_tokens(
        "review scope to 2 files",
        "",
        "codex",
        task_type="review",
    )

    assert prose["target_diff_size"] == 1
    assert prose["input"] < scoped["input"] + 20_000 * 10
    assert scoped["target_diff_size"] == 2


def test_explicit_implement_task_type_ignores_review_keywords(db, tmp_path, monkeypatch):
    """gh:#2233 — --task-type implement must not be reclassified from prompt text."""
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    db.execute(
        "INSERT OR REPLACE INTO harness_status "
        "(harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) "
        "VALUES (?,?,?,?)",
        ("codex", 110_000, 16_000, 128),
    )
    db.commit()
    prompt = "review the PR thoroughly; the bug report mentions 14 files"
    result = _dispatch_capacity_check(
        "codex", prompt, prompt, db, task_type="implement",
    )
    assert result["passed"] is True


def test_get_avg_tool_calls_default():
    from synlynk.status import _get_avg_tool_calls

    assert _get_avg_tool_calls("claude", db_conn=None) == 25.0


def test_compute_cycle_capability_upserts(db):
    import time as _t
    from synlynk.status import _compute_cycle_capability

    now = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
    db.execute(
        "INSERT INTO harness_verb_map (synlynk_verb, verb_category, harness_name, verb, cycle_hint, support, notes, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        ("dispatch.task", "dispatch", "testbot", "dispatch.task", "work", "full", "", now),
    )
    db.commit()
    result = _compute_cycle_capability("testbot", db)
    assert result["execute"]["support"] == "full"
    row = db.execute(
        "SELECT support, verb_count, full_count FROM cycle_capability WHERE harness_name='testbot' AND cycle='execute'"
    ).fetchone()
    assert row[0] == "full"
    assert row[1] >= 1
    assert row[2] >= 1


def test_harness_snapshot_empty(tmp_path):
    from synlynk.hud import HarnessSnapshot

    snap = HarnessSnapshot(str(tmp_path / "missing.db"))
    assert snap.load() == {}


def test_harness_snapshot_loads_rows(db, tmp_path):
    from synlynk.hud import HarnessSnapshot

    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, attach_point_in_time, installed_version) VALUES (?,?,?)",
        ("claude", 1, "1.2.3"),
    )
    db.commit()
    snap = HarnessSnapshot(str(tmp_path / "state.db"))
    data = snap.load()
    assert "claude" in data
    assert data["claude"]["attach_point_in_time"] == 1


def test_format_status_terminal_structure(db):
    from synlynk.status import _format_status_terminal

    rows = [{"harness_name": "claude", "attach_rate_24h": 1.0, "attach_point_in_time": 1, "completion_rate_24h": 0.99, "installed_version": "1.2.3", "latest_version": "1.2.3"}]
    cycle_map = {"claude": {c: "full" for c in ["goal", "open", "visualize", "execute", "release", "notify", "sustain"]}}
    output = _format_status_terminal(rows, cycle_map, 4.2, "daily-grind", 0)
    assert "HEADLESS EFFICIENCY" in output
    assert "4.2×" in output
    assert "FLEET" in output
    assert "CAPACITY" in output
    assert "CYCLE CAPABILITY" in output
    assert "SENTINELS" in output


def test_format_status_terminal_reports_unknown_capacity_as_unknown(monkeypatch):
    # Muse now carries a provisional Codex-equivalent row (see
    # test_muse_has_nonzero_dispatch_capacity); this keeps the original
    # coverage that an unmeasured (None) capacity renders "unknown", never "0K".
    from synlynk import status
    from synlynk.status import _format_status_terminal

    monkeypatch.setitem(status.TIER1_CAPACITY, "muse", {
        "ctx_window_tokens": None, "read_budget_tokens": None,
        "write_budget_tokens": None, "tool_budget_count": None,
    })
    rows = [{"harness_name": "muse", "fleet_tier": "experimental", "installed_version": "1.4.12"}]
    output = _format_status_terminal(rows, {}, 1.0, "daily-grind", 0)

    assert "muse         experimental" in output
    capacity_line = next(line for line in output.splitlines() if line.startswith("  muse") and "experimental" not in line)
    assert capacity_line.count("unknown") == 4
    assert "0K" not in capacity_line


def test_format_status_terminal_shows_rates_updated_date():
    from synlynk.status import _format_status_terminal

    rows = [{"harness_name": "claude", "attach_rate_24h": 1.0, "attach_point_in_time": 1, "completion_rate_24h": 0.99, "installed_version": "1.2.3", "latest_version": "1.2.3"}]
    cycle_map = {"claude": {c: "full" for c in ["goal", "open", "visualize", "execute", "release", "notify", "sustain"]}}
    output = _format_status_terminal(rows, cycle_map, 4.2, "daily-grind", 0, rates_updated_at="2026-07-13")
    assert "RATES   updated 2026-07-13" in output


def test_format_status_terminal_shows_rates_never_updated_warning():
    from synlynk.status import _format_status_terminal

    rows = [{"harness_name": "claude", "attach_rate_24h": 1.0, "attach_point_in_time": 1, "completion_rate_24h": 0.99, "installed_version": "1.2.3", "latest_version": "1.2.3"}]
    cycle_map = {"claude": {c: "full" for c in ["goal", "open", "visualize", "execute", "release", "notify", "sustain"]}}
    output = _format_status_terminal(rows, cycle_map, 4.2, "daily-grind", 0)
    assert "RATES   never updated ⚠ (hardcoded defaults)" in output


def test_format_status_terminal_shows_host_auth_audit_summary():
    from synlynk.status import _format_status_terminal

    events = [{
        "type": "gh_host_auth",
        "recorded_at": "2026-10-06T01:02:03Z",
        "actor": "operator",
        "repo": "nikhilsoman/synlynk",
    }]
    output = _format_status_terminal(
        [], {}, 1.0, "daily-grind", 0, host_auth_events=events
    )

    assert "GH HOST AUTH  1 call(s); latest 2026-10-06T01:02:03Z" in output
    assert "by operator on nikhilsoman/synlynk" in output


def test_format_status_json_valid():
    from synlynk.status import _format_status_terminal

    rows = [{"harness_name": "claude", "attach_rate_24h": 1.0, "attach_point_in_time": 1, "completion_rate_24h": None, "installed_version": "1.2.3", "latest_version": None}]
    output = _format_status_terminal(rows, {}, 1.0, "eco", 2, json_output=True)
    data = json.loads(output)
    assert data["fleet"]["dispatch_mode"] == "eco"
    assert data["sentinels_active"] == 2
    assert "headless_efficiency" in data


def test_format_status_json_includes_rates_updated_at():
    from synlynk.status import _format_status_terminal

    rows = [{"harness_name": "claude", "attach_rate_24h": 1.0, "attach_point_in_time": 1, "completion_rate_24h": None, "installed_version": "1.2.3", "latest_version": None}]
    output = _format_status_terminal(rows, {}, 1.0, "eco", 2, json_output=True, rates_updated_at="2026-07-13")
    data = json.loads(output)
    assert data["rates_updated_at"] == "2026-07-13"


def test_cmd_status_outputs_sections(tmp_path, monkeypatch, db):
    from synlynk.status import cmd_status

    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path)
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, attach_point_in_time, installed_version) VALUES (?,?,?)",
        ("claude", 1, "1.2.3"),
    )
    db.commit()
    buf = io.StringIO()
    with redirect_stdout(buf):
        cmd_status(db_conn=db, json_output=False)
    output = buf.getvalue()
    assert "HEADLESS EFFICIENCY" in output
    assert "FLEET" in output
    assert "CYCLE CAPABILITY" in output


def test_cmd_status_json_output(tmp_path, monkeypatch, db):
    from synlynk.status import cmd_status

    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, dispatch_mode="eco")
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, attach_point_in_time, installed_version) VALUES (?,?,?)",
        ("claude", 1, "1.2.3"),
    )
    db.commit()
    buf = io.StringIO()
    with redirect_stdout(buf):
        cmd_status(db_conn=db, json_output=True)
    data = json.loads(buf.getvalue())
    assert data["fleet"]["dispatch_mode"] == "eco"
    assert "cycle_capability" in data


def test_cmd_status_json_output_reads_rates_from_file(tmp_path, monkeypatch, db):
    from synlynk.status import cmd_status

    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path)
    os.makedirs(tmp_path / ".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "model_rates.json").write_text(
        json.dumps({
            "rates_updated_at": "2026-07-13",
            "unit": "usd_per_1k_tokens",
            "models": {},
            "default": {"input": 0.003, "output": 0.015, "cache_read": 0.0000003},
            "billing_mode": {"default": "subscription", "local": "actual"},
        })
    )
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, attach_point_in_time, installed_version) VALUES (?,?,?)",
        ("claude", 1, "1.2.3"),
    )
    db.commit()
    buf = io.StringIO()
    with redirect_stdout(buf):
        cmd_status(db_conn=db, json_output=True)
    data = json.loads(buf.getvalue())
    assert data["rates_updated_at"] == "2026-07-13"


def test_cmd_status_json_output_rates_null_when_no_file(tmp_path, monkeypatch, db):
    from synlynk.status import cmd_status

    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path)
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, attach_point_in_time, installed_version) VALUES (?,?,?)",
        ("claude", 1, "1.2.3"),
    )
    db.commit()
    buf = io.StringIO()
    with redirect_stdout(buf):
        cmd_status(db_conn=db, json_output=True)
    data = json.loads(buf.getvalue())
    assert data["rates_updated_at"] is None


def test_preflight_blocks_input_overflow(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "context.md").write_text("word " * 160_000)
    _seed_probe_row(db, "codex")
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)",
        ("codex", 110_000, 16_000, 128),
    )
    db.commit()
    result = _dispatch_capacity_check("codex", "word " * 160_000, "implement a feature", db)
    assert result["passed"] is False
    assert result["sentinel"] == "CAPACITY_EXCEEDED_INPUT"


def test_early_preflight_does_not_reject_stale_global_snapshot(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "context.md").write_text("word " * 160_000)
    _seed_probe_row(db, "codex")
    db.execute("INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)", ("codex", 110_000, 16_000, 128))
    db.commit()
    monkeypatch.setattr("synlynk.policy_gates.gate_mode", lambda *args: "observe")
    result = _preflight_dispatch("codex", [], db_conn=db, _task_hint="implement a feature")
    assert result["passed"] is True, result


def test_preflight_blocks_output_overflow(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    _seed_probe_row(db, "codex")
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)",
        ("codex", 110_000, 7_999, 128),
    )
    db.commit()
    result = _dispatch_capacity_check("codex", "implement a large complex system with many files", "implement a large complex system with many files", db)
    assert result["passed"] is False
    assert result["sentinel"] == "CAPACITY_EXCEEDED_OUTPUT"


def test_capacity_gate_ignores_stale_snapshot_and_checks_assembled_prompt(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "context.md").write_text("word " * 160_000)
    db.execute("INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)", ("codex", 110_000, 16_000, 128))
    db.commit()
    assert _dispatch_capacity_check("codex", "small final prompt", "implement feature", db)["passed"]
    result = _dispatch_capacity_check("codex", "pack " * 160_000, "implement feature", db)
    assert result["sentinel"] == "CAPACITY_EXCEEDED_INPUT"
    assert "prompt" in result["reason"] and "read allowance" in result["reason"]


def test_capacity_gate_uses_default_budget_without_database(tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    result = _dispatch_capacity_check("codex", "word " * 160_000, "implement feature", None)
    assert result["sentinel"] == "CAPACITY_EXCEEDED_INPUT"


def test_capacity_gate_counts_final_prompt_once(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    db.execute("INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)", ("codex", 110_000, 16_000, 128))
    db.commit()
    result = _dispatch_capacity_check("codex", "word " * 50_000, "implement feature", db)
    assert result["passed"] is True


def test_capacity_gate_honors_explicit_review_type(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _dispatch_capacity_check

    monkeypatch.chdir(tmp_path)
    db.execute("INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)", ("codex", 60_000, 16_000, 128))
    db.commit()
    result = _dispatch_capacity_check("codex", "Inspect this change", "Inspect this change", db, task_type="review")
    assert result["sentinel"] == "CAPACITY_EXCEEDED_INPUT"


def test_rejected_dispatch_cleanup_preserves_dirty_worktree(tmp_path, monkeypatch):
    import subprocess
    from synlynk.dispatch import _cleanup_rejected_dispatch_worktree

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", "initial"], check=True)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "worktrees" / "job-codex-job-test"
    branch = "job/codex/job-test"
    monkeypatch.setattr("synlynk.dispatch._job_worktree_details", lambda job, agent: (str(path), branch))
    subprocess.run(["git", "worktree", "add", "-qb", branch, str(path)], check=True)
    (path / "user-work.txt").write_text("keep")
    _cleanup_rejected_dispatch_worktree({"path": str(path), "branch": branch}, "job-test", "codex")
    assert (path / "user-work.txt").read_text() == "keep"


def test_rejected_dispatch_cleanup_removes_clean_owned_worktree(tmp_path, monkeypatch):
    import subprocess
    from synlynk.dispatch import _cleanup_rejected_dispatch_worktree

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", "initial"], check=True)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "worktrees" / "job-test"
    branch = "dispatch/codex/job-test"
    monkeypatch.setattr("synlynk.dispatch._job_worktree_details", lambda job, agent: (str(path), branch))
    monkeypatch.setattr("synlynk.worktree_lease.release_worktree_lease", lambda *args, **kwargs: True)
    subprocess.run(["git", "worktree", "add", "-qb", branch, str(path)], check=True)
    _cleanup_rejected_dispatch_worktree({"path": str(path), "branch": branch}, "job-test", "codex")
    assert not path.exists()
    assert subprocess.run(["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"]).returncode != 0


def test_rejected_dispatch_cleanup_preserves_ignored_user_file(tmp_path, monkeypatch):
    import subprocess
    from synlynk.dispatch import _cleanup_rejected_dispatch_worktree

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("private.txt\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", ".gitignore"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "initial"], check=True)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "worktrees" / "job-test"
    branch = "dispatch/codex/job-test"
    monkeypatch.setattr("synlynk.dispatch._job_worktree_details", lambda job, agent: (str(path), branch))
    subprocess.run(["git", "worktree", "add", "-qb", branch, str(path)], check=True)
    (path / "private.txt").write_text("keep")
    _cleanup_rejected_dispatch_worktree({"path": str(path), "branch": branch}, "job-test", "codex")
    assert (path / "private.txt").read_text() == "keep"


def test_rejected_dispatch_cleanup_preserves_log_before_removal(tmp_path, monkeypatch):
    """gh:#6168: the raw job log inside a rejected dispatch's worktree must be
    copied to a durable location before the worktree is removed."""
    import subprocess
    from synlynk.dispatch import _cleanup_rejected_dispatch_worktree

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(".synlynk/*\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", ".gitignore"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "initial"], check=True)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "worktrees" / "job-test"
    branch = "dispatch/codex/job-test"
    monkeypatch.setattr("synlynk.dispatch._job_worktree_details", lambda job, agent: (str(path), branch))
    monkeypatch.setattr("synlynk.worktree_lease.release_worktree_lease", lambda *args, **kwargs: True)
    subprocess.run(["git", "worktree", "add", "-qb", branch, str(path)], check=True)
    log_dir = path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-test.log").write_text("rejected dispatch raw log\n", encoding="utf-8")

    _cleanup_rejected_dispatch_worktree({"path": str(path), "branch": branch}, "job-test", "codex")

    assert not path.exists()
    durable = tmp_path / ".synlynk" / "logs" / "job-test.log"
    assert durable.exists()
    assert durable.read_text(encoding="utf-8") == "rejected dispatch raw log\n"


def test_preflight_warns_tool_pressure(db, tmp_path, monkeypatch):
    from synlynk.dispatch import _preflight_dispatch
    from synlynk.status import estimate_dispatch_tokens

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    _seed_probe_row(db, "claude")
    db.execute(
        "INSERT OR REPLACE INTO harness_status (harness_name, read_budget_tokens, write_budget_tokens, tool_budget_count) VALUES (?,?,?,?)",
        ("claude", 999_999, 999_999, 1),
    )
    db.commit()
    result = _preflight_dispatch("claude", [], db_conn=db, _task_hint="review this small function")
    assert "passed" in result
    assert estimate_dispatch_tokens("review this small function", "", "claude")["tools"] > 0


def test_probe_writes_status_and_cycle_capability(db, tmp_path, monkeypatch):
    from synlynk import probe as probe_mod

    monkeypatch.chdir(tmp_path)

    def fake_run(cmd, capture_output=False, text=False, timeout=None):
        if cmd[:2] == ["claude", "--version"]:
            return type("R", (), {"stdout": "claude 1.2.3\n", "returncode": 0, "stderr": ""})()
        if cmd[:3] == ["npm", "info", "@anthropic-ai/claude-code"]:
            return type("R", (), {"stdout": "1.2.4\n", "returncode": 0, "stderr": ""})()
        return type("R", (), {"stdout": "", "returncode": 0, "stderr": ""})()

    monkeypatch.setattr(probe_mod.subprocess, "run", fake_run)
    result = probe_mod._probe_agent("claude", db, fast_path_ok=False)
    assert result["status"] in {"ok", "degraded"}
    row = db.execute(
        "SELECT installed_version, ctx_window_tokens, read_budget_tokens FROM harness_status WHERE harness_name='claude'"
    ).fetchone()
    assert row is not None
    assert row[0] == "1.2.3"
    cycle_row = db.execute(
        "SELECT COUNT(*) FROM cycle_capability WHERE harness_name='claude'"
    ).fetchone()
    assert cycle_row[0] == 7


def test_dispatch_agent_records_dispatch_mode(monkeypatch, tmp_path):
    import synlynk
    from synlynk import dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "config.json").write_text(json.dumps({"dispatch_mode": "eco", "budget": {"limit_usd": 10, "limit_requests": 100}}))

    class FakeProc:
        pid = 12345

    saved = []
    monkeypatch.setattr(synlynk, "_load_jobs", lambda: [])
    monkeypatch.setattr(synlynk, "_save_jobs", lambda jobs: saved.extend(jobs))
    monkeypatch.setattr(synlynk, "_count_dispatch_rework", lambda _story_id: 0)
    monkeypatch.setattr(synlynk, "_best_agent_for_story", lambda _story_id: None)
    monkeypatch.setattr(synlynk, "_get_db", lambda: None)
    monkeypatch.setattr(synlynk, "_preflight_dispatch", lambda **kwargs: {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(synlynk, "_load_agent_profile", lambda _agent: {})
    monkeypatch.setattr(synlynk, "_probe_model_version", lambda _agent, _cli: "model")
    monkeypatch.setattr(synlynk, "_warn_context_size", lambda _context: None)
    monkeypatch.setattr(synlynk, "_relevant_files_for_story", lambda _story_id: [])
    monkeypatch.setattr(synlynk, "_verify_contract_for_story", lambda _story_id, _task: "")
    monkeypatch.setattr(synlynk, "generate_context", lambda scope="full", out_path=None: "")
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())

    job = synlynk.dispatch_agent("codex", "fix bug")
    assert job["dispatch_mode"] == "eco"
    assert saved[0]["dispatch_mode"] == "eco"


def test_exec_command_telemetry_enrichment(monkeypatch, tmp_path):
    import synlynk
    from synlynk import dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    captured = []
    monkeypatch.setattr(synlynk, "generate_context", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "check_budgets", lambda: None, raising=False)
    monkeypatch.setattr(synlynk, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(synlynk, "set_state", lambda *_a, **_kw: None)
    monkeypatch.setattr(synlynk, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(synlynk, "update_costs", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(synlynk, "extract_tokens", lambda text, agent=None: (0, 0), raising=False)
    monkeypatch.setattr(synlynk, "get_username", lambda: "nikhil")
    monkeypatch.setattr(synlynk, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(synlynk, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(synlynk, "WatchDaemon", None)
    monkeypatch.setattr(synlynk, "log_telemetry_event", lambda event: captured.append(event))

    exit_code = dispatch_mod.exec_command(["python3", "-c", "print('Tool: one');print('tool_use')", "--print"])
    assert exit_code == 0
    event = captured[-1]
    assert event["first_output_at"] is not None
    assert event["tool_call_count"] >= 2
    assert event["output_velocity_bpm"] is not None
    assert event["rescue_agent"] is None


def test_preflight_receives_real_db_conn(monkeypatch, tmp_path, db):
    """dispatch_agent() passes a real db_conn to _preflight_dispatch, not None."""
    import synlynk
    from synlynk import dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    (tmp_path / ".synlynk" / "config.json").write_text(
        json.dumps({"dispatch_mode": "daily-grind", "budget": {"limit_usd": 10, "limit_requests": 100}})
    )

    received = {}

    def fake_preflight(harness_name, dispatch_flags, db_conn=None, _task_hint=""):
        received["db_conn"] = db_conn
        return {"passed": True, "sentinel": None, "reason": None}

    class FakeProc:
        pid = 99999

    monkeypatch.setattr(synlynk, "_load_jobs", lambda: [])
    monkeypatch.setattr(synlynk, "_save_jobs", lambda jobs: None)
    monkeypatch.setattr(synlynk, "_count_dispatch_rework", lambda _story_id: 0)
    monkeypatch.setattr(synlynk, "_best_agent_for_story", lambda _story_id: None)
    monkeypatch.setattr(synlynk, "_get_db", lambda: db)
    monkeypatch.setattr(synlynk, "_preflight_dispatch", fake_preflight)
    monkeypatch.setattr(synlynk, "_load_agent_profile", lambda _agent: {})
    monkeypatch.setattr(synlynk, "_probe_model_version", lambda _agent, _cli: "model")
    monkeypatch.setattr(synlynk, "_warn_context_size", lambda _context: None)
    monkeypatch.setattr(synlynk, "_relevant_files_for_story", lambda _story_id: [])
    monkeypatch.setattr(synlynk, "_verify_contract_for_story", lambda _story_id, _task: "")
    monkeypatch.setattr(synlynk, "generate_context", lambda scope="full", out_path=None: "")
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())

    synlynk.dispatch_agent("codex", "fix a small bug")
    assert received["db_conn"] is db, "dispatch_agent must pass a real db_conn to _preflight_dispatch"
