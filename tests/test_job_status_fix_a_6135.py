"""Job-status fix A: daemon env sanitation, durable log lookup, exit-0 preservation.

Covers causes 1 and 3 of section 4 in
``docs/investigations/2026-12-29-review-dispatch-failures.md`` (gh:#6135):

1. ``_daemonize_via_reexec`` handed the daemon child a verbatim copy of the
   dispatching harness environment, so ``CLAUDECODE`` plus ``~/.synlynk/gh-shim``
   on ``PATH`` made the shim refuse the daemon's own ``gh pr view``
   verification calls (empty stdout, rc=1).
2. ``_apply_gh_write_verification`` read only ``daemon_jobs.log_path``, which
   points inside an already-removed worktree, and so concluded there was no
   transcript even when the durable/central copy was on disk.
3. ``_terminal_status_after_verification`` rewrote a verified ``exit_code == 0``
   to ``1`` whenever verification came back ``unknown``.
"""

import os

import synlynk.daemon as daemon_mod
import synlynk.jobs as jobs_mod
from synlynk.gh_shim import HARNESS_ENV_KEYS


# ---------------------------------------------------------------- cause 1 ---


def test_daemon_child_env_strips_harness_markers_and_gh_shim_path():
    shim_dir = os.path.expanduser("~/.synlynk/gh-shim")
    env = {
        "PATH": f"{shim_dir}:/usr/bin:/bin",
        "CLAUDECODE": "1",
        "SYNLYNK_HARNESS": "claude",
        "GROK_BUILD": "1",
        "HOME": os.path.expanduser("~"),
    }

    sanitized = daemon_mod._sanitized_daemon_child_env(env)

    for key in HARNESS_ENV_KEYS:
        assert key not in sanitized, f"{key} leaked into the daemon child env"
    assert shim_dir not in sanitized["PATH"].split(os.pathsep)
    assert sanitized["PATH"] == os.pathsep.join(["/usr/bin", "/bin"])
    assert sanitized["HOME"] == env["HOME"]


def test_daemon_child_env_strips_non_default_home_gh_shim_entry():
    shim_dir = os.path.join("/tmp", "fakehome", ".synlynk", "gh-shim")
    env = {"PATH": f"/usr/bin:{shim_dir}:/bin"}

    sanitized = daemon_mod._sanitized_daemon_child_env(env)

    assert shim_dir not in sanitized["PATH"].split(os.pathsep)
    assert sanitized["PATH"] == os.pathsep.join(["/usr/bin", "/bin"])


def test_daemon_child_env_keeps_role_tokens_and_without_path():
    env = {
        "GH_TOKEN": "ghs_role_token",
        "SYNLYNK_GH_ROLE": "qa",
        "GITHUB_TOKEN": "ghs_other",
    }

    sanitized = daemon_mod._sanitized_daemon_child_env(env)

    assert sanitized["GH_TOKEN"] == "ghs_role_token"
    assert sanitized["SYNLYNK_GH_ROLE"] == "qa"
    assert sanitized["GITHUB_TOKEN"] == "ghs_other"
    assert "PATH" not in sanitized


def test_daemonize_via_reexec_spawns_child_with_sanitized_env(monkeypatch, tmp_path):
    shim_dir = os.path.expanduser("~/.synlynk/gh-shim")
    monkeypatch.setenv("PATH", f"{shim_dir}:/usr/bin:/bin")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("GH_TOKEN", "ghs_role_token")

    captured = {}

    class FakePopen:
        def __init__(self, *args, **kwargs):
            captured["env"] = kwargs.get("env")
            captured["cwd"] = kwargs.get("cwd")

    monkeypatch.setattr(daemon_mod.subprocess, "Popen", FakePopen)

    workspace = tmp_path / "repo"
    workspace.mkdir()
    daemon_mod._daemonize_via_reexec(
        "synlynk.daemon._watch_daemon_child_main",
        str(tmp_path / "logs" / "watch.log"),
        cwd=str(workspace),
    )

    env = captured["env"]
    assert "CLAUDECODE" not in env
    assert shim_dir not in env["PATH"].split(os.pathsep)
    assert env["GH_TOKEN"] == "ghs_role_token"
    assert env["_SYNLYNK_DAEMON_CHILD"] == "1"
    assert env["SYNLYNK_DAEMON_WORKSPACE_ROOT"] == str(workspace)


# ---------------------------------------------------------------- cause 2 ---


