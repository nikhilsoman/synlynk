"""synlynk daemon: background watch daemon, HTTP context server, SSE relay broker."""

import fcntl
import glob
import http.server
import errno
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import traceback as _traceback
from typing import Mapping, NamedTuple, Optional

from synlynk._lazy import pkg as _pkg
from synlynk.context import generate_context
from synlynk.gh_shim import HARNESS_ENV_KEYS
from synlynk.jobs import _dispatch_ready_jobs, _reconcile_daemon_jobs
from synlynk.scheduler import _autonomy_pass, _autonomy_pass_interval_seconds
from synlynk.sentinel import _write_sentinel_alert, log_telemetry_event
from synlynk.team import get_username
from synlynk import github_app_auth
from synlynk import local_http_auth
from synlynk.product_store import resolve_github_apps_dir


def _repo_common_dir(*, strict: bool = False) -> str:
    """Return the repository root shared by all worktrees.

    Git's common directory is ``<repo>/.git`` for a normal repository and is
    shared by linked worktrees.  Bare repositories report the repository
    directory itself, so only strip the final component when it is actually
    named ``.git``.  Commands outside a Git repository retain the historical
    current-working-directory behavior.
    """
    configured_root = os.environ.get("SYNLYNK_DAEMON_WORKSPACE_ROOT")
    if configured_root and os.path.isdir(configured_root):
        return os.path.abspath(configured_root)
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            check=True,
            capture_output=True,
            text=True,
        )
        common_dir = result.stdout.strip()
        if not common_dir:
            raise ValueError("git returned an empty common directory")
        common_dir = os.path.abspath(common_dir)
        if os.path.basename(common_dir) == ".git":
            return os.path.dirname(common_dir)
        return common_dir
    except Exception:
        if strict:
            raise
        # One-shot CLI callers retain the historical cwd fallback. Daemon
        # constructors pass strict=True so failures surface before the process
        # starts its long-lived loop.
        try:
            return os.getcwd()
        except FileNotFoundError as exc:
            raise RuntimeError(
                "cwd no longer exists; cannot resolve repo root"
            ) from exc


def _daemon_state_path(*parts: str, workspace_root: Optional[str] = None) -> str:
    root = workspace_root if workspace_root is not None else _repo_common_dir()
    return os.path.join(root, ".synlynk", *parts)


def _daemon_package_path() -> str:
    """Return the installed source path used to launch the daemon."""
    return os.path.abspath(__file__)


def _is_disposable_worktree_path(path: str) -> bool:
    path = os.path.abspath(path)
    return any(marker in path for marker in (
        f"{os.sep}.claude{os.sep}worktrees{os.sep}",
        f"{os.sep}worktrees{os.sep}",
    ))


def _daemon_caller_path() -> str:
    return os.path.abspath(os.getcwd())


