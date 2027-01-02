import hashlib
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
import synlynk as sl

from synlynk.dispatch import _ensure_daemon_job_columns, _format_job_summary


def _seed_dispatch_stories(*story_ids):
    with closing(sl._get_db()) as conn, conn:
        conn.executemany("INSERT INTO stories (story_id) VALUES (?)", [(sid,) for sid in story_ids])


@pytest.mark.parametrize("alert_fails", [False, True])
@pytest.mark.parametrize("existing_reservation", [False, True])
def test_dispatch_rejects_oversized_assembled_prompt_before_spawn(project_dir, isolated_db, monkeypatch, alert_fails, existing_reservation):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(dispatch_mod, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True}, raising=False)
    monkeypatch.setattr(dispatch_mod, "_format_prompt_for_agent", lambda *a, **kw: "pack " * 160_000)
    monkeypatch.setattr(sl, "_format_prompt_for_agent", lambda *a, **kw: "pack " * 160_000, raising=False)
    if alert_fails:
        def fail_alert(*args, **kwargs):
            raise OSError("sentinel unavailable")
        monkeypatch.setattr(sl, "_write_sentinel_alert", fail_alert)
    conn = sl._get_db()
    if existing_reservation:
        from synlynk.quota import _open_reservation
        _open_reservation(conn, "codex", 1000, scope="session", job_id="job-capacity-test")
    with pytest.raises(RuntimeError, match="CAPACITY_EXCEEDED_INPUT|input tokens"):
        dispatch_mod.dispatch_agent("codex", "implement a feature", force_agent=True, context_mode="none", job_id="job-capacity-test", db_conn=conn)
    assert conn.execute("SELECT COUNT(*) FROM harness_reservations WHERE job_id=? AND status='open'", ("job-capacity-test",)).fetchone()[0] == int(existing_reservation)
    conn.close()


def test_dispatch_capacity_rejection_releases_coordinator_claim_for_retry(project_dir, isolated_db, monkeypatch):
    """gh:#6194: a story-scoped dispatch rejected by the capacity preflight
    (which runs after the coordinator attempt is already admitted) must not
    leave that attempt 'active' — otherwise an immediate retry on the same
    story is blocked by the ux_attempts_active unique index.
    """
    import synlynk.dispatch as dispatch_mod
    from synlynk import coordinator

    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(dispatch_mod, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True}, raising=False)
    monkeypatch.setattr(dispatch_mod, "_format_prompt_for_agent", lambda *a, **kw: "pack " * 160_000)
    monkeypatch.setattr(sl, "_format_prompt_for_agent", lambda *a, **kw: "pack " * 160_000, raising=False)

    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-capacity-retry')")
    conn.commit()

    with pytest.raises(RuntimeError, match="CAPACITY_EXCEEDED_INPUT|input tokens"):
        dispatch_mod.dispatch_agent(
            "codex", "implement a feature", story_id="story-capacity-retry",
            force_agent=True, context_mode="none", job_id="job-capacity-retry-test",
            db_conn=conn,
        )

    leaked = conn.execute(
        """SELECT COUNT(*) FROM attempts a
           JOIN work_item_aliases al ON al.work_item_id=a.work_item_id
           WHERE al.alias='story-capacity-retry' AND al.kind='story'
             AND a.purpose='build' AND a.status='active'"""
    ).fetchone()[0]
    assert leaked == 0, "rejected dispatch left an active coordinator attempt behind"

    retry = coordinator.gate_dispatch(
        conn, alias="story-capacity-retry", owner_session="retry-session",
        request_key="retry-key", role="dev", purpose="build", harness="codex",
        legacy_story=True,
    )
    assert retry["admitted"] is True
    conn.close()


@pytest.mark.parametrize("mode", ["none", "task", "full"])
def test_dispatch_uses_final_prompt_with_stale_snapshot_and_truncated_context(project_dir, isolated_db, monkeypatch, mode):
    import synlynk.dispatch as dispatch_mod
    import synlynk.pack as pack

    (project_dir / ".synlynk" / "context.md").write_text("stale " * 160_000)
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True}, raising=False)
    monkeypatch.setattr(sl, "_load_agent_profile", lambda agent: {"context_max_bytes": 12})
    monkeypatch.setattr(sl, "generate_context", lambda **kwargs: "first second third fourth")
    monkeypatch.setattr(pack, "synthesize_sub3k_context_pack", lambda *a, **kw: "PACK-MARKER")
    real_popen = subprocess.Popen

    class FakeProc:
        pid = 12345

    def popen(*args, **kwargs):
        if kwargs.get("start_new_session"):
            return FakeProc()
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)
    job = dispatch_mod.dispatch_agent("codex", "implement a feature", force_agent=True, context_mode=mode)
    prompt = open(job["prompt_file"]).read()
    assert "PACK-MARKER" in prompt
    assert "stale stale" not in prompt
    if mode == "none":
        assert "first second" not in prompt
    else:
        assert "first second" in prompt
        assert "third fourth" not in prompt


def test_dispatch_rejects_oversized_injected_pack(project_dir, isolated_db, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import synlynk.pack as pack

    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(sl, "_dispatch_capability_preflight", lambda *a, **kw: {"passed": True}, raising=False)
    monkeypatch.setattr(pack, "synthesize_sub3k_context_pack", lambda *a, **kw: "pack " * 160_000)
    with pytest.raises(RuntimeError, match="input tokens"):
        dispatch_mod.dispatch_agent("codex", "implement a feature", force_agent=True, context_mode="none")


def test_ensure_daemon_job_columns_reads_schema_once_and_adds_missing_columns():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY)")
    statements = []
    conn.set_trace_callback(statements.append)

    _ensure_daemon_job_columns(conn, {
        "context_mode": "TEXT",
        "impact_score": "INTEGER DEFAULT 0",
    })
    _ensure_daemon_job_columns(conn, {
        "context_mode": "TEXT",
        "impact_score": "INTEGER DEFAULT 0",
    })

    pragma_count = sum("PRAGMA table_info(daemon_jobs)" in statement for statement in statements)
    assert [row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)").fetchall()] == [
        "job_id", "context_mode", "impact_score"
    ]
    assert pragma_count == 2
    conn.close()


def test_dispatch_agent_rejects_explicit_incompatible_role(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    with pytest.raises(RuntimeError, match=r"correct role for task_type 'implement' is dev"):
        sl.dispatch_agent(
            "codex", "implement the feature", task_type="implement", role="pm",
            context_mode="none",
        )


def test_dispatch_agent_raises_when_task_type_not_in_policy_allocation_table(tmp_path, monkeypatch, isolated_db):
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    with pytest.raises(RuntimeError, match="not an authorized task_type"):
        sl.dispatch_agent(
            "codex", "do something", task_type="not_a_real_task_type",
            context_mode="none",
        )


def test_dispatch_agent_rejects_harness_without_adapter_before_opening_db(monkeypatch):
    import synlynk.dispatch as dispatch_mod

    baselines = dict(dispatch_mod.HARNESS_CAPABILITY_BASELINES)
    baselines["future-harness"] = {}
    original_pkg = dispatch_mod._pkg

    def package_value(name, default=None):
        if name == "HARNESS_CAPABILITY_BASELINES":
            return baselines
        if name == "_get_db":
            raise AssertionError("database must not be opened for an unregistered harness")
        return original_pkg(name, default)

    monkeypatch.setattr(dispatch_mod, "_pkg", package_value)
    monkeypatch.setattr(dispatch_mod, "resolve_dispatch_harness", lambda *args, **kwargs: "future-harness")

    with pytest.raises(ValueError, match="Harness 'future-harness' has no registered dispatch adapter"):
        dispatch_mod.dispatch_agent("future-harness", "run task", force_agent=True, context_mode="none")


def test_preflight_blocks_missing_instruction_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("# Claude")
    from synlynk.dispatch import _preflight_dispatch

    result = _preflight_dispatch("agy", [], root=str(tmp_path))
    assert result["passed"] is False
    assert result["sentinel"] == "INSTRUCTION_FILE_MISSING"
    assert "GEMINI.md" in result["reason"]

    result_forced = _preflight_dispatch("agy", [], root=str(tmp_path), force_agent=True)
    # With force_agent=True, instruction file check is bypassed (does not fail with INSTRUCTION_FILE_MISSING)
    assert result_forced.get("sentinel") != "INSTRUCTION_FILE_MISSING"


def test_dispatch_agent_sets_instruction_receipt_fields(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "AGENTS.md").write_text('<!-- synlynk:start version="0.13.0" tool="codex" -->\n')
    from synlynk.dispatch import dispatch_agent

    class FakeProc:
        pid = 999

    monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr("synlynk.dispatch._preflight_dispatch", lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr("synlynk.load_config", lambda: {"roles": {"codex": ["review"]}})

    job = dispatch_agent("codex", "review codebase", skip_preflight=True)
    assert job["instruction_file"] == "AGENTS.md"
    assert job["expected_instruction_version"] == "0.13.0"
    assert job["instruction_receipt"] is None


def test_dispatch_agent_injects_bound_skills_into_real_context_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "AGENTS.md").write_text('<!-- synlynk:start version="0.13.0" tool="codex" -->\n')
    (tmp_path / "project-docs").mkdir()
    from synlynk import agent_store
    from synlynk.charters import adapt_charters_for_installed_tools
    from synlynk.agent_cli import SEED_CHARTERS

    fake_home = tmp_path / "fake_home"
    monkeypatch.setattr("os.path.expanduser", lambda path: path.replace("~", str(fake_home)))
    agent_store.register_agent("dev-primary", [{"kind": "role_slug", "value": "dev"}])
    agent_store.propose_charter_revision(
        "dev-primary", SEED_CHARTERS["dev"], actor="test", parent_revision=0
    )
    monkeypatch.setattr("synlynk.tool_installer.is_tool_available", lambda tool: False)
    adapted = adapt_charters_for_installed_tools(dry_run=False)
    assert "test-driven-development" in adapted["dev"]["skills"]

    class FakeProc:
        pid = 12345
        returncode = 0

        def communicate(self, *args, **kwargs):
            return (b"", b"")

        def poll(self):
            return None

    monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        "synlynk.dispatch._preflight_dispatch",
        lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None},
    )
    worktree = tmp_path / "dispatch-worktree"
    (worktree / ".synlynk" / "contexts").mkdir(parents=True)
    monkeypatch.setattr(
        "synlynk.dispatch._create_job_worktree",
        lambda job_id, agent, base=None: {
            "path": str(worktree),
            "branch": f"dispatch/{agent}/{job_id}",
            "base_branch": None,
            "base_sha": None,
        },
    )

    job = sl.dispatch_agent(
        "codex", "implement the feature", role="dev", context_mode="full", skip_preflight=True
    )
    with open(job["context_file"]) as context_file:
        context = context_file.read()

    assert "## Bound Skills (required)" in context
    assert "- test-driven-development" in context
    assert "- systematic-debugging" in context


def test_preflight_blocks_missing_stitch_mcp_when_required(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "GEMINI.md").write_text("# Agy")
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.setattr("synlynk.doctor._run_tc8", lambda *a, **kw: {"passed": False, "error": "stitch MCP server not configured"})

    result = _preflight_dispatch("agy", [], root=str(tmp_path), declared_requires=["stitch"])
    assert result["passed"] is False
    assert result["sentinel"] == "MCP_SERVER_MISSING"
    assert "stitch" in result["reason"]

    result_forced = _preflight_dispatch("agy", [], root=str(tmp_path), declared_requires=["stitch"], force_agent=True)
    assert result_forced.get("sentinel") != "MCP_SERVER_MISSING"


def test_preflight_blocks_unavailable_local_capability(monkeypatch):
    from synlynk import local_agent
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.setattr(
        local_agent,
        "_load_local_config",
        lambda: {"endpoint": "http://127.0.0.1:8000", "models": []},
    )
    monkeypatch.setattr(
        local_agent,
        "_health_check",
        lambda endpoint, api_key=None: {"reachable": False, "error": "connection refused"},
    )

    result = _preflight_dispatch("local", [])

    assert result["passed"] is False
    assert result["sentinel"] == "LOCAL_CAPABILITY_UNAVAILABLE"
    assert "synlynk local doctor" in result["reason"]


def test_preflight_blocks_missing_local_config(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from synlynk.dispatch import _preflight_dispatch

    result = _preflight_dispatch("local", [])

    assert result["passed"] is False
    assert result["sentinel"] == "LOCAL_CAPABILITY_UNAVAILABLE"
    assert "configuration is unavailable" in result["reason"]


def test_preflight_blocks_local_config_without_endpoint(monkeypatch):
    from synlynk import local_agent
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.setattr(local_agent, "_load_local_config", lambda: {"models": []})

    result = _preflight_dispatch("local", [])

    assert result["passed"] is False
    assert result["sentinel"] == "LOCAL_CAPABILITY_UNAVAILABLE"
    assert "no oMLX endpoint" in result["reason"]


def test_preflight_blocks_missing_aider(monkeypatch):
    from synlynk import local_agent
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.setattr(
        local_agent,
        "_load_local_config",
        lambda: {"endpoint": "http://127.0.0.1:8000", "models": []},
    )
    monkeypatch.setattr(
        local_agent,
        "_health_check",
        lambda endpoint, api_key=None: {"reachable": True},
    )
    monkeypatch.setattr("synlynk.dispatch.shutil.which", lambda name: None if name == "aider" else "/usr/bin/orbctl")

    result = _preflight_dispatch("local", [])

    assert result["passed"] is False
    assert result["sentinel"] == "LOCAL_CAPABILITY_UNAVAILABLE"
    assert "requires `aider`" in result["reason"]


@pytest.mark.parametrize(
    "orb_health",
    [
        {"reachable": False, "error": "orbctl is not installed or not on PATH"},
        {"reachable": False, "error": "OrbStack is not running"},
    ],
    ids=["missing", "unhealthy"],
)
def test_preflight_blocks_missing_or_unhealthy_orbstack(monkeypatch, orb_health):
    from synlynk import local_agent
    from synlynk.dispatch import _preflight_dispatch

    monkeypatch.setattr(
        local_agent,
        "_load_local_config",
        lambda: {
            "endpoint": "http://127.0.0.1:8000",
            "models": [],
            "container_required": True,
        },
    )
    monkeypatch.setattr(
        local_agent,
        "_health_check",
        lambda endpoint, api_key=None: {"reachable": True},
    )
    monkeypatch.setattr("synlynk.dispatch.shutil.which", lambda name: "/usr/local/bin/aider")
    monkeypatch.setattr(local_agent, "_orbstack_health_check", lambda: orb_health)

    result = _preflight_dispatch("local", [])

    assert result["passed"] is False
    assert result["sentinel"] == "LOCAL_ORBSTACK_UNAVAILABLE"
    assert "requires OrbStack" in result["reason"]
    assert "orbctl" in result["reason"] or "not running" in result["reason"]


def test_fleet_parity_agy_stitch_mcp_integration_preflight_blocks(tmp_path, monkeypatch):
    test_preflight_blocks_missing_stitch_mcp_when_required(tmp_path, monkeypatch)


def test_format_prompt_for_agy_injects_stitch_tool_hint():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "agy", "some context", "story-1", "Design new checkout screen using stitch MCP", "", ""
    )
    assert "## Stitch MCP Tool Usage Note" in prompt
    assert "call_mcp_tool" in prompt
    assert "mcp__stitch__" in prompt


def test_fleet_parity_agy_stitch_mcp_integration_prompt_format():
    test_format_prompt_for_agy_injects_stitch_tool_hint()


def test_format_job_summary_flags_cancelled_github_mcp_write():
    summary = _format_job_summary(
        "job-gh-cancelled", "codex", None, 0, 1.0, 0, 0, 0.0,
        log_text='{"error":{"message":"user cancelled MCP tool call"}}',
    )

    assert "status:   OK (exit 0) — GH WRITE CANCELLED" in summary


@pytest.mark.parametrize("denials", [[], [{"tool_name": "Bash", "tool_use_id": "tool-1"}]])
def test_claude_receipt_only_summary_records_structured_diagnostics(denials, tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("HOME", str(tmp_path))
    session_id = "12345678-1234-1234-1234-123456789abc"
    transcript = tmp_path / ".claude" / "projects" / "project" / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True)
    content = [{"type": "tool_use", "id": "tool-1"}] if denials else []
    transcript.write_text(json.dumps({"type": "assistant", "message": {"id": "msg-1", "stop_reason": "end_turn", "content": content}}) + "\n")
    log = json.dumps({"type": "result", "session_id": session_id, "result":
                      "SYNLYNK_TASK_RECEIVED: abc", "permission_denials": denials})
    summary = _format_job_summary("job-receipt", "claude", None, 0, 1.0, 0, 0, 0.0, log_text=log)
    assert "stop_reason: end_turn" in summary
    assert f"tool_call_count: {len(denials)}" in summary
    assert f"permission_denials: {json.dumps(denials, sort_keys=True)}" in summary


def test_format_job_summary_does_not_false_positive_on_success():
    summary = _format_job_summary(
        "job-success", "codex", None, 0, 1.0, 0, 0, 0.0,
        log_text="review submitted successfully",
    )

    assert "status:   OK (exit 0)\n" in summary
    assert "GH WRITE CANCELLED" not in summary


def test_format_job_summary_does_not_double_flag_failed_job():
    summary = _format_job_summary(
        "job-gh-failed", "codex", None, 1, 1.0, 0, 0, 0.0,
        log_text='{"error":{"message":"user cancelled MCP tool call"}}',
    )

    assert "status:   FAILED (exit 1)" in summary
    assert "GH WRITE CANCELLED" not in summary


def test_grok_shell_denial_is_detected_even_when_wrapper_exits_zero():
    from synlynk.costs import _log_has_permission_denied_signature

    assert _log_has_permission_denied_signature(
        "Error: execution denied in headless sandbox"
    ) is True


def test_cli_dispatch_preview_preserves_flight_log(project_dir, monkeypatch):
    import synlynk.cli as cli_mod

    flight = project_dir / ".synlynk" / "flight.jsonl"
    flight.write_text('existing record\n')
    before = flight.read_bytes()
    cli_mod.main(["dispatch", "auto", "--task", "preview routing", "--dry-run"])
    assert flight.read_bytes() == before


def test_cli_dispatch_dry_run_prints_preview_and_creates_no_job(project_dir, monkeypatch, capsys):
    import synlynk as sl
    import synlynk.cli as cli_mod

    called = {"dispatch_agent": False}
    monkeypatch.setattr(sl, "dispatch_agent", lambda *a, **kw: called.__setitem__("dispatch_agent", True))
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "claude", "--task", "Fix issue #720", "--dry-run"],
    )

    cli_mod.main()

    captured = capsys.readouterr()
    assert called["dispatch_agent"] is False
    assert "agent:" in captured.out
    assert "claude" in captured.out
    assert "task_sha256:" in captured.out
    assert "no job, worktree, or cost entry created" in captured.out


def test_cli_dispatch_reports_deferred_job_without_assuming_started_pid(
    project_dir, monkeypatch, capsys
):
    import synlynk as sl
    import synlynk.cli as cli_mod

    monkeypatch.setattr(
        sl,
        "dispatch_agent",
        lambda *a, **kw: {
            "deferred": True,
            "reason": "local_concurrency",
            "job_id": "job-deferred",
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "local", "--task", "summarize a test log", "--force-agent"],
    )

    cli_mod.main()

    output = capsys.readouterr().out
    assert "[job-deferred] queued for retry (deferred: local_concurrency)" in output
    assert "dispatched  PID" not in output


@pytest.mark.parametrize("harness_args", [["auto"], []])
def test_cli_dispatch_uses_selected_harness_model(
    project_dir, monkeypatch, harness_args
):
    import synlynk as sl
    import synlynk.cli as cli_mod

    # Explicit auto routing opens the project database in read-only mode.
    state_db = project_dir / ".synlynk" / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(state_db))
    with closing(sl._get_db(db_path=str(state_db))):
        pass

    monkeypatch.setattr(
        "synlynk.dispatch._resolve_dispatch_agent", lambda *a, **kw: "codex"
    )
    monkeypatch.setattr(
        "synlynk.dispatch._infer_dispatch_defaults",
        lambda *a, **kw: {
            "harness": "codex", "role": "dev", "worktree": "full",
            "permission_profile": "default",
        },
    )
    monkeypatch.setattr(
        "synlynk.models.valid_harness_model_ids", lambda *a, **kw: ["gpt-5.3-codex"]
    )

    def dispatch(harness, task, **kwargs):
        assert harness == "codex"
        assert kwargs["model"] is None
        return {"deferred": True, "job_id": "job-model"}

    monkeypatch.setattr(sl, "dispatch_agent", dispatch)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", *harness_args, "--task", "inspect logs",
         "--model", "claude-sonnet-4-6"],
    )
    cli_mod.main()