class _FakeCursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeConn:
    """Minimal stand-in for the daemon_jobs sqlite connection."""

    def __init__(self, *, attempts=0, log_path=None, log_file_durable=None):
        self.attempts = attempts
        self.log_path = log_path
        self.log_file_durable = log_file_durable
        self.updates = []

    def execute(self, sql, params=()):
        normalized = " ".join(sql.split())
        if "gh_write_verification_attempts" in normalized and normalized.startswith("SELECT"):
            return _FakeCursor((self.attempts,))
        if normalized.startswith("SELECT") and "log_path" in normalized:
            row = [self.log_path]
            if "log_file_durable" in normalized:
                row.append(self.log_file_durable)
            return _FakeCursor(tuple(row))
        self.updates.append((normalized, params))
        return None


_TRANSCRIPT = "Approved pull request #6328 at head 782f70bb\n"


def test_gh_write_verification_reads_durable_log_when_worktree_log_is_gone(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *a, **k: None)
    durable = tmp_path / "job-89332dd2.log"
    durable.write_text(_TRANSCRIPT)
    conn = _FakeConn(
        log_path=str(tmp_path / "gone" / "worktree" / "job-89332dd2.log"),
        log_file_durable=str(durable),
    )

    status, verified_str = jobs_mod._apply_gh_write_verification(
        conn, "job-89332dd2", True, "pr:6328", "done", expect="review_posted",
    )

    assert verified_str == "true"
    assert status == "done"


def test_gh_write_verification_falls_back_to_central_log_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *a, **k: None)
    central_dir = tmp_path / ".synlynk" / "logs"
    central_dir.mkdir(parents=True)
    (central_dir / "job-89332dd2.log").write_text(_TRANSCRIPT)
    monkeypatch.setattr(
        daemon_mod,
        "_daemon_state_path",
        lambda *parts, workspace_root=None: os.path.join(str(tmp_path), ".synlynk", *parts),
    )
    conn = _FakeConn(
        log_path=str(tmp_path / "gone" / "worktree" / "job-89332dd2.log"),
        log_file_durable=None,
    )

    status, verified_str = jobs_mod._apply_gh_write_verification(
        conn, "job-89332dd2", True, "pr:6328", "done", expect="review_posted",
    )

    assert verified_str == "true"
    assert status == "done"


def test_gh_write_verification_rejects_unsafe_job_id_for_central_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *a, **k: None)
    monkeypatch.setattr(
        daemon_mod,
        "_daemon_state_path",
        lambda *parts, workspace_root=None: os.path.join(str(tmp_path), ".synlynk", *parts),
    )
    conn = _FakeConn(log_path=None, log_file_durable=None)

    status, verified_str = jobs_mod._apply_gh_write_verification(
        conn, "../../etc/passwd", True, "pr:6328", "done", expect="review_posted",
    )

    assert verified_str == "unknown"
    assert status == "done"


def test_gh_write_verification_still_unknown_without_any_transcript(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *a, **k: None)
    monkeypatch.setattr(
        daemon_mod,
        "_daemon_state_path",
        lambda *parts, workspace_root=None: os.path.join(str(tmp_path), ".synlynk", *parts),
    )
    conn = _FakeConn(log_path=str(tmp_path / "nope.log"), log_file_durable=str(tmp_path / "also-nope.log"))

    status, verified_str = jobs_mod._apply_gh_write_verification(
        conn, "job-89332dd2", True, "pr:6328", "done", expect="review_posted",
    )

    assert verified_str == "unknown"
    assert status == "done"


# ---------------------------------------------------------------- cause 3 ---


def test_terminal_status_keeps_verified_exit_zero_when_verification_unknown():
    status, exit_code = jobs_mod._terminal_status_after_verification(
        "done", 0, "unknown", requires_gh_write=True,
    )

    assert status == jobs_mod.STATUS_FAILED_VERIFICATION
    assert exit_code == 0, "a process that exited 0 must not be relabelled exit 1"


def test_terminal_status_preserves_real_failure_exit_codes():
    assert jobs_mod._terminal_status_after_verification("done", 3, "unknown") == (
        jobs_mod.STATUS_FAILED_VERIFICATION,
        3,
    )
    assert jobs_mod._terminal_status_after_verification("done", None, "unknown") == (
        jobs_mod.STATUS_FAILED_VERIFICATION,
        1,
    )
    assert jobs_mod._terminal_status_after_verification("done", 0, "true") == ("done", 0)