def _current_repo_revision(repo_dir: Optional[str] = None) -> Optional[str]:
    """Return the current HEAD commit hash of the git repository."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_dir or _repo_common_dir(),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return None


def _quota_poll_interval_seconds() -> int:
    """How often the daemon captures quota, from the capture overlay (T0).

    Read per tick rather than cached at startup so changing the interval does
    not require a daemon restart. Falls back to the capture module's own
    default if it cannot be imported.
    """
    try:
        from synlynk.quota_capture import load_poll_interval_seconds
        return load_poll_interval_seconds()
    except Exception:  # pragma: no cover - defensive
        return 900


def _daemon_lock_path(pidfile: str) -> str:
    """Return the exclusive-lock path sibling to a daemon pidfile (#349)."""
    return pidfile + ".lock"


def _daemon_start_lock_path(pidfile: str) -> str:
    """Return the lock path used to serialize concurrent ``start()`` calls.

    This is deliberately distinct from ``_daemon_lock_path``.  The starter
    waits for its re-exec child to publish a pidfile, while the child needs the
    lifetime lock before it can publish that pidfile.  Sharing the lock creates
    a parent/child flock deadlock (gh:#2262).
    """
    return pidfile.replace(".pid", ".start.lock")


def _try_acquire_daemon_lock(lock_path: str, *, blocking: bool = False):
    """Acquire an exclusive flock on *lock_path*.

    Returns an open file object holding the lock, or ``None`` if the lock
    could not be acquired (another starter/daemon already holds it).
    The caller must keep the returned file open for as long as exclusivity
    is required; closing it (or process exit) releases the lock.
    """
    parent = os.path.dirname(lock_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fh = open(lock_path, "a+")
    flags = fcntl.LOCK_EX
    if not blocking:
        flags |= fcntl.LOCK_NB
    try:
        fcntl.flock(fh.fileno(), flags)
    except (BlockingIOError, OSError):
        fh.close()
        return None
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(f"{os.getpid()}\n")
        fh.flush()
    except OSError:
        pass
    return fh


def _daemon_lock_owner_pid(lock_path: str) -> Optional[int]:
    """Return the diagnostic PID recorded by the current lock owner."""
    try:
        with open(lock_path) as fh:
            return int(fh.read().strip())
    except (OSError, TypeError, ValueError):
        return None


def _daemon_lock_is_held(lock_path: str) -> bool:
    """Check whether an existing daemon lock is held without changing it."""
    try:
        with open(lock_path, "rb") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            except OSError:
                return False
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            return False
    except OSError:
        return False


def _pid_is_alive(pid: Optional[int]) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, ValueError, OSError):
        return False
    return True


def _release_daemon_lock(lock_fh) -> None:
    """Release and close a lock file returned by ``_try_acquire_daemon_lock``."""
    if lock_fh is None:
        return
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        lock_fh.close()
    except OSError:
        pass


class _WatchHealth(NamedTuple):
    state: str
    pid: Optional[int]
    pidfile_state: str


def _find_pid_listening_on_port(port: int) -> Optional[int]:
    """Return the PID listening on 127.0.0.1:*port*, or None if not found."""
    try:
        res = subprocess.run(
            ["lsof", "-ti", f":{port}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            pids = [int(line) for line in res.stdout.strip().split() if line.isdigit()]
            if pids:
                return pids[0]
    except Exception:
        pass
    return None


def _process_matches_workspace(pid: int, workspace_root: str) -> bool:
    """Verify that a given PID belongs to workspace_root."""
    if not pid or pid <= 0:
        return False
    proc_cwd = f"/proc/{pid}/cwd"
    if os.path.exists(proc_cwd):
        try:
            target = os.path.realpath(proc_cwd)
            ws_real = os.path.realpath(workspace_root)
            if target == ws_real or target.startswith(ws_real + os.sep):
                return True
        except (OSError, ValueError):
            pass
    try:
        res = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            capture_output=True,
            text=True,
            check=False,
            timeout=2.0,
        )
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                if line.startswith("n/"):
                    target = os.path.realpath(line[1:])
                    ws_real = os.path.realpath(workspace_root)
                    if target == ws_real or target.startswith(ws_real + os.sep):
                        return True
    except Exception:
        pass
    return False


def _is_gh_shim_path_entry(entry: str) -> bool:
    """Return whether a PATH entry is a synlynk ``gh`` shim directory."""
    normalized = os.path.normpath(os.path.expanduser(entry or ""))
    if not normalized:
        return False
    parent, name = os.path.split(normalized)
    return name == "gh-shim" and os.path.basename(parent) == ".synlynk"


def _sanitized_daemon_child_env(env: Mapping[str, str]) -> dict:
    """Return *env* with harness markers and the ``gh`` shim stripped (gh:#6135).

    The daemon runs its own ``gh pr view`` verification calls. When it was
    re-execed from a harness session it inherited that session's harness marker
    (``CLAUDECODE`` and friends) plus ``~/.synlynk/gh-shim`` on ``PATH``, so the
    shim refused every verification call with ``rc=1`` and empty stdout, and
    genuinely-reviewed jobs were settled ``failed_verification``.

    Role credentials that dispatch injects per job (``GH_TOKEN``,
    ``SYNLYNK_GH_ROLE``, ...) are deliberately preserved — only the harness
    markers and the shim ``PATH`` entry are removed.
    """
    sanitized = {k: v for k, v in env.items() if k not in HARNESS_ENV_KEYS}
    path = sanitized.get("PATH")
    if path:
        entries = [e for e in path.split(os.pathsep) if not _is_gh_shim_path_entry(e)]
        sanitized["PATH"] = os.pathsep.join(entries)
    return sanitized


def _daemonize_via_reexec(entry_point: str, logfile: str, cwd: Optional[str] = None) -> None:
    """Spawn a detached child process running a module-level entry point.

    Never detaches with a disposable dispatch/worktree path as the child's cwd
    (gh:#2261): if the requested cwd is disposable, pin to the canonical repo
    root instead. A disposable canonical root fails closed.
    """
    cwd = os.path.abspath(cwd or os.getcwd())
    if _is_disposable_worktree_path(cwd):
        cwd = os.path.abspath(_repo_common_dir(strict=True))
        if _is_disposable_worktree_path(cwd):
            raise RuntimeError(
                "refusing to daemonize with a disposable worktree as its "
                f"workspace root: {cwd}"
            )
    logfile = os.path.abspath(logfile)
    os.makedirs(os.path.dirname(logfile), exist_ok=True)
    module_path, func_name = entry_point.rsplit(".", 1)
    code = f"from {module_path} import {func_name}; {func_name}()"
    log = open(logfile, "a")
    env = {**_sanitized_daemon_child_env(os.environ), "_SYNLYNK_DAEMON_CHILD": "1"}
    env["SYNLYNK_DAEMON_WORKSPACE_ROOT"] = cwd
    subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
        env=env,
        cwd=cwd,
    )
    log.close()


class WatchDaemon:
    """Polls project-docs/ and regenerates context.md on change.

    Subclass and override on_change() for the v1.3.0 LCP JSON-RPC daemon.
    """

    _already_running_message = "  synlynk watch is already running."
    _started_message = "  ● synlynk watch started."
    _child_entry_point = "synlynk.daemon._watch_daemon_child_main"

    def __init__(self):
        self.workspace_root = _repo_common_dir(strict=True)
        self.pidfile = os.path.join(self.workspace_root, ".synlynk", "watch.pid")
        self.logfile = os.path.join(self.workspace_root, ".synlynk", "watch.log")
        self.settle_seconds = 3
        self.token_refresh_interval_seconds = 50 * 60
        self._lock_fh = None

    def start(self) -> None:
        if _is_disposable_worktree_path(self.workspace_root):
            raise RuntimeError(
                "refusing to start the daemon with a disposable worktree as its "
                f"workspace root: {self.workspace_root}"
            )
        # Hold only the short-lived starter lock while waiting for re-exec
        # readiness.  The child independently holds daemon.pid.lock for its
        # entire lifetime, so it can publish its pidfile immediately.
        lock_path = _daemon_start_lock_path(self.pidfile)
        lock_fh = _try_acquire_daemon_lock(lock_path, blocking=False)
        if lock_fh is None:
            owner_pid = _daemon_lock_owner_pid(lock_path)
            if self._is_running() or _pid_is_alive(owner_pid):
                print(self._already_running_message)
                return
            # Recover deterministically from stale lock metadata. A real
            # flock held by a live starter/daemon still fails this retry.
            lock_fh = _try_acquire_daemon_lock(lock_path, blocking=False)
            if lock_fh is None:
                print(self._already_running_message)
                return
        try:
            # A starter lock only serializes start() calls.  Preserve the
            # lifetime lock check so a live daemon (including one whose
            # pidfile has not been observed yet) is never replaced.
            lifetime_lock_fh = _try_acquire_daemon_lock(
                _daemon_lock_path(self.pidfile), blocking=False
            )
            if lifetime_lock_fh is None:
                print(self._already_running_message)
                return
            _release_daemon_lock(lifetime_lock_fh)
            if self._is_running():
                print(self._already_running_message)
                return
            if os.path.exists(self.pidfile):
                os.remove(self.pidfile)
            self._prepare_start()
            # Watermark the append-only logfile before spawn so a failure
            # report never attributes stale prior-session lines (gh:#2333).
            log_offset = 0
            try:
                if os.path.exists(self.logfile):
                    log_offset = os.path.getsize(self.logfile)
            except OSError:
                log_offset = 0
            _daemonize_via_reexec(
                self._child_entry_point, self.logfile, cwd=self.workspace_root
            )
            # Hold the start lock until the child writes its pidfile (or we
            # time out) so a concurrent start() cannot also pass the
            # not-running check and double-spawn (#349).
            self._await_child_pidfile()
            if not self._is_running():
                time.sleep(0.5)
            if self._is_running():
                print(self._started_message)
                print("    Tip: run 'synlynk daemon --install-service' so this survives a crash/reboot.")
            else:
                last_error = ""
                try:
                    with open(self.logfile) as log:
                        log.seek(max(0, log_offset))
                        new_bytes = log.read()
                        last_error = next(
                            (
                                line.strip()
                                for line in reversed(new_bytes.splitlines())
                                if line.strip()
                            ),
                            "",
                        )
                except OSError:
                    pass
                if last_error:
                    print(f"  ⚠ Failed to start daemon: {last_error}", file=sys.stderr)
                else:
                    print(
                        "  ⚠ Failed to start daemon: child did not report "
                        "readiness in time, no error output produced.",
                        file=sys.stderr,
                    )
        finally:
            _release_daemon_lock(lock_fh)

    def _prepare_start(self) -> None:
        """Hook for subclasses (e.g. autonomous env) before re-exec spawn."""
        return

    def _await_child_pidfile(self, timeout: float = 10.0) -> None:
        """Wait for the re-exec child to publish a live pidfile, with backoff.

        A flat 2.0s cutoff was too short under load (gh:#2333): the child
        often published its pidfile moments after start() had already taken
        the failure branch. Poll with exponential backoff up to ``timeout``.
        """
        deadline = time.time() + timeout
        delay = 0.05
        while time.time() < deadline:
            if self._is_running():
                return
            remaining = deadline - time.time()
            if remaining <= 0:
                return
            time.sleep(min(delay, remaining))
            delay = min(delay * 1.5, 0.5)

    def _cleanup_stale_pidfile(self) -> bool:
        """Remove stale PID metadata only while excluding a concurrent start.

        Health is a snapshot; a new daemon can acquire the lifetime lock and
        publish its PID file after that snapshot. Acquiring the same lifetime
        lock before re-reading and cleaning the file closes that check/unlink
        race. False means another owner won the race, so callers leave state
        untouched.
        """
        lock_fh = _try_acquire_daemon_lock(
            _daemon_lock_path(self.pidfile), blocking=False
        )
        if lock_fh is None:
            return False
        try:
            try:
                with open(self.pidfile) as f:
                    contents = f.read().strip()
            except FileNotFoundError:
                return True
            except OSError:
                return False

            try:
                pid = int(contents)
                if pid > 0 and _pid_is_alive(pid):
                    return False
            except (TypeError, ValueError):
                pass

            try:
                os.remove(self.pidfile)
            except FileNotFoundError:
                pass
            except OSError:
                return False
            return True
        finally:
            _release_daemon_lock(lock_fh)

    def stop(self) -> None:
        health = self._health_snapshot()
        if health.state not in ("running", "degraded") or health.pid is None:
            if not self._cleanup_stale_pidfile():
                print("  synlynk watch changed state; left pidfile untouched.")
                return
            _pkg("set_state")("stopped")
            if health.pidfile_state == "absent":
                print("  synlynk watch is not running.")
            else:
                print("  synlynk watch was not running (cleaned stale pidfile).")
            return
        try:
            os.kill(health.pid, 15)  # SIGTERM
            try:
                os.remove(self.pidfile)
            except FileNotFoundError:
                pass
            _pkg("set_state")("stopped")
            print("  ✓ synlynk watch stopped.")
        except ProcessLookupError:
            try:
                os.remove(self.pidfile)
            except FileNotFoundError:
                pass
            _pkg("set_state")("stopped")
            print("  synlynk watch was not running (cleaned stale pidfile).")
        except OSError as e:
            print(f"  Error stopping watch daemon: {e}")

    def status(self) -> None:
        health = self._health_snapshot()
        if health.state in ("running", "degraded"):
            print(f"  ● synlynk watch {health.state} (PID {health.pid})")
            if os.path.exists(self.logfile):
                try:
                    with open(self.logfile) as f:
                        lines = f.readlines()
                    if lines:
                        print(f"    Last log: {lines[-1].strip()}")
                except OSError:
                    pass
        else:
            if self._cleanup_stale_pidfile():
                print("  ○ synlynk watch stopped")
            else:
                print("  ○ synlynk watch changed state; left pidfile untouched")

    def _health(self) -> str:
        """Returns 'running', 'stopped', or 'zombie' (pidfile exists but process dead)."""
        health = self._health_snapshot()
        return "running" if health.state == "degraded" else health.state

    def _health_snapshot(self) -> _WatchHealth:
        """Return process health and PID-file condition without trusting lock text alone."""
        pid = None
        pidfile_state = "absent"
        try:
            with open(self.pidfile) as f:
                contents = f.read().strip()
        except FileNotFoundError:
            contents = None
        except OSError:
            contents = None
            pidfile_state = "unreadable"

        if contents is not None:
            try:
                pid = int(contents)
                if pid <= 0:
                    raise ValueError("PID must be positive")
            except (TypeError, ValueError):
                pid = None
                pidfile_state = "malformed"
            else:
                if _pid_is_alive(pid):
                    return _WatchHealth("running", pid, "valid")
                pidfile_state = "stale"

        lock_path = _daemon_lock_path(self.pidfile)
        lock_held = _daemon_lock_is_held(lock_path)
        owner_pid = _daemon_lock_owner_pid(lock_path) if lock_held else None
        if owner_pid == os.getpid():
            owner_pid = None
        if lock_held and _pid_is_alive(owner_pid):
            return _WatchHealth("degraded", owner_pid, pidfile_state)
        state = "zombie" if pidfile_state in ("stale", "malformed", "unreadable") else "stopped"
        return _WatchHealth(state, None, pidfile_state)

    def _is_running(self) -> bool:
        return self._health() == "running"

    def _get_mtimes(self, directory: str) -> dict:
        mtimes = {}
        if not os.path.exists(directory):
            return mtimes
        for root, _, files in os.walk(directory):
            for fname in files:
                if fname.endswith((".md", ".json")):
                    path = os.path.join(root, fname)
                    try:
                        mtimes[path] = os.path.getmtime(path)
                    except OSError:
                        pass
        return mtimes

    def on_change(self, filepath: str) -> None:
        """Called when a project-docs file changes. Override in v1.3.0 LCP daemon."""
        _pkg("generate_context")()
        _pkg("log_telemetry_event")({
            "type": "watch_trigger",
            "schema_version": 1,
            "timestamp": time.strftime('%Y-%m-%d %H:%M:%S'),
            "user": _pkg("get_username")(),
            "changed_file": filepath,
        })

    def _refresh_github_tokens(self) -> None:
        """Mint fresh tokens for every provisioned role's GitHub App.

        Best-effort per role: one role's failure (revoked App, bad
        installation_id) must not stop the others or crash the daemon loop.
        """
        repo_dir = self.workspace_root
        apps_dir = str(resolve_github_apps_dir(repo_dir))
        if not os.path.isdir(apps_dir):
            return
        for json_path in sorted(glob.glob(os.path.join(apps_dir, "*.json"))):
            if json_path.endswith(".token.json"):
                continue
            role = os.path.basename(json_path)[:-len(".json")]
            try:
                with open(json_path) as fh:
                    app_config = json.load(fh)
                if not app_config.get("installation_id"):
                    continue
                github_app_auth.refresh_installation_token(role, app_config, apps_dir=apps_dir)
            except Exception as exc:
                print(
                    f"  ⚠ could not refresh GitHub App token for role '{role}': {exc}",
                    file=sys.stderr,
                )
        try:
            from synlynk.vizor_daemon import probe_health
            probe_health()
        except Exception:
            pass

    def _check_graph_staleness_and_refresh(self) -> None:
        """Checks if the knowledge graph is stale compared to HEAD commit and triggers background refresh."""
        now = time.time()
        if now - getattr(self, "_last_graph_refresh_attempt", 0.0) < 30.0:
            return  # Debounce 30s cooldown

        self._last_graph_refresh_attempt = now
        repo_root = self.workspace_root
        current_head = _current_repo_revision(repo_root)
        if not current_head:
            return

        manifest_path = os.path.join(repo_root, ".synlynk", "graphify-out", "manifest.json")
        graph_path = os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")

        need_refresh = False
        if not os.path.exists(graph_path):
            need_refresh = True
        else:
            stamp = ""
            if os.path.exists(manifest_path):
                try:
                    with open(manifest_path) as fh:
                        man = json.load(fh)
                    if isinstance(man, dict):
                        stamp = str(man.get("built_at_commit") or man.get("head_commit") or "")
                except Exception as exc:
                    from synlynk.dispatch import _warn_context_build_failure
                    _warn_context_build_failure("graph daemon manifest", str(exc), repo_root)
                    stamp = ""
            if stamp != current_head:
                need_refresh = True

        if need_refresh:
            threading.Thread(
                target=self._run_background_graph_refresh,
                args=(repo_root,),
                daemon=True,
                name="synlynk-bg-graph-refresh"
            ).start()

    def _run_background_graph_refresh(self, repo_root: str) -> None:
        try:
            from synlynk.scan import ensure_graph_for_head
            ensure_graph_for_head(repo_root)
        except Exception as exc:
            from synlynk.dispatch import _warn_context_build_failure
            _warn_context_build_failure("graph daemon refresh", str(exc), repo_root)

    def _check_auto_update_and_upgrade(self) -> None:
        """Periodic background update check & optional auto-upgrade."""
        now = time.time()
        if now - getattr(self, "_last_update_check_attempt", 0.0) < 3600.0:
            return  # 1 hour cooldown

        self._last_update_check_attempt = now
        try:
            from synlynk.upgrade import check_for_updates_cached, maybe_auto_upgrade

            cfg_path = os.path.join(self.workspace_root, ".synlynk", "config.json")
            cfg = {}
            if os.path.isfile(cfg_path):
                try:
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                except Exception:
                    pass

            check_for_updates_cached()
            if cfg.get("auto_upgrade", False):
                maybe_auto_upgrade(config=cfg)
        except Exception:
            pass

    def _run_loop(self) -> None:
        config = _pkg("load_config")()
        interval = config.get("watch_interval_seconds", 30)
        last_mtimes = self._get_mtimes("project-docs")
        # Refresh after daemonization so daemon start never performs signing or
        # network I/O in the foreground process.  This also keeps the refresh
        # in the same post-daemonization execution path as periodic refreshes.
        self._refresh_github_tokens()
        self._check_graph_staleness_and_refresh()
        self._check_auto_update_and_upgrade()
        last_token_refresh = 0.0
        while True:
            time.sleep(interval)
            current_mtimes = self._get_mtimes("project-docs")
            changed = [f for f in current_mtimes
                       if current_mtimes[f] != last_mtimes.get(f)]
            if changed:
                time.sleep(self.settle_seconds)
                _pkg("set_state")("active")
                self.on_change(changed[0])
                _pkg("set_state")("watching")
                last_mtimes = self._get_mtimes("project-docs")
            self._check_graph_staleness_and_refresh()
            self._check_auto_update_and_upgrade()
            if time.time() - last_token_refresh >= self.token_refresh_interval_seconds:
                self._refresh_github_tokens()
                last_token_refresh = time.time()



def _watch_daemon_child_main() -> None:
    os.chdir(_repo_common_dir(strict=True))
    d = WatchDaemon()
    d._lock_fh = _try_acquire_daemon_lock(_daemon_lock_path(d.pidfile), blocking=True)
    if d._lock_fh is None:
        print("  synlynk watch is already running.", file=sys.stderr)
        return
    # The starter holds *.start.lock, not this lifetime lock, so this can be
    # acquired before publishing readiness without a parent/child deadlock.
    with open(d.pidfile, "w") as f:
        f.write(str(os.getpid()))
    _pkg("set_state")("watching")
    d._run_loop()

def _make_daemon_handler(daemon_instance):
    """Returns a BaseHTTPRequestHandler class with daemon_instance bound via closure."""
    import http.server as _http_server
    import json as _json
    import urllib.parse as _urlparse

    class DaemonHTTPHandler(_http_server.BaseHTTPRequestHandler):
        _daemon = daemon_instance

        def log_message(self, fmt, *args):
            pass  # silence access log

        def _send_json(self, code: int, data) -> None:
            body = _json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, code: int, text: str) -> None:
            body = text.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _parse_path(self):
            parsed = _urlparse.urlparse(self.path)
            return parsed.path, dict(_urlparse.parse_qsl(parsed.query))

        def _drain_body(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
            except (TypeError, ValueError):
                length = 0
            if length > 0:
                self.rfile.read(length)

        def _authorize(self, drain: bool = False) -> bool:
            ok, code, message = local_http_auth.authorize_local_request(self.headers)
            if ok:
                return True
            if drain:
                self._drain_body()
            self._send_json(code, {"error": message})
            return False

        def do_GET(self):
            if not self._authorize():
                return
            path, params = self._parse_path()
            try:
                if path == "/context":
                    self._handle_context()
                elif path == "/status":
                    self._handle_status()
                elif path == "/jobs":
                    self._handle_jobs(params)
                elif path.startswith("/jobs/"):
                    self._handle_job_detail(path[6:])
                elif path == "/stories":
                    self._handle_stories()
                elif path.startswith("/stories/"):
                    self._handle_story_detail(path[9:])
                elif path == "/capability":
                    self._handle_capability()
                elif path == "/sentinel":
                    self._handle_sentinel()
                else:
                    self._send_json(404, {"error": "not found"})
            except Exception as e:
                self._send_json(500, {"error": str(e)})

        def do_POST(self):
            if not self._authorize(drain=True):
                return
            path, _ = self._parse_path()
            try:
                if path == "/dispatch":
                    self._handle_dispatch()
                elif path == "/checkpoint":
                    self._handle_checkpoint()
                else:
                    self._send_json(404, {"error": "not found"})
            except Exception as e:
                self._send_json(500, {"error": str(e)})

        def _handle_context(self):
            context_path = ".synlynk/context.md"
            content = ""
            if os.path.exists(context_path):
                with open(context_path) as f:
                    content = f.read()
            accept = self.headers.get("Accept", "")
            if "text/plain" in accept:
                self._send_text(200, content)
            else:
                self._send_json(200, {"content": content})

        def _handle_status(self):
            uptime = int(time.time() - getattr(self._daemon, "_start_time", time.time()))
            conn = _pkg("_get_db")()
            try:
                counts = {}
                for status in ("queued", "running", "done", "failed", "permission_denied"):
                    counts[status] = conn.execute(
                        "SELECT COUNT(*) FROM daemon_jobs WHERE status=?", (status,)
                    ).fetchone()[0]
            finally:
                conn.close()
            self._send_json(200, {
                "running": True,
                "uptime_s": uptime,
                "pid": os.getpid(),
                "jobs": counts,
            })

        def _handle_jobs(self, params):
            conn = _pkg("_get_db")()
            try:
                status_filter = params.get("status")
                if status_filter:
                    rows = conn.execute(
                        "SELECT job_id, agent, task, story_id, status, priority, "
                        "depends_on, pid, enqueued_at, started_at, completed_at, exit_code "
                        "FROM daemon_jobs WHERE status=? ORDER BY enqueued_at DESC",
                        (status_filter,)
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT job_id, agent, task, story_id, status, priority, "
                        "depends_on, pid, enqueued_at, started_at, completed_at, exit_code "
                        "FROM daemon_jobs ORDER BY enqueued_at DESC"
                    ).fetchall()
            finally:
                conn.close()
            cols = ["job_id", "agent", "task", "story_id", "status", "priority",
                    "depends_on", "pid", "enqueued_at", "started_at", "completed_at", "exit_code"]
            self._send_json(200, [dict(zip(cols, r)) for r in rows])

        def _handle_job_detail(self, job_id):
            conn = _pkg("_get_db")()
            try:
                row = conn.execute(
                    "SELECT job_id, agent, task, story_id, status, priority, depends_on, "
                    "pid, enqueued_at, started_at, completed_at, exit_code, log_path "
                    "FROM daemon_jobs WHERE job_id=?", (job_id,)
                ).fetchone()
            finally:
                conn.close()
            if not row:
                self._send_json(404, {"error": f"job {job_id!r} not found"})
                return
            cols = ["job_id", "agent", "task", "story_id", "status", "priority",
                    "depends_on", "pid", "enqueued_at", "started_at", "completed_at",
                    "exit_code", "log_path"]
            data = dict(zip(cols, row))
            log_tail = []
            if data.get("log_path") and os.path.exists(data["log_path"]):
                with open(data["log_path"]) as f:
                    log_tail = f.readlines()[-100:]
            data["log_tail"] = "".join(log_tail)
            self._send_json(200, data)

        def _handle_dispatch(self):
            import hashlib as _hashlib
            import json as _json
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            try:
                payload = _json.loads(body)
            except Exception:
                self._send_json(400, {"error": "invalid JSON body"})
                return
            agent = payload.get("agent")
            task = payload.get("task")
            if not agent or not task:
                self._send_json(400, {"error": "agent and task are required"})
                return
            job_id = "djob-" + _hashlib.md5(
                f"{agent}{task}{time.time()}".encode()
            ).hexdigest()[:8]
            conn = _pkg("_get_db")()
            try:
                # Daemon enqueue runs without an interactive operator.
                dispatch_context = "headless"
                conn.execute(
                    "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, "
                    "priority, depends_on, enqueued_at, dispatch_context) VALUES (?,?,?,?,?,?,?,?,?)",
                    (job_id, agent, task, payload.get("story_id"),
                     "queued", payload.get("priority", 5),
                     _json.dumps(payload.get("depends_on", [])),
                     time.strftime("%Y-%m-%dT%H:%M:%S"), dispatch_context)
                )
                conn.commit()
            finally:
                conn.close()
            self._send_json(200, {"job_id": job_id})

        def _handle_stories(self):
            conn = _pkg("_get_db")()
            try:
                rows = conn.execute(
                    "SELECT story_id, title, engg_domain, org_domain, industry, phase, "
                    "estimated_tokens, actual_tokens, created_at "
                    "FROM stories ORDER BY created_at DESC"
                ).fetchall()
            finally:
                conn.close()
            cols = ["story_id", "title", "engg_domain", "org_domain", "industry",
                    "phase", "estimated_tokens", "actual_tokens", "created_at"]
            self._send_json(200, [dict(zip(cols, r)) for r in rows])

        def _handle_story_detail(self, story_id):
            conn = _pkg("_get_db")()
            try:
                row = conn.execute(
                    "SELECT story_id, title, engg_domain, org_domain, industry, phase, "
                    "estimated_tokens, actual_tokens, created_at "
                    "FROM stories WHERE story_id=?", (story_id,)
                ).fetchone()
            finally:
                conn.close()
            if not row:
                self._send_json(404, {"error": f"story {story_id!r} not found"})
                return
            cols = ["story_id", "title", "engg_domain", "org_domain", "industry",
                    "phase", "estimated_tokens", "actual_tokens", "created_at"]
            self._send_json(200, dict(zip(cols, row)))

        def _handle_capability(self):
            # Advisory shadow-review rows carry a quality score but are not
            # binding evidence: including them would move both this average
            # and its sample count (gh:#5821).
            from synlynk.shadow_review_projection import BINDING_EXCLUSION_SQL

            conn = _pkg("_get_db")()
            try:
                rows = conn.execute(
                    "SELECT agent, engg_domain, AVG(quality), COUNT(*) "
                    f"FROM capability_ratings WHERE {BINDING_EXCLUSION_SQL} "
                    "GROUP BY agent, engg_domain"
                ).fetchall()
            finally:
                conn.close()
            result = [
                {"agent": r[0], "domain": r[1], "avg_quality": r[2], "count": r[3]}
                for r in rows
            ]
            self._send_json(200, result)

        def _handle_sentinel(self):
            sentinel_file = daemon_instance.sentinel_path
            alerts = _pkg("_read_sentinel_alerts")(sentinel_path=sentinel_file)
            self._send_json(200, alerts)

        def _handle_checkpoint(self):
            with daemon_instance._context_lock:
                _pkg("generate_context")()
            self._send_json(200, {"regenerated": True})

    return DaemonHTTPHandler

def _daemon_install_service(daemon_instance) -> None:
    import textwrap as _textwrap

    package_path = _daemon_package_path()
    if _is_disposable_worktree_path(package_path):
        raise RuntimeError(
            "refusing to install the daemon service from a disposable worktree: "
            f"{package_path}"
        )
    python_path = os.path.abspath(sys.executable)
    home = os.path.expanduser("~")
    caller_root = _daemon_caller_path()
    if _is_disposable_worktree_path(caller_root):
        raise RuntimeError(
            "refusing to install the daemon service with a disposable worktree as its "
            f"workspace root: {caller_root}"
        )
    workspace_root = _repo_common_dir()
    service_command = [python_path, "-m", "synlynk", "daemon", "run"]

    def _run_checked(command, **kwargs):
        result = subprocess.run(command, check=False, **kwargs)
        if getattr(result, "returncode", 0) != 0:
            raise RuntimeError(
                f"service command failed ({result.returncode}): {' '.join(command)}"
            )
        return result

    try:
        from synlynk._constants import augment_path_for_harnesses

        service_path = augment_path_for_harnesses(os.environ.get("PATH"))

        if sys.platform == "darwin":
            launchagents_dir = os.path.join(home, "Library", "LaunchAgents")
            os.makedirs(launchagents_dir, exist_ok=True)
            log_dir = os.path.join(home, ".synlynk")
            os.makedirs(log_dir, exist_ok=True)
            plist_path = os.path.join(launchagents_dir, "com.synlynk.daemon.plist")
            log_path = os.path.join(log_dir, "launchd.log")
            plist = _textwrap.dedent(f"""\
                <?xml version="1.0" encoding="UTF-8"?>
                <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
                <plist version="1.0">
                  <dict>
                    <key>Label</key>
                    <string>com.synlynk.daemon</string>
                    <key>ProgramArguments</key>
                    <array>
                      <string>{service_command[0]}</string>
                      <string>-m</string>
                      <string>synlynk</string>
                      <string>daemon</string>
                      <string>run</string>
                    </array>
                    <key>WorkingDirectory</key>
                    <string>{workspace_root}</string>
                    <key>EnvironmentVariables</key>
                    <dict>
                      <key>SYNLYNK_DAEMON_WORKSPACE_ROOT</key>
                      <string>{workspace_root}</string>
                      <key>SYNLYNK_AUTONOMOUS</key>
                      <string>1</string>
                      <key>PATH</key>
                      <string>{service_path}</string>
                    </dict>
                    <key>RunAtLoad</key>
                    <true/>
                    <key>KeepAlive</key>
                    <true/>
                    <key>ThrottleInterval</key>
                    <integer>30</integer>
                    <key>StandardOutPath</key>
                    <string>{log_path}</string>
                    <key>StandardErrorPath</key>
                    <string>{log_path}</string>
                  </dict>
                </plist>
            """)
            with open(plist_path, "w", encoding="utf-8") as f:
                f.write(plist)
            # launchctl refuses to load a label that remains registered after
            # a prior failed/exited instance.  Best-effort unload makes every
            # install a clean reload; a first install naturally has nothing to
            # unload and its non-zero result is intentionally ignored.
            subprocess.run(
                ["launchctl", "unload", plist_path],
                check=False,
                capture_output=True,
            )
            _run_checked(["launchctl", "load", "-w", plist_path])
            print(f"  ✓ installed launchd service: {plist_path}")
            return

        if shutil.which("systemctl"):
            unit_dir = os.path.join(home, ".config", "systemd", "user")
            os.makedirs(unit_dir, exist_ok=True)
            synlynk_dir = os.path.join(home, ".synlynk")
            os.makedirs(synlynk_dir, exist_ok=True)
            unit_path = os.path.join(unit_dir, "synlynk-daemon.service")
            unit = _textwrap.dedent(f"""\
                [Unit]
                Description=Synlynk daemon
                After=default.target

                [Service]
                Type=simple
                WorkingDirectory={workspace_root}
                ExecStart={python_path} -m synlynk daemon run
                Environment=SYNLYNK_DAEMON_WORKSPACE_ROOT={workspace_root}
                Environment=SYNLYNK_AUTONOMOUS=1
                Environment=PATH={service_path}
                Restart=on-failure
                RestartSec=30

                [Install]
                WantedBy=default.target
            """)
            with open(unit_path, "w", encoding="utf-8") as f:
                f.write(unit)
            _run_checked(["systemctl", "--user", "enable", "--now", "synlynk-daemon"])
            print(f"  ✓ installed systemd user service: {unit_path}")
            return

        synlynk_dir = os.path.join(home, ".synlynk")
        os.makedirs(synlynk_dir, exist_ok=True)
        entry = f"@reboot SYNLYNK_AUTONOMOUS=1 {python_path} -m synlynk daemon start"
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        current = result.stdout if result.returncode == 0 else ""
        if entry not in current:
            new_crontab = current.rstrip("\n")
            if new_crontab:
                new_crontab += "\n"
            new_crontab += entry + "\n"
            _run_checked(["crontab", "-"], input=new_crontab, text=True)
        print("  ✓ installed @reboot crontab entry")
    except FileNotFoundError:
        print("  not installed")


def _daemon_service_path() -> Optional[str]:
    """Return the expected launchd/systemd unit path for the synlynk daemon."""
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "LaunchAgents", "com.synlynk.daemon.plist")
    if shutil.which("systemctl") or os.path.exists("/run/systemd/system"):
        return os.path.join(home, ".config", "systemd", "user", "synlynk-daemon.service")
    return None


