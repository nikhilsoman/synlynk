"""User-space node disk health, log/backup pruning, and pytest retention checks."""

from __future__ import annotations

import configparser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import Callable

from synlynk._lazy import pkg as _pkg
from synlynk.autonomy import AutonomyLevel

DEFAULT_NODE_HEALTH_CONFIG: dict[str, int] = {
    "warn_free_pct": 20,
    "cleanup_free_pct": 15,
    "emergency_free_pct": 10,
    "daemon_log_max_mb": 20,
    "log_retention_days": 14,
    "backup_retention_days": 30,
    "keep_backups": 2,
}

_VALID_RETENTION_POLICIES = frozenset({"failed", "none"})

_EMERGENCY_CACHE_COMMANDS: tuple[list[str], ...] = (
    ["uv", "cache", "clean"],
    ["pip3", "cache", "purge"],
    ["npm", "cache", "clean", "--force"],
)


def _read_pytest_ini_policy(ini_path: Path) -> str | None:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(ini_path, encoding="utf-8")
    except (configparser.Error, OSError):
        return None
    if not parser.has_section("pytest"):
        return None
    value = parser.get("pytest", "tmp_path_retention_policy", fallback=None)
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


_TOML_SECTION_RE = re.compile(r"^\s*\[\s*([^\[\]]+?)\s*\]\s*(?:#.*)?$")
_TOML_STRING_KV_RE = re.compile(
    r"""^\s*([A-Za-z0-9_.-]+)\s*=\s*(?:"([^"\r\n]*)"|'([^'\r\n]*)')\s*(?:#.*)?$"""
)
_PYTEST_INI_OPT_TOML_KEYS = frozenset(
    {
        ("tool.pytest.ini_options", "tmp_path_retention_policy"),
        ("tool.pytest", "ini_options.tmp_path_retention_policy"),
        ("tool", "pytest.ini_options.tmp_path_retention_policy"),
    }
)


def _load_toml_module():
    """Return stdlib tomllib (3.11+) or optional tomli if installed."""
    try:
        import tomllib

        return tomllib
    except ImportError:
        try:
            import tomli  # type: ignore[import-not-found]

            return tomli
        except ImportError:
            return None