def test_cli_dispatch_dry_run_empty_task_fails_closed_before_preview(project_dir, monkeypatch, capsys):
    import synlynk as sl
    import synlynk.cli as cli_mod

    called = {"dispatch_agent": False}
    monkeypatch.setattr(sl, "dispatch_agent", lambda *a, **kw: called.__setitem__("dispatch_agent", True))
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "claude", "--task", "   ", "--dry-run"],
    )

    with pytest.raises(SystemExit) as exc_info:
        cli_mod.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "empty or whitespace-only" in captured.out
    assert "task_sha256:" not in captured.out
    assert called["dispatch_agent"] is False


def test_render_dispatch_preview_includes_task_digest_and_no_context_file(tmp_path, monkeypatch):
    from synlynk.dispatch import _render_dispatch_preview
    import hashlib

    monkeypatch.chdir(tmp_path)
    task = "Fix issue #720 fail-closed on empty tasks"

    preview = _render_dispatch_preview("claude", task, "task")

    expected_digest = hashlib.sha256(task.encode("utf-8")).hexdigest()
    assert preview["agent"] == "claude"
    assert preview["task"] == task
    assert preview["task_len"] == len(task)
    assert preview["task_sha256"] == expected_digest
    assert preview["context_mode"] == "task"
    assert preview["context_digest"] is None
    assert preview["context_bytes"] is None


def test_render_dispatch_preview_includes_context_digest_when_context_md_exists(tmp_path, monkeypatch):
    from synlynk.dispatch import _render_dispatch_preview
    import hashlib

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    context_bytes = b"# Context\nactive tasks here\n"
    (tmp_path / ".synlynk" / "context.md").write_bytes(context_bytes)

    preview = _render_dispatch_preview("claude", "some task", "full")

    assert preview["context_digest"] == hashlib.sha256(context_bytes).hexdigest()
    assert preview["context_bytes"] == len(context_bytes)


def test_render_dispatch_preview_skips_context_when_mode_none(tmp_path, monkeypatch):
    from synlynk.dispatch import _render_dispatch_preview

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "context.md").write_bytes(b"unused")

    preview = _render_dispatch_preview("claude", "some task", "none")

    assert preview["context_digest"] is None
    assert preview["context_bytes"] is None


def test_render_task_receipt_instruction_contains_marker_and_digest():
    import synlynk.dispatch as dispatch_mod

    instruction = dispatch_mod._render_task_receipt_instruction("abc123")

    assert "SYNLYNK_TASK_RECEIVED: abc123" in instruction
    assert "very first output" in instruction


def test_format_prompt_for_agent_prepends_receipt_instruction_for_all_agents():
    import synlynk.dispatch as dispatch_mod

    for agent in ("claude", "codex", "agy", "grok"):
        prompt = dispatch_mod._format_prompt_for_agent(
            agent, "context", "story-1", "do the thing", "", "",
            task_sha256="deadbeef",
        )
        assert prompt.startswith("## Task Receipt (required)")
        assert "SYNLYNK_TASK_RECEIVED: deadbeef" in prompt


def test_render_instruction_receipt_instruction_contains_marker_and_filename():
    import synlynk.dispatch as dispatch_mod

    instruction = dispatch_mod._render_instruction_receipt_instruction("AGENTS.md")

    assert "## Instruction Receipt (required)" in instruction
    assert "AGENTS.md" in instruction
    assert "SYNLYNK_INSTRUCTION_VERSION: <version>" in instruction
    assert "SYNLYNK_INSTRUCTION_VERSION: none" in instruction


def test_format_prompt_for_agent_includes_instruction_receipt_instruction():
    import synlynk.dispatch as dispatch_mod

    for agent in ("claude", "codex", "agy", "grok"):
        prompt = dispatch_mod._format_prompt_for_agent(
            agent, "context", "story-1", "do the thing", "", "",
            task_sha256="deadbeef",
            instruction_file="AGENTS.md",
        )
        assert "## Instruction Receipt (required)" in prompt
        assert "SYNLYNK_INSTRUCTION_VERSION: <version>" in prompt
        assert "AGENTS.md" in prompt
        assert "do the thing" in prompt
        assert "SYNLYNK_INSTRUCTION_RECEIPT_FILE" in prompt


def test_format_prompt_for_grok_embeds_instruction_file_body():
    import synlynk.dispatch as dispatch_mod

    body = '<!-- synlynk:start version="0.23.0-dev" tool="grok" -->\n# Grok rules\n'
    prompt = dispatch_mod._format_prompt_for_agent(
        "grok", "context", "story-1", "do the thing", "", "",
        task_sha256="deadbeef",
        instruction_file="GROK.md",
        instruction_body=body,
    )
    assert 'version="0.23.0-dev"' in prompt
    assert "Project Instruction File (GROK.md)" in prompt
    assert prompt.index("## Task Receipt (required)") < prompt.index("Project Instruction File")


def test_grok_dispatch_injects_rules_and_receipt_env(project_dir, monkeypatch):
    """GROK.md must be on the grok command and the child env must carry the receipt gate."""
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs.get("env") or {}

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    (project_dir / "GROK.md").write_text(
        '<!-- synlynk:start version="0.23.0-dev" tool="grok" -->\n# Grok rules\n'
    )

    job = dispatch_mod.dispatch_agent(
        agent="grok",
        task="approve and merge the pull request",
        role="qa",
        force_agent=True,
        skip_preflight=True,
        skip_permissions=True,
        context_mode="none",
    )

    shell_cmd = captured["command"][2]
    assert "--rules" in shell_cmd
    assert "GROK.md" in shell_cmd
    single_pos = shell_cmd.index("--single")
    rules_pos = shell_cmd.index("--rules")
    assert rules_pos < single_pos
    env = captured["env"]
    assert env.get("SYNLYNK_EXPECTED_INSTRUCTION_VERSION")
    assert env.get("SYNLYNK_JOB_LOG")
    assert env.get("SYNLYNK_INSTRUCTION_RECEIPT_FILE")
    assert env.get("SYNLYNK_JOB_ID") == job["id"]
    prompt_path = os.path.join(job["worktree_path"], ".synlynk", "prompts", f"{job['id']}.md")
    prompt = open(prompt_path, encoding="utf-8").read()
    assert "synlynk:start" in prompt
    assert "GROK.md" in prompt


def test_format_prompt_for_agent_extracts_graph_when_missing(tmp_path, no_stub_graphify_extract):
    """Verify that _format_prompt_for_agent triggers graphify extract when graph.json is absent, using a mocked subprocess."""
    import json
    import subprocess
    from unittest.mock import patch, MagicMock
    import synlynk.dispatch as dispatch_mod
    from tests.graphify_fixture import make_fixture_repo

    repo = make_fixture_repo(tmp_path)
    real_run = subprocess.run

    def fake_run(cmd, **kwargs):
        if isinstance(cmd, list) and cmd[:2] == ["graphify", "extract"]:
            out = cmd[cmd.index("--out") + 1]
            gout = os.path.join(out, "graphify-out")
            os.makedirs(gout, exist_ok=True)
            with open(os.path.join(gout, "graph.json"), "w") as fh:
                json.dump({"nodes": [], "links": []}, fh)
            return MagicMock(returncode=0, stdout="", stderr="")
        return real_run(cmd, **kwargs)

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("synlynk.scan.graphify_version", return_value="0.9.67"), \
         patch("subprocess.run", side_effect=fake_run) as mock_run:
        prompt = dispatch_mod._format_prompt_for_agent(
            "codex", "context", "story-1", "do the thing", "", "",
            cwd_hint=str(repo),
        )
        assert prompt
        extract_calls = [
            c for c in mock_run.call_args_list
            if isinstance(c.args[0], list) and c.args[0][:2] == ["graphify", "extract"]
        ]
        assert len(extract_calls) == 1
        args = extract_calls[0].args[0]
        assert args[0] == "graphify"
        assert args[1] == "extract"
        assert str(repo) in args


def _init_repo_with_graph(repo, built_at_commit: str) -> None:
    import json
    import subprocess

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "config", "user.email", "graph@example.com"],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Graph Test"],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "init"],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    out = repo / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text("{}\n")
    (out / "manifest.json").write_text(json.dumps({"built_at_commit": built_at_commit}))


def _head_sha(repo) -> str:
    import subprocess

    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    return result.stdout.strip()


def _empty_commit(repo, message: str) -> None:
    import subprocess

    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", message],
        cwd=repo, check=True, capture_output=True, text=True,
    )


def test_format_prompt_refreshes_graph_when_commit_distance_exceeds_threshold(tmp_path, monkeypatch):
    """A graph file that still exists refreshes once HEAD moves past the threshold (#2140)."""
    import synlynk.dispatch as dispatch_mod

    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo_with_graph(repo, built_at_commit="placeholder")
    built = _head_sha(repo)
    manifest = repo / ".synlynk" / "graphify-out" / "manifest.json"
    graph = repo / ".synlynk" / "graphify-out" / "graph.json"
    manifest.write_text('{"built_at_commit": "%s"}\n' % built)
    graph_bytes = graph.read_bytes()

    calls = []
    monkeypatch.setattr(
        "synlynk.scan._run_graphify_extract",
        lambda root: calls.append(root) or True,
    )
    monkeypatch.setattr("synlynk.pack.synthesize_context_pack", lambda *a, **k: "")

    for i in range(dispatch_mod._GRAPH_STALE_COMMIT_THRESHOLD):
        _empty_commit(repo, f"advance {i}")
    assert graph.read_bytes() == graph_bytes
    dispatch_mod._format_prompt_for_agent(
        "grok", "context", "story-1", "do the thing", "", "",
        cwd_hint=str(repo),
    )
    assert calls == []

    _empty_commit(repo, "past threshold")
    assert graph.read_bytes() == graph_bytes
    dispatch_mod._format_prompt_for_agent(
        "grok", "context", "story-1", "do the thing", "", "",
        cwd_hint=str(repo),
    )
    assert calls == [str(repo)]
    assert graph.read_bytes() == graph_bytes


def test_format_prompt_refreshes_graph_on_mtime_when_commit_distance_unknown(tmp_path, monkeypatch):
    """No recorded commit and an old graph.json still forces regeneration."""
    import os
    import time
    import synlynk.dispatch as dispatch_mod

    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    graph = out / "graph.json"
    graph.write_text("{}\n")
    old = time.time() - dispatch_mod._GRAPH_STALE_MTIME_SECONDS - 5
    os.utime(graph, (old, old))

    calls = []
    monkeypatch.setattr(
        "synlynk.scan._run_graphify_extract",
        lambda root: calls.append(root) or True,
    )
    monkeypatch.setattr("synlynk.pack.synthesize_context_pack", lambda *a, **k: "")
    dispatch_mod._format_prompt_for_agent(
        "claude", "context", "", "task", "", "",
        cwd_hint=str(tmp_path),
    )
    assert calls == [str(tmp_path)]


@pytest.mark.parametrize(
    ("step", "explode_target", "reason"),
    [
        ("graph extraction", "synlynk.scan._run_graphify_extract", "graphify exploded"),
        ("pack synthesis", "synlynk.pack.synthesize_context_pack", "pack exploded"),
    ],
)
def test_format_prompt_logs_context_build_failure(tmp_path, monkeypatch, capsys, step, explode_target, reason):
    """A forced failure in either context step is warned and sentinel-visible (#2141)."""
    import synlynk.dispatch as dispatch_mod

    def _boom(*_args, **_kwargs):
        raise RuntimeError(reason)

    if step == "pack synthesis":
        out = tmp_path / ".synlynk" / "graphify-out"
        out.mkdir(parents=True)
        (out / "graph.json").write_text("{}\n")
        monkeypatch.setattr("synlynk.scan._run_graphify_extract", lambda root: True)
    monkeypatch.setattr(explode_target, _boom)
    if step == "graph extraction":
        monkeypatch.setattr("synlynk.pack.synthesize_context_pack", lambda *a, **k: "")

    prompt = dispatch_mod._format_prompt_for_agent(
        "grok", "context", "story-1", "do the thing", "", "",
        cwd_hint=str(tmp_path),
    )
    assert "do the thing" in prompt
    err = capsys.readouterr().err
    assert f"context build: {step} failed: RuntimeError: {reason}" in err
    sentinel = (tmp_path / ".synlynk" / "sentinel.md").read_text()
    assert "CONTEXT_BUILD_DEGRADED" in sentinel
    assert f"{step} failed: RuntimeError: {reason}" in sentinel


def test_format_prompt_for_agent_adds_codex_gh_write_guardrail():
    import synlynk.dispatch as dispatch_mod

    prompt = dispatch_mod._format_prompt_for_agent(
        "codex", "context", "story-1", "review the pull request", "", "",
        requires_gh_write=True,
    )

    assert "gh pr review" in prompt
    assert "add_review_to_pr" not in prompt
    assert "add_comment_to_issue" not in prompt


def test_format_prompt_for_agent_omits_codex_gh_write_guardrail_by_default():
    import synlynk.dispatch as dispatch_mod

    prompt = dispatch_mod._format_prompt_for_agent(
        "codex", "context", "story-1", "review the local code", "", "",
    )

    assert "gh pr review" not in prompt


def test_format_prompt_for_agent_auto_detects_issue_closing_task_shape():
    import synlynk.dispatch as dispatch_mod

    task = (
        "Close GitHub issues #935 and #701, citing the implementation PR "
        "and verification job."
    )

    assert dispatch_mod._task_requires_gh_write(task) is True
    prompt = dispatch_mod._format_prompt_for_agent(
        "grok", "context", "story-1", task, "", "",
        requires_gh_write=False,
    )

    assert "GitHub Write Instructions (MANDATORY)" in prompt
    assert "gh issue close" in prompt
    assert "Do not use MCP GitHub tools" in prompt
    assert "close_issue" in prompt


@pytest.mark.parametrize(
    "task",
    [
        "Implement Task 1 in docs/superpowers/plans/2026-08-20-doctor-pr-review-cycles-check.md on issue 1200",
        "In synlynk/dispatch.py, handle --requires-gh-write flag when reviewing code",
        "Fix bug in synlynk/jobs.py (gh#1200). Write unit tests and review error handling.",
        "Investigate the issue where state.db lock causes review timeout in job-1234",
        "Refactor PR review checklist generator in synlynk/instructions.py (closes #1317)",
        "See docs/blog/130-pr1245-doctor-pr-review-cycles-check.md for review context on issue #1200",
        "Fix issue with token extraction in synlynk/costs.py (see issue #1246)",
        "Write tests for the review cycles check without touching GitHub",
        "Update the README docs for #42",
        "Fix bug described in gh#1202: update GEMINI.md and review documentation",
        "",
        None,
    ],
)
def test_task_requires_gh_write_does_not_false_positive_on_incidental_prose(task):
    from synlynk.dispatch import _task_requires_gh_write

    assert _task_requires_gh_write(task) is False


def test_task_requires_gh_write_respects_calibration_task_types():
    from synlynk.dispatch import _task_requires_gh_write

    task = "Review calibration output containing gh pr review 123"
    assert _task_requires_gh_write(task, task_type="calibration") is False
    assert _task_requires_gh_write(task, task_type="calibration_verify") is False
    assert _task_requires_gh_write(task, task_type="eval") is False



@pytest.mark.parametrize(
    "task",
    [
        "Close GitHub issues #935 and #701, citing the implementation PR and verification job.",
        "Close issue #99 as duplicate",
        "Review PR #1303 (fix/1295-qa-admin-permission). Check out branch fix/1295-qa-admin-permission, run tests, post review, and merge PR 1303.",
        "review PR 1038",
        "Please do a code review of PR #42 and leave comments",
        "Post a GitHub PR review for PR #1164",
        "gh pr merge 1303 --squash --delete-branch --admin",
        "gh issue close 1246 --comment 'Fixed'",
        "Merge pull request #1294 using gh pr merge",
        "Comment on issue #1200 with the benchmark results",
        "Post a review comment on PR #1234 approving the changes",
        "Create a pull request for branch feat/123",
    ],
)
def test_task_requires_gh_write_detects_actual_gh_write_actions(task):
    from synlynk.dispatch import _task_requires_gh_write

    assert _task_requires_gh_write(task) is True


def test_gh_write_instruction_present_for_grok_when_required():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "grok", "context", "story-1", "review PR 1038", "", "",
        requires_gh_write=True,
    )
    assert "GitHub Write Instructions" in prompt
    assert "Do not use MCP GitHub tools" in prompt


def test_gh_write_instruction_present_for_agy_when_required():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "agy", "context", "story-1", "review PR 1038", "", "",
        requires_gh_write=True,
    )
    assert "GitHub Write Instructions" in prompt


def test_gh_write_instruction_present_for_codex_when_required():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "codex", "context", "story-1", "review PR 1038", "", "",
        requires_gh_write=True,
    )
    assert "GitHub Write Instructions" in prompt


def test_gh_write_review_prompt_caps_behind_update_branch_cycles():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "codex", "context", "story-1", "review and merge PR #1038", "", "",
        requires_gh_write=True,
    )

    assert "at most 2" in prompt
    assert "gh pr update-branch" in prompt
    assert "stop retrying" in prompt


def test_gh_write_review_prompt_requires_publication_when_ci_is_red():
    from synlynk.dispatch import _format_prompt_for_agent

    prompt = _format_prompt_for_agent(
        "claude", "context", "story-1", "review PR 1038", "", "", requires_gh_write=True,
    )
    assert "gh pr review --comment" in prompt
    assert "CI or the QA gate" in prompt
    assert "exit status" in prompt
    assert "approval" in prompt


def test_gh_write_instruction_absent_when_not_required():
    from synlynk.dispatch import _format_prompt_for_agent

    for agent in ("codex", "agy", "grok"):
        prompt = _format_prompt_for_agent(
            agent, "context", "story-1", "review code locally", "", "",
            requires_gh_write=False,
        )
        assert "GitHub Write Instructions" not in prompt


def test_dispatch_agent_writes_receipt_instruction_to_prompt_file(tmp_path, monkeypatch):
    import hashlib
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(
        dispatch_mod,
        "_create_job_worktree",
        lambda *a, **kw: {
            "path": str(tmp_path),
            "branch": "dispatch/test/job-x",
            "base_branch": "main",
            "base_sha": "deadbeef",
        },
    )
    monkeypatch.setattr(sl, "generate_context", lambda *a, **kw: "context")
    monkeypatch.setattr(
        dispatch_mod.subprocess,
        "Popen",
        lambda *a, **kw: type("P", (), {"pid": 99999999})(),
    )

    task = "implement the receipt protocol"
    expected_digest = hashlib.sha256(task.encode("utf-8")).hexdigest()

    dispatch_mod.dispatch_agent("claude", task, force_agent=True, skip_preflight=True)

    prompt_files = list(tmp_path.glob(".synlynk/prompts/*"))
    assert prompt_files, "expected a prompt file to be written"
    prompt_text = prompt_files[0].read_text()
    assert f"SYNLYNK_TASK_RECEIVED: {expected_digest}" in prompt_text


def test_format_job_summary_includes_watch_reminder():
    summary = _format_job_summary(
        "job-d63c4cf4",
        "codex",
        "story-e528c886",
        0,
        123,
        3916492,
        33996,
        12.26,
        files_touched=["a.py"],
    )
    assert "synlynk watch" in summary
    assert "$12.26" in summary


def test_format_job_summary_includes_base_and_suite_result_when_present():
    from synlynk.dispatch import _format_job_summary

    summary = _format_job_summary(
        "job-abc",
        "codex",
        "story-1",
        0,
        12.5,
        100,
        200,
        0.01,
        files_touched=["a.py"],
        base_branch="feat/example",
        base_sha="deadbeefcafe",
        suite_result={"passed": 5, "failed": 0, "skipped": 1, "ran_at": "2026-07-23T00:00:00"},
    )

    assert "base:     feat/example @ deadbeef" in summary
    assert "suite:    5 passed, 0 failed, 1 skipped" in summary


def test_format_job_summary_includes_task_sha256_and_preview_when_present():
    summary = _format_job_summary(
        "job-abc",
        "codex",
        "story-1",
        0,
        12.5,
        100,
        200,
        0.01,
        files_touched=["a.py"],
        task_sha256="a3f9c2e1b8d4",
        task_preview="Fix issue #720 fail-closed on empty tasks",
    )

    assert "task_sha256: a3f9c2e1b8d4" in summary
    assert "task:     Fix issue #720 fail-closed on empty tasks" in summary


def test_format_job_summary_omits_task_fields_when_absent():
    summary = _format_job_summary(
        "job-abc",
        "codex",
        "story-1",
        0,
        12.5,
        100,
        200,
        0.01,
        files_touched=["a.py"],
    )

    assert "task_sha256:" not in summary
    assert "task:     " not in summary