def _daemon_service_installed() -> bool:
    path = _daemon_service_path()
    return bool(path and os.path.exists(path))


def _daemon_service_registration() -> Optional[bool]:
    """Return whether the configured service is registered, if detectable."""
    try:
        if sys.platform == "darwin":
            result = subprocess.run(
                ["launchctl", "print", f"gui/{os.getuid()}/com.synlynk.daemon"],
                capture_output=True,
                text=True,
                check=False,
            )
            return result.returncode == 0
        if shutil.which("systemctl"):
            result = subprocess.run(
                ["systemctl", "--user", "is-enabled", "synlynk-daemon"],
                capture_output=True,
                text=True,
                check=False,
            )
            return result.returncode == 0
    except OSError:
        return False
    return None


def _probe_pidfile_health(pidfile: str) -> str:
    """Return 'running', 'stopped', or 'zombie' for an arbitrary daemon pidfile."""
    probe = WatchDaemon.__new__(WatchDaemon)
    probe.pidfile = pidfile
    return WatchDaemon._health(probe)

def _daemon_uninstall_service() -> None:
    home = os.path.expanduser("~")

    try:
        if sys.platform == "darwin":
            plist_path = os.path.join(home, "Library", "LaunchAgents", "com.synlynk.daemon.plist")
            subprocess.run(["launchctl", "unload", plist_path], check=False)
            os.remove(plist_path)
            print(f"  ✓ uninstalled launchd service: {plist_path}")
            return

        if shutil.which("systemctl"):
            unit_path = os.path.join(home, ".config", "systemd", "user", "synlynk-daemon.service")
            subprocess.run(["systemctl", "--user", "disable", "--now", "synlynk-daemon"], check=False)
            os.remove(unit_path)
            print(f"  ✓ uninstalled systemd user service: {unit_path}")
            return

        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        current = result.stdout if result.returncode == 0 else ""
        filtered = "\n".join(
            line for line in current.splitlines()
            if not (line.strip().startswith("@reboot ") and line.strip().endswith(" daemon start"))
        )
        if filtered:
            filtered += "\n"
        subprocess.run(["crontab", "-"], input=filtered, text=True, check=False)
        print("  ✓ uninstalled @reboot crontab entry")
    except FileNotFoundError:
        print("  not installed")

