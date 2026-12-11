import os
import sqlite3

import pytest


class _DummySocket:
    def close(self):
        pass


def _make_stub_agent(tmp_path, name, version, version_output=None):
    script = tmp_path / name
    version_line = version_output or f"{name} {version}"
    script.write_text(
        f"""#!/bin/sh
case "$1" in
  --version) echo "{version_line}"; exit 0 ;;
  --help)    echo "  --flag  Example flag"; exit 0 ;;
  *)         echo "stub output"; exit 0 ;;
esac
"""
    )
    script.chmod(0o755)
    return script


def _seed_probe_db(db_path, harness_name="agy", installed_version="1.0.0", capability_hash="oldhash"):
    import synlynk

    record_harness_name = {"claude": "claude-cli"}.get(harness_name, harness_name)
    conn = sqlite3.connect(str(db_path))
    synlynk._migrate_db(conn)
    conn.execute(
        """
        INSERT INTO harness_records (
            harness_name, installed_version, compliance_status,
            active_contract, active_flags, capability_hash, last_probe_at
        ) VALUES (?, ?, 'ok', '{}', '{}', ?, datetime('now'))
        """,
        (record_harness_name, installed_version, capability_hash),
    )
    conn.commit()
    conn.close()


def _read_installed_version(db_path, harness_name):
    conn = sqlite3.connect(str(db_path))
    try:
        record_harness_name = {"claude": "claude-cli"}.get(harness_name, harness_name)
        row = conn.execute(
            "SELECT installed_version FROM harness_records WHERE harness_name=?",
            (record_harness_name,),
        ).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def test_probe_clears_drift_alert_for_matching_agent(tmp_path, monkeypatch):
    import socket
    import synlynk
    from synlynk.probe import cmd_probe

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    db_path = tmp_path / ".synlynk" / "state.db"
    _seed_probe_db(db_path, harness_name="agy", installed_version="1.0.0")
    _make_stub_agent(tmp_path, "agy", "2.0.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: _DummySocket())
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(str(db_path)))

    sentinel_path = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_path.write_text(
        "# Sentinel Alerts\n"
        "- [WARNING] [2026-07-15 10:00] HARNESS_VERSION_DRIFT: Agent 'agy' version changed: 1.0.0 -> 2.0.0. Run synlynk probe to update.\n"
        "- [CRITICAL] [2026-07-15 10:01] OTHER_ALERT: leave this alone\n"
    )

    cmd_probe(agent="agy")

    content = sentinel_path.read_text()
    assert "HARNESS_VERSION_DRIFT" not in content
    assert "OTHER_ALERT" in content
    assert _read_installed_version(db_path, "agy") == "2.0.0"


def test_probe_leaves_other_agent_drift_alert_untouched(tmp_path, monkeypatch):
    import socket
    import synlynk
    from synlynk.probe import cmd_probe

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    db_path = tmp_path / ".synlynk" / "state.db"
    _seed_probe_db(db_path, harness_name="agy", installed_version="1.0.0")
    _make_stub_agent(tmp_path, "agy", "2.0.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: _DummySocket())
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(str(db_path)))

    sentinel_path = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_path.write_text(
        "# Sentinel Alerts\n"
        "- [WARNING] [2026-07-15 10:00] HARNESS_VERSION_DRIFT: Agent 'codex' version changed: 1.0.0 -> 2.0.0. Run synlynk probe to update.\n"
        "- [WARNING] [2026-07-15 10:01] OTHER_AGENT_ALERT: keep this too\n"
    )
    before = sentinel_path.read_text()

    cmd_probe(agent="agy")

    assert sentinel_path.read_text() == before
    assert _read_installed_version(db_path, "agy") == "2.0.0"


def test_probe_no_drift_alerts_is_noop_for_sentinel_state(tmp_path, monkeypatch):
    import socket
    import synlynk
    from synlynk.probe import cmd_probe

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    db_path = tmp_path / ".synlynk" / "state.db"
    _seed_probe_db(db_path, harness_name="agy", installed_version="1.0.0")
    _make_stub_agent(tmp_path, "agy", "2.0.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: _DummySocket())
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(str(db_path)))

    sentinel_path = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_path.write_text(
        "# Sentinel Alerts\n"
        "- [INFO] [2026-07-15 10:00] VERIFY_SKIP: unrelated sentinel state\n"
    )
    before = sentinel_path.read_text()

    cmd_probe(agent="agy")

    assert sentinel_path.read_text() == before
    assert _read_installed_version(db_path, "agy") == "2.0.0"