def test_format_job_summary_falls_back_when_jobs_not_allowlisted(monkeypatch):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setattr(
        dispatch_mod,
        "_pkg",
        lambda name, default=None: ((lambda: {"fenced_commands": []}) if name == "load_config" else default),
    )
    summary = _format_job_summary(
        "job-x",
        "codex",
        None,
        0,
        10,
        100,
        50,
        0.01,
        files_touched=[],
    )
    assert "job job-x complete" in summary
    assert "synlynk watch" not in summary


def test_exec_command_prints_fence_when_exec_allowlisted(tmp_path, monkeypatch, capsys):
    import synlynk as sl
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.setattr(sl, "generate_context", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "check_budgets", lambda: None)
    monkeypatch.setattr(sl, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(sl, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(sl, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(sl, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(sl, "WatchDaemon", None)
    monkeypatch.setattr(sl, "update_costs", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "load_config", lambda: {"fenced_commands": ["exec"]})

    exec_command(["echo", "--print", "Input tokens: 10 Output tokens: 5"])

    captured = capsys.readouterr()
    assert "-- exec complete" in captured.out
    assert "cost:" in captured.out


def test_exec_command_falls_back_when_exec_not_allowlisted(tmp_path, monkeypatch, capsys):
    import synlynk as sl
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.setattr(sl, "generate_context", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "check_budgets", lambda: None)
    monkeypatch.setattr(sl, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(sl, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(sl, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(sl, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(sl, "WatchDaemon", None)
    monkeypatch.setattr(sl, "update_costs", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "load_config", lambda: {"fenced_commands": []})

    exec_command(["echo", "--print", "Input tokens: 10 Output tokens: 5"])

    captured = capsys.readouterr()
    assert "⚡ Tokens: 10 in / 5 out" in captured.out
    assert "-- exec complete" not in captured.out


def test_exec_command_context_includes_charter(project_dir, tmp_path, monkeypatch):
    from synlynk import agent_store
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(project_dir)
    monkeypatch.setattr("os.path.expanduser", lambda path: path.replace("~", str(tmp_path / "fake_home")))
    agent_store.register_agent("pm-primary", [{"kind": "role_slug", "value": "pm"}])
    agent_store.propose_charter_revision(
        "pm-primary",
        "---\nschema_version: 1\nrole: pm\ndescription: test\n"
        "primary_archetype: strategist\nsfia_mapping:\n  sfia_code: PROD\n  sfia_level: 5\n"
        "durability: dispatch-only\ntools: []\ncredentials: []\n---\n\n"
        "## Instructions\n\nDo PM things.\n\n"
        "## Authority & Escalation\n\nEscalates per policy.\n\n"
        "## Workflow Ownership\n\nOwns this test.\n",
        actor="test", parent_revision=0,
    )
    monkeypatch.setattr(sl, "check_budgets", lambda: None)
    monkeypatch.setattr(sl, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(sl, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(sl, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(sl, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(sl, "WatchDaemon", None)
    monkeypatch.setattr(sl, "update_costs", lambda *a, **kw: None)
    monkeypatch.setattr(sl, "load_config", lambda: {"fenced_commands": []})

    exec_command(["echo", "hi"])
    context_text = (project_dir / ".synlynk" / "context.md").read_text()
    assert "## Role Charter" in context_text
    assert "Do PM things." in context_text


def test_dispatch_agent_auto_provisions_story_id_when_not_given(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.story_provisioning as sp

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(sp.subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError("gh not found")))

    job = sl.dispatch_agent("claude", "rebind DB_PATH per #395", context_mode="none")

    assert job["story_id"] == "story-issue-395"
    conn = sl._get_db()
    row = conn.execute(
        "SELECT story_id FROM stories WHERE story_id=?",
        ("story-issue-395",)
    ).fetchone()
    conn.close()
    assert row is not None


def test_pilot_intent_refuses_local_after_downstream_capability_reroute(
    project_dir, monkeypatch
):
    import synlynk.dispatch as dispatch_mod
    from synlynk import dispatch_pipeline

    monkeypatch.setattr(
        dispatch_pipeline, "resolve",
        lambda request: request.__class__(**{**request.__dict__, "agent": "local"}),
    )
    monkeypatch.setattr(dispatch_pipeline, "authorize", lambda _request: None)

    with pytest.raises(RuntimeError, match="requires a valid admitted isolated-runner receipt"):
        dispatch_mod.dispatch_agent(
            "agy", "summarize a focused test", task_type="test",
            force_agent=True, local_pilot_requested=True,
        )


def test_dispatch_agent_defers_when_quota_exhausted(project_dir, monkeypatch):
    """Even with --force-agent, dispatch_agent must not bypass the quota gate."""
    import synlynk as sl

    conn = sl._get_db()
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=1_000, used_tokens=1_000, unit="tokens", conn=conn
    )

    result = sl.dispatch_agent(
        "codex", "do a small task", force_agent=True, skip_preflight=True
    )

    assert result.get("deferred") is True
    assert result["reason"]
    assert "retry_after" in result

    row = conn.execute(
        "SELECT status, blocked_reason FROM daemon_jobs WHERE agent='codex' "
        "ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    assert row == ("queued", "quota_exhausted")
    conn.close()


def test_dispatch_agent_defers_when_credit_pool_is_empty(project_dir):
    """An empty credit pool defers before spawn even when token headroom remains."""
    import synlynk as sl

    conn = sl._get_db()
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=100_000, used_tokens=0, unit="tokens", conn=conn
    )
    conn.execute(
        "INSERT INTO credit_grants (agent, face_value_usd, remaining_usd, granted_at) "
        "VALUES ('codex', 10, 0, '2026-01-01')"
    )
    conn.commit()

    result = sl.dispatch_agent(
        "codex", "do a small task", force_agent=True, skip_preflight=True
    )

    assert result.get("deferred") is True
    assert result["reason"] == "credit_pool_exhausted"
    row = conn.execute(
        "SELECT status, blocked_reason FROM daemon_jobs WHERE agent='codex' "
        "ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    assert row == ("queued", "credit_pool_exhausted")
    conn.close()


def test_dispatch_agent_existing_job_quota_exhaustion_updates_row(project_dir):
    import synlynk as sl

    conn = sl._get_db()
    job_id = "job-existing-quota-exhausted"
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at) "
        "VALUES (?, ?, ?, 'running', ?)",
        (job_id, "codex", "queued task", "2026-08-08T00:00:00"),
    )
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=1_000, used_tokens=1_000, unit="tokens", conn=conn
    )

    result = sl.dispatch_agent(
        "codex", "retry queued task", job_id=job_id, force_agent=True, skip_preflight=True
    )

    assert result["deferred"] is True
    row = conn.execute(
        "SELECT status, blocked_reason FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    assert row == ("queued", "quota_exhausted")
    assert conn.execute("SELECT COUNT(*) FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()[0] == 1
    conn.close()


def test_dispatch_agent_reuses_existing_open_reservation(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    conn = sl._get_db()
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=100_000, used_tokens=0, unit="tokens", conn=conn
    )
    job_id = "job-existing-reservation"
    sl._open_reservation(conn, "codex", 2_000, scope="plan", scope_id="run-1", job_id=job_id)
    before = conn.execute(
        "SELECT COUNT(*) FROM harness_reservations WHERE job_id=? AND status='open'", (job_id,)
    ).fetchone()[0]

    class _P:
        pid = 12345

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *args, **kwargs: _P())
    sl.dispatch_agent("codex", "dispatch reserved task", job_id=job_id, force_agent=True, skip_preflight=True)

    after = conn.execute(
        "SELECT COUNT(*) FROM harness_reservations WHERE job_id=? AND status='open'", (job_id,)
    ).fetchone()[0]
    assert after == before == 1
    conn.close()


def test_dispatch_agent_opens_reservation_when_headroom_exists(project_dir, monkeypatch):
    import synlynk as sl

    conn = sl._get_db()
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=100_000, used_tokens=0, unit="tokens", conn=conn
    )

    class _P:
        pid = 12345

    monkeypatch.setattr(sl.subprocess, "Popen", lambda *args, **kwargs: _P())

    sl.dispatch_agent("codex", "do a small task", force_agent=True, skip_preflight=True)

    reservations = conn.execute(
        "SELECT harness, status FROM harness_reservations WHERE harness='codex'"
    ).fetchall()
    assert len(reservations) == 1
    assert reservations[0] == ("codex", "open")
    conn.close()


def test_dispatch_agent_reuses_existing_story_id_for_repeat_issue_dispatch(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.story_provisioning as sp
    from synlynk.jobs import release_task_lease

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(sp.subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError("gh not found")))

    job1 = sl.dispatch_agent("claude", "first pass on #395", context_mode="none")
    blocked = sl.dispatch_agent("codex", "follow-up fix on #395", context_mode="none")
    assert blocked["coordination_reason"] == "queued"
    assert release_task_lease(job1["story_id"], f"dispatch:claude:{job1['id']}", new_status="ready")
    job2 = sl.dispatch_agent("codex", "follow-up fix on #395", context_mode="none")

    assert job1["story_id"] == job2["story_id"] == "story-issue-395"


def test_issue_alias_dispatch_uses_existing_story_without_provisioning(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id, gh_issue) VALUES ('story-linked', '987')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(sl, "resolve_or_create_story_id", lambda *a, **kw: pytest.fail("unexpected provisioning"))
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: type("Proc", (), {"pid": 1})())
    job = sl.dispatch_agent("claude", "issue task", story_id="gh:#987", context_mode="none", skip_preflight=True)
    assert job["story_id"] == "story-linked"
    conn = sl._get_db()
    assert conn.execute("SELECT COUNT(*) FROM stories WHERE story_id='gh:#987'").fetchone()[0] == 0
    conn.close()


def test_dispatch_gates_resolved_story_id(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-resolved')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(sl, "resolve_or_create_story_id", lambda *a, **kw: "story-resolved")
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: type("Proc", (), {"pid": 1})())
    job = sl.dispatch_agent("claude", "resolved task", story_id="story-original", create_story=True, context_mode="none", skip_preflight=True)
    assert job["story_id"] == "story-resolved"


def test_dispatch_agent_create_story_provisions_missing_story(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    verification = "## How to Verify\npytest tests/test_example.py"
    monkeypatch.setattr(sl, "_verify_contract_for_story", lambda *a, **kw: "\n\n" + verification)
    job = sl.dispatch_agent("claude", "task text with #999", story_id="story-manual-1", create_story=True, context_mode="none")

    assert job["story_id"] == "story-manual-1"
    assert verification in Path(job["prompt_file"]).read_text()
    conn = sl._get_db()
    try:
        assert conn.execute(
            "SELECT 1 FROM stories WHERE story_id=?", ("story-manual-1",)
        ).fetchone() is not None
    finally:
        conn.close()


def test_dispatch_agent_requires_gh_write_false_is_noop(project_dir, monkeypatch):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    job = sl.dispatch_agent("agy", "write docs", story_id="story-manual-1", context_mode="none")

    assert job["agent"] == "agy"


def test_dispatch_agent_stores_scope_paths_and_requires_gh_write_on_job(project_dir, monkeypatch):
    monkeypatch.chdir(project_dir)
    import synlynk.dispatch as dispatch_mod

    saved = {}

    def fake_save_jobs(jobs):
        saved["jobs"] = jobs

    monkeypatch.setattr(dispatch_mod, "_pkg", lambda name, default=None: {
        "_load_jobs": lambda: [],
        "_save_jobs": fake_save_jobs,
    }.get(name, default))

    class FakeProc:
        pid = 12345

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_permissions_to_flags", lambda agent, perms: [])
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_permissions", lambda *a, **kw: [])

    job = dispatch_mod.dispatch_agent(
        "codex", "write a spec only",
        scope_paths=["docs/superpowers/specs/**"],
        requires_gh_write=False,
        skip_preflight=True,
    )

    assert job["scope_paths"] == ["docs/superpowers/specs/**"]
    assert job["requires_gh_write"] is False


def test_dispatch_agent_rejects_empty_task(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    called = {"worktree": False}
    monkeypatch.setattr(
        dispatch_mod, "_create_job_worktree",
        lambda *a, **kw: called.__setitem__("worktree", True) or {"path": "/tmp/x", "base_branch": "main", "base_sha": "abc"}
    )

    with pytest.raises(ValueError, match=r"empty or whitespace-only"):
        sl.dispatch_agent("claude", "", context_mode="none")

    assert called["worktree"] is False


def test_dispatch_agent_rejects_whitespace_only_task(project_dir, monkeypatch):
    import synlynk as sl

    with pytest.raises(ValueError, match=r"empty or whitespace-only"):
        sl.dispatch_agent("claude", "   \n\t  ", context_mode="none")


def test_cli_dispatch_passes_requires_gh_write_flag(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["requires_gh_write"] = kwargs.get("requires_gh_write")
        return {"id": "job-test", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "grok", "--task", "review and merge PR #500",
         "--requires-gh-write", "--force-agent"],
    )

    cli_mod.main()

    assert captured["requires_gh_write"] is True


def test_cli_dispatch_passes_task_type_flag(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["task_type"] = kwargs.get("task_type")
        return {"id": "job-test", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "codex", "--task", "check PR #935",
         "--task-type", "review", "--force-agent"],
    )

    cli_mod.main()

    assert captured["task_type"] == "review"


def test_cli_dispatch_infers_pr_gh_write_target_for_review(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["gh_write_target_kind"] = kwargs.get("gh_write_target_kind")
        return {"id": "job-test", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "codex", "--task", "review PR 1038",
         "--task-type", "review", "--requires-gh-write", "--issue", "1038"],
    )

    cli_mod.main()

    assert captured["gh_write_target_kind"] == "pr"


def test_cli_dispatch_explicitly_overrides_gh_write_target_kind(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["gh_write_target_kind"] = kwargs.get("gh_write_target_kind")
        return {"id": "job-test", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "codex", "--task", "review PR 1038",
         "--task-type", "review", "--gh-write-target-kind", "issue"],
    )

    cli_mod.main()

    assert captured["gh_write_target_kind"] == "issue"


def test_cli_dispatch_defaults_gh_write_target_to_issue(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["gh_write_target_kind"] = kwargs.get("gh_write_target_kind")
        return {"id": "job-test", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "codex", "--task", "do the work"],
    )

    cli_mod.main()

    assert captured["gh_write_target_kind"] == "issue"


def test_review_dispatch_job_stores_task_type(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    saved = {}

    monkeypatch.setattr(dispatch_mod, "_pkg", lambda name, default=None: {
        "_load_jobs": lambda: [],
        "_save_jobs": lambda jobs: saved.setdefault("jobs", jobs),
    }.get(name, default))

    class FakeProc:
        pid = 12345

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_permissions_to_flags", lambda agent, perms: [])
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_permissions", lambda *a, **kw: [])

    job = dispatch_mod.dispatch_agent(
        "codex", "check PR #935", task_type="review", skip_preflight=True,
    )

    assert job["task_type"] == "review"
    assert saved["jobs"][0]["task_type"] == "review"


_AGY_WRITE_BUNDLE_ROLES = ["implement", "test", "css", "templates", "content"]
_AGY_DEFAULT_PERMISSIONS = ["read:*", "run:tests", "write:docs/", "write:src/"]


def _dispatch_capturing_permissions(monkeypatch, *, task_type=None, grants=None):
    """Dispatch agy with its write-capable default roles and capture permissions."""
    import synlynk.dispatch as dispatch_mod

    real_pkg = dispatch_mod._pkg
    saved = {}
    captured = {}

    def fake_pkg(name, default=None):
        if name == "_load_jobs":
            return lambda: []
        if name == "_save_jobs":
            return lambda jobs: saved.setdefault("jobs", jobs)
        if name == "_get_db":
            return lambda: None
        if name == "load_config":
            return lambda: {"roles": {"agy": list(_AGY_WRITE_BUNDLE_ROLES)}}
        return real_pkg(name, default)

    def capture_flags(agent, perms, **kwargs):
        captured["permissions"] = list(perms)
        return []

    monkeypatch.setattr(dispatch_mod, "_pkg", fake_pkg)
    monkeypatch.setattr(dispatch_mod, "_permissions_to_flags", capture_flags)

    class FakeProc:
        pid = 12345

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())

    kwargs = {"skip_preflight": True, "grants": grants}
    if task_type is not None:
        kwargs["task_type"] = task_type
    dispatch_mod.dispatch_agent("agy", "review this PR", **kwargs)
    return captured.get("permissions")


def test_review_task_type_scopes_permissions_to_read_only(project_dir, monkeypatch):
    permissions = _dispatch_capturing_permissions(monkeypatch, task_type="review")

    assert permissions == ["read:*"]
    assert not any(perm.startswith("write:") for perm in permissions)


def test_review_task_type_still_applies_explicit_grants(project_dir, monkeypatch):
    permissions = _dispatch_capturing_permissions(
        monkeypatch, task_type="review", grants=["run:tests"],
    )

    assert "read:*" in permissions
    assert "run:tests" in permissions
    assert not any(perm.startswith("write:") for perm in permissions)


def test_review_dispatch_strips_explicit_write_grants(project_dir, monkeypatch):
    permissions = _dispatch_capturing_permissions(
        monkeypatch,
        task_type="review",
        grants=["write:src/", "write:docs/", "run:tests"],
    )

    assert permissions == ["read:*", "run:tests"]
    assert "write:src/" not in permissions
    assert "write:docs/" not in permissions


def test_review_codex_gh_write_keeps_repository_read_only(project_dir, monkeypatch):
    _seed_dispatch_stories("story-937")
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(
        dispatch_mod,
        "_build_subprocess_env",
        lambda *a, **kw: ({}, None),
    )
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    job = dispatch_mod.dispatch_agent(
        "codex",
        "review PR #937 and post findings",
        task_type="review",
        requires_gh_write=True,
        role="qa",
        grants=["write:src/", "write:docs/"],
        story_id="story-937",
        job_id="job-review-937",
        skip_preflight=True,
    )

    command = " ".join(captured["command"])
    assert "-s workspace-write" in command
    assert "-c sandbox_workspace_write.network_access=true" in command
    assert "sandbox_workspace_write.writable_roots=[]" in command
    assert "-s read-only" not in command
    assert "sandbox_workspace_read_only" not in command


def test_review_dispatch_child_skips_cli_reconciliation(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    captured = {}

    class FakeProc:
        pid = 12345

    def fake_popen(command, *args, **kwargs):
        captured["env"] = kwargs["env"]
        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})

    dispatch_mod.dispatch_agent(
        "codex",
        "review the patch",
        task_type="review",
        role="qa",
        force_agent=True,
        skip_preflight=True,
        context_mode="none",
    )

    assert captured["env"]["SYNLYNK_SKIP_RECONCILE"] == "1"


def test_codex_review_permission_flags_match_live_network_no_write_probe():
    from synlynk._constants import _CODEX_NETWORK_PERMISSION
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags(
        "codex", ["read:*", "run:shell", _CODEX_NETWORK_PERMISSION], read_only=True
    ) == [
        "-s", "workspace-write",
        "-c", "sandbox_workspace_write.network_access=true",
        "-c", "sandbox_workspace_write.writable_roots=[]",
    ]


@pytest.mark.parametrize("task_type", [None, "", "implement"])
def test_non_review_task_type_keeps_default_role_bundle_permissions(
    project_dir, monkeypatch, task_type,
):
    permissions = _dispatch_capturing_permissions(monkeypatch, task_type=task_type)

    assert permissions == _AGY_DEFAULT_PERMISSIONS
    assert "write:src/" in permissions
    assert "write:docs/" in permissions


@pytest.mark.parametrize(
    ("task_type", "age_minutes", "expected_killed"),
    [("review", 60, False), ("review", 100, True), (None, 60, True)],
)
def test_check_job_stall_uses_review_timeout_without_changing_default(
    tmp_path, monkeypatch, task_type, age_minutes, expected_killed,
):
    import os
    import signal
    import time
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    log_file = tmp_path / "job-stall.log"
    log_file.write_bytes(b"")
    old_time = time.time() - age_minutes * 60
    os.utime(log_file, (old_time, old_time))
    job = {
        "id": "job-stall",
        "agent": "codex",
        "status": "running",
        "pid": 12345,
        "pid_identity": {"start_time": "dispatch-time"},
        "started_at": old_time,
        "log_file": str(log_file),
    }
    if task_type is not None:
        job["task_type"] = task_type

    killed = []
    monkeypatch.setattr(sl.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(dispatch_mod, "process_identity_check", lambda pid, expected: "safe to kill")
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **kw: None)

    result = sl._check_job_stall(
        job,
        {"stall_timeout_minutes": 30},
        str(tmp_path / "sentinel.md"),
    )

    assert result is expected_killed
    assert bool(killed) is expected_killed
    if expected_killed:
        assert killed[0] == (12345, signal.SIGTERM)
        assert job["process_state"] == "cleanup_unverified"
    else:
        assert job["status"] == "running"


def test_check_job_stall_extends_timeout_when_gh_write_verified_true(project_dir, monkeypatch, tmp_path, capsys):
    import os
    import time as _time
    import synlynk.dispatch as dispatch_mod

    log_file = tmp_path / "job.log"
    log_file.write_text("working...")
    old_mtime = _time.time() - 3600
    os.utime(log_file, (old_mtime, old_mtime))
    job = {
        "id": "job-abc123", "status": "running", "log_file": str(log_file),
        "agent": "grok", "pid": 999999,
        "requires_gh_write": True, "gh_write_target": "issue:701",
    }
    monkeypatch.setattr(dispatch_mod, "gh_write_verified", lambda target, expect, **kw: True)
    stalled = dispatch_mod._check_job_stall(job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md"))
    assert stalled is False
    assert job["status"] == "running"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "  Stall check extended for job job-abc123: gh-write target issue:701 "
        "verified delivered (ground truth).\n"
    )


def test_check_job_stall_kills_when_gh_write_verified_false(project_dir, monkeypatch, tmp_path):
    import os
    import time as _time
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    log_file = tmp_path / "job.log"
    log_file.write_text("working...")
    old_mtime = _time.time() - 3600
    os.utime(log_file, (old_mtime, old_mtime))
    job = {
        "id": "job-abc123", "status": "running", "log_file": str(log_file),
        "agent": "grok", "pid": None,
        "requires_gh_write": True, "gh_write_target": "issue:701",
    }
    monkeypatch.setattr(dispatch_mod, "gh_write_verified", lambda target, expect, **kw: False)
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **kw: None)
    stalled = dispatch_mod._check_job_stall(job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md"))
    assert stalled is True
    assert job["status"] == "failed"
    assert job.get("gh_write_verified") == "false"


def test_check_job_stall_records_verified_domain_cleanup(tmp_path, monkeypatch):
    import time as _time
    import synlynk.dispatch as dispatch_mod
    from synlynk.process_lifecycle import TerminationResult

    log_file = tmp_path / "job.log"
    log_file.write_text("")
    old_mtime = _time.time() - 3600
    os.utime(log_file, (old_mtime, old_mtime))
    domain = {
        "version": 1, "kind": "host_process_group", "leader_pid": 12345,
        "pgid": 12345, "leader_identity": {"start_time": "launch"},
        "dispatcher_pgid": 99,
    }
    calls = []
    monkeypatch.setattr(
        dispatch_mod,
        "terminate_job_domain",
        lambda value, **kwargs: calls.append(value) or TerminationResult(
            "stopped_verified", True, "host_process_group", "forced_stop_verified",
            ({"phase": "after_sigkill", "state": "stopped"},),
        ),
    )
    import synlynk as sl
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **kw: None)
    job = {
        "id": "job-domain", "agent": "codex", "status": "running",
        "pid": 12345, "log_file": str(log_file), "termination_domain": domain,
    }

    assert dispatch_mod._check_job_stall(
        job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md")
    )
    assert calls == [domain]
    assert job["process_state"] == "stopped_verified"
    assert [item["process_state"] for item in job["lifecycle_evidence"][:2]] == [
        "stop_requested", "stopped_verified",
    ]


def test_local_pilot_lock_released_only_after_verified_domain_stop(monkeypatch):
    import synlynk.dispatch as dispatch_mod
    from synlynk.process_lifecycle import TerminationResult

    events = []

    class Process:
        def wait(self):
            events.append("waited")

    class Lock:
        def __exit__(self, *args):
            events.append("released")

    monkeypatch.setattr(
        dispatch_mod,
        "terminate_job_domain",
        lambda domain, **kwargs: events.append("verified") or TerminationResult(
            "stopped_verified", False, "host_process_group", "already_stopped"
        ),
    )
    job = {"process_state": "running"}

    assert dispatch_mod._release_local_pilot_control_after_cleanup(
        Process(), Lock(), {"kind": "host_process_group"}, job
    ) is True
    assert events == ["waited", "verified", "released"]
    assert job["process_state"] == "stopped_verified"


def test_parent_cleanup_remains_unverified_while_child_job_is_running(
    tmp_path, monkeypatch,
):
    import time as _time
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk.process_lifecycle import TerminationResult

    monkeypatch.chdir(tmp_path)
    log_file = tmp_path / "parent.log"
    log_file.write_text("")
    os.utime(log_file, (_time.time() - 3600, _time.time() - 3600))
    sl._save_jobs([{
        "id": "job-child", "parent_job_id": "job-parent",
        "status": "running", "process_state": "running",
    }])
    monkeypatch.setattr(
        dispatch_mod,
        "terminate_job_domain",
        lambda domain, **kwargs: TerminationResult(
            "stopped_verified", True, "host_process_group", "forced_stop_verified"
        ),
    )
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **kw: None)
    job = {
        "id": "job-parent", "agent": "codex", "status": "running",
        "pid": 12345, "log_file": str(log_file),
        "termination_domain": {
            "version": 1, "kind": "host_process_group", "leader_pid": 12345,
            "pgid": 12345, "leader_identity": {"start_time": "launch"},
            "dispatcher_pgid": 99,
        },
    }

    assert dispatch_mod._check_job_stall(
        job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md")
    )
    assert job["process_state"] == "cleanup_unverified"
    assert job["cleanup_result"]["reason_code"] == "active_child_job"


@pytest.mark.parametrize("requires_gh_write", [True, False])
def test_check_job_stall_skips_kill_when_pid_identity_mismatches(
    project_dir, monkeypatch, tmp_path, requires_gh_write,
):
    import os
    import time as _time
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    log_file = tmp_path / "job.log"
    log_file.write_text("working...")
    old_mtime = _time.time() - 3600
    os.utime(log_file, (old_mtime, old_mtime))
    job = {
        "id": "job-recycled-pid", "status": "running", "log_file": str(log_file),
        "agent": "grok", "pid": 4242,
        "pid_identity": {"start_time": "original process"},
        "requires_gh_write": requires_gh_write,
        "gh_write_target": "issue:701",
    }
    if requires_gh_write:
        monkeypatch.setattr(dispatch_mod, "gh_write_verified", lambda *args, **kwargs: False)
    monkeypatch.setattr(dispatch_mod, "process_identity_check", lambda pid, expected: "do not kill")
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *args, **kwargs: None)
    killed = []
    monkeypatch.setattr(dispatch_mod.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    stalled = dispatch_mod._check_job_stall(
        job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md")
    )

    assert stalled is True
    assert killed == []
    assert job["pid_identity_kill_skipped"] is True
    assert "kill skipped" in (tmp_path / "sentinel.md").read_text()


def test_check_job_stall_falls_through_to_git_state_when_gh_write_unknown(project_dir, monkeypatch, tmp_path):
    import os
    import time as _time
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    log_file = tmp_path / "job.log"
    log_file.write_text("working...")
    old_mtime = _time.time() - 3600
    os.utime(log_file, (old_mtime, old_mtime))
    job = {
        "id": "job-abc123", "status": "running", "log_file": str(log_file),
        "agent": "grok", "pid": None,
        "requires_gh_write": True, "gh_write_target": "issue:701",
        "worktree_path": "/tmp/fake-wt", "worktree_branch": "dispatch/grok/job-abc123",
        "started_at": "2026-08-15T00:00:00",
    }
    monkeypatch.setattr(dispatch_mod, "gh_write_verified", lambda target, expect, **kw: None)
    monkeypatch.setattr(
        sl, "_inspect_worktree_git_state",
        lambda *a, **kw: {"has_activity": True, "commits_ahead": 1, "dirty": False},
    )
    stalled = dispatch_mod._check_job_stall(job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md"))
    assert stalled is False


def test_create_job_worktree_anchors_to_base_tip_sha_and_returns_details(git_worktree_repo, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import subprocess
    import os as _os

    monkeypatch.chdir(git_worktree_repo)
    subprocess.run(["git", "checkout", "-b", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)
    tip = subprocess.run(
        ["git", "-C", str(git_worktree_repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    result = dispatch_mod._create_job_worktree("job-test1", "codex")

    assert result["path"] == _os.path.abspath(_os.path.join("worktrees", "job-test1"))
    assert result["base_branch"] == "feat/example"
    assert result["base_sha"] == tip
    assert _os.path.isdir(result["path"])


def test_create_job_worktree_provisions_github_apps_symlink(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    apps_dir = git_worktree_repo / ".synlynk" / "github_apps"
    apps_dir.mkdir(parents=True)
    token_path = apps_dir / "qa.token.json"
    token_path.write_text('{"token":"role-token"}')
    monkeypatch.chdir(git_worktree_repo)

    result = dispatch_mod._create_job_worktree("job-apps", "codex")

    linked_apps = __import__("pathlib").Path(result["path"]) / ".synlynk" / "github_apps"
    assert linked_apps.is_symlink()
    assert linked_apps.resolve() == apps_dir.resolve()
    assert (linked_apps / "qa.token.json").read_text() == token_path.read_text()


def test_create_job_worktree_serializes_git_ref_operation_and_retries_contention(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.chdir(git_worktree_repo)
    monkeypatch.setattr(dispatch_mod, "_job_worktree_details", lambda *a: ("worktrees/wt", "branch"))
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_worktree_base_ref", lambda *a, **k: "HEAD")
    monkeypatch.setattr(dispatch_mod, "_assert_dispatch_worktree_base_is_fresh", lambda *a: None)

    lock_events = []
    lock_held = {"value": False}
    class FakeLock:
        def __enter__(self):
            lock_held["value"] = True
            lock_events.append("acquire")
        def __exit__(self, *exc):
            lock_held["value"] = False
            lock_events.append("release")
    monkeypatch.setattr(dispatch_mod, "git_ref_operation_lock", lambda *a: FakeLock())
    monkeypatch.setattr(dispatch_mod.random, "uniform", lambda *a: 0.01)
    monkeypatch.setattr(dispatch_mod.time, "sleep", lambda delay: lock_events.append(("sleep", delay)))

    add_attempts = []
    def fake_run(cmd, **kwargs):
        if cmd[1:3] == ["worktree", "add"]:
            add_attempts.append(lock_held["value"])
            if len(add_attempts) < 3:
                return type("Result", (), {"returncode": 1, "stdout": "", "stderr": "File exists"})()
        return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    monkeypatch.setattr(dispatch_mod.subprocess, "run", fake_run)

    result = dispatch_mod._create_job_worktree("job-test", "codex")

    assert result["branch"] == "branch"
    assert len(add_attempts) == 3
    assert all(add_attempts)
    assert lock_events[0] == "acquire"
    assert lock_events[-1] == "release"


def test_create_job_worktree_contention_exhaustion_raises_runtime_error(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.chdir(git_worktree_repo)
    monkeypatch.setattr(dispatch_mod, "_job_worktree_details", lambda *a: ("worktrees/wt", "branch"))
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_worktree_base_ref", lambda *a, **k: "HEAD")
    monkeypatch.setattr(dispatch_mod, "_assert_dispatch_worktree_base_is_fresh", lambda *a: None)
    monkeypatch.setattr(dispatch_mod, "git_ref_operation_lock", lambda *a: __import__("contextlib").nullcontext())
    monkeypatch.setattr(dispatch_mod.time, "sleep", lambda *a: None)
    monkeypatch.setattr(
        dispatch_mod.subprocess, "run",
        lambda cmd, **kwargs: type("Result", (), {"returncode": 1, "stdout": "", "stderr": "Operation not permitted"})(),
    )

    with pytest.raises(RuntimeError, match=r"after 3 attempts\. Operation not permitted"):
        dispatch_mod._create_job_worktree("job-test", "codex")


def test_dispatch_agent_records_base_branch_and_sha_on_job(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 4242

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True, "reasons": []})
    monkeypatch.setattr(
        dispatch_mod, "_create_job_worktree",
        lambda job_id, agent, base=None: {
            "path": "worktrees/job-fake",
            "branch": f"dispatch/{agent}/job-fake",
            "base_branch": base or "feat/example",
            "base_sha": "deadbeef",
        },
    )

    job = dispatch_mod.dispatch_agent("codex", "do the thing", force_agent=True, base="feat/example")

    assert job["base_branch"] == "feat/example"
    assert job["base_sha"] == "deadbeef"
    assert job["suite_result"] is None


def test_cli_dispatch_passes_base_flag(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.cli as cli_mod

    captured = {}

    def fake_dispatch(agent, task, **kwargs):
        captured.update(kwargs)
        return {"id": "job-x", "pid": 1, "fence": None}

    monkeypatch.setattr(sl, "dispatch_agent", fake_dispatch)
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "codex", "--task", "do it", "--base", "feat/example", "--force-agent"],
    )

    cli_mod.main()

    assert captured["base"] == "feat/example"


def test_build_subprocess_env_points_pythonpath_at_the_worktree(tmp_path, monkeypatch):
    """gh:#2442 — the job imports its checkout, not a stale editable install."""
    from synlynk.dispatch import _build_subprocess_env

    package = tmp_path / "synlynk"
    package.mkdir()
    (package / "__init__.py").write_text("VERSION = 'worktree'\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", "/operator/other/checkout")

    env, shim_dir = _build_subprocess_env(
        "codex",
        {},
        requires_gh_write=False,
        story_id="story-1",
        worktree_path=str(tmp_path),
    )
    try:
        assert env["PYTHONPATH"] == os.path.abspath(str(tmp_path))
        assert "/operator/other/checkout" not in env["PYTHONPATH"]
    finally:
        shim_dir.cleanup()


def test_build_subprocess_env_omits_pythonpath_without_a_package(tmp_path, monkeypatch):
    from synlynk.dispatch import _build_subprocess_env

    monkeypatch.setenv("PYTHONPATH", "/operator/other/checkout")
    env, shim_dir = _build_subprocess_env(
        "codex",
        {},
        requires_gh_write=False,
        story_id="story-1",
        worktree_path=str(tmp_path),
    )
    try:
        assert "PYTHONPATH" not in env
    finally:
        shim_dir.cleanup()


def test_build_subprocess_env_allowlists_base_vars_only(monkeypatch):
    from synlynk.dispatch import _build_subprocess_env

    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("HOME", "/home/test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "leaked-if-present")
    monkeypatch.setenv("SOME_RANDOM_API_TOKEN", "also-leaked-if-present")

    env, shim_dir = _build_subprocess_env("codex", {}, requires_gh_write=False, story_id="story-1")

    assert "/usr/bin" in env.get("PATH").split(os.pathsep)
    assert env.get("HOME") == "/home/test"
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "SOME_RANDOM_API_TOKEN" not in env
    shim_dir.cleanup()


def test_dispatch_pass_env_is_per_job_and_redacts_output(project_dir, monkeypatch):
    from types import SimpleNamespace
    import synlynk.dispatch as dispatch_mod

    name = "OPENROUTER_API_KEY"
    secret = "synthetic-openrouter-secret"
    monkeypatch.setenv(name, secret)
    real_popen = dispatch_mod.subprocess.Popen
    launches = []

    def fake_popen(command, *args, **kwargs):
        if command[:2] == ["sh", "-c"] and kwargs.get("start_new_session"):
            launches.append((command, kwargs["env"]))
            return SimpleNamespace(pid=12345)
        return real_popen(command, *args, **kwargs)

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    options = dict(force_agent=True, skip_preflight=True, context_mode="none")
    job = dispatch_mod.dispatch_agent("codex", "Run a test", pass_env=[name], **options)
    dispatch_mod.dispatch_agent("codex", "Run another test", **options)

    command, env = launches[0]
    assert env[name] == secret
    assert name not in launches[1][1]
    assert secret not in repr(command)
    record = next(record for record in sl._load_jobs() if record["id"] == job["id"])
    assert record["pass_env"] == [name]
    assert secret not in json.dumps(record)
    log = Path(job["log_file"])
    assert name in log.read_text()

    # Run the same launch wrapper against a worker that echoes the value.
    import shlex

    argv = shlex.split(command[2])
    wrapper = argv[:argv.index("--") + 1]
    with log.open("ab") as output:
        result = subprocess.run(
            [*wrapper, "/bin/sh", "-c",
             'printf "%s\\n" "$OPENROUTER_API_KEY"; printf "%s\\n" "$OPENROUTER_API_KEY" >&2; exit 23'],
            env=env, stdout=output, check=False,
        )
    assert result.returncode == 23
    assert log.read_text().count("[REDACTED]") == 2
    assert secret not in log.read_text()


@pytest.mark.parametrize(
    ("name", "message"),
    [("AWS_SECRET_ACCESS_KEY", "not allowlisted"), ("OPENROUTER_API_KEY", "not set")],
)
def test_dispatch_pass_env_fails_closed(monkeypatch, name, message):
    from synlynk.dispatch import dispatch_agent

    monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError, match=message) as error:
        dispatch_agent("codex", "Run a test", pass_env=[name])
    if name == "OPENROUTER_API_KEY":
        assert name in str(error.value)


def test_build_subprocess_env_includes_env_passthrough_vars(monkeypatch):
    from synlynk.dispatch import _build_subprocess_env
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setenv("MY_AGENT_TOKEN", "should-be-included")
    fake_baselines = {
        "codex": {"env_passthrough": ["MY_AGENT_TOKEN"], "headless_contract": {}},
    }
    monkeypatch.setattr(dispatch_mod, "HARNESS_CAPABILITY_BASELINES", fake_baselines)

    env, shim_dir = _build_subprocess_env("codex", {}, requires_gh_write=False, story_id="story-1")

    assert env.get("MY_AGENT_TOKEN") == "should-be-included"
    shim_dir.cleanup()


@pytest.mark.parametrize(
    ("agent", "base_url", "api_key", "port"),
    [
        ("codex", "OPENAI_BASE_URL", "OPENAI_API_KEY", 8000),
        ("agy", "GEMINI_BASE_URL", "GEMINI_API_KEY", 4000),
    ],
)
def test_build_subprocess_env_retains_universal_proxy_credentials(
    monkeypatch, agent, base_url, api_key, port
):
    """Codex and Agy dispatches retain explicit OpenAI-compatible proxies."""
    from synlynk.dispatch import _build_subprocess_env

    endpoint = f"http://127.0.0.1:{port}/v1"
    monkeypatch.setenv(base_url, endpoint)
    monkeypatch.setenv(api_key, "local-test-key")

    env, shim_dir = _build_subprocess_env(
        agent, {}, requires_gh_write=False, story_id="story-1"
    )
    try:
        assert env[base_url] == endpoint
        assert env[api_key] == "local-test-key"
    finally:
        shim_dir.cleanup()


def test_build_subprocess_env_applies_headless_contract_required_vars():
    from synlynk.dispatch import _build_subprocess_env
    import synlynk.dispatch as dispatch_mod

    fake_baselines = {
        "agy": {"env_passthrough": [], "headless_contract": {"env_vars_required": ["PYTHONUNBUFFERED=1"]}},
    }
    dispatch_mod_patch_target = dispatch_mod.HARNESS_CAPABILITY_BASELINES
    dispatch_mod.HARNESS_CAPABILITY_BASELINES = fake_baselines
    try:
        env, shim_dir = _build_subprocess_env("agy", {}, requires_gh_write=False, story_id="story-1")
        assert env.get("PYTHONUNBUFFERED") == "1"
        shim_dir.cleanup()
    finally:
        dispatch_mod.HARNESS_CAPABILITY_BASELINES = dispatch_mod_patch_target


def test_build_subprocess_env_overrides_win_over_allowlist(monkeypatch):
    from synlynk.dispatch import _build_subprocess_env

    monkeypatch.setenv("PATH", "/usr/bin")

    env, shim_dir = _build_subprocess_env("codex", {"env": {"PATH": "/custom/bin"}}, requires_gh_write=False, story_id="story-1")

    assert env.get("PATH").endswith(os.pathsep + "/custom/bin")
    shim_dir.cleanup()


def test_dispatch_env_quiets_pytest_v_without_task_verbosity(tmp_path, monkeypatch):
    from synlynk.dispatch import _build_subprocess_env

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_pytest = fake_bin / "pytest"
    fake_pytest.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "  *\" -q \"*) printf '1 passed in 0.01s\\n' ;;\n"
        "  *) printf 'tests/test_one.py::test_one PASSED\\n%.0s' $(seq 1 100) ;;\n"
        "esac\n"
    )
    fake_pytest.chmod(0o700)
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ["PATH"])

    env, shim_dir = _build_subprocess_env(
        "codex", {}, requires_gh_write=False, story_id="story-verbosity"
    )
    try:
        quiet = subprocess.run(
            ["pytest", "tests/", "-v"], env=env, text=True, capture_output=True, check=True
        )
        baseline = subprocess.run(
            [str(fake_pytest), "tests/", "-q"], text=True, capture_output=True, check=True
        )
    finally:
        shim_dir.cleanup()

    assert "PASSED" not in quiet.stdout
    assert len(quiet.stdout) <= len(baseline.stdout) * 3


def test_dispatch_agent_requires_gh_write_true_capable_agent_unchanged(project_dir, monkeypatch):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    # #569 fail-closed: tests without Apps must mock a minted token
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    job = sl.dispatch_agent(
        "codex", "review and merge PR #500", story_id="story-manual-1",
        context_mode="none", requires_gh_write=True, force_agent=True, role="qa",
    )

    assert job["agent"] == "codex"


def test_dispatch_agent_gh_write_valid_token_proceeds(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        sl,
        "_preflight_dispatch",
        lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None},
    )
    with closing(sl._get_db()) as conn:
        conn.execute("INSERT INTO stories (story_id) VALUES ('story-gh-write')")
        conn.commit()
    monkeypatch.setattr(sl, "resolve_or_create_story_id", lambda *a, **kw: "story-gh-write")
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "fresh-token")

    job = sl.dispatch_agent(
        "codex",
        "review PR #500",
        force_agent=True,
        requires_gh_write=True,
        role="qa",
        context_mode="none",
    )

    assert job["agent"] == "codex"


def test_dispatch_agent_gh_write_missing_token_fails_before_worktree_or_job(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    worktree_calls = []
    monkeypatch.setattr(
        dispatch_mod,
        "_create_job_worktree",
        lambda *a, **kw: worktree_calls.append((a, kw)) or pytest.fail("worktree was created"),
    )
    monkeypatch.setattr(
        dispatch_mod, "_resolve_dispatch_gh_token", lambda role: None
    )

    with pytest.raises(RuntimeError, match=r"role 'qa'.*synlynk identity init --role qa"):
        sl.dispatch_agent(
            "codex",
            "review PR #500",
            force_agent=True,
            requires_gh_write=True,
            role="qa",
            context_mode="none",
        )

    assert worktree_calls == []
    conn = sl._get_db()
    try:
        assert conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0] == 0
    finally:
        conn.close()


def test_daemon_jobs_migration_adds_requires_gh_write_and_gh_write_target(project_dir):
    from synlynk import _get_db
    conn = _get_db()
    cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
    assert "requires_gh_write" in cols
    assert "gh_write_target" in cols
    conn.close()


def test_daemon_jobs_migration_adds_agent_id_column(project_dir):
    from synlynk import _get_db
    conn = _get_db()
    cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
    assert "agent_id" in cols
    conn.close()


def test_dispatch_agent_persists_requires_gh_write_and_target_on_daemon_jobs(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        dispatch_mod.subprocess,
        "run",
        lambda *a, **kw: dispatch_mod.subprocess.CompletedProcess(
            a[0], 0, stdout='{"title":"close stale issues","body":"","labels":[]}', stderr=""
        ),
    )
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    sl.dispatch_agent("codex", "close stale issues", force_agent=True, requires_gh_write=True, issue=701, role="qa")
    conn = sl._get_db()
    row = conn.execute(
        "SELECT requires_gh_write, gh_write_target FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    assert row[0] == 1
    assert row[1] == "issue:701"


def test_dispatch_agent_extracts_pr_target_from_task_for_gh_write(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        dispatch_mod.subprocess,
        "run",
        lambda *a, **kw: dispatch_mod.subprocess.CompletedProcess(
            a[0], 0, stdout='{"title":"review PR","body":"","labels":[]}', stderr=""
        ),
    )
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_bot_login", lambda role: "qa-bot")

    sl.dispatch_agent(
        "codex", "post a review on PR #1180", force_agent=True,
        requires_gh_write=True, task_type="review", role="qa",
    )

    conn = sl._get_db()
    row = conn.execute(
        "SELECT gh_write_target, gh_write_author, gh_write_expect FROM daemon_jobs "
        "ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    assert row[0] == "pr:1180"
    assert row[1]
    assert row[2] == "review_posted"


def test_dispatch_agent_warns_and_falls_back_without_gh_write_target(project_dir, monkeypatch, capsys):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        dispatch_mod.subprocess,
        "run",
        lambda *a, **kw: dispatch_mod.subprocess.CompletedProcess(
            a[0], 0, stdout='{"title":"sign-off note","body":"","labels":[]}', stderr=""
        ),
    )
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    sl.dispatch_agent(
        "codex", "post the requested sign-off note", force_agent=True,
        requires_gh_write=True, role="qa",
    )

    captured = capsys.readouterr()
    assert "no numbered PR/issue target" in captured.err
    conn = sl._get_db()
    row = conn.execute(
        "SELECT gh_write_target, gh_write_author FROM daemon_jobs "
        "ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    assert row[0] is None
    assert row[1] is None


def test_dispatch_agent_task_pr_beats_different_issue_link(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        dispatch_mod.subprocess,
        "run",
        lambda *a, **kw: dispatch_mod.subprocess.CompletedProcess(
            a[0], 0, stdout='{"title":"explicit issue","body":"","labels":[]}', stderr=""
        ),
    )
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda *a, **kw: {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    sl.dispatch_agent(
        "codex", "post a review on PR #1180 and reference issue #1200", force_agent=True,
        requires_gh_write=True, issue=1300, gh_write_target_kind="issue", role="qa",
    )

    conn = sl._get_db()
    row = conn.execute(
        "SELECT gh_write_target FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    # #2056: --issue is the GOVERNS link. The PR named in the task is the
    # verification target when the two numbers differ.
    assert row[0] == "pr:1180"


def test_dispatch_agent_persists_agent_id_on_daemon_jobs(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk import agent_cli

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    agent_id = agent_cli.cmd_agent_init("dev")

    sl.dispatch_agent(
        "codex", "do work", agent_id=agent_id, force_agent=True, context_mode="none",
    )

    conn = sl._get_db()
    row = conn.execute(
        "SELECT agent_id FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    assert row[0] == agent_id


def test_dispatch_agent_requires_gh_write_allows_grok_after_live_retest(project_dir, monkeypatch, capsys):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    job = sl.dispatch_agent(
        "grok", "review and merge PR #500", story_id="story-manual-1",
        context_mode="none", requires_gh_write=True, role="qa",
    )

    assert job["agent"] == "grok"
    assert sl.HARNESS_CAPABILITY_BASELINES[job["agent"]]["can_gh_write"] is True
    captured = capsys.readouterr()
    assert "rerouted" not in captured.out


def test_dispatch_agent_requires_gh_write_force_agent_allows_grok(project_dir, monkeypatch, capsys):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    job = sl.dispatch_agent(
        "grok", "review and merge PR #500", story_id="story-manual-1",
        context_mode="none", requires_gh_write=True, force_agent=True, role="qa",
    )

    assert job["agent"] == "grok"
    captured = capsys.readouterr()
    assert "cannot reliably complete GitHub-write" not in captured.out + captured.err


def test_dispatch_agent_requires_gh_write_allows_codex_without_reroute(project_dir, monkeypatch, capsys):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")

    job = sl.dispatch_agent(
        "codex", "review and merge PR #500", story_id="story-manual-1",
        context_mode="none", requires_gh_write=True, role="qa",
    )

    assert job["agent"] == "codex"
    captured = capsys.readouterr()
    assert "#426" not in captured.out + captured.err


def test_dispatch_agent_requires_gh_write_blocks_agy_when_tc7_fails(project_dir, monkeypatch, capsys):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setattr(
        dispatch_mod,
        "_run_tc7",
        lambda: {"passed": False, "missing": ["command(gh pr merge)"], "error": ""},
    )
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    with pytest.raises(SystemExit):
        dispatch_mod.dispatch_agent("agy", "review PR 964", force_agent=True, requires_gh_write=True, role="qa")
    out = capsys.readouterr().out
    assert "TC-7" in out or "allow-rule" in out


def test_dispatch_agent_requires_gh_write_allows_agy_when_tc7_passes(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class FakeProc:
        pid = 1

    monkeypatch.setattr(
        dispatch_mod,
        "_run_tc7",
        lambda: {"passed": True, "missing": [], "error": ""},
    )
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    monkeypatch.setattr(
        sl,
        "_preflight_dispatch",
        lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {
            "passed": True,
            "sentinel": None,
            "reason": None,
        },
    )
    result = dispatch_mod.dispatch_agent("agy", "review PR 964", force_agent=True, requires_gh_write=True, role="qa")
    assert result is not None


def test_dispatch_agent_requires_gh_write_raises_when_no_capable_agent(project_dir, monkeypatch):
    _seed_dispatch_stories("story-manual-1")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    no_capable = {
        name: {**baseline, "can_gh_write": False}
        for name, baseline in sl.HARNESS_CAPABILITY_BASELINES.items()
    }
    monkeypatch.setattr(sl, "HARNESS_CAPABILITY_BASELINES", no_capable)
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    with pytest.raises(ValueError, match="can_gh_write"):
        sl.dispatch_agent(
            "agy", "review and merge PR #500", story_id="story-manual-1",
            context_mode="none", requires_gh_write=True, role="qa",
        )


def test_grok_permission_flags_emits_always_approve_when_shell_or_tests_granted():
    from synlynk.dispatch import _grok_permission_flags

    shell_flags = _grok_permission_flags(["read:*", "run:shell"], skip_permissions=True)
    test_flags = _grok_permission_flags(["read:*", "run:tests"], skip_permissions=True)
    write_flags = _grok_permission_flags(["read:*", "write:src/"], skip_permissions=True)

    assert shell_flags == ["--always-approve", "--permission-mode", "bypassPermissions"]
    assert test_flags == ["--always-approve", "--permission-mode", "bypassPermissions"]
    assert write_flags == ["--always-approve", "--permission-mode", "bypassPermissions"]
    assert "dontAsk" not in shell_flags
    assert "dontAsk" not in test_flags
    assert "dontAsk" not in write_flags
    assert _grok_permission_flags([]) == []
    assert _grok_permission_flags([], skip_permissions=False) == []


def test_grok_permission_flags_raises_when_not_skipped():
    from synlynk.dispatch import _grok_permission_flags, PermissionEnforcementError

    with pytest.raises(PermissionEnforcementError, match="grok"):
        _grok_permission_flags(["run:shell"], skip_permissions=False)


def test_grok_permission_flags_empty_permissions_never_raises():
    from synlynk.dispatch import _grok_permission_flags

    # No permissions requested means nothing to enforce, regardless of the flag.
    assert _grok_permission_flags([], skip_permissions=False) == []
    assert _grok_permission_flags(None, skip_permissions=False) == []


def test_default_sandbox_writable_paths_cover_gh_shim():
    """Dispatch jobs must be able to install the durable gh shim (gh:#5242)."""
    import os

    from synlynk.dispatch import default_sandbox_writable_paths, sandbox_writable_allows

    shim_dir = os.path.expanduser("~/.synlynk/gh-shim")
    paths = default_sandbox_writable_paths()
    assert sandbox_writable_allows(shim_dir, paths)
    assert sandbox_writable_allows(os.path.join(shim_dir, "gh"), paths)
    assert not sandbox_writable_allows(os.path.expanduser("~/.ssh"), paths)


def test_grok_dispatch_sandbox_profile_grants_gh_shim(tmp_path):
    import os

    from synlynk.dispatch import (
        DISPATCH_GROK_SANDBOX_PROFILE,
        ensure_grok_dispatch_sandbox,
    )

    profile = ensure_grok_dispatch_sandbox(str(tmp_path))
    text = (tmp_path / ".grok" / "sandbox.toml").read_text(encoding="utf-8")
    assert profile == DISPATCH_GROK_SANDBOX_PROFILE
    assert f"[profiles.{DISPATCH_GROK_SANDBOX_PROFILE}]" in text
    assert 'extends = "workspace"' in text
    assert os.path.expanduser("~/.synlynk/gh-shim") in text
    again = ensure_grok_dispatch_sandbox(str(tmp_path))
    assert again == profile
    assert (tmp_path / ".grok" / "sandbox.toml").read_text(encoding="utf-8").count(
        f"[profiles.{DISPATCH_GROK_SANDBOX_PROFILE}]"
    ) == 1


def test_codex_writable_root_flags_include_gh_shim_except_for_review():
    import os

    from synlynk.dispatch import codex_sandbox_writable_root_flags

    flags = codex_sandbox_writable_root_flags(read_only=False)
    rendered = " ".join(flags)
    assert "sandbox_workspace_write.writable_roots=" in rendered
    assert os.path.expanduser("~/.synlynk/gh-shim") in rendered
    assert codex_sandbox_writable_root_flags(read_only=True) == []


def test_codex_writable_root_flags_do_not_override_existing_roots():
    from synlynk.dispatch import codex_sandbox_writable_root_flags

    assert codex_sandbox_writable_root_flags(
        read_only=False,
        existing_flags=["-c", "sandbox_workspace_write.writable_roots=[\"/custom\"]"],
    ) == []


def test_grok_baseline_declares_sandbox_flag_for_preflight():
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES

    assert "--sandbox" in HARNESS_CAPABILITY_BASELINES["grok"]["dispatch_flags"]["valid_flags"]


def test_grok_sandbox_profile_keeps_git_worktree_clean(git_worktree_repo):
    import subprocess

    from synlynk.dispatch import ensure_grok_dispatch_sandbox

    ensure_grok_dispatch_sandbox(str(git_worktree_repo))
    result = subprocess.run(
        ["git", "-C", str(git_worktree_repo), "status", "--short"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_install_durable_gh_shim_returns_none_on_os_error(monkeypatch):
    import synlynk.dispatch as dispatch_mod

    def fail_install():
        raise OSError("read-only home")

    monkeypatch.setattr("synlynk.gh_shim.install_shim", fail_install)
    assert dispatch_mod._install_durable_gh_shim() is None


def test_grok_dispatch_launches_with_gh_shim_sandbox_profile(project_dir, monkeypatch, tmp_path):
    import os

    import synlynk.dispatch as dispatch_mod

    monkeypatch.setenv("HOME", str(tmp_path))

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(
        dispatch_mod, "_dispatch_flags_for_agent",
        lambda agent, skip_permissions=False: ["--always-approve"],
    )

    dispatch_mod.dispatch_agent(
        agent="grok",
        task="install the gh shim",
        grants=["run:shell"],
        force_agent=True,
        skip_preflight=True,
        context_mode="none",
        skip_permissions=True,
    )

    shell = captured["command"][2]
    assert "--sandbox" in shell
    assert dispatch_mod.DISPATCH_GROK_SANDBOX_PROFILE in shell
    shim = os.path.expanduser("~/.synlynk/gh-shim")
    found = False
    for root, _dirs, files in os.walk(project_dir):
        if "sandbox.toml" in files and os.path.basename(root) == ".grok":
            with open(os.path.join(root, "sandbox.toml"), encoding="utf-8") as handle:
                if shim in handle.read():
                    found = True
                    break
    assert found


def test_dispatch_flags_for_agent_grok_adds_always_approve_only_when_skipped():
    from synlynk.dispatch import _dispatch_flags_for_agent

    assert "--always-approve" not in _dispatch_flags_for_agent("grok")
    assert "--always-approve" not in _dispatch_flags_for_agent("grok", skip_permissions=False)
    assert "--always-approve" in _dispatch_flags_for_agent("grok", skip_permissions=True)


def test_dispatch_flags_for_agent_grok_never_adds_dangerously_skip_permissions():
    from synlynk.dispatch import _dispatch_flags_for_agent

    # --dangerously-skip-permissions is in Grok's invalid_flags; the skip gate
    # must add --always-approve for Grok, never this flag.
    flags = _dispatch_flags_for_agent("grok", skip_permissions=True)
    assert "--dangerously-skip-permissions" not in flags


def test_grok_dispatch_deduplicates_boolean_permission_and_baseline_flags(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        dispatch_mod, "_dispatch_flags_for_agent",
        lambda agent, skip_permissions=False: ["--always-approve"],
    )
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})

    dispatch_mod.dispatch_agent(
        agent="grok",
        task="run tests",
        grants=["run:shell"],
        force_agent=True,
        skip_preflight=True,
        context_mode="none",
        skip_permissions=True,
    )

    assert captured["command"][2].count("--always-approve") == 1


def test_dispatch_does_not_auto_enable_skip_permissions_agy(project_dir, monkeypatch):
    """Agy review/shell dispatches stay on --sandbox by default unless explicitly opted in."""
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="review the patch",
        task_type="review",
        grants=["run:shell"],
        force_agent=True,
        role="qa",
        skip_preflight=True,
        context_mode="none",
        # skip_permissions omitted -> must default to False
    )

    shell_cmd = captured["command"][2]
    assert "--sandbox" in shell_cmd
    assert "--dangerously-skip-permissions" not in shell_cmd


def test_dispatch_does_not_auto_enable_skip_permissions_grok(project_dir, monkeypatch):
    """Grok dispatches fail closed when permissions are requested without explicit skip_permissions."""
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})

    with pytest.raises(dispatch_mod.PermissionEnforcementError) as exc_info:
        dispatch_mod.dispatch_agent(
            agent="grok",
            task="run tests",
            grants=["run:shell"],
            force_agent=True,
            skip_preflight=True,
            context_mode="none",
            # skip_permissions omitted -> must fail closed
        )
    assert "grok has no scoped-permission headless mode" in str(exc_info.value)


def test_dispatch_explicit_skip_permissions_emits_audit_and_warning(project_dir, monkeypatch, capsys):
    """Explicit skip_permissions emits a security warning to stderr and writes a sentinel alert."""
    import synlynk.dispatch as dispatch_mod

    captured = {}
    alerts = []

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(dispatch_mod, "_write_sentinel_alert", lambda *a, **kw: alerts.append(a))

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="review the patch",
        task_type="review",
        grants=["run:shell"],
        force_agent=True,
        role="qa",
        skip_preflight=True,
        context_mode="none",
        skip_permissions=True,
    )

    err = capsys.readouterr().err
    assert "SECURITY WARNING: --dangerously-skip-permissions is enabled" in err
    assert any(a[1] == "DANGEROUS_PERMISSIONS_BYPASS" for a in alerts)


def test_claude_dispatch_injects_settings_json(project_dir, monkeypatch, tmp_path):
    """Claude dispatch injects .claude/settings.json into the job worktree based on role permission profile."""
    import synlynk.dispatch as dispatch_mod
    import json

    captured = {}

    def fake_popen(command, *args, **kwargs):
        captured["command"] = command

        class FakeProc:
            pid = 12345

        return FakeProc()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})

    # Mock worktree creation to point to tmp_path
    worktree_dir = tmp_path / "worktree"
    worktree_dir.mkdir()
    monkeypatch.setattr(
        dispatch_mod,
        "_create_job_worktree",
        lambda *a, **kw: {"path": str(worktree_dir), "base_branch": "main", "base_sha": "abc"},
    )
    # Also patch pipeline.prepare_worktree
    import synlynk.dispatch_pipeline as dispatch_pipeline
    monkeypatch.setattr(dispatch_pipeline, "prepare_worktree", lambda req: {"path": str(worktree_dir), "base_branch": "main", "base_sha": "abc"})

    dispatch_mod.dispatch_agent(
        agent="claude",
        task="implement feature",
        role="dev",
        force_agent=True,
        skip_preflight=True,
        context_mode="none",
    )

    settings_file = worktree_dir / ".claude" / "settings.json"
    assert settings_file.exists()
    settings_data = json.loads(settings_file.read_text())
    assert "allowedTools" in settings_data
    assert "run_command:pytest" in settings_data["allowedTools"]



def test_permissions_to_flags_agy_review_shell_uses_skip_when_opted_in():
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags(
        "agy", ["run:shell"], read_only=True, skip_permissions=True
    ) == ["--dangerously-skip-permissions"]
    assert _permissions_to_flags(
        "agy", ["run:shell"], read_only=True, skip_permissions=False
    ) == ["--sandbox"]


def test_permissions_to_flags_agy_warns_on_empty_permissions(capsys):
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags("agy", []) == []
    out = capsys.readouterr().out
    assert "no write/run permissions granted" in out


def test_permissions_to_flags_agy_write_permissions_use_sandbox_without_warning(capsys):
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags("agy", ["write:src/"]) == ["--sandbox"]
    out = capsys.readouterr().out
    assert out == ""


def test_agy_permission_flags_read_only_emits_mode_plan():
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags("agy", ["read:*"]) == ["--mode", "plan"]


def test_agy_dispatch_flags_includes_print_timeout(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_cmd = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_cmd.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="write docs",
        skip_preflight=True,
        context_mode="none",
    )

    assert len(recorded_cmd) == 1
    shell_cmd = recorded_cmd[0][2]
    assert "--print-timeout 30m0s" in shell_cmd


def test_agy_review_dispatch_uses_shorter_print_timeout(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_cmd = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_cmd.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="review the PR",
        task_type="review",
        skip_preflight=True,
        context_mode="none",
    )

    assert len(recorded_cmd) == 1
    shell_cmd = recorded_cmd[0][2]
    assert "--print-timeout 10m0s" in shell_cmd
    assert "--print-timeout 30m0s" not in shell_cmd


def test_prompt_wrapper_uses_non_reserved_shell_variable(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_cmd = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_cmd.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    dispatch_mod.dispatch_agent(
        agent="agy",
        task="run tests",
        skip_preflight=True,
        context_mode="none",
    )

    shell_cmd = recorded_cmd[0][2]
    assert "synlynk_prompt=$(cat " in shell_cmd
    assert "$synlynk_prompt" in shell_cmd
    assert "PROMPT=$(cat " not in shell_cmd


def test_dispatch_emits_model_and_effort_flags(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_cmd = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_cmd.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="write docs",
        model="gemini-3.8-flash-high",
        effort="high",
        skip_preflight=True,
        context_mode="none",
    )

    shell_cmd = recorded_cmd[0][2]
    assert "--model gemini-3.8-flash-high" in shell_cmd
    assert "--effort high" in shell_cmd


def test_dispatch_accepts_explicit_model_in_active_harness_catalog(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk.db import upsert_harness_model

    conn = sl._get_db()
    upsert_harness_model(conn, "codex", "catalog-model")
    conn.commit()
    spawned = []
    monkeypatch.setattr(
        dispatch_mod.subprocess, "Popen",
        lambda *args, **kwargs: spawned.append(args) or type("DummyProc", (), {"pid": 9999})(),
    )

    dispatch_mod.dispatch_agent(
        "codex", "run task", model="catalog-model", db_conn=conn,
        skip_preflight=True, context_mode="none",
    )

    assert spawned
    conn.close()


def test_dispatch_rejects_unknown_explicit_model_before_spawning(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk.db import upsert_harness_model

    conn = sl._get_db()
    upsert_harness_model(conn, "codex", "current-a")
    upsert_harness_model(conn, "codex", "current-b")
    conn.commit()
    monkeypatch.setattr(
        dispatch_mod.subprocess, "Popen",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not spawn")),
    )

    with pytest.raises(ValueError) as exc_info:
        dispatch_mod.dispatch_agent(
            "codex", "run task", model="removed-model", db_conn=conn,
            skip_preflight=True, context_mode="none",
        )

    message = str(exc_info.value)
    assert "Invalid model 'removed-model'" in message
    assert "harness 'codex'" in message
    assert "current-a" in message and "current-b" in message
    conn.close()


def test_agy_dispatch_flags_does_not_duplicate_print_timeout_if_already_present(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_cmd = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_cmd.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        dispatch_mod,
        "_load_harness_overrides",
        lambda agent: {"dispatch_flags": {"print-timeout": "10m0s"}},
    )

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="write docs",
        skip_preflight=True,
        context_mode="none",
    )

    assert len(recorded_cmd) == 1
    shell_cmd = recorded_cmd[0][2]
    assert "--print-timeout 10m0s" in shell_cmd
    assert "--print-timeout 30m0s" not in shell_cmd



def test_permissions_to_flags_local_raises_on_any_permissions():
    from synlynk.dispatch import _permissions_to_flags, PermissionEnforcementError

    with pytest.raises(PermissionEnforcementError, match="local"):
        _permissions_to_flags("local", ["read:*"])

    with pytest.raises(PermissionEnforcementError, match="local"):
        _permissions_to_flags("local", ["write:src/"])


def test_permissions_to_flags_local_no_permissions_is_noop():
    from synlynk.dispatch import _permissions_to_flags

    assert _permissions_to_flags("local", []) == []
    assert _permissions_to_flags("local", None) == []


def test_local_dispatch_forwards_one_live_selected_model_through_adapter(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    from synlynk.harness_adapters.local import LocalAdapter

    adapter = LocalAdapter()
    calls = []
    recorded_commands = []
    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000","pinned_model":"ornith",'
        '"models":[{"id":"ornith","pinned":true,"edit_format":"diff"},'
        '{"id":"other","edit_format":"whole"}]}'
    )
    monkeypatch.setattr(
        "synlynk.local_agent._health_check",
        lambda endpoint, timeout=5, api_key=None: {
            "reachable": True, "status": "healthy", "available_models": ["ornith", "other"]
        },
    )
    original_build = adapter.build_cmd

    def spy_build(request):
        calls.append(request)
        return original_build(request)

    monkeypatch.setattr(adapter, "build_cmd", spy_build)
    monkeypatch.setattr("synlynk.harness_adapters.registry.get_adapter", lambda agent: adapter)
    def fake_popen(cmd, *args, **kwargs):
        if cmd[:2] == ["sh", "-c"]:
            recorded_commands.append(cmd)
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)

    job = dispatch_mod.dispatch_agent(
        agent="local",
        task="summarize this file",
        model="other",
        skip_preflight=True,
        context_mode="none",
    )

    assert len(calls) == 1
    assert calls[0].agent == "local"
    assert calls[0].permissions == []
    shell_cmd = recorded_commands[0][2]
    assert "--model openai/other" in shell_cmd
    assert "--model openai/ornith" not in shell_cmd
    assert job["model_at_dispatch"] == "other"
    assert job["requested_model"] == "other"
    assert job["resolved_model"] == "other"
    assert job["local_model_receipt"]["effective_model"] == "other"
    assert job["local_model_receipt"]["edit_format"] == "whole"


def test_local_pilot_dispatch_uses_isolated_runner_and_records_cohort_receipt(project_dir, monkeypatch):
    _seed_dispatch_stories("test-2")
    import synlynk.dispatch as dispatch_mod
    from synlynk.harness_adapters.local import LocalAdapter

    adapter = LocalAdapter()
    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000","pinned_model":"ornith",'
        '"models":[{"id":"ornith","pinned":true,"edit_format":"diff"}]}'
    )
    monkeypatch.setenv("OPENAI_API_KEY", "local-pilot-test-key")
    monkeypatch.setattr(
        "synlynk.local_agent._health_check",
        lambda endpoint, timeout=5, api_key=None: {
            "reachable": True, "status": "healthy", "available_models": ["ornith"]
        },
    )
    monkeypatch.setattr("synlynk.harness_adapters.registry.get_adapter", lambda agent: adapter)
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda root: {
        "enabled": True, "qualified": True, "isolated": True,
        "share": 0.2, "max_concurrent": 1, "qualified_models": ["ornith"],
    })
    monkeypatch.setattr(
        "synlynk.local_pilot_ledger.active_resume_authorization_matches_runtime",
        lambda _conn, **_kwargs: True,
    )
    runner_calls = []

    def fake_build(**kwargs):
        runner_calls.append(kwargs)
        return (["python", "-m", "synlynk.local_pilot_runner"], {
            "PATH": "/usr/bin", "OPENAI_API_KEY": "local-pilot-test-key",
        })

    monkeypatch.setattr("synlynk.local_pilot.build_isolated_compose_shell", fake_build)
    monkeypatch.setattr(
        sl, "_verify_contract_for_story", lambda *a, **kw: "\n\n## How to Verify\npytest"
    )
    spawned = []
    original_popen = dispatch_mod.subprocess.Popen

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "git":
            return original_popen(cmd, *args, **kwargs)
        spawned.append((cmd, kwargs))
        return type("DummyProc", (), {"pid": 9998})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    receipt_payload = {
        "route_local": True, "reason": "eligible_local_cohort",
        "pilot_class": "test_summary", "share": 0.2, "bucket": 137,
        "dispatch_key_sha256": hashlib.sha256(b"test-2").hexdigest(),
        "dispatch_key": "test-2", "task_sha256": hashlib.sha256(
            b"summarize focused test output"
        ).hexdigest(),
        "role": "dev", "scope_paths": ["test.log"],
        "requested_model": None,
        "effective_model": "ornith", "qualified_models": ["ornith"],
        "edit_format": "diff", "model_health": "available",
    }
    receipt = dispatch_mod._seal_local_pilot_receipt(receipt_payload)
    job = dispatch_mod.dispatch_agent(
        agent="local", story_id="test-2", task="summarize focused test output", role="dev",
        skip_preflight=True, context_mode="none", scope_paths=["test.log"],
        local_pilot_receipt=receipt,
    )

    assert len(runner_calls) == 1
    assert "## How to Verify" not in Path(runner_calls[0]["prompt_file"]).read_text()
    assert runner_calls[0]["aider_args"]
    command, spawn_kwargs = spawned[0]
    assert command[1].endswith("/coordinator_worker.py")
    assert command[2:] == ["python", "-m", "synlynk.local_pilot_runner"]
    worker_env = spawn_kwargs["env"]
    assert worker_env["OPENAI_API_KEY"] == "local-pilot-test-key"
    assert "GH_TOKEN" not in worker_env
    expected_receipt = {
        **{key: value for key, value in receipt_payload.items() if key != "dispatch_key"},
        "cohort": "validation",
        "admission_id": job["id"],
        "receipt_digest": job["local_pilot_receipt"]["receipt_digest"],
        "result_receipt_file": job["log_file"] + ".pilot.json",
    }
    assert job["local_pilot_receipt"] == expected_receipt
    assert job["local_model_receipt"]["pilot"] == expected_receipt
    from synlynk import _get_db

    conn = _get_db()
    try:
        evidence = conn.execute(
            "SELECT cohort, task_class, safety_verdict, quality_verdict "
            "FROM local_pilot_evidence WHERE job_id = ?",
            (job["id"],),
        ).fetchone()
        intent = conn.execute(
            "SELECT status, token, request_key FROM attempts WHERE attempt_id=?",
            (worker_env["SYNLYNK_ATTEMPT_ID"],),
        ).fetchone()
    finally:
        conn.close()

    assert evidence == ("validation", "test_summary", "pending", "pending")
    assert tuple(intent) == ("launching", worker_env["SYNLYNK_ATTEMPT_TOKEN"],
                             worker_env["SYNLYNK_ATTEMPT_REQUEST"])


def test_disabled_local_pilot_uses_frontier_without_creating_ledger_evidence(project_dir, monkeypatch):
    """A disabled runtime must not consume a re-baseline sample."""
    import synlynk.dispatch as dispatch_mod
    from synlynk import _get_db

    conn = _get_db()
    try:
        monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path: "codex")
        monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
            "enabled": False, "qualified": True, "isolated": True,
            "share": 0.2, "qualified_models": ["ornith"],
        })

        routed = dispatch_mod._resolve_dispatch_agent(
            "auto", "test", conn, task="summarize focused test output", role="dev",
            pilot_class="test_summary", dispatch_key="disabled-pilot", scope_paths=["test.log"],
        )
        evidence_count = conn.execute("SELECT COUNT(*) FROM local_pilot_evidence").fetchone()[0]
    finally:
        conn.close()

    assert routed == "codex"
    assert evidence_count == 0


def test_enabled_local_pilot_without_active_resume_authorization_falls_back(project_dir, monkeypatch):
    """A config switch alone is never an operational-resume authority."""
    import synlynk.dispatch as dispatch_mod
    from synlynk import _get_db

    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path: "codex")
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 1,
        "qualified": True, "isolated": True, "qualified_models": ["ornith"],
    })
    monkeypatch.setattr("synlynk.local_agent.resolve_effective_local_model", lambda **_kwargs: {
        "effective_model": "ornith", "edit_format": "diff", "health": "available",
    })

    conn = _get_db()
    try:
        from synlynk.local_pilot_ledger import ensure_local_pilot_ledger
        ensure_local_pilot_ledger(conn)
        routed = dispatch_mod._resolve_dispatch_agent(
            "auto", "test", conn, task="summarize focused output", role="dev",
            pilot_class="test_summary", dispatch_key="local-5", scope_paths=["test.log"],
        )
    finally:
        conn.close()

    assert routed == "codex"


def test_active_resume_authorization_with_concurrency_config_drift_falls_back(project_dir, monkeypatch):
    """Changing the one-job cap after approval must invalidate Local admission."""
    import synlynk.dispatch as dispatch_mod
    from synlynk import _get_db

    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path: "codex")
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 2,
        "qualified": True, "isolated": True, "qualified_models": ["ornith"],
    })
    monkeypatch.setattr("synlynk.local_pilot_ledger.active_resume_authorization", lambda _conn: {
        "authorization_id": "resume-1",
        "safety_watermark": 0,
        "preflight_receipt_json": json.dumps({
            "result": "passed", "requested_share": 0.2, "requested_max_concurrent": 1,
        }),
    })
    monkeypatch.setattr("synlynk.local_agent.resolve_effective_local_model", lambda **_kwargs: {
        "effective_model": "ornith", "edit_format": "diff", "health": "available",
    })

    conn = _get_db()
    try:
        from synlynk.local_pilot_ledger import ensure_local_pilot_ledger
        ensure_local_pilot_ledger(conn)
        routed = dispatch_mod._resolve_dispatch_agent(
            "auto", "test", conn, task="summarize focused output", role="dev",
            pilot_class="test_summary", dispatch_key="local-5", scope_paths=["test.log"],
        )
    finally:
        conn.close()

    assert routed == "codex"


def test_resume_authorization_requires_the_preflight_selected_model(project_dir, monkeypatch):
    """Another qualified Ornith model is not an approved replacement."""
    import synlynk.dispatch as dispatch_mod
    from synlynk import _get_db

    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path: "codex")
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 1,
        "qualified": True, "isolated": True,
        "qualified_models": ["ornith-approved", "ornith-other"],
    })
    monkeypatch.setattr("synlynk.local_pilot_ledger.active_resume_authorization", lambda _conn: {
        "authorization_id": "resume-1", "safety_watermark": 0,
        "preflight_receipt_json": json.dumps({
            "result": "passed", "requested_share": 0.2, "requested_max_concurrent": 1,
            "resolved_model": "ornith-approved",
        }),
    })
    monkeypatch.setattr("synlynk.local_agent.resolve_effective_local_model", lambda **_kwargs: {
        "effective_model": "ornith-other", "edit_format": "diff", "health": "available",
    })

    conn = _get_db()
    try:
        from synlynk.local_pilot_ledger import ensure_local_pilot_ledger
        ensure_local_pilot_ledger(conn)
        routed = dispatch_mod._resolve_dispatch_agent(
            "auto", "test", conn, task="summarize focused output", role="dev",
            pilot_class="test_summary", dispatch_key="local-5", scope_paths=["test.log"],
        )
    finally:
        conn.close()

    assert routed == "codex"