def _make_relay_handler(subscribers: list, sub_lock) -> type:
    """Returns an HTTP handler class for the stateless relay broker."""
    import http.server as _http
    import json as _json
    import queue as _queue_mod

    class RelayHandler(_http.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # suppress access logs

        def do_GET(self):
            if self.path == "/health":
                self._send_json({"ok": True})
            elif self.path == "/events":
                self._stream_sse()
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/publish":
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                try:
                    event = _json.loads(body)
                except ValueError:
                    self.send_error(400, "invalid JSON")
                    return
                data = f"data: {_json.dumps(event)}\n\n"
                with sub_lock:
                    dead = []
                    for q in subscribers:
                        try:
                            q.put_nowait(data)
                        except _queue_mod.Full:
                            pass  # slow subscriber — skip event, keep alive
                        except Exception:
                            dead.append(q)
                    for d in dead:
                        subscribers.remove(d)
                    fans = len(subscribers)
                self._send_json({"ok": True, "fans": fans})
            else:
                self.send_error(404)

        def _send_json(self, obj):
            body = _json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _stream_sse(self):
            import queue as _q
            q = _q.Queue(maxsize=256)
            with sub_lock:
                subscribers.append(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    try:
                        data = q.get(timeout=30)
                        self.wfile.write(data.encode())
                        self.wfile.flush()
                    except _q.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except Exception:
                pass
            finally:
                with sub_lock:
                    try:
                        subscribers.remove(q)
                    except ValueError:
                        pass

    return RelayHandler

class SynlynkRelay:
    """Stateless HTTP relay broker for synlynk node events."""

    RELAY_PORT = 27472

    def __init__(self, port: int = None):
        import threading as _threading
        self.port = port or self.RELAY_PORT
        self._subscribers: list = []
        self._sub_lock = _threading.Lock()
        self._server = None

    def start(self) -> None:
        """Starts the relay HTTP server in a background thread."""
        import http.server as _http
        import threading as _threading

        handler = _make_relay_handler(self._subscribers, self._sub_lock)
        self._server = _http.HTTPServer(("", self.port), handler)
        t = _threading.Thread(target=self._server.serve_forever, daemon=True)
        t.start()
        print(f"  {_pkg('_GREEN')}✓{_pkg('_RESET')} Relay started on port {self.port}")
        print(f"  {_pkg('_DIM')}Subscribe: GET http://localhost:{self.port}/events{_pkg('_RESET')}")
        print(f"  {_pkg('_DIM')}Publish:   POST http://localhost:{self.port}/publish{_pkg('_RESET')}")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            self._server.shutdown()
            print("\n  Relay stopped.")

    def is_alive(self, relay_url: str = None) -> bool:
        """Checks if the relay at relay_url (or localhost) is responding."""
        import urllib.request as _req

        url = relay_url or f"http://localhost:{self.port}/health"
        try:
            _req.urlopen(url, timeout=1)
            return True
        except Exception:
            return False

class SynlynkDaemon(WatchDaemon):
    """Always-running daemon: mtime polling + HTTP API + persistent job queue.

    Subclasses WatchDaemon (double-fork, pidfile, mtime loop) and adds:
    - HTTP server thread on localhost:27471
    - _reconcile_daemon_jobs() + _dispatch_ready_jobs() on each poll tick
    """

    HTTP_PORT = 27471
    _already_running_message = "  synlynk daemon is already running."
    _started_message = "  ● synlynk daemon started."
    _child_entry_point = "synlynk.daemon._synlynk_daemon_child_main"

    def __init__(self, autonomous: bool = False):
        import threading as _threading
        super().__init__()
        self.pidfile = os.path.join(self.workspace_root, ".synlynk", "daemon.pid")
        self.logfile = os.path.join(self.workspace_root, ".synlynk", "daemon.log")
        self._start_time = time.time()
        self._context_lock = _threading.Lock()
        self.autonomous = autonomous
        self._last_autonomous_run = 0.0
        self._last_autonomy_pass_at = 0.0
        self._last_dispatch_count = 0
        # Bind request handlers to the workspace that created this daemon;
        # relative CWD resolution is unsafe for linked worktrees.
        self.sentinel_path = os.path.join(self.workspace_root, ".synlynk", "sentinel.md")
        self.start_revision = _current_repo_revision(self.workspace_root)
        self.revision_file = os.path.join(self.workspace_root, ".synlynk", "daemon.revision")
        if self.start_revision:
            try:
                os.makedirs(os.path.dirname(self.revision_file), exist_ok=True)
                with open(self.revision_file, "w") as f:
                    f.write(self.start_revision + "\n")
            except OSError:
                pass

    def _health(self) -> str:
        """Retain daemon health semantics; issue #2537 hardens the watch CLI."""
        lock_path = _daemon_lock_path(self.pidfile)
        owner_pid = _daemon_lock_owner_pid(lock_path)
        if owner_pid == os.getpid():
            owner_pid = None
        if not os.path.exists(self.pidfile):
            return "running" if _pid_is_alive(owner_pid) else "stopped"
        try:
            with open(self.pidfile) as f:
                pid = int(f.read().strip())
            os.kill(pid, 0)
            return "running"
        except (ProcessLookupError, ValueError, OSError):
            return "running" if _pid_is_alive(owner_pid) else "zombie"

    def _autonomous_tick(self) -> None:
        """Run one bounded heal/TPM pass and leave an SRE heartbeat."""
        errors = []
        try:
            from synlynk.heal import cmd_heal
            cmd_heal(batch_size=1, auto_merge=False)
        except Exception as exc:
            errors.append(f"cmd_heal: {exc}")
            _traceback.print_exc()

        try:
            from synlynk.tpm_sweep import run_tpm_wake_cycle
            run_tpm_wake_cycle()
        except Exception as exc:
            errors.append(f"tpm_wake: {exc}")
            _traceback.print_exc()

        try:
            # GA autonomy ladder T8: the PR-flow tick used to live in a
            # session-only cron that expired after 7 days. It is opt-in and
            # observe-only unless .synlynk/config.json enables act mode.
            from synlynk.daemon_tick import tick_wake_hook
            tick_wake_hook()
        except Exception as exc:
            errors.append(f"daemon_tick: {exc}")
            _traceback.print_exc()

        try:
            from contextlib import closing
            from synlynk import _get_db, coordinator

            with closing(_get_db()) as conn:
                coordinator.recover(conn)
                coordinator.enforce_deadlines(conn)
        except Exception as exc:
            errors.append(f"coordination: {exc}")
            _traceback.print_exc()

        if errors:
            log_telemetry_event({
                "event": "sre_heartbeat",
                "status": "degraded",
                "component": "autonomous_loop",
                "error": "; ".join(errors),
            })
        else:
            log_telemetry_event({
                "event": "sre_heartbeat",
                "status": "ok",
                "component": "autonomous_loop",
            })

    def _run_capability_watch_tick(self, config: dict) -> None:
        """Run due capability checks from the daemon cadence.

        CLI startup also triggers this check, but a continuously running
        daemon must provide the cadence when no interactive commands run.
        """
        conn = None
        try:
            from synlynk.capability_watch import maybe_trigger_staleness_checks

            conn = _pkg("_get_db")()
            maybe_trigger_staleness_checks(conn, config)
        except Exception as exc:
            _write_sentinel_alert(
                "ERROR",
                "CAPABILITY_WATCH_FAILED",
                f"Daemon capability watch tick failed: {exc}. Check daemon.log and state.db.",
                self.sentinel_path,
            )
        finally:
            if conn is not None:
                conn.close()

    def _run_quota_calibration_tick(self, config: dict) -> None:
        """Runs automatic quota calibration from the daemon cadence.

        calibrate_and_update_quota previously had no scheduled caller (only
        the manual `synlynk quota calibrate` CLI command) and so silently
        never ran unless a human remembered to invoke it (v0.26.9). This
        mirrors _run_capability_watch_tick's structure: staleness gating
        lives in the called function/module, not here.
        """
        conn = None
        try:
            from synlynk.quota import is_quota_calibration_stale, maybe_calibrate_quota

            conn = _pkg("_get_db")()
            if is_quota_calibration_stale(conn, threshold_hours=24):
                maybe_calibrate_quota(conn=conn)
        except Exception as exc:
            _write_sentinel_alert(
                "ERROR",
                "QUOTA_CALIBRATION_TICK_FAILED",
                f"Daemon quota calibration tick failed: {exc}. Check daemon.log and state.db.",
                self.sentinel_path,
            )
        finally:
            if conn is not None:
                conn.close()

    def _maybe_run_autonomy_pass(self, launched: int) -> None:
        """Hybrid interval+idle trigger for the backlog/scheduling autonomy pass.

        Both triggers call the exact same _autonomy_pass() -- no divergent
        logic path. Resets the interval timer on every actual run so the
        two triggers can't double-fire back to back in the same tick.
        """
        import time as _time

        now = _time.time()
        interval_elapsed = (
            now - self._last_autonomy_pass_at
        ) >= _autonomy_pass_interval_seconds()

        idle_transition = False
        if self._last_dispatch_count > 0 and launched == 0:
            conn = None
            try:
                conn = _pkg("_get_db")()
                row = conn.execute(
                    "SELECT COUNT(*) FROM daemon_jobs WHERE status IN ('queued','running')"
                ).fetchone()
                idle_transition = bool(row and row[0] == 0)
            except Exception:
                idle_transition = False
            finally:
                if conn is not None:
                    conn.close()

        if interval_elapsed or idle_transition:
            try:
                _autonomy_pass()
            except Exception:
                import traceback as _traceback
                _traceback.print_exc()
            self._last_autonomy_pass_at = now

        self._last_dispatch_count = launched

    def _prepare_start(self) -> None:
        # Existence alone is a stale-pidfile false positive (gh:#2333) —
        # require a live process, same liveness rule as WatchDaemon._health().
        watch_pidfile = _daemon_state_path(
            "watch.pid", workspace_root=self.workspace_root
        )
        watch_alive = False
        if os.path.exists(watch_pidfile):
            try:
                with open(watch_pidfile) as f:
                    watch_pid = int(f.read().strip())
            except (OSError, ValueError):
                watch_pid = None
            watch_alive = _pid_is_alive(watch_pid)
            if not watch_alive:
                # Also honour a live lock owner (child mid-start) the way
                # WatchDaemon._health() does, without treating the caller's
                # own PID as evidence of a concurrent watch.
                lock_owner = _daemon_lock_owner_pid(_daemon_lock_path(watch_pidfile))
                if lock_owner and lock_owner != os.getpid():
                    watch_alive = _pid_is_alive(lock_owner)
        if watch_alive:
            print("  ⚠ synlynk watch is also running — both will poll project-docs/.")
        if self.autonomous:
            os.environ["SYNLYNK_AUTONOMOUS"] = "1"

    def _reconcile_orphans_on_startup(self) -> None:
        """Reap dead orphaned daemon_jobs left behind by a prior daemon crash (#349).

        Alive orphans are adopted in place: ``_reconcile_daemon_jobs`` leaves
        still-running PIDs as ``status='running'`` so the new daemon monitors
        them. Dead PIDs are settled via the shared GTV path (failed /
        failed_unverified / timed_out / …) rather than a divergent local rule.
        """
        try:
            _reconcile_daemon_jobs()
        except Exception:
            import traceback as _traceback
            _traceback.print_exc()

    def _resolve_live_pid(self) -> Optional[int]:
        """Resolve a live PID for this daemon: pidfile, then lock owner, then
        whatever process is listening on the daemon's HTTP port.

        Pidfile is the primary source of truth; the lock-owner and port-listener
        fallbacks exist because SynlynkDaemon._health() can already consider the
        daemon "running" via those signals alone when the pidfile is absent or
        stale. Shared between stop() (unchanged behavior) and status() (gh:#2553,
        which previously opened the pidfile unconditionally once _is_running()
        passed, raising FileNotFoundError on exactly this fallback path).
        """
        lock_path = _daemon_lock_path(self.pidfile)
        owner_pid = _daemon_lock_owner_pid(lock_path)
        pid = None
        if os.path.exists(self.pidfile):
            try:
                with open(self.pidfile) as f:
                    pid = int(f.read().strip())
            except (OSError, ValueError):
                pass

        if owner_pid == os.getpid():
            owner_pid = None
        target_pid = pid if (pid and _pid_is_alive(pid)) else (owner_pid if _pid_is_alive(owner_pid) else None)
        if not target_pid:
            # Guard against probing or reclaiming unrelated processes on the default port:
            # Under test environments or when using default HTTP_PORT, verify workspace match.
            if not (os.environ.get("SYNLYNK_TEST_PROJECT_DIR") == "1" and self.HTTP_PORT == SynlynkDaemon.HTTP_PORT):
                port_pid = _find_pid_listening_on_port(self.HTTP_PORT)
                if port_pid and _pid_is_alive(port_pid) and port_pid != os.getpid():
                    if self.HTTP_PORT == SynlynkDaemon.HTTP_PORT:
                        if _process_matches_workspace(port_pid, self.workspace_root):
                            target_pid = port_pid
                    else:
                        target_pid = port_pid
        return target_pid

    def stop(self) -> None:
        target_pid = self._resolve_live_pid()
        lock_path = _daemon_lock_path(self.pidfile)
        start_file = self.pidfile.replace(".pid", ".start")
        heartbeat = self.pidfile.replace(".pid", ".heartbeat")

        if not target_pid:
            cleaned = False
            if os.path.exists(heartbeat):
                try:
                    os.remove(heartbeat)
                    cleaned = True
                except OSError:
                    pass
            if os.path.exists(self.pidfile):
                try:
                    os.remove(self.pidfile)
                    cleaned = True
                except OSError:
                    pass
            if os.path.exists(start_file):
                try:
                    os.remove(start_file)
                    cleaned = True
                except OSError:
                    pass
            if os.path.exists(lock_path):
                lock_fh = _try_acquire_daemon_lock(lock_path, blocking=False)
                if lock_fh is not None:
                    _release_daemon_lock(lock_fh)
                    try:
                        os.remove(lock_path)
                        cleaned = True
                    except OSError:
                        pass
            if cleaned:
                print("  ✦ daemon not running (cleaned stale lock/pidfile).")
            else:
                print("  ✦ daemon not running")
            return

        try:
            os.kill(target_pid, 15)
            for _ in range(10):
                if not _pid_is_alive(target_pid):
                    break
                time.sleep(0.1)
            if _pid_is_alive(target_pid):
                try:
                    os.kill(target_pid, 9)
                except OSError:
                    pass
            if os.path.exists(self.pidfile):
                os.remove(self.pidfile)
            if os.path.exists(heartbeat):
                os.remove(heartbeat)
            if os.path.exists(start_file):
                os.remove(start_file)
            if os.path.exists(lock_path):
                lock_fh = _try_acquire_daemon_lock(lock_path, blocking=False)
                if lock_fh is not None:
                    _release_daemon_lock(lock_fh)
                    try:
                        os.remove(lock_path)
                    except OSError:
                        pass
            print("  ✓ synlynk daemon stopped.")
        except (ProcessLookupError, ValueError):
            if os.path.exists(heartbeat):
                try:
                    os.remove(heartbeat)
                except OSError:
                    pass
            if os.path.exists(self.pidfile):
                try:
                    os.remove(self.pidfile)
                except OSError:
                    pass
            if os.path.exists(start_file):
                try:
                    os.remove(start_file)
                except OSError:
                    pass
            if os.path.exists(lock_path):
                lock_fh = _try_acquire_daemon_lock(lock_path, blocking=False)
                if lock_fh is not None:
                    _release_daemon_lock(lock_fh)
                    try:
                        os.remove(lock_path)
                    except OSError:
                        pass
            print("  ✦ daemon not running (cleaned stale pidfile).")
        except OSError as e:
            print(f"  Error stopping daemon: {e}")

    def _print_not_running(self) -> None:
        stale_pidfile = os.path.exists(self.pidfile)
        if stale_pidfile:
            os.remove(self.pidfile)
        print("  ✦ synlynk daemon not running")
        if stale_pidfile:
            print("    stale pidfile cleaned")
        if _daemon_service_installed():
            registration = _daemon_service_registration()
            registration_text = (
                "registered" if registration is True
                else "not registered" if registration is False
                else "registration unknown"
            )
            print(
                f"    service: installed ({registration_text}) but process is not healthy"
            )
        else:
            print("    service: not installed")
        print("    Tip: run 'synlynk daemon --install-service' to supervise and auto-start across reboots.")

    def status(self) -> None:
        # _health() treats a missing pidfile as running only for a live lock
        # owner. A live HTTP-port listener is still daemon evidence (same
        # fallback stop() already uses). Consult it before the not-running
        # branch so gh:#2553's port-only case reports degraded running
        # instead of "not running".
        if not self._is_running() and self._resolve_live_pid() is None:
            self._print_not_running()
            return
        pidfile_pid = None
        if os.path.exists(self.pidfile):
            try:
                with open(self.pidfile) as f:
                    pidfile_pid = int(f.read().strip())
            except (OSError, ValueError):
                pidfile_pid = None

        degraded = pidfile_pid is None
        pid = pidfile_pid if pidfile_pid is not None else self._resolve_live_pid()

        if pid is None:
            # _is_running() and _resolve_live_pid() disagree (e.g. the lock
            # owner died between the two checks): no safe PID to report.
            self._print_not_running()
            return

        start_file = self.pidfile.replace(".pid", ".start")
        try:
            with open(start_file) as f:
                start_time = float(f.read().strip())
        except (OSError, ValueError):
            start_time = time.time()
        uptime_s = int(time.time() - start_time)
        h, rem = divmod(uptime_s, 3600)
        m = rem // 60
        uptime_str = f"{h}h {m}m" if h else f"{m}m"
        conn = _pkg("_get_db")()
        try:
            counts = {s: conn.execute(
                "SELECT COUNT(*) FROM daemon_jobs WHERE status=?", (s,)
            ).fetchone()[0] for s in ("queued", "running", "done", "failed", "permission_denied")}
        finally:
            conn.close()
        print(f"  ✦ synlynk daemon running  (pid {pid}, up {uptime_str})")
        print(f"    jobs: {counts['queued']} queued · {counts['running']} running "
              f"· {counts['done']} done · {counts['failed']} failed · {counts['permission_denied']} permission_denied")
        print(f"    http: http://localhost:{self.HTTP_PORT}")
        apps_dir = str(resolve_github_apps_dir(self.workspace_root))
        now = time.time()
        for config_path in sorted(glob.glob(os.path.join(apps_dir, "*.json"))):
            if config_path.endswith(".token.json"):
                continue
            role = os.path.basename(config_path)[:-len(".json")]
            try:
                with open(config_path, encoding="utf-8") as f:
                    app_config = json.load(f)
                if (app_config.get("installation_id") and
                        not os.path.exists(os.path.join(apps_dir, f"{role}.token.json"))):
                    print(f"    no token cache {role}: [MISSING]")
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        for cache_path in sorted(glob.glob(os.path.join(apps_dir, "*.token.json"))):
            role = os.path.basename(cache_path)[:-len(".token.json")]
            try:
                with open(cache_path, encoding="utf-8") as f:
                    cache = json.load(f)
                expires_at = float(cache["expires_at"])
                age = max(0, int(now - os.path.getmtime(cache_path)))
                expiry = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(expires_at))
                expired = " [EXPIRED]" if expires_at <= now else ""
                print(f"    token cache {role}: age {age}s · expires {expiry}{expired}")
            except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
                print(f"    token cache {role}: unavailable [EXPIRED]")
        heartbeat = self.pidfile.replace(".pid", ".heartbeat")
        try:
            with open(heartbeat, encoding="utf-8") as f:
                heartbeat_timestamp = float(f.read().strip())
            heartbeat_age = max(0, int(now - heartbeat_timestamp))
            print(f"    heartbeat: {heartbeat_age}s ago")
            if heartbeat_age > 120:
                print("    [WEDGED] heartbeat is stale")
        except (OSError, ValueError):
            print("    heartbeat: unavailable [WEDGED]")
        if degraded:
            print("    (pidfile missing — reporting degraded evidence)")

    def _record_heartbeat(self) -> None:
        """Write current timestamp to heartbeat file for dead-man's switch."""
        hb_path = self.pidfile.replace(".pid", ".heartbeat")
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(hb_path) or ".", delete=False) as f:
                tmp_path = f.name
                f.write(str(time.time()))
            os.replace(tmp_path, hb_path)
        except OSError:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    def _safe_autonomous_tick(self) -> bool:
        """Run autonomous tick inside robust exception boundary."""
        try:
            self._autonomous_tick()
            return True
        except Exception:
            _traceback.print_exc()
            return False

    def _run_loop(self) -> None:
        import threading as _threading
        import http.server as _http_server
        import traceback as _traceback

        class _ReuseAddrHTTPServer(_http_server.HTTPServer):
            allow_reuse_address = True

        local_http_auth.ensure_local_token()
        handler_class = _make_daemon_handler(self)
        try:
            http_server = _ReuseAddrHTTPServer(("127.0.0.1", self.HTTP_PORT), handler_class)
            t = _threading.Thread(target=http_server.serve_forever, daemon=True)
            t.start()
        except OSError as exc:
            print(
                f"  ⚠ Failed to bind HTTP server on port {self.HTTP_PORT}: {exc}",
                file=sys.stderr,
            )
            if os.path.exists(self.pidfile):
                try:
                    os.remove(self.pidfile)
                except OSError:
                    pass
            if self._lock_fh is not None:
                _release_daemon_lock(self._lock_fh)
                self._lock_fh = None
            try:
                _write_sentinel_alert(
                    "ERROR",
                    "DAEMON_PORT_CONFLICT",
                    f"Daemon HTTP server failed to bind 127.0.0.1:{self.HTTP_PORT}: {exc}. "
                    "Another process may be using this port. Run 'synlynk daemon stop' to reclaim.",
                    self.sentinel_path,
                )
            except Exception:
                pass
            return

        try:  # gh:#6176 stack dump when the heartbeat goes stale
            from synlynk.daemon_stall_dump import start_stall_watchdog
            start_stall_watchdog(self.pidfile.replace(".pid", ".heartbeat"),
                                 os.path.dirname(self.pidfile))
        except Exception:
            _traceback.print_exc()

        config = _pkg("load_config")()
        max_parallel = config.get("max_parallel", 4)
        interval = config.get("watch_interval_seconds", 30)
        last_mtimes = self._get_mtimes("project-docs")
        # Defer the initial refresh until the detached daemon has completed
        # its setup. The caller of daemon start must not wait for
        # openssl signing or a GitHub API request.
        try:
            self._refresh_github_tokens()
        except Exception:
            _traceback.print_exc()
        last_token_refresh = 0.0
        last_quota_poll = 0.0
        while True:
            try:
                time.sleep(interval)
                current_mtimes = self._get_mtimes("project-docs")
                changed = [f for f in current_mtimes
                           if current_mtimes[f] != last_mtimes.get(f)]
                if changed:
                    time.sleep(self.settle_seconds)
                    try:
                        with self._context_lock:
                            self.on_change(changed[0])
                    except Exception:
                        _traceback.print_exc()
                    last_mtimes = self._get_mtimes("project-docs")
                if self.autonomous and time.time() - self._last_autonomous_run >= max(interval, 60):
                    self._safe_autonomous_tick()
                    self._last_autonomous_run = time.time()
                try:
                    self._run_capability_watch_tick(config)
                except Exception:
                    _traceback.print_exc()
                try:
                    self._run_quota_calibration_tick(config)
                except Exception:
                    _traceback.print_exc()
                # gh:#6176: _reconcile_daemon_jobs() gets its own try/except
                # (like every sibling tick step above) so a persistent
                # failure there can no longer skip the dead-man's-switch
                # heartbeat write below -- previously the heartbeat was
                # sequenced after reconcile inside the same try, so a
                # repeatedly-raising reconcile silently skipped the
                # heartbeat every tick while the process itself stayed
                # alive and the loop kept spinning. (GitHub token refresh
                # was never affected by this: it's a separate,
                # independently try/except-guarded statement later in the
                # loop body, outside this shared try, so it already ran on
                # every tick regardless of reconcile's outcome.)
                try:
                    _reconcile_daemon_jobs()
                except OSError as exc:
                    if exc.errno == errno.EMFILE:
                        print(
                            f"  ✗ daemon loop stopping: too many open files (EMFILE): {exc}",
                            file=sys.stderr,
                        )
                        raise SystemExit(1) from exc
                    _traceback.print_exc()
                except Exception:
                    _traceback.print_exc()
                try:
                    self._record_heartbeat()
                except OSError as exc:
                    if exc.errno == errno.EMFILE:
                        print(
                            f"  ✗ daemon loop stopping: too many open files (EMFILE): {exc}",
                            file=sys.stderr,
                        )
                        raise SystemExit(1) from exc
                    _traceback.print_exc()
                except Exception:
                    _traceback.print_exc()
                try:
                    launched = _dispatch_ready_jobs(max_parallel=max_parallel)
                except OSError as exc:
                    if exc.errno == errno.EMFILE:
                        print(
                            f"  ✗ daemon loop stopping: too many open files (EMFILE): {exc}",
                            file=sys.stderr,
                        )
                        raise SystemExit(1) from exc
                    _traceback.print_exc()
                    launched = 0
                except Exception:
                    _traceback.print_exc()
                    launched = 0
                try:
                    self._maybe_run_autonomy_pass(launched)
                except Exception:
                    _traceback.print_exc()
                current_rev = _current_repo_revision(self.workspace_root)
                if self.start_revision and current_rev and current_rev != self.start_revision:
                    try:
                        _write_sentinel_alert(
                            "WARN",
                            "RUNTIME_REVISION_DRIFT",
                            f"Daemon was started at commit {self.start_revision[:8]}, but repo HEAD is at {current_rev[:8]}. "
                            "Restart daemon (synlynk watch restart) to load latest code.",
                            self.sentinel_path,
                        )
                    except Exception:
                        pass
                if time.time() - last_token_refresh >= self.token_refresh_interval_seconds:
                    try:
                        self._refresh_github_tokens()
                    except Exception:
                        _traceback.print_exc()
                    last_token_refresh = time.time()
                # T0 (gh:#6184): poll on the *configured* interval. A hardcoded
                # 900s here would silently contradict a tighter configured
                # staleness TTL, leaving every snapshot permanently stale.
                if time.time() - last_quota_poll >= _quota_poll_interval_seconds():
                    try:
                        from synlynk.quota_capture import poll_once
                        poll_once()
                    except Exception:
                        _traceback.print_exc()
                    last_quota_poll = time.time()
            except OSError as exc:
                if exc.errno == errno.EMFILE:
                    print(
                        f"  ✗ daemon loop stopping: too many open files (EMFILE): {exc}",
                        file=sys.stderr,
                    )
                    raise SystemExit(1) from exc
                _traceback.print_exc()
            except Exception:
                _traceback.print_exc()


