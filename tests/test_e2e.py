"""
E2E tests for the synlynk CLI.

These tests invoke `python3 bin/synlynk.py` as a subprocess and treat
it as a black box — no imports from synlynk, no monkeypatching.

Run with:  pytest tests/test_e2e.py -v
Run only:  pytest tests/test_e2e.py -m e2e -v

Extending:
  1. Add your test to the appropriate feature section (or create a new one)
  2. Use the `cli` fixture — it provides a `Cli` helper with a fresh initialized project
  3. For commands that need a clean (uninitialised) dir, use `tmp_path` + `Cli.from_dir(tmp_path)`
  4. Follow the naming convention: test_<feature>_<scenario>
"""
import json
import os
import subprocess
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SYNLYNK_BIN = Path(__file__).parent.parent / "bin" / "synlynk.py"
PYTHON = "python3"

pytestmark = pytest.mark.e2e


def _seed_probe_row(project_dir: Path, agent_name: str) -> None:
    import synlynk

    cwd = Path.cwd()
    home = os.environ.get("HOME")
    try:
        # Seed the exact DB path the subprocess will resolve for this repo/worktree.
        os.environ["HOME"] = str(project_dir)
        os.chdir(project_dir)
        db_path = Path(synlynk._resolve_db_path())
    finally:
        if home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = home
        os.chdir(cwd)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    synlynk._migrate_db(conn)
    baseline = synlynk.HARNESS_CAPABILITY_BASELINES[agent_name]
    conn.execute(
        """
        INSERT OR REPLACE INTO harness_records (
            harness_name, installed_version, compliance_status,
            active_contract, active_flags, capability_hash, last_probe_at
        ) VALUES (?, ?, 'ok', ?, ?, ?, ?)
        """,
        (
            baseline["cli"],
            "1.0.0",
            json.dumps(baseline["headless_contract"]),
            json.dumps(baseline["dispatch_flags"]),
            "seeded-probe",
            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.localtime()),
        ),
    )
    conn.commit()
    conn.close()