def test_matching_signed_resume_authorization_auto_routes_local(project_dir, monkeypatch):
    """A valid active authority and its exact preflight model admit the pilot lane."""
    import synlynk.dispatch as dispatch_mod
    from synlynk import _get_db

    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path: "codex")
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 1,
        "qualified": True, "isolated": True, "qualified_models": ["ornith-approved"],
    })
    monkeypatch.setattr("synlynk.local_pilot_ledger.active_resume_authorization", lambda _conn: {
        "authorization_id": "resume-1", "safety_watermark": 0,
        "preflight_receipt_json": json.dumps({
            "result": "passed", "requested_share": 0.2, "requested_max_concurrent": 1,
            "resolved_model": "ornith-approved",
        }),
    })
    monkeypatch.setattr("synlynk.local_agent.resolve_effective_local_model", lambda **_kwargs: {
        "effective_model": "ornith-approved", "edit_format": "diff", "health": "available",
    })

    conn = _get_db()
    try:
        from synlynk.local_pilot_ledger import ensure_local_pilot_ledger
        ensure_local_pilot_ledger(conn)
        routed = dispatch_mod._resolve_dispatch_agent(
            "auto", "test", conn, task="summarize focused output", role="dev",
            pilot_class="test_summary", dispatch_key="local-5", scope_paths=["test.log"],
        )
        receipt = dispatch_mod.take_local_pilot_receipt()
    finally:
        conn.close()

    assert routed == "local"
    assert receipt["effective_model"] == "ornith-approved"