def test_probe_clears_all_drift_alerts_for_same_agent(tmp_path, monkeypatch):
    import socket
    import synlynk
    from synlynk.probe import cmd_probe

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    db_path = tmp_path / ".synlynk" / "state.db"
    _seed_probe_db(db_path, harness_name="agy", installed_version="1.0.0")
    _make_stub_agent(tmp_path, "agy", "2.0.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: _DummySocket())
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(str(db_path)))

    sentinel_path = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_path.write_text(
        "# Sentinel Alerts\n"
        "- [WARNING] [2026-07-15 10:00] HARNESS_VERSION_DRIFT: Agent 'agy' version changed: 1.0.0 -> 2.0.0. Run synlynk probe to update.\n"
        "- [WARNING] [2026-07-15 10:01] HARNESS_VERSION_DRIFT: Agent 'agy' version changed: 2.0.0 -> 3.0.0. Run synlynk probe to update.\n"
        "- [WARNING] [2026-07-15 10:02] HARNESS_VERSION_DRIFT: Agent 'codex' version changed: 1.0.0 -> 2.0.0. Run synlynk probe to update.\n"
    )

    cmd_probe(agent="agy")

    content = sentinel_path.read_text()
    assert content.count("HARNESS_VERSION_DRIFT") == 1
    assert "Agent 'codex' version changed" in content
    assert "Agent 'agy' version changed" not in content
    assert _read_installed_version(db_path, "agy") == "2.0.0"


def test_probe_extracts_claude_version_from_descriptive_output(tmp_path, monkeypatch):
    import socket
    import subprocess
    import synlynk
    from synlynk import probe as probe_mod
    from synlynk.probe import cmd_probe

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(
        '{"model": "claude-sonnet-4-6"}\n'
    )
    monkeypatch.setenv("HOME", str(home))
    real_expanduser = os.path.expanduser
    monkeypatch.setattr(
        os.path,
        "expanduser",
        lambda path: (
            str(home / path[2:]) if path.startswith("~/")
            else str(home) if path == "~"
            else real_expanduser(path)
        ),
    )

    db_path = tmp_path / ".synlynk" / "state.db"
    _seed_probe_db(db_path, harness_name="claude", installed_version="2.0.0")
    _make_stub_agent(tmp_path, "claude", "2.1.208", version_output="2.1.208 (Claude Code)")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: _DummySocket())

    probe_conn = None

    class _ProbeConnection:
        def __init__(self, connection):
            self._connection = connection

        def __setattr__(self, name, value):
            if name == "_connection":
                object.__setattr__(self, name, value)
            else:
                setattr(self._connection, name, value)

        def __getattr__(self, name):
            return getattr(self._connection, name)

        def close(self):
            # Keep the underlying connection available for the post-probe
            # transaction assertion; the test closes it in the finally block.
            pass

    observed_conn = None

    def patched_get_db():
        nonlocal observed_conn, probe_conn
        probe_conn = sqlite3.connect(str(db_path))
        observed_conn = _ProbeConnection(probe_conn)
        return observed_conn

    monkeypatch.setattr(synlynk, "_get_db", patched_get_db)

    environmental_probes = []
    real_run = probe_mod.subprocess.run

    def fake_run(command, *args, **kwargs):
        if command == ["npm", "info", "@anthropic-ai/claude-code", "version"]:
            environmental_probes.append(tuple(command))
            return subprocess.CompletedProcess(command, 0, stdout="2.1.209\n", stderr="")
        if command == ["gh", "auth", "status"]:
            environmental_probes.append(tuple(command))
            return subprocess.CompletedProcess(command, 0, stdout="Logged in\n", stderr="")
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(probe_mod.subprocess, "run", fake_run)

    try:
        cmd_probe(agent="claude")

        assert _read_installed_version(db_path, "claude") == "2.1.208"
        assert environmental_probes == [
            ("npm", "info", "@anthropic-ai/claude-code", "version"),
            ("gh", "auth", "status"),
        ]
        assert tuple(
            observed_conn.execute(
                "SELECT status, discovery_source FROM harness_models "
                "WHERE harness_name='claude' AND model_id='claude-sonnet-4-6'"
            ).fetchone()
        ) == ("active", "self_report")
        assert observed_conn.execute(
            "SELECT COUNT(*) FROM harness_reservations WHERE harness='claude'"
        ).fetchone()[0] == 0
        # Probe records the model and releases its write transaction without
        # opening a calibration reservation; calibration is an explicit sweep.
        assert observed_conn.in_transaction is False
    finally:
        if probe_conn is not None:
            probe_conn.close()


# --- #287: Tier-2 model probe reads agent config files, not CLI version text ---