def _read_pyproject_policy_stdlib(toml_path: Path) -> str | None:
    """Fallback stdlib parser for pyproject.toml pytest retention policy on Python <3.11."""
    try:
        text = toml_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    current_section = ""
    ini_options_val: str | None = None
    has_ini_options_key = False
    pytest_val: str | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[["):
            current_section = ""
            continue
        sec_match = _TOML_SECTION_RE.match(raw_line)
        if sec_match:
            parts = [part.strip().strip("\"'") for part in sec_match.group(1).split(".")]
            current_section = ".".join(parts)
            continue
        kv_match = _TOML_STRING_KV_RE.match(raw_line)
        if not kv_match:
            continue
        key = kv_match.group(1)
        raw_val = kv_match.group(2) if kv_match.group(2) is not None else kv_match.group(3)
        normalized = raw_val.strip().lower() or None

        if (current_section, key) in _PYTEST_INI_OPT_TOML_KEYS:
            ini_options_val = normalized
            has_ini_options_key = True
        elif (current_section, key) == ("tool.pytest", "tmp_path_retention_policy"):
            pytest_val = normalized

    return ini_options_val if has_ini_options_key else pytest_val


def _read_pyproject_policy(toml_path: Path) -> str | None:
    toml_mod = _load_toml_module()
    if toml_mod is None:
        return _read_pyproject_policy_stdlib(toml_path)

    try:
        with toml_path.open("rb") as f:
            data = toml_mod.load(f)
    except (OSError, ValueError):
        return None

    if not isinstance(data, dict):
        return None
    tool_cfg = data.get("tool", {})
    if not isinstance(tool_cfg, dict):
        return None
    pytest_cfg = tool_cfg.get("pytest", {})
    if not isinstance(pytest_cfg, dict):
        return None
    ini_opts = pytest_cfg.get("ini_options", {})
    value = None
    if isinstance(ini_opts, dict):
        value = ini_opts.get("tmp_path_retention_policy")
    if value is None:
        value = pytest_cfg.get("tmp_path_retention_policy")
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def check_pytest_ini_retention(repo_root: str) -> dict:
    """Check whether pytest.ini or pyproject.toml sets bounded tmp_path retention."""
    root = Path(repo_root)
    ini_path = root / "pytest.ini"
    toml_path = root / "pyproject.toml"
    has_ini = ini_path.is_file()
    has_toml = toml_path.is_file()

    if not has_ini and not has_toml:
        return {
            "applicable": False,
            "configured": False,
            "source": None,
            "policy": None,
            "message": "No pytest.ini or pyproject.toml found",
        }

    candidates: list[tuple[str, str | None]] = []
    if has_ini:
        candidates.append(("pytest.ini", _read_pytest_ini_policy(ini_path)))
    if has_toml:
        candidates.append(("pyproject.toml", _read_pyproject_policy(toml_path)))

    for source, policy in candidates:
        if policy in _VALID_RETENTION_POLICIES:
            return {
                "applicable": True,
                "configured": True,
                "source": source,
                "policy": policy,
                "message": f"{source} configures tmp_path_retention_policy = {policy}",
            }

    found_source, found_policy = next(
        ((src, pol) for src, pol in candidates if pol is not None),
        (candidates[0][0], None),
    )
    if found_policy is not None:
        msg = (
            f"{found_source} sets tmp_path_retention_policy = {found_policy!r}; "
            "expected 'failed' to prevent $TMPDIR accumulation"
        )
    else:
        msg = (
            f"{found_source} does not configure tmp_path_retention_policy = failed"
        )
    return {
        "applicable": True,
        "configured": False,
        "source": found_source,
        "policy": found_policy,
        "message": msg,
    }


def rotate_daemon_log(log_path: str, max_bytes: int = 20 * 1024 * 1024) -> bool:
    """Truncate log_path in-place to its trailing max_bytes when oversized."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    path = Path(log_path)
    if not path.is_file():
        return False

    with path.open("r+b") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        if size <= max_bytes:
            return False
        if max_bytes > 0:
            f.seek(-max_bytes, os.SEEK_END)
            tail = f.read(max_bytes)
        else:
            tail = b""
        f.seek(0)
        f.write(tail)
        f.truncate(len(tail))
        f.flush()
    return True


def _job_id_from_log_filename(name: str) -> str | None:
    """Return the job_id a durable job-log filename was written under, if any."""
    if name.endswith(".log.exit"):
        return name[: -len(".log.exit")]
    if name.endswith(".log"):
        return name[: -len(".log")]
    return None


def _running_job_ids_for_log_retention() -> set[str] | None:
    """Best-effort set of job_ids still marked 'running' in daemon_jobs.

    Retention pruning is purely age-based on mtime and has no visibility into
    whether a log's owning job is still active (gh:#6170 finding 2) -- a
    still-running job's durable log copy can be older than the retention
    cutoff while the job itself keeps appending to it. Returns ``None`` on a
    lookup failure (no DB available, schema mismatch, etc.) so the caller can
    distinguish "no jobs running" from "status unknown" and defer job-log
    pruning rather than silently treating a lookup failure as if no jobs
    were running (gh:#6170 finding 1).
    """
    try:
        get_db = _pkg("_get_db")
        if not get_db:
            return None
        conn = get_db()
        try:
            rows = conn.execute("SELECT job_id FROM daemon_jobs WHERE status='running'").fetchall()
        finally:
            conn.close()
        return {row[0] for row in rows if row and row[0]}
    except Exception:
        return None


def prune_old_logs_and_backups(
    synlynk_home: str,
    log_retention_days: int = 14,
    backup_retention_days: int = 30,
    keep_backups: int = 2,
) -> dict:
    """Remove expired logs in .synlynk/logs and old pre-migration DB backups."""
    home = Path(synlynk_home)
    now = time.time()
    log_cutoff = now - max(0, log_retention_days) * 86400
    backup_cutoff = now - max(0, backup_retention_days) * 86400

    logs_removed: list[str] = []
    backups_removed: list[str] = []
    bytes_freed = 0

    running_job_ids = _running_job_ids_for_log_retention()

    logs_dir = home / "logs"
    if running_job_ids is None:
        # gh:#6170 finding 1: a lookup failure must not be treated the same
        # as "no jobs running" -- defer all job-log pruning rather than risk
        # deleting a still-running job's durable log on a stale mtime.
        pass
    elif logs_dir.is_dir():
        for dirpath, dirnames, filenames in os.walk(logs_dir, topdown=False):
            for name in filenames:
                fpath = Path(dirpath) / name
                job_id = _job_id_from_log_filename(name)
                if job_id and job_id in running_job_ids:
                    continue
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if st.st_mtime < log_cutoff:
                    try:
                        fpath.unlink()
                        logs_removed.append(str(fpath))
                        bytes_freed += st.st_size
                    except OSError:
                        continue
            for dname in dirnames:
                dpath = Path(dirpath) / dname
                try:
                    dpath.rmdir()
                except OSError:
                    pass

    backups: list[tuple[float, str, int, Path]] = []
    if home.is_dir():
        for bak in home.glob("state.db.pre-migration-*.bak"):
            if not bak.is_file():
                continue
            try:
                st = bak.stat()
            except OSError:
                continue
            backups.append((st.st_mtime, bak.name, st.st_size, bak))

    backups.sort(key=lambda item: (item[0], item[1]), reverse=True)
    protected = max(0, keep_backups)
    for mtime, _, size, bak_path in backups[protected:]:
        if mtime < backup_cutoff:
            try:
                bak_path.unlink()
                backups_removed.append(str(bak_path))
                bytes_freed += size
            except OSError:
                continue

    return {
        "logs_removed": logs_removed,
        "backups_removed": backups_removed,
        "bytes_freed": bytes_freed,
    }


def _is_pytest_process_running() -> bool:
    """Return True if any external pytest process appears active (fail-closed)."""
    try:
        res = subprocess.run(
            ["pgrep", "-f", "pytest"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError):
        return True

    if res.returncode == 1:
        return False
    if res.returncode != 0:
        return True

    own_pid = str(os.getpid())
    pids = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    return any(pid != own_pid for pid in pids)


def prune_stale_pytest_tmp(
    tmp_root: str,
    is_pytest_running_fn: Callable[[], bool] | None = None,
) -> list[str]:
    """Remove $TMPDIR/pytest-of-*/pytest-* entries when no pytest process is running."""
    running_fn = is_pytest_running_fn or _is_pytest_process_running
    if running_fn():
        return []

    root = Path(tmp_root)
    if not root.is_dir():
        return []

    removed: list[str] = []
    for owner_dir in sorted(root.glob("pytest-of-*")):
        if not owner_dir.is_dir() or owner_dir.is_symlink():
            continue
        for entry in sorted(owner_dir.glob("pytest-*")):
            try:
                if entry.is_symlink() or entry.is_file():
                    entry.unlink()
                elif entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    continue
                removed.append(str(entry))
            except OSError:
                continue
    return removed


def _load_node_health_config(repo_root: str, override: dict | None) -> dict[str, int]:
    cfg = dict(DEFAULT_NODE_HEALTH_CONFIG)
    ws_path = Path(repo_root) / ".synlynk" / "workspace.json"
    if ws_path.is_file():
        try:
            with ws_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("node_health"), dict):
                for key in cfg:
                    if key in data["node_health"]:
                        cfg[key] = int(data["node_health"][key])
        except (OSError, ValueError, TypeError):
            pass
    if override:
        for key in cfg:
            if key in override:
                cfg[key] = int(override[key])
    return cfg


def _default_run_emergency_cmd(cmd: list[str]) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return res.returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def _emit_disk_pressure_warning(
    free_pct: float,
    status: str,
    synlynk_home: str,
    sentinel_path: str | None,
) -> bool:
    try:
        from synlynk.sentinel import _write_sentinel_alert

        target = sentinel_path
        if target is None:
            candidate = Path(synlynk_home) / "sentinel.md"
            if Path(synlynk_home).is_dir():
                target = str(candidate)
        if target is None and not os.path.exists(".synlynk"):
            return False
        res = _write_sentinel_alert(
            "warn",
            "DISK_PRESSURE_WARN",
            f"Low disk headroom: {free_pct:.1f}% free (tier={status})",
            sentinel_path=target,
        )
        return res.get("status") != "skipped"
    except Exception:
        return False


def run_node_health_check(
    repo_root: str,
    synlynk_home: str,
    autonomy_level: AutonomyLevel | str,
    free_pct: float | None = None,
    *,
    config: dict | None = None,
    tmp_root: str | None = None,
    sentinel_path: str | None = None,
    is_pytest_running_fn: Callable[[], bool] | None = None,
    run_emergency_cmd_fn: Callable[[list[str]], bool] | None = None,
) -> dict:
    """Evaluate disk thresholds and execute autonomy-gated user-space hygiene."""
    level = (
        autonomy_level
        if isinstance(autonomy_level, AutonomyLevel)
        else AutonomyLevel(str(autonomy_level))
    )
    cfg = _load_node_health_config(repo_root, config)

    if free_pct is None:
        probe_target = repo_root if os.path.exists(repo_root) else synlynk_home
        usage = shutil.disk_usage(probe_target)
        free_pct = (usage.free / usage.total) * 100.0 if usage.total > 0 else 100.0

    pytest_retention = check_pytest_ini_retention(repo_root)

    if free_pct < cfg["emergency_free_pct"]:
        status = "emergency"
    elif free_pct < cfg["cleanup_free_pct"]:
        status = "action"
    elif free_pct < cfg["warn_free_pct"]:
        status = "warn"
    else:
        status = "ok"

    sentinel_alerted = False
    if free_pct < cfg["warn_free_pct"]:
        sentinel_alerted = _emit_disk_pressure_warning(
            free_pct, status, synlynk_home, sentinel_path
        )

    daemon_log_rotated = False
    pruned: dict | None = None
    pytest_tmp_removed: list[str] = []
    emergency_caches_cleaned: list[str] = []

    if free_pct < cfg["cleanup_free_pct"] and level in (
        AutonomyLevel.L2_GATED,
        AutonomyLevel.L3_AUTONOMOUS,
    ):
        daemon_log_rotated = rotate_daemon_log(
            os.path.join(synlynk_home, "daemon.log"),
            max_bytes=cfg["daemon_log_max_mb"] * 1024 * 1024,
        )
        pruned = prune_old_logs_and_backups(
            synlynk_home,
            log_retention_days=cfg["log_retention_days"],
            backup_retention_days=cfg["backup_retention_days"],
            keep_backups=cfg["keep_backups"],
        )
        pytest_tmp_removed = prune_stale_pytest_tmp(
            tmp_root or tempfile.gettempdir(),
            is_pytest_running_fn=is_pytest_running_fn,
        )

    if free_pct < cfg["emergency_free_pct"] and level == AutonomyLevel.L3_AUTONOMOUS:
        exec_fn = run_emergency_cmd_fn or _default_run_emergency_cmd
        for cmd in _EMERGENCY_CACHE_COMMANDS:
            if exec_fn(list(cmd)):
                emergency_caches_cleaned.append(" ".join(cmd))

    return {
        "status": status,
        "free_pct": round(free_pct, 2),
        "autonomy_level": level.value,
        "pytest_retention": pytest_retention,
        "sentinel_alerted": sentinel_alerted,
        "daemon_log_rotated": daemon_log_rotated,
        "pruned": pruned,
        "pytest_tmp_removed": pytest_tmp_removed,
        "emergency_caches_cleaned": emergency_caches_cleaned,
    }