def test_final_local_slot_claim_refuses_agent_concurrency_drift(project_dir, monkeypatch):
    """The operative capacity source cannot widen the signed one-job lane."""
    _seed_dispatch_stories("test-2")
    import synlynk.dispatch as dispatch_mod
    from synlynk.harness_adapters.local import LocalAdapter

    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000","pinned_model":"ornith",'
        '"max_concurrent":2,"models":[{"id":"ornith","pinned":true,"edit_format":"diff"}]}'
    )
    monkeypatch.setattr("synlynk.local_agent._health_check", lambda *_args, **_kwargs: {
        "reachable": True, "status": "healthy", "available_models": ["ornith"],
    })
    monkeypatch.setattr("synlynk.harness_adapters.registry.get_adapter", lambda _agent: LocalAdapter())
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 1,
        "qualified": True, "isolated": True, "qualified_models": ["ornith"],
    })
    monkeypatch.setattr(
        "synlynk.local_pilot_ledger.active_resume_authorization_matches_runtime",
        lambda _conn, **_kwargs: True,
    )
    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path=None: "codex")
    captured = {}
    original_dispatch = dispatch_mod.dispatch_agent

    def intercept_dispatch(agent, *args, **kwargs):
        if agent == "codex":
            captured.update(kwargs)
            return {"agent": "codex"}
        return original_dispatch(agent, *args, **kwargs)

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", intercept_dispatch)
    receipt = dispatch_mod._seal_local_pilot_receipt({
        "route_local": True, "reason": "eligible_local_cohort", "pilot_class": "test_summary",
        "share": 0.2, "bucket": 137, "dispatch_key": "test-2",
        "dispatch_key_sha256": hashlib.sha256(b"test-2").hexdigest(),
        "task_sha256": hashlib.sha256(b"summarize focused test output").hexdigest(),
        "role": "dev", "scope_paths": ["test.log"], "requested_model": None,
        "effective_model": "ornith", "qualified_models": ["ornith"],
    })

    result = dispatch_mod.dispatch_agent(
        "local", "summarize focused test output", story_id="test-2", role="dev",
        skip_preflight=True, context_mode="none", scope_paths=["test.log"],
        local_pilot_receipt=receipt, local_pilot_requested=True,
    )

    assert result == {"agent": "codex"}
    assert captured["local_pilot_requested"] is False