def _install_fake_home(tmp_path, monkeypatch):
    """Point ~ at tmp_path for isolated agent config probes."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    # expanduser respects HOME on POSIX; also pin for safety on all platforms.
    real_expanduser = os.path.expanduser

    def _expand(path):
        if path.startswith("~/") or path == "~":
            return str(home / path[2:]) if path.startswith("~/") else str(home)
        return real_expanduser(path)

    monkeypatch.setattr(os.path, "expanduser", _expand)
    return home


def test_probe_model_version_codex_reads_config_toml(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    codex_dir = home / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text(
        'model = "gpt-5.4-mini"\nmodel_reasoning_effort = "medium"\n'
    )

    assert _probe_model_version("codex", "codex") == "gpt-5.4-mini"


def test_probe_model_version_grok_reads_models_default(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    grok_dir = home / ".grok"
    grok_dir.mkdir()
    (grok_dir / "config.toml").write_text(
        '[cli]\ninstaller = "internal"\n\n[models]\ndefault = "grok-build"\n'
    )

    assert _probe_model_version("grok", "grok") == "grok-build"


def test_probe_model_version_agy_session_scoped(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    _install_fake_home(tmp_path, monkeypatch)
    # No config file required — agy has no persistent default model.
    result = _probe_model_version("agy", "agy")
    assert result == "session-scoped, no fixed default"


def test_probe_model_version_claude_reads_settings_model(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    claude_dir = home / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(
        '{\n  "model": "claude-sonnet-4-6",\n  "permissions": {}\n}\n'
    )

    assert _probe_model_version("claude", "claude") == "claude-sonnet-4-6"


def test_probe_model_version_claude_built_in_default_when_no_model_key(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    claude_dir = home / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text('{"permissions": {}}\n')

    result = _probe_model_version("claude", "claude")
    assert result == "uses Claude Code's built-in default, no override"


def test_probe_model_version_claude_built_in_default_when_settings_missing(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    _install_fake_home(tmp_path, monkeypatch)
    result = _probe_model_version("claude", "claude")
    assert result == "uses Claude Code's built-in default, no override"


def test_probe_model_version_codex_unknown_when_config_missing(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    _install_fake_home(tmp_path, monkeypatch)
    assert _probe_model_version("codex", "codex") == "unknown"


def test_probe_model_version_grok_unknown_when_models_section_missing(tmp_path, monkeypatch):
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    grok_dir = home / ".grok"
    grok_dir.mkdir()
    (grok_dir / "config.toml").write_text('[cli]\ninstaller = "internal"\n')

    assert _probe_model_version("grok", "grok") == "unknown"


def test_probe_model_version_does_not_shell_out(tmp_path, monkeypatch):
    """Regression: old probe shelled out to CLI --version /status and scraped text."""
    import subprocess
    from synlynk.probe import _probe_model_version

    home = _install_fake_home(tmp_path, monkeypatch)
    codex_dir = home / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text('model = "gpt-5.4-mini"\n')

    def _boom(*a, **k):
        raise AssertionError("subprocess.run must not be called for model probe")

    monkeypatch.setattr(subprocess, "run", _boom)
    monkeypatch.setattr(subprocess, "Popen", _boom)
    assert _probe_model_version("codex", "codex") == "gpt-5.4-mini"
    assert _probe_model_version("agy", "agy") == "session-scoped, no fixed default"


def test_read_toml_string_value_top_level_and_section(tmp_path):
    from synlynk.probe import _read_toml_string_value

    path = tmp_path / "cfg.toml"
    path.write_text(
        'model = "gpt-test"\n\n[models]\ndefault = "grok-test"\nother = "x"\n'
    )
    assert _read_toml_string_value(str(path), "model") == "gpt-test"
    assert _read_toml_string_value(str(path), "default", section="models") == "grok-test"
    assert _read_toml_string_value(str(path), "missing") is None
    assert _read_toml_string_value(str(path / "nope"), "model") is None


def _make_repo_requirement_fixture(repo_path, requirements):
    if "docker" in requirements:
        (repo_path / "Dockerfile").write_text("FROM scratch\n")

    if "mcp" in requirements:
        (repo_path / ".mcp.json").write_text('{"name": "fixture"}\n')

    if "gh-actions" in requirements:
        workflows = repo_path / ".github" / "workflows"
        workflows.mkdir(parents=True, exist_ok=True)
        (workflows / "ci.yml").write_text("name: ci\n")


@pytest.mark.parametrize(
    ("requirements", "expected"),
    [
        (set(), set()),
        ({"docker"}, {"docker"}),
        ({"mcp"}, {"mcp"}),
        ({"gh-actions"}, {"gh-actions"}),
        ({"docker", "mcp"}, {"docker", "mcp"}),
        ({"docker", "gh-actions"}, {"docker", "gh-actions"}),
        ({"mcp", "gh-actions"}, {"mcp", "gh-actions"}),
        ({"docker", "mcp", "gh-actions"}, {"docker", "mcp", "gh-actions"}),
    ],
)
def test_scan_repo_requirements_detects_artifact_presence(tmp_path, requirements, expected):
    from synlynk.probe import _scan_repo_requirements

    repo = tmp_path / "repo"
    repo.mkdir()
    _make_repo_requirement_fixture(repo, requirements)

    assert _scan_repo_requirements(str(repo)) == expected


def test_probe_records_new_model_without_importing_or_dispatching_calibration(tmp_path, monkeypatch, capsys):
    import builtins
    import sys

    from synlynk import db, probe
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    conn.execute(
        "INSERT INTO harness_models (harness_name, model_id, first_seen_at, last_seen_at, status, discovery_source) "
        "VALUES ('codex', 'gpt-5', '2026-08-01', '2026-08-01', 'active', 'curated')"
    )
    conn.commit()

    dispatched = []
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *args, **kwargs: dispatched.append(args))
    imported = []
    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "synlynk.capability_sweep" or name.startswith("synlynk.capability_sweep."):
            imported.append(name)
            raise AssertionError("probe must not import capability_sweep")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    sys.modules.pop("synlynk.capability_sweep", None)

    probe._diff_and_queue_new_models("codex", ["gpt-5", "gpt-5.5"], conn)
    assert imported == []
    assert dispatched == []
    row = conn.execute(
        "SELECT status, discovery_source FROM harness_models WHERE harness_name=? AND model_id=?",
        ("codex", "gpt-5.5"),
    ).fetchone()
    assert row == ("active", "self_report")
    assert "run `synlynk capability sweep --story <linked-story-id>` to calibrate" in capsys.readouterr().out
    assert conn.in_transaction is False
    conn.close()


def test_probe_database_setup_does_not_import_capability_sweep(tmp_path, monkeypatch):
    import builtins
    import sys

    from synlynk import db

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    sys.modules.pop("synlynk.capability_sweep", None)
    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "synlynk.capability_sweep" or name.startswith("synlynk.capability_sweep."):
            raise AssertionError("probe database setup must not import capability_sweep")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    conn = db._get_db()
    conn.close()


def test_probe_model_discovery_releases_write_transaction_promptly(tmp_path, monkeypatch):
    import time

    from synlynk import db, probe

    db_path = tmp_path / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    conn = db._get_db()
    conn.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    probe._diff_and_queue_new_models("codex", ["gpt-5.5"], conn)
    assert time.monotonic() - started < 1.0
    assert conn.in_transaction is False

    second_conn = db._get_db()
    try:
        second_conn.execute("BEGIN IMMEDIATE")
        second_conn.rollback()
    finally:
        second_conn.close()
        conn.close()


def test_sop_blocks_no_hardcoded_claude_authority():
    from synlynk.probe import SOP_BLOCKS

    combined_sops = "\n".join(SOP_BLOCKS)
    assert "without explicit Claude approval" not in combined_sops
    assert "escalate to Claude" not in combined_sops
    assert "Run the brainstorm using Claude via synlynk dispatch" not in combined_sops
    assert "without explicit Home Harness approval" in combined_sops
    assert "escalate to the Home Harness" in combined_sops


def test_pr_review_sop_caps_behind_update_branch_cycles():
    from synlynk.probe import SOP_BLOCKS

    review_sop = next(block for block in SOP_BLOCKS if block.startswith("## PR Review Discipline"))
    assert "at most 2" in review_sop
    assert "gh pr update-branch" in review_sop
    assert "stop retrying" in review_sop


def test_repair_sops_detects_legacy_claude_references(tmp_path, monkeypatch):
    from synlynk import probe

    gemini_file = tmp_path / "GEMINI.md"
    gemini_file.write_text(
        "<!-- synlynk:harness v1.0.0 verified:2026-08-01T00:00:00Z -->\n"
        "# Harness Instructions (synlynk-managed — do not edit)\n\n"
        "## Your Role\nimplement, test\n\n"
        "## PR Review Discipline\n1. If the reviewer is unavailable, escalate to Claude.\n\n"
        "## Brainstorm-First Policy\n2. Run the brainstorm using Claude via synlynk dispatch.\n\n"
        "## Capability-Based Task Allocation\nDo not start a task outside your role column without explicit Claude approval.\n"
        "<!-- /synlynk:harness -->\n"
    )
    monkeypatch.chdir(tmp_path)
    cfg = {"agent_slots": {"agy": "agy"}, "roles": {"agy": ["implement", "test"]}}
    probe._repair_sops_only(harness_name="agy", cfg=cfg, dry_run=False)

    updated = gemini_file.read_text()
    # GEMINI.md is a per-turn file: stale full SOP bodies converge to the lean
    # SOP index (gh:#2284) rather than being refreshed as full bodies.
    assert "escalate to Claude" not in updated
    assert "Run the brainstorm using Claude" not in updated
    assert "without explicit Claude approval" not in updated
    assert "## SOP Index (load on demand)" in updated
    assert "## PR Review Discipline" in updated
    assert "escalate to the Home Harness" not in updated