Daemon = SynlynkDaemon


def _synlynk_daemon_child_main(*, blocking_lock: bool = True) -> None:
    os.chdir(_repo_common_dir(strict=True))
    d = SynlynkDaemon(autonomous=os.environ.get("SYNLYNK_AUTONOMOUS") == "1")
    # Acquire the lifetime lock before publishing the pidfile so a foreground
    # service cannot overwrite the identity of an already-running daemon.
    d._lock_fh = _try_acquire_daemon_lock(
        _daemon_lock_path(d.pidfile), blocking=blocking_lock
    )
    if d._lock_fh is None:
        print("  synlynk daemon is already running.", file=sys.stderr)
        return
    with open(d.pidfile, "w") as f:
        f.write(str(os.getpid()))
    start_time = time.time()
    d._start_time = start_time
    start_file = d.pidfile.replace(".pid", ".start")
    with open(start_file, "w") as f:
        f.write(str(start_time))
    d._record_heartbeat()
    # Crash-recovery pass: settle dead orphans / adopt still-alive ones before
    # the poll loop begins, so reconciliation is not stuck waiting for a
    # daemon that already died (#349).
    d._reconcile_orphans_on_startup()
    d._run_loop()


def _synlynk_daemon_foreground_main() -> None:
    """Run the daemon in the current process for launchd/systemd supervision."""
    _synlynk_daemon_child_main(blocking_lock=False)