def _seed_governs_story(project_dir: Path, story_id: str) -> None:
    """Create the linked goal/story required by dispatch preflight."""
    import synlynk

    cwd = Path.cwd()
    home = os.environ.get("HOME")
    try:
        os.environ["HOME"] = str(project_dir)
        os.chdir(project_dir)
        db_path = Path(synlynk._resolve_db_path())
    finally:
        if home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = home
        os.chdir(cwd)
    conn = sqlite3.connect(str(db_path))
    synlynk._migrate_db(conn)
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion) VALUES (?, ?, ?)",
        ("goal-dispatch-e2e", "Exercise dispatch", "Dispatch creates a job"),
    )
    conn.execute("INSERT INTO roadmap_arcs (version, title) VALUES ('v-test-e2e', 'E2E')")
    conn.execute("INSERT INTO roadmap_phases (arc_version, phase_title) VALUES ('v-test-e2e', 'E2E phase')")
    e2e_phase = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("UPDATE goals SET phase_id=?, placement_status='placed' WHERE goal_id='goal-dispatch-e2e'", (e2e_phase,))
    conn.execute(
        "INSERT INTO stories (story_id, title, goal_id) VALUES (?, ?, ?)",
        (story_id, "Dispatch creates a job", "goal-dispatch-e2e"),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

class Cli:
    """Helper wrapping subprocess calls to the synlynk CLI."""

    def __init__(self, project_dir: Path):
        self.dir = project_dir
        self.env = {
            **os.environ,
            "HOME": str(project_dir),
            "SYNLYNK_SKIP_GRAPHIFY_EXTRACT": "1",
        }

    @classmethod
    def from_dir(cls, directory: Path) -> "Cli":
        """Return a Cli for an arbitrary directory (no init performed)."""
        return cls(directory)

    def run(self, *args, timeout: int = 30, **kwargs) -> subprocess.CompletedProcess:
        """Run synlynk with the given args in the project directory."""
        env = {**kwargs.pop("env", {}), **self.env}
        return subprocess.run(
            [PYTHON, str(SYNLYNK_BIN)] + list(args),
            cwd=str(self.dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            **kwargs,
        )

    def write_file(self, rel_path: str, content: str) -> None:
        """Write content to a file relative to the project directory."""
        target = self.dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def read_file(self, rel_path: str) -> str:
        """Read a file relative to the project directory."""
        return (self.dir / rel_path).read_text()

    @property
    def sentinel_file(self) -> Path:
        return self.dir / ".synlynk" / "sentinel.md"


@pytest.fixture
def cli(tmp_path) -> Cli:
    """Provides a Cli helper with a fresh initialized synlynk project."""
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "codex@example.com"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Codex"], cwd=tmp_path, capture_output=True, check=True)
    instance = Cli(tmp_path)
    result = instance.run("init")
    assert result.returncode == 0, f"init failed:\n{result.stdout}\n{result.stderr}"
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, capture_output=True, check=True)
    return instance


@pytest.fixture
def uninit_cli(tmp_path) -> Cli:
    """Provides a Cli helper for a bare directory with no synlynk project."""
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "codex@example.com"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Codex"], cwd=tmp_path, capture_output=True, check=True)
    return Cli.from_dir(tmp_path)


# ---------------------------------------------------------------------------
# Feature: CLI basics
# ---------------------------------------------------------------------------

def test_version_shows_synlynk(uninit_cli):
    result = uninit_cli.run("--version")
    assert result.returncode == 0
    assert "synlynk" in result.stdout


def test_help_exits_zero_and_lists_commands(uninit_cli):
    result = uninit_cli.run("--help")
    assert result.returncode == 0
    for cmd in ("init", "status", "dispatch", "jobs"):
        assert cmd in result.stdout, f"'{cmd}' missing from --help output"


def test_init_creates_project_structure(uninit_cli):
    result = uninit_cli.run("init")
    assert result.returncode == 0
    assert (uninit_cli.dir / "project-docs").is_dir()
    assert (uninit_cli.dir / ".synlynk" / "config.json").exists()


def test_init_force_reruns_without_error(cli):
    result = cli.run("init", "--force")
    assert result.returncode == 0


# ---------------------------------------------------------------------------
# Feature: exec
# ---------------------------------------------------------------------------

def test_exec_echo_exits_zero(cli):
    result = cli.run("exec", "echo", "hello")
    assert result.returncode == 0
    assert "Executing:" in result.stdout


def test_exec_propagates_non_zero_exit_code(cli):
    result = cli.run("exec", PYTHON, "-c", "import sys; sys.exit(42)")
    assert result.returncode == 42


def test_exec_missing_command_returns_127(cli):
    result = cli.run("exec", "nonexistentcommand_synlynk_e2e_xyz")
    assert result.returncode == 127


def test_exec_writes_telemetry_event(cli):
    cli.run("exec", "echo", "hello")
    telemetry_path = cli.dir / ".synlynk" / "telemetry.json"
    assert telemetry_path.exists(), "telemetry.json not created after exec"
    data = json.loads(telemetry_path.read_text())
    assert isinstance(data, list)
    assert len(data) >= 1
    last = data[-1]
    assert last.get("type") == "exec"
    assert last.get("command") is not None
    assert "_ts" in last, "telemetry event missing _ts field"


# ---------------------------------------------------------------------------
# Feature: sentinel
# ---------------------------------------------------------------------------

def _recent_sentinel_ts(minutes_ago: int = 0) -> str:
    """Return a UTC timestamp within the active sentinel TTL window."""
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M")


def test_sentinel_list_empty_on_fresh_project(cli):
    result = cli.run("sentinel", "list")
    assert result.returncode == 0
    assert "No active" in result.stdout


def test_sentinel_list_shows_alert_after_write(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
    )
    result = cli.run("sentinel", "list")
    assert result.returncode == 0
    assert "ZOMBIE_DAEMON" in result.stdout


def test_sentinel_clear_removes_all_alerts(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
        f"- [WARN] [{_recent_sentinel_ts(1)}] STALL: stalled\n"
    )
    clear_result = cli.run("sentinel", "clear")
    assert clear_result.returncode == 0
    list_result = cli.run("sentinel", "list")
    assert "No active" in list_result.stdout


def test_sentinel_clear_severity_removes_only_matching(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
        f"- [WARN] [{_recent_sentinel_ts(1)}] STALL: stalled\n"
    )
    cli.run("sentinel", "clear", "--severity", "WARN")
    result = cli.run("sentinel", "list")
    assert "ZOMBIE_DAEMON" in result.stdout
    assert "STALL" not in result.stdout


def test_sentinel_clear_code_removes_only_matching(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
        f"- [WARN] [{_recent_sentinel_ts(1)}] STALL: stalled\n"
    )
    cli.run("sentinel", "clear", "--code", "STALL")
    result = cli.run("sentinel", "list")
    assert "ZOMBIE_DAEMON" in result.stdout
    assert "STALL" not in result.stdout


# ---------------------------------------------------------------------------
# Feature: pre-exec gate
# ---------------------------------------------------------------------------

def test_exec_blocked_by_critical_alert(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
    )
    result = cli.run("exec", "echo", "hello")
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "blocked" in combined.lower() or "CRITICAL" in combined


def test_exec_force_bypasses_critical_alert(cli):
    cli.write_file(
        ".synlynk/sentinel.md",
        "# Sentinel Alerts\n"
        f"- [CRITICAL] [{_recent_sentinel_ts(2)}] ZOMBIE_DAEMON: daemon dead\n"
    )
    result = cli.run("exec", "--force", "echo", "hello")
    assert result.returncode == 0


# ---------------------------------------------------------------------------
# Feature: status
# ---------------------------------------------------------------------------

def test_status_exits_zero_on_initialized_project(cli):
    result = cli.run("status")
    assert result.returncode == 0


def test_status_output_contains_expected_sections(cli):
    result = cli.run("status")
    assert result.returncode == 0
    # Human-readable status output always includes BUDGET and SENTINEL sections
    for section in ("BUDGET", "SENTINEL"):
        assert section in result.stdout, f"'{section}' missing from status output"


# ---------------------------------------------------------------------------
# TODO: watch lifecycle tests
#
# synlynk watch start / stop are not covered here because daemon forking
# is unreliable in subprocess-based test environments (PID files, signal
# handling, timing). Add these as a dedicated test module that is opt-in
# and marked @pytest.mark.slow when the daemon API stabilises.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# v0.4.0 — dispatch / jobs / logs / reconcile E2E
# ---------------------------------------------------------------------------

import os as _os


def test_dispatch_creates_job(cli):
    fake_bin = cli.dir / ".fake_bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text("#!/bin/sh\ncat > /dev/null\n")
    fake_claude.chmod(0o755)
    env = {**_os.environ, "PATH": str(fake_bin) + ":" + _os.environ["PATH"]}
    _seed_probe_row(cli.dir, "claude")
    story_id = "story-dispatch-e2e"
    _seed_governs_story(cli.dir, story_id)
    r = cli.run(
        "dispatch", "claude", "--task", "test task", "--story", story_id,
        "--force-harness", env=env,
    )
    assert r.returncode == 0, r.stderr
    jobs_file = cli.dir / ".synlynk" / "jobs.json"
    assert jobs_file.exists()
    jobs = json.loads(jobs_file.read_text())
    assert len(jobs) == 1
    assert jobs[0]["agent"] == "claude"


def test_jobs_shows_no_jobs_when_empty(cli):
    r = cli.run("jobs")
    assert r.returncode == 0
    assert "no jobs" in r.stdout.lower() or r.stdout.strip() == ""


def test_logs_error_for_missing_job(cli):
    r = cli.run("logs", "--job", "job-missing")
    assert r.returncode == 0
    assert "not found" in r.stdout.lower() or "no job" in r.stdout.lower()


def test_jobs_reconciles_on_explicit_verification(cli):
    jobs = [{"id": "job-stale", "agent": "claude", "pid": 9999999, "status": "running",
              "task": "stale", "story_id": "", "log_file": "", "prompt_file": "",
              "started_at": "2026-06-14T09:00:00", "ended_at": None, "exit_code": None}]
    jobs_path = cli.dir / ".synlynk" / "jobs.json"
    jobs_path.write_text(json.dumps(jobs))
    r = cli.run("jobs", "--verify")
    assert r.returncode == 0
    result = json.loads(jobs_path.read_text())
    assert result[0]["status"] == "unknown"