def test_local_frontier_fallback_preserves_pr_context(project_dir, monkeypatch):
    """The fallback must retain PR-scoped policy and worktree context."""
    _seed_dispatch_stories("story-77")
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setattr(dispatch_mod, "_read_local_fallback", lambda _path=None: "codex")
    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda _root: {
        "enabled": True, "share": 0.2, "max_concurrent": 1,
        "qualified": True, "isolated": True, "qualified_models": ["ornith"],
    })
    captured = {}
    original_dispatch = dispatch_mod.dispatch_agent

    def intercept_dispatch(agent, *args, **kwargs):
        if agent == "codex":
            captured.update(kwargs)
            return {"agent": "codex"}
        return original_dispatch(agent, *args, **kwargs)

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", intercept_dispatch)
    receipt = dispatch_mod._seal_local_pilot_receipt({
        "route_local": True, "reason": "eligible_local_cohort", "pilot_class": "test_summary",
        "share": 0.2, "bucket": 1, "dispatch_key": "story-77",
        "dispatch_key_sha256": hashlib.sha256(b"story-77").hexdigest(),
        "task_sha256": "wrong-task-digest", "role": "dev", "scope_paths": ["test.log"],
        "requested_model": None, "qualified_models": ["ornith"], "effective_model": "ornith",
    })

    result = dispatch_mod.dispatch_agent(
        "local", "summarize focused output", story_id="story-77", pr=77, role="dev",
        scope_paths=["test.log"], local_pilot_receipt=receipt, local_pilot_requested=True,
    )

    assert result == {"agent": "codex"}
    assert captured["pr"] == 77


def test_local_pilot_rejects_forged_and_cross_story_replayed_receipts(project_dir, monkeypatch):
    _seed_dispatch_stories("story-8", "story-9")
    import synlynk.dispatch as dispatch_mod

    forged = {"route_local": True, "pilot_class": "test_summary"}
    with monkeypatch.context() as forged_dispatch:
        def unexpected_prompt(*args, **kwargs):
            pytest.fail("A forged Local Pilot receipt reached prompt assembly")

        forged_dispatch.setattr(sl, "_format_prompt_for_agent", unexpected_prompt)
        with pytest.raises(RuntimeError, match="invalid Local Pilot routing receipt"):
            dispatch_mod.dispatch_agent(
                agent="local", story_id="story-8", task="summarize something", role="dev",
                local_pilot_receipt=forged,
            )

    monkeypatch.setattr("synlynk.local_pilot.load_pilot_runtime", lambda root: {
        "enabled": True, "qualified": True, "isolated": True,
        "share": 0.2, "qualified_models": ["ornith"],
    })
    payload = {
        "route_local": True, "reason": "eligible_local_cohort",
        "pilot_class": "test_summary", "share": 0.2, "bucket": 688,
        "dispatch_key_sha256": hashlib.sha256(b"story-8").hexdigest(),
        "dispatch_key": "story-8",
        "task_sha256": hashlib.sha256(b"original task").hexdigest(),
        "role": "dev", "scope_paths": ["test.log"], "requested_model": None,
        "effective_model": "ornith", "qualified_models": ["ornith"],
    }
    signed = dispatch_mod._seal_local_pilot_receipt(payload)
    with pytest.raises(RuntimeError, match="admission no longer matches"):
        dispatch_mod.dispatch_agent(
            agent="local", story_id="story-9", task="original task", role="dev",
            scope_paths=["test.log"], local_pilot_receipt=signed,
        )