def cmd_relay_start(port: int = None) -> None:
    """Starts the relay broker in the foreground (Ctrl-C to stop)."""
    relay = SynlynkRelay(port=port)
    relay.start()

def cmd_relay_broadcast(kind: str, body: str, relay_url: str = None) -> None:
    """Publishes a broadcast event to the relay."""
    import json as _json
    import socket as _socket
    import urllib.request as _req

    url = relay_url or f"http://localhost:{SynlynkRelay.RELAY_PORT}/publish"
    event = _pkg("_build_relay_event")("broadcast", {
        "kind": kind,
        "body": body,
        "from": f"cli@{_socket.gethostname()}",
    })
    data = _json.dumps(event).encode()
    req = _req.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with _req.urlopen(req, timeout=5) as resp:
            result = _json.loads(resp.read())
        fans = result.get("fans", 0)
        print(f"  {_pkg('_GREEN')}✓{_pkg('_RESET')} broadcast sent ({kind}) → {fans} subscriber(s)")
    except Exception as e:
        print(f"  {_pkg('_YELLOW')}⚠{_pkg('_RESET')} relay not reachable: {e}")
        print(f"  Start relay: synlynk relay start")

def check_daemon_health(sentinel_path: Optional[str] = None) -> None:
    """Surface dead watch/synlynk daemons via sentinel (gh:#2261 self-health-check).

    Covers two failure modes:
    - zombie pidfile (process gone, pidfile left behind)
    - service unit installed but the detached/supervised process is not running
      (launchd KeepAlive does not recover a child that exited after the wrapper
      already returned success — the dormancy mode from gh:#2261)
    """
    watch = WatchDaemon()
    if watch._health() == "zombie":
        _write_sentinel_alert(
            "CRITICAL", "ZOMBIE_DAEMON",
            "Watch daemon pidfile exists but process is dead. "
            "Run: synlynk watch stop && synlynk watch start", sentinel_path=sentinel_path
        )
        print("  🚨 [ZOMBIE_DAEMON] Watch daemon is dead — "
              "run: synlynk watch stop && synlynk watch start")

    synlynk_pidfile = _daemon_state_path("daemon.pid")
    synlynk_health = _probe_pidfile_health(synlynk_pidfile)
    hb_file = synlynk_pidfile.replace(".pid", ".heartbeat") if synlynk_pidfile else None
    if hb_file and os.path.exists(hb_file) and synlynk_health == "running":
        try:
            with open(hb_file, encoding="utf-8") as f:
                last_hb = float(f.read().strip())
            age = time.time() - last_hb
            if age > 120:
                _write_sentinel_alert(
                    "CRITICAL", "DAEMON_FLATLINE",
                    f"Synlynk daemon is running but heartbeat flatlined ({age:.0f}s > 120s threshold). "
                    "Process may be hung. Run: synlynk daemon restart",
                    sentinel_path=sentinel_path,
                )
                print(f"  🚨 [DAEMON_FLATLINE] Synlynk daemon heartbeat flatlined ({age:.0f}s) — run: synlynk daemon restart")
        except Exception:
            pass

    if synlynk_health == "zombie":
        _write_sentinel_alert(
            "CRITICAL", "ZOMBIE_SYNLYNK_DAEMON",
            "Synlynk daemon pidfile exists but process is dead. "
            "Run: synlynk daemon stop && synlynk daemon start",
            sentinel_path=sentinel_path,
        )
        print("  🚨 [ZOMBIE_SYNLYNK_DAEMON] Synlynk daemon is dead — "
              "run: synlynk daemon stop && synlynk daemon start")
    elif synlynk_health == "stopped" and _daemon_service_installed():
        registration = _daemon_service_registration()
        registration_text = (
            "registered" if registration is True
            else "not registered" if registration is False
            else "registration unknown"
        )
        _write_sentinel_alert(
            "ERROR", "DAEMON_DETACHED_DEAD",
            "Synlynk daemon service is installed "
            f"({registration_text}) but the process is not running. "
            "A detached child can die after the launcher exits 0 with no "
            "KeepAlive recovery. Run: synlynk daemon start",
            sentinel_path=sentinel_path,
        )
        print("  🚨 [DAEMON_DETACHED_DEAD] Daemon service installed but process "
              "not running — run: synlynk daemon start")

def check_stall(sentinel_path: Optional[str] = None) -> None:
    """Writes WARN alert if .synlynk/state has been 'active' longer than exec_timeout_minutes."""
    state_file = ".synlynk/state"
    if not os.path.exists(state_file):
        return
    try:
        with open(state_file) as f:
            state = f.read().strip()
        if state != "active":
            return
        age_minutes = (time.time() - os.path.getmtime(state_file)) / 60
        timeout = _pkg("load_config")().get("exec_timeout_minutes", 30)
        if age_minutes > timeout:
            _write_sentinel_alert(
                "WARN", "STALL",
                f"Exec has been running for {age_minutes:.0f} min "
                f"(threshold: {timeout} min). May be stalled.", sentinel_path=sentinel_path
            )
            print(f"  ⚠ [STALL] Exec has been active for {age_minutes:.0f} min — "
                  f"consider checking or restarting.")
    except (IOError, OSError):
        pass