def test_local_dispatch_rejects_approved_model_not_live_before_aider(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000","pinned_model":"ornith",'
        '"models":[{"id":"ornith","pinned":true,"edit_format":"diff"},'
        '{"id":"other","edit_format":"whole"}]}'
    )
    monkeypatch.setattr(
        "synlynk.local_agent._health_check",
        lambda endpoint, timeout=5, api_key=None: {
            "reachable": True, "status": "healthy", "available_models": ["ornith"]
        },
    )
    spawn_calls = []
    monkeypatch.setattr(
        dispatch_mod.subprocess, "Popen", lambda *args, **kwargs: spawn_calls.append(args)
    )

    with pytest.raises(ValueError, match="other.*not currently served.*discovered IDs: ornith"):
        dispatch_mod.dispatch_agent(
            agent="local", task="summarize this file", model="other",
            skip_preflight=True, context_mode="none",
        )

    assert spawn_calls == []


def test_local_dispatch_uses_policy_and_live_inventory_not_stale_catalog(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk.db import upsert_harness_model

    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000","pinned_model":"ornith",'
        '"models":[{"id":"ornith","pinned":true,"edit_format":"diff"}]}'
    )
    monkeypatch.setattr(
        "synlynk.local_agent._health_check",
        lambda endpoint, timeout=5, api_key=None: {
            "reachable": True, "status": "healthy", "available_models": ["ornith"]
        },
    )
    conn = sl._get_db()
    # This is the failure mode observed on the evaluated host: an unauthenticated
    # oMLX catalog probe recorded model-file shard stems, not live model IDs.
    upsert_harness_model(conn, "local", "model-00001-of-00003")
    conn.commit()
    spawned = []
    monkeypatch.setattr(
        dispatch_mod.subprocess, "Popen",
        lambda *args, **kwargs: spawned.append(args)
        or type("DummyProc", (), {"pid": 9999})(),
    )

    try:
        result = dispatch_mod.dispatch_agent(
            "local", "summarize this file", model="ornith", db_conn=conn,
            skip_preflight=True, context_mode="none",
        )
        assert result["id"]
        assert spawned
    finally:
        conn.close()


def test_local_dispatch_rejects_prism_model_without_fallback(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    policy_dir = project_dir / ".agents"
    policy_dir.mkdir()
    (policy_dir / "local.json").write_text(
        '{"endpoint":"http://127.0.0.1:8000",'
        '"pinned_model":"bonsai","models":['
        '{"id":"ornith","edit_format":"diff"},'
        '{"id":"bonsai","pinned":true,"edit_format":"diff","loader":"prism-ml"}]}'
    )
    monkeypatch.setattr("synlynk.local_agent._check_prism_ml_available", lambda: False)

    with pytest.raises(ValueError, match="refusing to substitute"):
        dispatch_mod.dispatch_agent(
            agent="local",
            task="summarize this file",
            skip_preflight=True,
            context_mode="none",
        )


def test_resolve_dispatch_base_ref_stacks_on_current_feature_branch(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "checkout", "-b", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(git_worktree_repo), stacking_mode="auto"
    )

    assert base_ref == "feat/example"


def test_resolve_dispatch_base_ref_falls_back_to_mainline_on_main_branch(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)

    real_run = subprocess.run

    def fake_run(cmd, **kw):
        if cmd[:2] == ["git", "fetch"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no remote")
        return real_run(cmd, **kw)

    monkeypatch.setattr(dispatch_mod.subprocess, "run", fake_run)

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(git_worktree_repo), stacking_mode="auto"
    )

    assert base_ref == "main"


def test_resolve_dispatch_base_ref_stacking_never_always_uses_mainline(git_worktree_repo, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)
    subprocess.run(["git", "checkout", "-b", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(git_worktree_repo), stacking_mode="never"
    )

    assert base_ref == "main"


def test_resolve_dispatch_base_ref_stacking_always_errors_on_mainline(git_worktree_repo):
    import synlynk.dispatch as dispatch_mod
    import subprocess
    import pytest

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)

    with pytest.raises(RuntimeError, match="stacking is 'always'"):
        dispatch_mod._resolve_dispatch_worktree_base_ref(
            str(git_worktree_repo), stacking_mode="always"
        )


def test_resolve_dispatch_base_ref_explicit_base_wins(git_worktree_repo):
    """Without origin, --base main falls back to local main."""
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)
    subprocess.run(["git", "checkout", "-b", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(git_worktree_repo), stacking_mode="auto", explicit_base="main"
    )

    # No remote → local main (still honors explicit base over stacking).
    assert base_ref == "main"


def test_explicit_base_main_uses_origin_tip_when_local_main_stale(
    git_worktree_repo, tmp_path, monkeypatch
):
    """#832: --base main must follow origin/main after fetch, not stale local main."""
    import subprocess
    from pathlib import Path
    import synlynk.dispatch as dispatch_mod

    repo = Path(git_worktree_repo)
    monkeypatch.chdir(repo)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True, check=True)

    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", str(bare)], capture_output=True, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare)],
        cwd=repo, capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"],
        cwd=repo, capture_output=True, check=True,
    )
    old = subprocess.run(
        ["git", "rev-parse", "main"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()

    (repo / "advance.txt").write_text("ahead of local main\n")
    subprocess.run(["git", "add", "advance.txt"], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "advance origin tip"],
        cwd=repo, capture_output=True, check=True,
    )
    new = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=repo, capture_output=True, check=True,
    )
    # Leave local main behind origin/main
    subprocess.run(
        ["git", "reset", "--hard", old], cwd=repo, capture_output=True, check=True,
    )
    local_now = subprocess.run(
        ["git", "rev-parse", "main"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert local_now == old
    assert local_now != new

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(repo), stacking_mode="auto", explicit_base="main"
    )
    assert base_ref == "origin/main"
    tip = subprocess.run(
        ["git", "rev-parse", base_ref], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert tip == new

    # Worktree created from --base main must land on the fresh tip
    wt = dispatch_mod._create_job_worktree("job-fresh-base", "codex", base="main")
    assert wt["base_branch"] == "origin/main"
    assert wt["base_sha"] == new
    head = subprocess.run(
        ["git", "-C", wt["path"], "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert head == new


def _push_main_to_local_origin(repo, bare):
    """Point ``repo`` at a local bare origin and publish its current main tip."""
    import subprocess

    subprocess.run(["git", "init", "--bare", str(bare)], capture_output=True, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare)],
        cwd=repo, capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"],
        cwd=repo, capture_output=True, check=True,
    )


def test_auto_base_ignores_long_lived_local_branch(git_worktree_repo, tmp_path, monkeypatch):
    """#2229: dispatch from a long-lived non-task branch anchors to origin/main.

    The caller's checkout can be a PM workspace branch with commits that are
    not the task. Auto mode must not inherit that history into the job worktree.
    """
    import subprocess
    from pathlib import Path
    import synlynk.dispatch as dispatch_mod

    repo = Path(git_worktree_repo)
    monkeypatch.chdir(repo)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True, check=True)
    _push_main_to_local_origin(repo, tmp_path / "origin.git")
    main_tip = subprocess.run(
        ["git", "rev-parse", "origin/main"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()

    subprocess.run(
        ["git", "checkout", "-b", "docs/claude/dev-preview-roadmap-execution"],
        cwd=repo, capture_output=True, check=True,
    )
    (repo / "long-lived.txt").write_text("unrelated workspace history\n")
    subprocess.run(["git", "add", "long-lived.txt"], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "long-lived workspace commit"],
        cwd=repo, capture_output=True, check=True,
    )

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(repo), stacking_mode="auto"
    )
    assert base_ref == "origin/main"

    wt = dispatch_mod._create_job_worktree("job-long-lived-base", "codex")
    assert wt["base_branch"] == "origin/main"
    assert wt["base_sha"] == main_tip
    head = subprocess.run(
        ["git", "-C", wt["path"], "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert head == main_tip
    assert not (Path(wt["path"]) / "long-lived.txt").exists()
    ahead = subprocess.run(
        ["git", "-C", wt["path"], "diff", "--name-only", "origin/main", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert ahead == ""


def test_auto_base_still_stacks_on_task_branch(git_worktree_repo, tmp_path, monkeypatch):
    """Task branches (feat/fix/chore/dispatch/release) still stack in auto mode."""
    import subprocess
    from pathlib import Path
    import synlynk.dispatch as dispatch_mod

    repo = Path(git_worktree_repo)
    monkeypatch.chdir(repo)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True, check=True)
    _push_main_to_local_origin(repo, tmp_path / "origin.git")
    subprocess.run(
        ["git", "checkout", "-b", "feat/example"],
        cwd=repo, capture_output=True, check=True,
    )
    (repo / "feature.txt").write_text("task commit\n")
    subprocess.run(["git", "add", "feature.txt"], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feature work"],
        cwd=repo, capture_output=True, check=True,
    )
    tip = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(repo), stacking_mode="auto"
    )
    assert base_ref == "feat/example"
    assert tip != subprocess.run(
        ["git", "rev-parse", "origin/main"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()


def test_auto_base_stacks_on_epic_integration_branch(git_worktree_repo, tmp_path, monkeypatch):
    """GA T9: lane dispatches checked out on an epic/<name> branch stack on
    it instead of silently falling back to origin/main (gh:#6194 pattern)."""
    import subprocess
    from pathlib import Path
    import synlynk.dispatch as dispatch_mod

    repo = Path(git_worktree_repo)
    monkeypatch.chdir(repo)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True, check=True)
    _push_main_to_local_origin(repo, tmp_path / "origin.git")
    subprocess.run(
        ["git", "checkout", "-b", "epic/example"],
        cwd=repo, capture_output=True, check=True,
    )
    (repo / "epic-lane.txt").write_text("epic lane commit\n")
    subprocess.run(["git", "add", "epic-lane.txt"], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "epic lane work"],
        cwd=repo, capture_output=True, check=True,
    )
    tip = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(repo), stacking_mode="auto"
    )
    assert base_ref == "epic/example"
    assert tip != subprocess.run(
        ["git", "rev-parse", "origin/main"], cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()

    wt = dispatch_mod._create_job_worktree("job-epic-lane", "codex")
    assert wt["base_branch"] == "epic/example"
    assert wt["base_sha"] == tip


def test_explicit_base_origin_main_still_works(git_worktree_repo, tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path
    import synlynk.dispatch as dispatch_mod

    repo = Path(git_worktree_repo)
    monkeypatch.chdir(repo)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True, check=True)
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", str(bare)], capture_output=True, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare)], cwd=repo, capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"], cwd=repo, capture_output=True, check=True,
    )

    base_ref = dispatch_mod._resolve_dispatch_worktree_base_ref(
        str(repo), stacking_mode="auto", explicit_base="origin/main"
    )
    assert base_ref == "origin/main"


def test_run_dispatch_gate_parses_pytest_summary_and_flags_failures(tmp_path, monkeypatch):
    import synlynk
    import synlynk.dispatch as dispatch_mod

    class FakeResult:
        returncode = 1
        stdout = "2 passed, 1 failed, 1 skipped in 0.05s"
        stderr = ""

    monkeypatch.setattr(dispatch_mod.subprocess, "run", lambda *a, **kw: FakeResult())

    job = {"worktree_path": str(tmp_path)}
    result = dispatch_mod._run_dispatch_gate(job, "pytest tests/ -q")

    assert result == {"passed": 2, "failed": 1, "skipped": 1}


def test_run_dispatch_gate_returns_none_when_no_gate_cmd_configured(tmp_path):
    import synlynk
    import synlynk.dispatch as dispatch_mod

    job = {"worktree_path": str(tmp_path)}
    result = dispatch_mod._run_dispatch_gate(job, "")

    assert result is None


def test_check_dispatch_base_still_fresh_true_when_sha_matches_current_tip(git_worktree_repo):
    import synlynk
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)
    tip = subprocess.run(
        ["git", "-C", str(git_worktree_repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    job = {"base_branch": "main", "base_sha": tip}
    assert dispatch_mod._check_dispatch_base_still_fresh(job, repo_path=str(git_worktree_repo)) is True


def test_check_dispatch_base_still_fresh_false_when_branch_advanced(git_worktree_repo):
    import synlynk
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "branch", "-M", "main"], cwd=git_worktree_repo, capture_output=True, check=True)
    old_tip = subprocess.run(
        ["git", "-C", str(git_worktree_repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    (git_worktree_repo / "new_file.txt").write_text("more work\n")
    subprocess.run(["git", "add", "."], cwd=git_worktree_repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "advance branch"], cwd=git_worktree_repo, capture_output=True, check=True)

    job = {"base_branch": "main", "base_sha": old_tip}
    assert dispatch_mod._check_dispatch_base_still_fresh(job, repo_path=str(git_worktree_repo)) is False


def test_sequential_dispatch_jobs_stack_with_zero_conflicts(git_worktree_repo, monkeypatch, tmp_path):
    """Simulates Task N and Task N+1 of a plan: job2 should be anchored to
    the tip left behind after job1's commit is merged, so merging job2
    produces no conflicts even though both jobs touch the same file
    """
    import synlynk
    import synlynk.dispatch as dispatch_mod
    import subprocess

    subprocess.run(["git", "checkout", "-b", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)

    monkeypatch.chdir(git_worktree_repo)

    # --- Job 1 ---
    worktree1 = dispatch_mod._create_job_worktree("job-seq1", "codex")
    shared_file = os_path_join(worktree1["path"], "shared.py")
    with open(shared_file, "w") as f:
        f.write("value = 1\n")
    subprocess.run(["git", "add", "."], cwd=worktree1["path"], capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "job1: set value=1"], cwd=worktree1["path"], capture_output=True, check=True)

    # Simulate the reviewer merging job1's commit back onto the feature branch
    subprocess.run(["git", "checkout", "feat/example"], cwd=git_worktree_repo, capture_output=True, check=True)
    merge1 = subprocess.run(
        ["git", "merge", "--no-ff", "-m", "merge job1", worktree1["branch"]],
        cwd=git_worktree_repo, capture_output=True, text=True,
    )
    assert merge1.returncode == 0, merge1.stderr

    # --- Job 2, dispatched after job1 merged ---
    worktree2 = dispatch_mod._create_job_worktree("job-seq2", "codex")

    assert worktree2["base_branch"] == "feat/example"
    new_tip = subprocess.run(
        ["git", "-C", str(git_worktree_repo), "rev-parse", "feat/example"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert worktree2["base_sha"] == new_tip

    with open(os_path_join(worktree2["path"], "shared.py"), "w") as f:
        f.write("value = 1\nextra = 2\n")
    subprocess.run(["git", "add", "."], cwd=worktree2["path"], capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "job2: add extra=2"], cwd=worktree2["path"], capture_output=True, check=True)

    merge2 = subprocess.run(
        ["git", "merge", "--no-ff", "-m", "merge job2", worktree2["branch"]],
        cwd=git_worktree_repo, capture_output=True, text=True,
    )
    assert merge2.returncode == 0, merge2.stderr
    assert "CONFLICT" not in (merge2.stdout + merge2.stderr)


def os_path_join(*parts):
    import os
    return os.path.join(*parts)


def test_check_dispatch_base_still_fresh_true_when_no_base_recorded():
    import synlynk
    import synlynk.dispatch as dispatch_mod

    job = {"base_branch": None, "base_sha": None}
    assert dispatch_mod._check_dispatch_base_still_fresh(job) is True


def test_dispatch_persists_context_mode_and_bytes(project_dir, monkeypatch):
    """dispatch_agent writes context_mode + context_bytes onto daemon_jobs."""
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from unittest.mock import MagicMock

    # Minimal stubs so dispatch reaches the DB write without spawning.
    monkeypatch.setattr(dispatch_mod, "_create_job_worktree", lambda *a, **k: {
        "path": str(project_dir / "wt"),
        "base_branch": "main",
        "base_sha": "abc12345",
    })
    monkeypatch.setattr(dispatch_mod, "_job_worktree_details", lambda *a, **k: ("wt", "branch"))
    monkeypatch.setattr(sl, "generate_context", lambda scope="full", out_path=None: "# ctx\n" + ("x" * 100))
    monkeypatch.setattr(sl, "_probe_model_version", lambda *a, **k: "test-model")
    monkeypatch.setattr(sl, "_warn_context_size", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_load_jobs", lambda: [])
    monkeypatch.setattr(sl, "_save_jobs", lambda jobs: None)
    monkeypatch.setattr(sl, "log_telemetry_event", lambda *a, **k: None)

    # Fake Popen
    proc = MagicMock()
    proc.pid = 424242
    proc.poll.return_value = None  # still running; a MagicMock poll() reads as a startup failure
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **k: proc)

    # Avoid heavy preflight
    monkeypatch.setattr(
        dispatch_mod,
        "_preflight_dispatch",
        lambda *a, **k: {"passed": True, "sentinel": None, "reason": None},
    )
    monkeypatch.setattr(sl, "_quota_status_for_agent", lambda *a, **k: {"status": "ok"})

    # ensure worktree dirs
    (project_dir / "wt").mkdir(exist_ok=True)

    job = dispatch_mod.dispatch_agent(
        "codex",
        "do a small thing",
        force_agent=True,
        context_mode="task",
        job_id="job-ctxmode1",
        skip_preflight=True,
    )
    assert job.get("context_mode") == "task"
    assert job.get("context_bytes", 0) > 0

    conn = sl._get_db()
    row = conn.execute(
        "SELECT context_mode, context_bytes FROM daemon_jobs WHERE job_id=?",
        ("job-ctxmode1",),
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "task"
    assert int(row[1]) > 0


def test_cost_entry_inherits_context_mode_from_job(project_dir):
    import synlynk as sl
    from synlynk.db import _insert_cost_row

    conn = sl._get_db()
    # migration should add columns
    cols = {r[1] for r in conn.execute("PRAGMA table_info(daemon_jobs)")}
    assert "context_mode" in cols
    assert "context_bytes" in cols
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, "
        "enqueued_at, context_mode, context_bytes) VALUES (?,?,?,?,?,?,?,?,?)",
        ("job-cm-cost", "claude", "t", "done", 5, "[]", "2026-08-09T00:00:00", "full", 50000),
    )
    conn.commit()
    conn.close()

    _insert_cost_row(
        session_date="2026-08-09",
        agent="claude",
        model="test",
        input_tokens=100,
        output_tokens=10,
        cache_read_tokens=0,
        cost_source="actual",
        total_cost_usd=0.01,
        job_id="job-cm-cost",
    )
    conn = sl._get_db()
    row = conn.execute(
        "SELECT context_mode FROM cost_entries WHERE job_id=?",
        ("job-cm-cost",),
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "full"


def test_dispatch_agent_with_unregistered_agent_id_raises(project_dir):
    import synlynk as sl

    with pytest.raises(ValueError, match="unregistered"):
        sl.dispatch_agent(
            "codex", "do work", agent_id="nonexistent-id", force_agent=True, context_mode="none",
        )


def test_dispatch_agent_with_disabled_agent_id_raises(project_dir):
    import synlynk as sl
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    agent_store.set_agent_disabled(agent_id, actor="test")

    with pytest.raises(ValueError, match="disabled"):
        sl.dispatch_agent(
            "codex", "do work", agent_id=agent_id, force_agent=True, context_mode="none",
        )


def test_dispatch_agent_id_auto_selects_harness_by_mapped_role(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk import agent_cli

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    agent_id = agent_cli.cmd_agent_init("qa")  # qa -> "verifier" -> agy

    job = sl.dispatch_agent(
        "claude", "run the test suite", agent_id=agent_id,
        force_agent=False, context_mode="none",
    )

    assert job["agent"] == "agy"


def test_harness_for_org_role_ignores_non_core_fleet_baselines(monkeypatch):
    import synlynk.dispatch as dispatch_mod

    fake_baselines = {
        "aardvark": {"roles": ["builder"], "can_gh_write": False},
        "agy": {"roles": ["builder", "verifier"], "can_gh_write": False},
    }

    result = dispatch_mod._harness_for_org_role("dev", fake_baselines)
    assert result == "agy"


def test_dispatch_agent_id_takes_precedence_over_story_id_for_gh_token_role(project_dir, monkeypatch):
    _seed_dispatch_stories("story-with-different-role")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk import agent_cli

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_run_tc7", lambda: {"passed": True, "missing": [], "error": ""})
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    captured_roles = []
    monkeypatch.setattr(
        dispatch_mod, "_resolve_dispatch_gh_token",
        lambda role: captured_roles.append(role) or "test-gh-token",
    )

    agent_id = agent_cli.cmd_agent_init("dev")

    sl.dispatch_agent(
        "grok", "review and merge PR #500", agent_id=agent_id, story_id="story-with-different-role",
        context_mode="none", requires_gh_write=True, force_agent=True,
        grants=["run:shell", "write:github"],
    )

    assert captured_roles == ["dev", "dev"]


def test_dispatch_agent_story_id_wins_over_agent_id_role_for_harness_selection(project_dir, monkeypatch):
    _seed_dispatch_stories("story-with-capability-match")
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk import agent_cli, agent_store

    class FakeProc:
        pid = 1

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})
    monkeypatch.setattr(
        agent_store, "_workspace_root",
        lambda workspace_id: str(project_dir / ".synlynk" / "workspaces" / workspace_id),
    )

    agent_id = agent_cli.cmd_agent_init("dev")
    monkeypatch.setattr(sl, "_best_agent_for_story", lambda story_id: "grok")

    job = sl.dispatch_agent(
        "claude", "implement the feature", agent_id=agent_id,
        story_id="story-with-capability-match", force_agent=False,
        context_mode="none", skip_permissions=True,
    )

    assert job["agent"] == "grok"


def test_dispatch_agent_populates_harness_and_role_in_daemon_jobs(project_dir, monkeypatch):
    import os
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    monkeypatch.setattr(sl, "DB_PATH", os.path.join(project_dir, "state.db"))
    class FakeProc:
        pid = 12345

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(sl, "_preflight_dispatch", lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {"passed": True, "sentinel": None, "reason": None})

    job = sl.dispatch_agent(
        "codex", "refactor module", role="dev", force_agent=True, context_mode="none"
    )

    assert job["harness"] == "codex"
    assert job["agent"] == "codex"
    assert job["role"] == "dev"

    conn = sl._get_db()
    row = conn.execute(
        "SELECT agent, harness, role FROM daemon_jobs WHERE job_id=?",
        (job["id"],)
    ).fetchone()
    conn.close()
    assert row == ("codex", "codex", "dev")


def test_dispatch_persists_lifecycle_metadata_and_parent_linkage(project_dir, monkeypatch):
    import json
    import os
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    captured = {}

    class FakeProc:
        pid = 12345

    def fake_popen(*args, **kwargs):
        captured["env"] = kwargs["env"]
        return FakeProc()

    monkeypatch.setattr(sl, "DB_PATH", os.path.join(project_dir, "state.db"))
    monkeypatch.setenv("SYNLYNK_JOB_ID", "job-parent")
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        dispatch_mod,
        "capture_process_identity",
        lambda pid, proc=None: {"pid": pid, "start_time": "launch"},
    )
    monkeypatch.setattr(
        sl,
        "_preflight_dispatch",
        lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {
            "passed": True, "sentinel": None, "reason": None,
        },
    )

    job = sl.dispatch_agent(
        "codex", "nested task", role="dev", force_agent=True, context_mode="none"
    )

    assert job["parent_job_id"] == "job-parent"
    assert job["process_state"] == "cleanup_unverified"
    assert job["termination_domain"]["version"] == 1
    assert job["termination_domain"]["kind"] == "unknown"
    assert captured["env"]["SYNLYNK_JOB_ID"] == job["id"]
    assert captured["env"]["SYNLYNK_PARENT_JOB_ID"] == "job-parent"
    saved = next(item for item in sl._load_jobs() if item["id"] == job["id"])
    assert saved["termination_domain"] == job["termination_domain"]
    assert saved["parent_job_id"] == "job-parent"

    conn = sl._get_db()
    row = conn.execute(
        "SELECT process_state, termination_domain_json, parent_job_id, cleanup_deadline_at "
        "FROM daemon_jobs WHERE job_id=?",
        (job["id"],),
    ).fetchone()
    conn.close()
    assert row[0] == "cleanup_unverified"
    assert json.loads(row[1]) == job["termination_domain"]
    assert row[2] == "job-parent"
    assert row[3] is not None


def test_dispatch_cost_capture_preserves_explicit_role_across_same_story_dispatches(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    class FakeProc:
        pid = 12345

    real_popen = subprocess.Popen
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(
        sl,
        "_preflight_dispatch",
        lambda harness_name, dispatch_flags, db_conn=None, _task_hint="": {
            "passed": True,
            "sentinel": None,
            "reason": None,
        },
    )

    story_id = "story-role-cost"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, status, role) VALUES (?, ?, ?, ?)",
        (story_id, "Role-specific cost attribution", "in_progress", "dev"),
    )
    conn.commit()
    conn.close()

    first_job = sl.dispatch_agent(
        "codex",
        "analyze the implementation",
        story_id=story_id,
        role="architect",
        job_id="job-role-cost-first",
        force_agent=True,
        context_mode="none",
    )
    assert jobs_mod.release_task_lease(
        story_id, f"dispatch:codex:{first_job['id']}", new_status="ready",
    )
    jobs = [
        first_job,
        sl.dispatch_agent(
            "codex",
            "verify the follow-up",
            story_id=story_id,
            role="qa",
            job_id="job-role-cost-second",
            force_agent=True,
            context_mode="none",
        ),
    ]
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", real_popen)

    original_pkg = jobs_mod._pkg

    def capture_cost(*args, **kwargs):
        from synlynk.db import _insert_cost_row

        _insert_cost_row(
            session_date="2026-10-21",
            agent=kwargs["agent"],
            harness=kwargs["harness"],
            agent_role=kwargs.get("agent_role"),
            model="test-model",
            input_tokens=1,
            output_tokens=1,
            cache_read_tokens=0,
            cost_source="actual",
            total_cost_usd=0.01,
            story_id=kwargs["story_id"],
            job_id=kwargs["job_id"],
        )

    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: {
            "_get_db": sl._get_db,
            "update_costs": capture_cost,
            "extract_tokens": lambda *a, **k: (0, 0),
            "extract_model_version": lambda *a, **k: "test-model",
        }.get(name, original_pkg(name, default)),
    )

    conn = sl._get_db()
    for job in jobs:
        jobs_mod._ensure_daemon_job_cost_entry(
            job["id"], job["agent"], story_id, "", conn=conn
        )

    rows = conn.execute(
        "SELECT job_id, agent_role FROM cost_entries "
        "WHERE job_id IN (?, ?) ORDER BY job_id",
        (jobs[0]["id"], jobs[1]["id"]),
    ).fetchall()
    conn.close()

    assert rows == [
        ("job-role-cost-first", "architect"),
        ("job-role-cost-second", "qa"),
    ]


def test_dispatch_logs_isolated_and_preserved_on_reap(tmp_path, monkeypatch):
    import os
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod
    from synlynk.daemon import _daemon_state_path

    monkeypatch.chdir(tmp_path)
    worktree_dir = tmp_path / "worktrees" / "job-test-123"
    worktree_dir.mkdir(parents=True)

    monkeypatch.setattr(
        dispatch_mod,
        "_create_job_worktree",
        lambda *a, **kw: {
            "path": str(worktree_dir),
            "branch": "dispatch/codex/job-test-123",
            "base_branch": "main",
            "base_sha": "deadbeef",
        },
    )
    monkeypatch.setattr(sl, "generate_context", lambda *a, **kw: "context")
    class FakeProc:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.pid = 99999999
            self.returncode = 0
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def communicate(self, *a, **kw):
            return ("", "")
        def poll(self):
            return 0
        def wait(self, *a, **kw):
            return 0

    orig_popen = dispatch_mod.subprocess.Popen
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc(*a, **kw))

    job = dispatch_mod.dispatch_agent("codex", "test task", force_agent=True, skip_preflight=True, context_mode="none")
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", orig_popen)
    log_path = job["log_file"]

    # Log is isolated inside the worktree during execution
    assert log_path.startswith(str(worktree_dir) + os.sep)
    assert os.path.exists(os.path.dirname(log_path))
    with open(log_path, "w") as f:
        f.write("dispatched worker output")

    # When zombie worktree is reaped, log is preserved in central .synlynk/logs
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(worktree_dir))
    reaped = jobs_mod._reap_zombie_worktree(job["id"], log_path)
    assert reaped is True
    assert not worktree_dir.exists()

    preserved_log = os.path.join(_daemon_state_path("logs"), os.path.basename(log_path))
    assert os.path.exists(preserved_log)
    assert open(preserved_log).read() == "dispatched worker output"


def test_verify_step_spills_output_over_inline_limit(tmp_path):
    """Oversized verify output is logged in full and the transcript stays small."""
    from synlynk.dispatch import VERIFY_OUTPUT_INLINE_LIMIT, run_verify_step

    worktree = tmp_path / "job-worktree"
    worktree.mkdir()
    command = (
        "python3 -c 'import sys; sys.stdout.write(\"L\\n\" * 3000); sys.exit(7)'"
    )
    returned = run_verify_step(command, job_id="job-abc", worktree=str(worktree))

    log_path = worktree / ".synlynk" / "logs" / "job-abc-verify-1.log"
    full = log_path.read_text(encoding="utf-8")
    assert len(full) > VERIFY_OUTPUT_INLINE_LIMIT
    assert full == "L\n" * 3000
    assert len(returned) <= VERIFY_OUTPUT_INLINE_LIMIT
    assert "exit_code=7" in returned
    assert returned.count("L") < full.count("L")


def test_job_purpose_is_fixed_and_requires_explicit_task_type():
    from synlynk.dispatch import _job_purpose

    assert _job_purpose("qa", "review") == "review"
    assert _job_purpose("dev", "test") == "implementation"
    assert _job_purpose("dev", None) == "other"
    assert _job_purpose("qa", "implement") == "other"
    assert _job_purpose("qa", "review", explicit=False) == "other"


def test_dispatch_gate_applies_burn_rate_multiplier(tmp_path, monkeypatch):
    import synlynk as sl
    from synlynk.quota import refresh_burn_rate_weights

    db_file = tmp_path / "state.db"
    conn = sl._get_db(str(db_file))
    try:
        # Seed a heavy-model history so its cached multiplier is > 1.0.
        for i in range(6):
            conn.execute(
                "INSERT INTO cost_entries (session_date, agent, harness, model, "
                "input_tokens, output_tokens, cache_read_tokens, cost_source, job_id) "
                "VALUES ('2026-10-31', 'claude', 'claude', 'claude-opus-4-7', 40000, 8000, 0, 'actual', ?)",
                (f"seed-heavy-{i}",),
            )
            conn.execute(
                "INSERT INTO cost_entries (session_date, agent, harness, model, "
                "input_tokens, output_tokens, cache_read_tokens, cost_source, job_id) "
                "VALUES ('2026-10-31', 'claude', 'claude', 'claude-haiku-5-5', 4000, 800, 0, 'actual', ?)",
                (f"seed-light-{i}",),
            )
        conn.commit()
        refresh_burn_rate_weights(conn=conn)

        from synlynk.quota import cached_burn_rate_multiplier
        multiplier = cached_burn_rate_multiplier("claude", "claude-opus-4-7", conn)
        assert multiplier > 1.0
    finally:
        conn.close()
def test_append_grok_dispatch_rules_does_not_duplicate_custom_rules(tmp_path):
    from synlynk import dispatch

    (tmp_path / "GROK.md").write_text("rules\n")
    flags = ["--rules", "custom-rules.md"]
    assert dispatch._append_grok_dispatch_rules(flags, str(tmp_path)) == flags


def test_observe_review_launch_records_running_attempt(project_dir, monkeypatch):
    _seed_dispatch_stories("story-937")
    import synlynk.dispatch as dispatch_mod
    from synlynk import review_fallback

    class FakeProc:
        pid = 12345

        def poll(self):
            if getattr(self, "checked", False):
                return 0
            import synlynk
            with synlynk._get_db() as conn:
                assert conn.execute(
                    "SELECT status FROM review_attempts WHERE job_id=?",
                    ("job-observe-review",),
                ).fetchone() == ("running",)
            self.checked = True
            return None

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "token")
    monkeypatch.setattr(review_fallback, "dispatch_head", lambda number, **kw: "abc")
    monkeypatch.setattr("synlynk.flow_control.mode", lambda item: "observe")
    job = dispatch_mod.dispatch_agent(
        "codex", "review PR #937 and post findings", task_type="review",
        requires_gh_write=True, role="qa", story_id="story-937",
        job_id="job-observe-review", skip_preflight=True,
    )
    import synlynk
    with synlynk._get_db() as conn:
        assert conn.execute(
            "SELECT status FROM review_attempts WHERE job_id=?", ("job-observe-review",)
        ).fetchone() == ("running",)


def test_render_dispatch_preview_discloses_governed_prerequisite(tmp_path, monkeypatch):
    from synlynk.dispatch import _render_dispatch_preview

    monkeypatch.chdir(tmp_path)
    without_story = _render_dispatch_preview("claude", "Add tests", "none")
    with_story = _render_dispatch_preview("claude", "Add tests", "none", story_id="story-1")

    assert without_story["governed_prerequisite"] == "required"
    assert with_story["governed_prerequisite"] == "present"


def test_resolve_dispatch_agent_preview_mode_performs_no_db_writes(tmp_path, monkeypatch):
    import sqlite3
    from synlynk import dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE capability_ratings (story_id TEXT, agent TEXT, task_type TEXT, pr_review_cycles REAL)")
    conn.execute("CREATE TABLE cost_entries (agent TEXT, type_id TEXT, total_cost_usd REAL, estimate_basis TEXT)")
    conn.execute("CREATE VIEW cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute("CREATE TABLE routing_rotation_state (task_type TEXT PRIMARY KEY, cursor INTEGER NOT NULL DEFAULT 0, exploration_spend_usd REAL DEFAULT 0.0, updated_at TEXT)")
    conn.execute("INSERT INTO routing_rotation_state (task_type, cursor) VALUES ('implement', 0)")
    conn.execute(
        "CREATE TABLE routing_observe_log (id INTEGER PRIMARY KEY AUTOINCREMENT, task_type TEXT, eligible_harnesses TEXT, would_route_to TEXT, actual_pick TEXT, match INTEGER, scores TEXT)"
    )
    conn.commit()

    monkeypatch.setattr(dispatch_mod, "_eligible_harnesses_for_task_type", lambda _tt: ["codex", "grok"])
    monkeypatch.setattr(dispatch_mod, "_preflight_local_silent", lambda: False)

    picked = dispatch_mod._resolve_dispatch_agent(
        "auto",
        "implement",
        conn,
        task="Add unit tests",
        review_fallback_enabled=False,
    )

    assert picked == "codex"
    assert conn.execute("SELECT cursor FROM routing_rotation_state WHERE task_type='implement'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM routing_observe_log").fetchone()[0] == 0
    assert not (tmp_path / ".synlynk" / "sentinel.md").exists()
    conn.close()


def test_cli_dispatch_auto_dry_run_discloses_governance_and_is_zero_mutation(
    git_worktree_repo, monkeypatch, capsys
):
    import json
    import subprocess
    import time
    import synlynk as sl
    import synlynk.cli as cli_mod
    import synlynk.dispatch as dispatch_mod

    db_path = git_worktree_repo / ".synlynk" / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    with closing(sl._get_db(db_path=str(db_path))) as conn:
        conn.execute(
            "INSERT INTO stories "
            "(story_id, title, engg_domain, discipline, org_domain, industry, phase, estimated_tokens) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("story-preview-1", "Preview story", "backend", "backend", "platform", "ott", "build", 10_000),
        )
        for agent, quality, model in (
            ("claude", 9.0, "claude-sonnet-4-6"),
            ("codex", 8.0, "gpt-5.4"),
        ):
            conn.execute(
                "INSERT INTO capability_ratings "
                "(story_id, agent, model_version, engg_domain, discipline, org_domain, industry, phase, "
                " signal_source, quality, quality_auto) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "story-preview-1", agent, model, "backend", "backend", "platform", "ott", "build",
                    "auto", quality, quality,
                ),
            )
        conn.execute(
            "INSERT INTO harness_quotas "
            "(harness, gateway, track, model, quota_type, unit, limit_tokens, used_tokens, reset_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("agy", "native", "default", "gemini-2.5-pro", "hourly", "tokens", 200_000, 500, "2027-01-02T18:00:00Z", "2027-01-02 16:00:00"),
        )
        conn.commit()

    (git_worktree_repo / ".synlynk" / "telemetry.json").write_text(
        json.dumps([
            {
                "type": "exec",
                "command": "claude --print",
                "_ts": time.time() - 5,
                "in_tokens": 12_000,
                "out_tokens": 3_000,
            },
            {
                "type": "exec",
                "command": "codex exec -",
                "_ts": time.time() - 5,
                "in_tokens": 4_000,
                "out_tokens": 1_000,
            },
        ]),
        encoding="utf-8",
    )

    jobs_json = git_worktree_repo / ".synlynk" / "jobs.json"
    jobs_json.write_text("[]", encoding="utf-8")

    policy = {
        "schema_version": 1,
        "role_task_type_compat": {
            "dev": ["implement", "testing"],
            "architect": ["review"],
        },
        "overrides": {
            "dev_authority": {
                "task_allocation": {
                    "implement": {"harness": "codex", "fallback": ["grok"]},
                    "testing": {"harness": "agy", "fallback": ["codex"]},
                    "review": {"harness": "claude", "fallback": ["codex"]},
                }
            }
        },
    }
    (git_worktree_repo / ".synlynk" / "policy.json").write_text(json.dumps(policy))
    monkeypatch.setattr(dispatch_mod, "_preflight_local_silent", lambda: False)

    def _snapshot():
        wt = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            cwd=git_worktree_repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        with closing(sl._get_db(db_path=str(db_path), read_only=True)) as conn:
            return {
                "daemon_jobs": conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0],
                "stories": [r[0] for r in conn.execute("SELECT story_id FROM stories ORDER BY story_id")],
                "cost_entries": conn.execute("SELECT COUNT(*) FROM cost_entries").fetchone()[0],
                "rotation": conn.execute("SELECT COUNT(*) FROM routing_rotation_state").fetchone()[0],
                "observe": conn.execute("SELECT COUNT(*) FROM routing_observe_log").fetchone()[0],
                "harness_quotas": conn.execute(
                    "SELECT harness, gateway, track, model, quota_type, unit, "
                    "limit_tokens, used_tokens, reset_at, updated_at "
                    "FROM harness_quotas ORDER BY harness, track, model, quota_type, unit"
                ).fetchall(),
                "jobs_json": jobs_json.read_text(encoding="utf-8"),
                "worktrees": wt,
                "sentinel_exists": (git_worktree_repo / ".synlynk" / "sentinel.md").exists(),
            }

    before = _snapshot()

    # 1. Without --story: discloses GOVERNS prerequisite.
    monkeypatch.setattr(
        "sys.argv",
        ["synlynk", "dispatch", "auto", "--task", "Add a dry-run preview test", "--dry-run"],
    )
    cli_mod.main()
    out_no_story = capsys.readouterr().out
    assert "GOVERNS requires --story <id> before live execution (off in --dry-run)" in out_no_story
    assert "no job, worktree, or cost entry created" in out_no_story
    assert _snapshot() == before

    # 2. With --story: satisfies GOVERNS prerequisite note and still creates nothing.
    monkeypatch.setattr(
        "sys.argv",
        [
            "synlynk", "dispatch", "auto",
            "--task", "Add a dry-run preview test",
            "--story", "story-preview-1",
            "--dry-run",
        ],
    )
    cli_mod.main()
    out_with_story = capsys.readouterr().out
    assert "GOVERNS requires --story <id>" not in out_with_story
    assert "story-preview-1" in out_with_story
    assert _snapshot() == before

    # 3. With --task-type review --role architect --requires-gh-write: zero mutation.
    monkeypatch.setattr(
        "sys.argv",
        [
            "synlynk", "dispatch", "auto",
            "--task", "Review PR #42 architecture",
            "--task-type", "review",
            "--role", "architect",
            "--requires-gh-write",
            "--dry-run",
        ],
    )
    cli_mod.main()
    out_review = capsys.readouterr().out
    assert "requires_gh_write=true" in out_review
    assert "GOVERNS requires --story <id> before live execution (off in --dry-run)" in out_review
    assert _snapshot() == before
