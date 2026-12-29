"""synlynk sentinel: alert writing, pattern detection, telemetry events."""

import json
import os
import re
import subprocess
import tempfile
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from synlynk._constants import QUOTA_PATTERNS
from synlynk.process_lifecycle import capture_termination_domain, terminate_job_domain

_REAL_POPEN_TYPE = subprocess.Popen

_SENTINEL_ALERT_RE = re.compile(
    r"^- \[(?P<severity>[A-Z]+)\] \[(?P<timestamp>[^\]]+)\] "
    r"(?P<code>[A-Z0-9_]+): (?P<message>.*)$"
)
_SENTINEL_ALERT_LEGACY_RE = re.compile(
    r"^- \[(?P<timestamp>[^\]]+)\] (?P<code>[A-Z0-9_]+): (?P<message>.*)$"
)
_SENTINEL_ALERT_NO_TIMESTAMP_RE = re.compile(
    r"^- \[(?P<severity>[A-Z]+)\] (?P<code>[A-Z0-9_]+): (?P<message>.*)$"
)
_SENTINEL_VERSION_DRIFT_AGENT_RE = re.compile(
    r"^Agent ['\"](?P<agent>[^'\"]+)['\"] version changed:"
)

_SENTINEL_HEADER = "# Sentinel Alerts\n"
_SENTINEL_FORMAT_MARKER = "<!-- sentinel-format: 1 -->\n"
DEFAULT_SENTINEL_MAX_LINES = 2000
DEFAULT_SENTINEL_DEDUP_WINDOW_SECONDS = 24 * 60 * 60
# Thirty days keeps an alert useful long enough to diagnose recurring health
# problems without allowing stale incidents to dominate the active view.
DEFAULT_SENTINEL_ALERT_TTL_SECONDS = 30 * 24 * 60 * 60
DEFAULT_SENTINEL_ACTIVE_TTL_SECONDS = {
    "CRITICAL": DEFAULT_SENTINEL_ALERT_TTL_SECONDS,
    "WARN": DEFAULT_SENTINEL_ALERT_TTL_SECONDS,
    "INFO": DEFAULT_SENTINEL_ALERT_TTL_SECONDS,
}

_ALERT_METADATA_RE = re.compile(
    r"\s+\[occurrences: (?P<count>\d+); first seen: (?P<first>[^;]+); "
    r"last seen: (?P<last>[^;\]]+)(?:;\s*constitution_law:\s*(?P<law>[^\]]+))?\]$"
)

CODE_TO_CONSTITUTION_LAW = {
    "TOKEN_BLOAT": "law-3",
    "CIRCUIT_BREAKER": "law-3",
    "COST_INFLATION": "law-3",
    "VERIFY_SKIP": "law-2",
    "FAILED_NOOP_DENIED": "law-2",
    "SECRET_EXPOSURE": "law-0",
    "SANDBOX_DENIAL": "law-0",
    "UNAUTHORIZED_TOKEN": "law-1",
    "ATTRIBUTION_MISSING": "law-1",
    "UNLINKED_GOAL": "intent-invariant",
    "ROADMAP_DRIFT": "intent-invariant",
}


def _sentinel_policy() -> dict:
    """Return config-backed persistence and active-alert policy."""
    policy = {
        "max_lines": DEFAULT_SENTINEL_MAX_LINES,
        "dedup_window_seconds": DEFAULT_SENTINEL_DEDUP_WINDOW_SECONDS,
        "active_ttl_seconds": dict(DEFAULT_SENTINEL_ACTIVE_TTL_SECONDS),
    }
    try:
        from synlynk import load_config
        configured = load_config().get("sentinel", {})
    except Exception:
        configured = {}
    if not isinstance(configured, dict):
        return policy
    try:
        policy["dedup_window_seconds"] = max(0, float(
            configured.get("dedup_window_seconds", policy["dedup_window_seconds"])
        ))
    except (TypeError, ValueError):
        pass
    try:
        policy["max_lines"] = max(3, int(configured.get("max_lines", DEFAULT_SENTINEL_MAX_LINES)))
    except (TypeError, ValueError, OverflowError):
        pass
    ttl = configured.get("active_ttl_seconds", configured.get("active_ttl", {}))
    if isinstance(ttl, (int, float)):
        policy["active_ttl_seconds"] = {key: max(0, float(ttl)) for key in policy["active_ttl_seconds"]}
    elif isinstance(ttl, dict):
        for severity, value in ttl.items():
            try:
                policy["active_ttl_seconds"][str(severity).upper()] = max(0, float(value))
            except (TypeError, ValueError):
                continue
    # Keep the earlier private key names available to integrations while the
    # descriptive names are used by the new readers and writer.
    policy["dedup_seconds"] = policy["dedup_window_seconds"]
    policy["ttl_seconds"] = policy["active_ttl_seconds"]
    return policy


def _normalize_sentinel_severity(severity: str) -> str:
    severity = str(severity or "INFO").strip().upper()
    return "WARN" if severity == "WARNING" else severity


def _parse_sentinel_timestamp(value: str):
    value = str(value or "").strip()
    if value.upper().endswith(" UTC"):
        value = value[:-4].rstrip() + "+00:00"
    value = value.replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.fromisoformat(value) if fmt is None else datetime.strptime(value, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except (TypeError, ValueError):
            continue
    return None


def _parse_sentinel_alert(line: str) -> Optional[dict]:
    """Parse canonical and legacy alert bullets without changing their text."""
    raw = (line or "").strip()
    match = _SENTINEL_ALERT_RE.match(raw)
    legacy = False
    if not match:
        match = _SENTINEL_ALERT_LEGACY_RE.match(raw)
        legacy = bool(match)
    if not match:
        match = _SENTINEL_ALERT_NO_TIMESTAMP_RE.match(raw)
        legacy = bool(match)
    if not match:
        return None
    groups = match.groupdict()
    severity = _normalize_sentinel_severity(groups.get("severity") or "INFO")
    message = groups["message"]
    metadata = _ALERT_METADATA_RE.search(message)
    count = 1
    first_seen = groups.get("timestamp")
    last_seen = groups.get("timestamp")
    constitution_law = CODE_TO_CONSTITUTION_LAW.get(groups.get("code"))
    if metadata:
        message = message[:metadata.start()].rstrip()
        count = int(metadata.group("count"))
        first_seen = metadata.group("first").strip()
        last_seen = metadata.group("last").strip()
        if metadata.group("law"):
            constitution_law = metadata.group("law").strip()
    return {
        "raw_line": raw,
        "line": raw,
        "severity": severity,
        "normalized_severity": severity,
        "original_severity": groups.get("severity") or None,
        "timestamp": groups.get("timestamp"),
        "timestamp_dt": _parse_sentinel_timestamp(last_seen),
        "first_seen": first_seen,
        "last_seen": last_seen,
        "first_seen_dt": _parse_sentinel_timestamp(first_seen),
        "last_seen_dt": _parse_sentinel_timestamp(last_seen),
        "occurrences": count,
        "code": groups["code"],
        "message": message,
        "legacy": legacy,
        "constitution_law": constitution_law,
    }


def _alert_identity(alert: dict) -> tuple:
    """Return a stable identity that excludes the write timestamp."""
    code = str(alert.get("code") or "").strip().upper()
    message = re.sub(r"\s+", " ", str(alert.get("message") or "").strip())
    if code == "CYCLE_SLA_BREACHED":
        breach = re.match(r"Goal (\S+) breached (\S+) SLA\b", message)
        if breach:
            return (code, *breach.groups())
    return (_normalize_sentinel_severity(alert.get("severity")), code, message)


def _alert_is_active(alert: dict, now=None, expiry_seconds=None) -> bool:
    """Apply the shared active-alert rule; unknown timestamps fail safe."""
    # Legacy lines do not carry a severity, so their historical meaning is
    # ambiguous. Keep them active until explicitly cleared for compatibility
    # and to avoid turning unknown state into a fail-open condition.
    if alert.get("legacy"):
        return True
    timestamp = alert.get("last_seen_dt") or alert.get("timestamp_dt")
    if timestamp is None:
        return True
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if expiry_seconds is None:
        expiry_seconds = _sentinel_policy()["active_ttl_seconds"].get(
            _normalize_sentinel_severity(alert.get("severity")),
            DEFAULT_SENTINEL_ACTIVE_TTL_SECONDS["INFO"],
        )
    return (now - timestamp).total_seconds() < float(expiry_seconds)


def _iter_sentinel_alerts(path: Optional[str] = None, active_only: bool = False,
                          now=None, policy: Optional[dict] = None):
    """Return parsed alerts from *path*, optionally applying active expiry."""
    sentinel_file = path or ".synlynk/sentinel.md"
    if not os.path.exists(sentinel_file):
        return []
    alerts = []
    try:
        with open(sentinel_file) as handle:
            for line in handle:
                alert = _parse_sentinel_alert(line)
                if alert is None:
                    # Preserve older/free-form bullets for active consumers.
                    # They have no trustworthy timestamp and therefore remain
                    # fail-safe until explicitly cleared.
                    raw = line.strip()
                    if not raw.startswith("- ["):
                        continue
                    severity_match = re.match(r"^- \[([A-Z]+)\]", raw)
                    alert = {
                        "raw_line": raw,
                        "severity": _normalize_sentinel_severity(
                            severity_match.group(1) if severity_match else "INFO"
                        ),
                        "original_severity": severity_match.group(1) if severity_match else None,
                        "timestamp": None,
                        "timestamp_dt": None,
                        "code": "",
                        "message": raw,
                        "legacy": True,
                    }
                expiry = None
                if policy and isinstance(policy.get("active_ttl_seconds"), dict):
                    expiry = policy["active_ttl_seconds"].get(alert.get("severity"))
                if active_only and not _alert_is_active(alert, now=now, expiry_seconds=expiry):
                    continue
                alerts.append(alert)
    except (OSError, UnicodeError):
        return []
    return alerts


@contextmanager
def _sentinel_file_lock(sentinel_file: str):
    """Serialize local writers with advisory locking where available."""
    lock_file = f"{sentinel_file}.lock"
    handle = None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(lock_file)), exist_ok=True)
        handle = open(lock_file, "a+")
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        yield
    finally:
        if handle is not None:
            try:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except (ImportError, OSError):
                pass
            handle.close()

def log_telemetry_event(event: dict) -> None:
    """Appends a structured event to .synlynk/telemetry.json (capped at 100)."""
    telemetry_file = ".synlynk/telemetry.json"
    if not os.path.exists(".synlynk"):
        return
    with _sentinel_file_lock(telemetry_file):
        data = []
        if os.path.exists(telemetry_file):
            try:
                with open(telemetry_file) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, IOError):
                pass
        data.append(event)
        data = data[-100:]
        with open(telemetry_file, "w") as f:
            json.dump(data, f, indent=2)


def _check_costs_freshness() -> None:
    """Warns if costs.md hasn't been updated in the current session (>1 hour)."""
    from synlynk import _docs_dir, _is_migrated, _synlynk_project_docs_dir
    docs = _synlynk_project_docs_dir() if _is_migrated() else _docs_dir()
    costs_file = os.path.join(docs, "costs.md")
    if not os.path.exists(costs_file):
        return
    if time.time() - os.path.getmtime(costs_file) > 3600:
        print("  ⚠ costs.md not updated this session — AI may have missed logging")


def _write_sentinel_alert(severity: str, code: str, message: str, sentinel_path: Optional[str] = None) -> dict:
    """Record an alert, collapsing identical subjects into one counted entry."""
    sentinel_file = sentinel_path or ".synlynk/sentinel.md"
    if not sentinel_path and not os.path.exists(".synlynk"):
        return {"status": "skipped", "reason": "workspace sentinel directory missing"}
    parent = os.path.dirname(os.path.abspath(sentinel_file))
    os.makedirs(parent, exist_ok=True)
    severity = _normalize_sentinel_severity(severity)
    candidate = {"severity": severity, "code": code, "message": message}
    identity = _alert_identity(candidate)
    now = datetime.now(timezone.utc)
    policy = _sentinel_policy()
    with _sentinel_file_lock(sentinel_file):
        existing = ""
        if os.path.exists(sentinel_file):
            with open(sentinel_file) as f:
                existing = f.read()
        max_lines = policy.get("max_lines", DEFAULT_SENTINEL_MAX_LINES)
        lines = existing.splitlines(keepends=True)
        current_format = existing.startswith(_SENTINEL_HEADER + _SENTINEL_FORMAT_MARKER)
        if len(lines) + (not current_format) >= max_lines:
            # Keep compaction and the alert update in one atomic write.
            lines, _ = _compact_sentinel_lines(lines, now, max_age_days=30, oldest_first=True)
        elif not current_format:
            migrated = _migrate_sentinel_content(existing, now)
            lines = migrated.splitlines(keepends=True)
            lines.remove(_SENTINEL_HEADER)
            lines[:0] = [_SENTINEL_HEADER, _SENTINEL_FORMAT_MARKER]

        matching = {}
        for index, line in enumerate(lines):
            if f"] {code}: " not in line:
                continue
            alert = _parse_sentinel_alert(line)
            if alert and (alert["code"] == "RUNTIME_REVISION_DRIFT" == code
                          or _alert_identity(alert) == identity):
                matching[index] = alert
        if matching:
            latest = max(
                (a.get("last_seen_dt") or a.get("timestamp_dt") for a in matching.values() if a.get("timestamp_dt")),
                default=None,
            )
            within_window = (
                latest is not None
                and (now - latest).total_seconds() <= policy["dedup_window_seconds"]
            )
            if within_window:
                first = min(
                    (a.get("first_seen_dt") or a.get("timestamp_dt") for a in matching.values() if a.get("timestamp_dt")),
                    default=now,
                )
                occurrences = sum(int(a.get("occurrences", 1)) for a in matching.values()) + 1
            else:
                # Keep one compact row per subject, but begin a fresh incident
                # window after a sufficiently long quiet period.
                first = now
                occurrences = 1
            replacement = _format_sentinel_alert(
                severity, code, message, occurrences, first, now,
            )
            lines[next(iter(matching))] = replacement
            for index in reversed(list(matching)[1:]):
                del lines[index]
            if len(lines) > max_lines:
                lines.append(lines.pop(next(iter(matching))))
        else:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.append(_format_sentinel_alert(severity, code, message, 1, now, now))
        if len(lines) > max_lines:
            # Compacted rows are ordered oldest first.
            del lines[2:2 + len(lines) - max_lines]
        output = "".join(lines)
        fd, tmp_file = tempfile.mkstemp(prefix=".sentinel-", dir=parent, text=True)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(output)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, sentinel_file)
        except Exception:
            try:
                os.unlink(tmp_file)
            except OSError:
                pass
            raise
    # #753: STALL / internal-timeout alerts must flip daemon_jobs off "running"
    # immediately — do not wait for the next manual `jobs reap` pass.
    if code in ("STALL_NO_OUTPUT", "HARNESS_INTERNAL_TIMEOUT"):
        try:
            from synlynk.jobs import auto_reap_job_from_sentinel
            auto_reap_job_from_sentinel(code, message)
        except Exception:
            pass
    return {"status": "deduplicated" if matching else "written", "identity": identity,
            "occurrences": occurrences if matching else 1}


def _format_sentinel_alert(severity, code, message, occurrences, first_seen, last_seen, constitution_law=None):
    """Render the durable counted representation used for new and migrated rows."""
    def stamp(value):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if not constitution_law:
        constitution_law = CODE_TO_CONSTITUTION_LAW.get(code)
    law_part = f"; constitution_law: {constitution_law}" if constitution_law else ""
    metadata = f"[occurrences: {occurrences}; first seen: {stamp(first_seen)}; last seen: {stamp(last_seen)}{law_part}]"
    return f"- [{severity}] [{stamp(last_seen)}] {code}: {message} {metadata}\n"


def _migrate_sentinel_content(existing, now):
    """Collapse pre-count and duplicate rows when the writer first touches a file."""
    if not existing:
        return "# Sentinel Alerts\n"
    lines = existing.splitlines(keepends=True)
    grouped = {}
    identities = {}
    for index, line in enumerate(lines):
        parsed = _parse_sentinel_alert(line.strip())
        if parsed is None:
            continue
        key = _alert_identity(parsed)
        identities[index] = key
        bucket = grouped.setdefault(key, {
            "severity": parsed["severity"], "code": parsed["code"],
            "message": parsed["message"], "occurrences": 0,
            "first": now, "last": None,
        })
        bucket["occurrences"] += int(parsed.get("occurrences", 1))
        first = parsed.get("first_seen_dt") or parsed.get("timestamp_dt")
        last = parsed.get("last_seen_dt") or parsed.get("timestamp_dt")
        if first is not None and first < bucket["first"]:
            bucket["first"] = first
        if last is not None and (bucket["last"] is None or last >= bucket["last"]):
            bucket["last"] = last
            if key[0] == "CYCLE_SLA_BREACHED":
                bucket["message"] = parsed["message"]
                bucket["severity"] = parsed["severity"]

    if not grouped:
        return existing if _SENTINEL_HEADER in lines else _SENTINEL_HEADER + existing
    output = []
    emitted = set()
    for index, line in enumerate(lines):
        key = identities.get(index)
        if key is None:
            output.append(line)
            continue
        if key in emitted:
            continue
        emitted.add(key)
        bucket = grouped[key]
        output.append(_format_sentinel_alert(
            bucket["severity"], bucket["code"], bucket["message"],
            bucket["occurrences"], bucket["first"], bucket["last"] or now,
        ))
    if _SENTINEL_HEADER not in output:
        output.insert(0, _SENTINEL_HEADER)
    return "".join(output)


def compact_sentinel_alerts(
    sentinel_path: Optional[str] = None,
    max_age_days: int = 30,
    now: Optional[datetime] = None,
) -> dict:
    """Prune alerts older than *max_age_days*, consolidate duplicates, and strip malformed lines."""
    sentinel_file = sentinel_path or ".synlynk/sentinel.md"
    if not os.path.exists(sentinel_file):
        return {"pruned": 0, "consolidated": 0, "sanitized": 0, "remaining": 0}

    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    with _sentinel_file_lock(sentinel_file):
        with open(sentinel_file, "r", encoding="utf-8", errors="replace") as f:
            lines, stats = _compact_sentinel_lines(f, now_dt, max_age_days)
        output = "".join(lines)
        parent = os.path.dirname(os.path.abspath(sentinel_file))
        os.makedirs(parent, exist_ok=True)
        fd, tmp_file = tempfile.mkstemp(prefix=".sentinel-compact-", dir=parent, text=True)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(output)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, sentinel_file)
        except Exception:
            try:
                os.unlink(tmp_file)
            except OSError:
                pass
            raise

    return stats


def _compact_sentinel_lines(lines, now_dt, max_age_days, *, oldest_first=False):
    """Share compaction between the atomic writer and manual maintenance."""
    max_age_seconds = max_age_days * 86400
    pruned = sanitized = consolidated = 0

    grouped = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or line in (_SENTINEL_HEADER, _SENTINEL_FORMAT_MARKER):
            continue
        parsed = _parse_sentinel_alert(stripped)
        if parsed is None:
            # Malformed / garbage lines (e.g. usage snippets, traces, corrupt text)
            sanitized += 1
            continue

        last_dt = parsed.get("last_seen_dt") or parsed.get("timestamp_dt")
        if last_dt is not None:
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age_seconds = (now_dt - last_dt).total_seconds()
            if age_seconds > max_age_seconds:
                pruned += 1
                continue

        grouped.setdefault(_alert_identity(parsed), []).append(parsed)

    compacted_lines = [_SENTINEL_HEADER, _SENTINEL_FORMAT_MARKER]
    remaining = 0
    rows = []
    for ident, group in grouped.items():
        if len(group) > 1:
            consolidated += len(group) - 1

        representative = group[0]
        if ident[0] == "CYCLE_SLA_BREACHED":
            representative = max(
                enumerate(group),
                key=lambda item: (item[1]["last_seen_dt"] or datetime.min.replace(tzinfo=timezone.utc), item[0]),
            )[1]
        total_occurrences = sum(a.get("occurrences", 1) for a in group)

        first_dt = min(
            (a.get("first_seen_dt") or a.get("timestamp_dt") for a in group if (a.get("first_seen_dt") or a.get("timestamp_dt"))),
            default=now_dt,
        )
        last_dt = max(
            (a.get("last_seen_dt") or a.get("timestamp_dt") for a in group if (a.get("last_seen_dt") or a.get("timestamp_dt"))),
            default=now_dt,
        )
        rows.append((last_dt, _format_sentinel_alert(
            representative["severity"], representative["code"], representative["message"],
            total_occurrences, first_dt, last_dt,
        )))
        remaining += 1

    if oldest_first:
        rows.sort(key=lambda item: item[0])
    compacted_lines.extend(row for _, row in rows)
    return compacted_lines, {
        "pruned": pruned,
        "consolidated": consolidated,
        "sanitized": sanitized,
        "remaining": remaining,
    }


def capture_process_identity(pid: int, process=None) -> Optional[dict]:
    """Capture stable, OS-provided identity metadata for a process.

    ``ps`` is available on macOS and Linux and keeps this guard dependency-free.
    The start time is authoritative when available; the command is a fallback
    for platforms where ``ps`` cannot provide a start time.
    """
    # Dispatch tests and callers may provide a lightweight process double.  Do
    # not let the identity probe turn that double's mocked Popen into a `ps`
    # invocation (or mistake an invalid PID for a real process).
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if process is not None and not isinstance(process, _REAL_POPEN_TYPE):
        return None
    try:
        start = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(int(pid))],
            capture_output=True, text=True, check=False,
        )
        command = subprocess.run(
            ["ps", "-o", "command=", "-p", str(int(pid))],
            capture_output=True, text=True, check=False,
        )
    except (OSError, TypeError, ValueError):
        return None
    start_time = (start.stdout or "").strip() if start.returncode == 0 else ""
    command_line = (command.stdout or "").strip() if command.returncode == 0 else ""
    identity = {}
    if start_time:
        identity["start_time"] = start_time
    if command_line:
        identity["command"] = command_line
    return identity or None


def process_identity_check(pid: int, expected: Optional[dict]) -> str:
    """Return ``safe to kill`` only when *pid* still identifies the job."""
    if not expected:
        return "do not kill"
    current = capture_process_identity(pid)
    if not current:
        return "do not kill"
    expected_start = expected.get("start_time")
    if expected_start:
        return "safe to kill" if current.get("start_time") == expected_start else "do not kill"
    expected_command = expected.get("command")
    if expected_command:
        return "safe to kill" if expected_command in current.get("command", "") else "do not kill"
    return "do not kill"


def _read_sentinel_alerts(severity: Optional[str] = None, sentinel_path: str = ".synlynk/sentinel.md",
                          active_only: bool = True) -> list:
    """Return active alert lines, optionally filtered by normalized severity."""
    wanted = _normalize_sentinel_severity(severity) if severity else None
    alerts = []
    for alert in _iter_sentinel_alerts(sentinel_path, active_only=active_only):
        if wanted and alert["severity"] != wanted:
            continue
        alerts.append(alert["raw_line"])
    return alerts


def _read_active_sentinel_alerts(sentinel_path: str = ".synlynk/sentinel.md") -> list:
    """Return parsed active alerts from *sentinel_path*."""
    return _iter_sentinel_alerts(sentinel_path, active_only=True)


def _summarize_sentinel_alerts(alert_lines: list, max_alert_types: int = 20) -> list:
    """Roll up active rows by pattern/code and severity for a compact view."""
    by_pattern = {}
    passthrough = []
    for raw_line in alert_lines:
        line = (raw_line or "").strip()
        if not line:
            continue
        alert = _parse_sentinel_alert(line)
        if alert is None:
            passthrough.append(line)
            continue
        pattern = (alert["code"], alert["severity"])
        bucket = by_pattern.setdefault(pattern, {
            "severity": alert["severity"], "count": 0, "subjects": set(),
            "latest": alert.get("last_seen_dt") or alert.get("timestamp_dt"),
            "line": line,
        })
        bucket["count"] += int(alert.get("occurrences", 1))
        bucket["subjects"].add(_alert_identity(alert))
        latest = alert.get("last_seen_dt") or alert.get("timestamp_dt")
        if latest and (bucket["latest"] is None or latest > bucket["latest"]):
            bucket["latest"] = latest
            bucket["line"] = line

    summarized = []
    for (code, _severity), bucket in by_pattern.items():
        if len(bucket["subjects"]) == 1:
            line = bucket["line"]
            if bucket["count"] > 1 and "[occurrences:" not in line:
                latest = bucket["latest"].strftime("%Y-%m-%d %H:%M:%S UTC") if bucket["latest"] else "unknown"
                line = f"{line} ({bucket['count']} occurrences, most recent {latest})"
        else:
            latest = bucket["latest"].strftime("%Y-%m-%d %H:%M:%S UTC") if bucket["latest"] else "unknown"
            line = (f"- [{bucket['severity']}] {code}: {bucket['count']} active occurrence(s) "
                    f"across {len(bucket['subjects'])} subject(s); latest {latest}")
        summarized.append((bucket["latest"] or datetime.min.replace(tzinfo=timezone.utc), line))
    summarized.sort(key=lambda item: item[0], reverse=True)
    return [line for _, line in summarized[:max_alert_types]] + passthrough


def _extract_sentinel_agent(line: str) -> Optional[str]:
    """Returns the agent name embedded in a structured alert message, when present."""
    match = _SENTINEL_ALERT_RE.match(line) or _SENTINEL_ALERT_LEGACY_RE.match(line)
    if not match:
        return None
    message = match.group("message")
    drift = _SENTINEL_VERSION_DRIFT_AGENT_RE.match(message)
    if drift:
        return drift.group("agent")
    return None


def _worktree_branch_name(worktree_path):
    """Returns the current git branch for a worktree, or None when unavailable."""
    root = worktree_path or os.getcwd()
    if not os.path.isdir(root):
        return None
    try:
        result = subprocess.run(
            ["git", "-C", root, "branch", "--show-current"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None
    branch = (result.stdout or "").strip()
    return branch or None


def _gh_pr_view_payload(worktree_path, worktree_branch, *, pr_number=None):
    """Returns gh pr view JSON payload for the specified PR or active branch."""
    ref = str(pr_number) if pr_number is not None else (
        worktree_branch or _worktree_branch_name(worktree_path)
    )
    if not ref:
        return None
    root = worktree_path or os.getcwd()
    try:
        result = subprocess.run(
            ["gh", "pr", "view", ref, "--json", "reviews"],
            capture_output=True,
            text=True,
            check=False,
            cwd=root,
        )
    except Exception:
        return None

    payload_text = (result.stdout or "").strip()
    if result.returncode != 0 or not payload_text:
        return None
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _extract_pr_review_cycles(worktree_path=None, worktree_branch=None, *, pr_number=None):
    """Counts review-request -> approval round trips from GH PR review data."""
    payload = _gh_pr_view_payload(worktree_path, worktree_branch, pr_number=pr_number)
    if not payload:
        return None
    reviews = payload.get("reviews")
    if not isinstance(reviews, list):
        return None

    events = []
    for review in reviews:
        if not isinstance(review, dict):
            continue
        state = (review.get("state") or review.get("reviewState") or "").strip().upper()
        if not state:
            continue
        ts = review.get("submittedAt") or review.get("createdAt") or ""
        events.append((ts, state))

    events.sort(key=lambda item: item[0] or "")
    cycles = 0
    awaiting_approval = False
    for _, state in events:
        if state == "CHANGES_REQUESTED":
            awaiting_approval = True
        elif state == "APPROVED" and awaiting_approval:
            cycles += 1
            awaiting_approval = False
    return cycles


_ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")


def _decode_gh_json(stdout: Optional[str]):
    """Decode the first JSON value, allowing trailing diagnostics."""
    clean_stdout = _ANSI_ESCAPE.sub("", stdout or "").lstrip()
    value, _ = json.JSONDecoder().raw_decode(clean_stdout)
    return value


def _extract_verified_by_ci(worktree_path=None, worktree_branch=None, pr_number=None):
    """Returns CI outcome for the active PR/branch when GH status data is available."""
    branch = worktree_branch or _worktree_branch_name(worktree_path)
    ref = str(pr_number) if pr_number is not None else branch
    if not ref:
        return None
    root = worktree_path or os.getcwd()

    try:
        result = subprocess.run(
            ["gh", "pr", "checks", ref],
            capture_output=True,
            text=True,
            check=False,
            cwd=root,
        )
    except Exception:
        result = None

    if result is not None:
        if not (result.stdout or "").strip():
            # No checks reported on the PR. Check if repository uses GitHub Actions at all.
            try:
                repo_runs = subprocess.run(
                    ["gh", "run", "list", "--limit", "1", "--json", "id"],
                    capture_output=True,
                    text=True,
                    check=False,
                    cwd=root,
                )
                if repo_runs.returncode == 0 and _decode_gh_json(repo_runs.stdout) == []:
                    return True
            except Exception:
                pass

        # Only the test-matrix jobs (e.g. "test (3.8)") count. Ignore the
        # in-progress qa-gate row — gh reports it as pending while this job
        # is the one asking, and that used to make the whole blob fail-closed.
        test_statuses = []
        for raw_line in (result.stdout or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            fields = line.split("\t")
            name = (fields[0] or "").strip()
            if not name.lower().startswith("test"):
                continue
            status = (fields[1] if len(fields) > 1 else "").strip().lower()
            test_statuses.append(status)
        if test_statuses:
            for status in test_statuses:
                if "fail" in status or "error" in status:
                    return False
            for status in test_statuses:
                if status not in ("pass", "success", "succeeded"):
                    return None
            return True

    try:
        result = subprocess.run(
            ["gh", "run", "list", "--branch", branch, "--limit", "1", "--json", "status,conclusion"],
            capture_output=True,
            text=True,
            check=False,
            cwd=root,
        )
    except Exception:
        return None

    if result.returncode != 0:
        return None
    try:
        runs = _decode_gh_json(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(runs, list) or not runs:
        return None
    run = runs[0]
    if not isinstance(run, dict):
        return None

    status = str(run.get("status") or "").lower()
    conclusion = str(run.get("conclusion") or "").lower()
    if status and status != "completed":
        return None
    if conclusion in ("success", "neutral", "skipped"):
        return True
    if conclusion in ("failure", "cancelled", "timed_out", "action_required"):
        return False
    return None


def _extract_auto_signals(log_text: str, started_at: str = None,
                           ended_at: str = None, exit_code: int = None,
                           worktree_path=None, worktree_branch=None) -> dict:
    """Extracts objective quality signals from a completed job's log text."""
    signals = {
        "test_pass_rate": None,
        "build_success": None,
        "duration_seconds": None,
        "test_count": None,
        "pr_review_cycles": None,
        "verified_by_ci": None,
    }

    patterns = [
        r"(\d+)\s+passed.*?(\d+)\s+(?:failed|error)",
        r"Tests:\s+(\d+)\s+passed.*?(\d+)\s+failed",
        r"(\d+)/(\d+)\s+tests?\s+passed",
    ]
    for pat in patterns:
        m = re.search(pat, log_text, re.IGNORECASE)
        if m:
            passed = int(m.group(1))
            second = int(m.group(2))
            if "passed" in pat and "failed" in pat:
                total = passed + second
            else:
                total = second
            signals["test_pass_rate"] = passed / total if total else None
            signals["test_count"] = passed
            break

    if signals["test_pass_rate"] is None:
        m = re.search(r"(\d+)\s+passed", log_text, re.IGNORECASE)
        if m and "failed" not in log_text.lower() and "error" not in log_text.lower():
            signals["test_pass_rate"] = 1.0
            signals["test_count"] = int(m.group(1))

    if exit_code is not None:
        signals["build_success"] = (exit_code == 0)

    if started_at and ended_at:
        try:
            fmt = "%Y-%m-%dT%H:%M:%S"
            import datetime as _dt
            delta = _dt.datetime.strptime(ended_at, fmt) - _dt.datetime.strptime(started_at, fmt)
            signals["duration_seconds"] = delta.total_seconds()
        except Exception:
            pass

    signals["pr_review_cycles"] = _extract_pr_review_cycles(worktree_path, worktree_branch)
    signals["verified_by_ci"] = _extract_verified_by_ci(worktree_path, worktree_branch)

    return signals


def _extract_compliance_tags(output_text: str) -> dict:
    """Scans agent output for compliance evidence. Returns a dict of bool flags."""
    lower = output_text.lower()
    import re as _re

    ran_tests_patterns = [
        r"\btests\s+pass",
        r"\bpassed\b",
        r"\bpytest\b",
        r"\btest\s+suite\b",
        r"\brunning\s+tests\b",
    ]
    verify_patterns = [
        r"\bverif",
        r"\blgtm\b",
        r"\breviewed\b",
        r"\bchecked\b",
    ]
    ran_tests = any(_re.search(pat, lower) for pat in ran_tests_patterns)
    verify_before_commit = any(_re.search(pat, lower) for pat in verify_patterns)
    return {
        "ran_tests": ran_tests,
        "verify_before_commit": verify_before_commit,
    }


def check_model_rates_freshness() -> None:
    """Sentinel check for model rate table staleness.
    Writes a STALE_MODEL_RATES alert if rates are None or older than 90 days.
    """
    from synlynk.costs import _RATES_PATH, _load_model_rates
    if not os.path.exists(_RATES_PATH):
        return
    rates = _load_model_rates()
    rates_updated_at = rates.get("rates_updated_at")
    if not rates_updated_at:
        _write_sentinel_alert(
            "WARN", "STALE_MODEL_RATES",
            "Model rates have never been updated (using hardcoded defaults)."
        )
        return
    try:
        t_parsed = time.mktime(time.strptime(rates_updated_at, "%Y-%m-%d"))
        age_days = (time.time() - t_parsed) / 86400
    except (ValueError, TypeError):
        _write_sentinel_alert(
            "WARN", "STALE_MODEL_RATES",
            f"Model rates have invalid timestamp: {rates_updated_at}."
        )
        return
    if age_days > 90:
        _write_sentinel_alert(
            "WARN", "STALE_MODEL_RATES",
            f"Model rates are stale (updated {rates_updated_at}, {int(age_days)} days ago)."
        )


DEFAULT_TOKEN_BLOAT_ZERO_FILE_THRESHOLD = 500_000
DEFAULT_TOKEN_PER_FILE_RATIO_THRESHOLD = 500_000
DEFAULT_REVIEW_TOKEN_BLOAT_THRESHOLD = 500_000
DEFAULT_COST_INFLATION_WARN_THRESHOLD = 3.00
DEFAULT_COST_INFLATION_CRITICAL_THRESHOLD = 5.00


def enforce_job_circuit_breaker(job: dict, process=None, *, sentinel_path: Optional[str] = None,
                                token_limit: int = DEFAULT_TOKEN_BLOAT_ZERO_FILE_THRESHOLD,
                                cost_limit: float = 5.00) -> bool:
    """Terminate an active zero-file job that has crossed a hard resource limit."""
    tokens = int(job.get("in_tokens", 0) or 0) + int(job.get("out_tokens", 0) or 0)
    files = job.get("files_touched", 0)
    files = len(files) if isinstance(files, (list, tuple, set)) else int(files or 0)
    cost = float(job.get("cost_usd", job.get("cost", 0.0)) or 0.0)
    reason = None
    if files == 0 and tokens >= token_limit:
        reason = f"{tokens:,} tokens with 0 files touched"
    elif cost >= cost_limit:
        reason = f"${cost:.2f} cost"
    if reason is None:
        return False
    domain = job.get("termination_domain")
    if not isinstance(domain, dict) and process is not None:
        domain = capture_termination_domain(process)
    if not isinstance(domain, dict):
        pid = job.get("pid")
        identity_verified = False
        try:
            identity_verified = (
                int(pid) > 1
                and process_identity_check(int(pid), job.get("pid_identity")) == "safe to kill"
            )
        except (TypeError, ValueError):
            pass
        domain = {
            "version": 1,
            "kind": "legacy_process",
            "leader_pid": pid,
            "leader_identity": job.get("pid_identity"),
            "identity_verified": identity_verified,
        }
    job["process_state"] = "stop_requested"
    job.setdefault("lifecycle_evidence", []).append({
        "kind": "cleanup", "process_state": "stop_requested",
    })
    cleanup = terminate_job_domain(domain)
    job["process_state"] = cleanup.process_state
    job["cleanup_result"] = {
        "process_state": cleanup.process_state,
        "attempted": cleanup.attempted,
        "method": cleanup.method,
        "reason_code": cleanup.reason_code,
        "evidence": list(cleanup.evidence),
    }
    job["lifecycle_evidence"].append({
        "kind": "cleanup",
        "process_state": cleanup.process_state,
        "reason_code": cleanup.reason_code,
    })
    if cleanup.process_state != "stopped_verified":
        legacy_identity_warning = (
            "; PID recycled, skipped kill"
            if cleanup.reason_code == "leader_identity_unverified"
            else ""
        )
        reason = (
            f"{reason}{legacy_identity_warning}; cleanup unverified "
            f"({cleanup.reason_code})"
        )
    job["status"] = "stalled_aborted"
    job["exit_code"] = -15
    job["circuit_breaker_reason"] = reason
    job["stack_trace"] = "".join(traceback.format_stack(limit=20))
    _write_sentinel_alert("CRITICAL", "CIRCUIT_BREAKER", f"Job {job.get('id', '')}: {reason}.", sentinel_path)
    if cleanup.process_state != "stopped_verified":
        _write_sentinel_alert(
            "CRITICAL",
            "CLEANUP_UNVERIFIED",
            f"Job {job.get('id', '')} may still be executing after Sentinel cleanup "
            f"({cleanup.reason_code}); operator follow-up is required.",
            sentinel_path,
        )
    log_telemetry_event({"type": "circuit_breaker", "job_id": job.get("id"),
                         "reason": reason, "stack_trace": job["stack_trace"]})
    return True


def monitor_active_job(job: dict, process=None, **kwargs) -> bool:
    """Compatibility-friendly active monitor entry point used by daemon loops."""
    return enforce_job_circuit_breaker(job, process, **kwargs)


def check_token_bloat(
    in_tokens: int = 0,
    out_tokens: int = 0,
    cost_usd: float = 0.0,
    files_touched: int = 0,
    job_id: str = "",
    agent: str = "",
    task_type: str = "",
    sentinel_path: Optional[str] = None,
    zero_file_token_threshold: int = DEFAULT_TOKEN_BLOAT_ZERO_FILE_THRESHOLD,
    token_per_file_threshold: int = DEFAULT_TOKEN_PER_FILE_RATIO_THRESHOLD,
    review_token_threshold: int = DEFAULT_REVIEW_TOKEN_BLOAT_THRESHOLD,
    cost_warn_threshold: float = DEFAULT_COST_INFLATION_WARN_THRESHOLD,
    cost_crit_threshold: float = DEFAULT_COST_INFLATION_CRITICAL_THRESHOLD,
    cache_read_tokens: int = 0,
) -> list:
    """Sentinel guard to detect and alert on anomalous token-per-file-touched ratios
    or cost inflation on dispatched agent jobs and historical telemetry.

    Returns a list of generated alert dictionaries: [{"severity": ..., "code": ..., "message": ...}].
    """
    alerts_generated = []

    # If no direct metrics provided, scan recent telemetry events
    if not in_tokens and not out_tokens and not cost_usd and not job_id:
        telemetry_file = ".synlynk/telemetry.json"
        data = []
        if os.path.exists(telemetry_file):
            try:
                with open(telemetry_file) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, IOError):
                pass
        for event in data:
            if not isinstance(event, dict):
                continue
            e_in = event.get("in_tokens") or event.get("input_tokens") or 0
            e_out = event.get("out_tokens") or event.get("output_tokens") or 0
            e_cost = event.get("cost_usd") or event.get("total_cost_usd") or 0.0
            e_files = event.get("files_touched") or 0
            e_job = event.get("job_id") or ""
            e_agent = event.get("agent") or event.get("harness") or ""
            if e_in or e_out or e_cost:
                alerts_generated.extend(
                    check_token_bloat(
                        in_tokens=e_in,
                        out_tokens=e_out,
                        cost_usd=e_cost,
                        files_touched=e_files,
                        job_id=e_job,
                        agent=e_agent,
                        task_type=event.get("task_type") or event.get("task_kind") or "",
                        sentinel_path=sentinel_path,
                        zero_file_token_threshold=zero_file_token_threshold,
                        token_per_file_threshold=token_per_file_threshold,
                        cost_warn_threshold=cost_warn_threshold,
                        cost_crit_threshold=cost_crit_threshold,
                    )
                )
        return alerts_generated

    from synlynk.costs import split_billed_tokens
    in_tokens, _cache = split_billed_tokens(agent, in_tokens, cache_read_tokens)
    total_tokens = int(in_tokens or 0) + int(out_tokens or 0)
    cost = float(cost_usd or 0.0)
    files_count = len(files_touched) if isinstance(files_touched, (list, tuple, set)) else int(files_touched or 0)
    job_label = f"Job {job_id}" if job_id else "Dispatched job"
    agent_label = f" on agent '{agent}'" if agent else ""

    # Reviews intentionally leave the worktree untouched; use token volume.
    if task_type == "review" and total_tokens >= review_token_threshold:
        severity = "CRITICAL" if total_tokens >= 2_000_000 else "WARN"
        msg = (
            f"{job_label}{agent_label} review consumed {total_tokens:,} tokens "
            f"({in_tokens:,} in / {out_tokens:,} out) — exceeds the review token "
            f"baseline of {review_token_threshold:,}; anomalous token bloat detected."
        )
        _write_sentinel_alert(severity, "TOKEN_BLOAT", msg, sentinel_path=sentinel_path)
        print(f"\n  ⚠ [TOKEN_BLOAT] {msg}")
        alerts_generated.append({"severity": severity, "code": "TOKEN_BLOAT", "message": msg})

    # 1. Zero-files touched with high token consumption for non-review jobs
    elif task_type != "review" and files_count == 0 and total_tokens >= zero_file_token_threshold:
        severity = "CRITICAL" if total_tokens >= 2_000_000 else "WARN"
        msg = (
            f"{job_label}{agent_label} consumed {total_tokens:,} tokens "
            f"({in_tokens:,} in / {out_tokens:,} out) with 0 files touched — "
            "anomalous token bloat detected."
        )
        _write_sentinel_alert(severity, "TOKEN_BLOAT", msg, sentinel_path=sentinel_path)
        print(f"\n  ⚠ [TOKEN_BLOAT] {msg}")
        alerts_generated.append({"severity": severity, "code": "TOKEN_BLOAT", "message": msg})

    # 2. High token-per-file-touched ratio
    elif task_type != "review" and files_count > 0:
        ratio = total_tokens / files_count
        if ratio >= token_per_file_threshold:
            severity = "CRITICAL" if (ratio >= 1_000_000 or total_tokens >= 2_000_000) else "WARN"
            msg = (
                f"{job_label}{agent_label} consumed {total_tokens:,} tokens across {files_count} file(s) "
                f"({ratio:,.0f} tok/file vs threshold {token_per_file_threshold:,}) — "
                "anomalous token-per-file ratio detected."
            )
            _write_sentinel_alert(severity, "TOKEN_BLOAT", msg, sentinel_path=sentinel_path)
            print(f"\n  ⚠ [TOKEN_BLOAT] {msg}")
            alerts_generated.append({"severity": severity, "code": "TOKEN_BLOAT", "message": msg})

    # 3. Cost Inflation
    if cost >= cost_crit_threshold:
        msg = (
            f"{job_label}{agent_label} accumulated ${cost:.2f} "
            f"(exceeds critical threshold ${cost_crit_threshold:.2f}) — "
            "anomalous cost inflation detected."
        )
        _write_sentinel_alert("CRITICAL", "COST_INFLATION", msg, sentinel_path=sentinel_path)
        print(f"\n  🚨 [COST_INFLATION] {msg}")
        alerts_generated.append({
            "severity": "CRITICAL",
            "code": "COST_INFLATION",
            "message": msg,
            "actionable": True,
        })
    elif cost >= cost_warn_threshold:
        msg = (
            f"{job_label}{agent_label} accumulated ${cost:.2f} "
            f"(exceeds warning threshold ${cost_warn_threshold:.2f}) — "
            "anomalous cost inflation detected."
        )
        _write_sentinel_alert("WARN", "COST_INFLATION", msg, sentinel_path=sentinel_path)
        print(f"\n  ⚠ [COST_INFLATION] {msg}")
        alerts_generated.append({"severity": "WARN", "code": "COST_INFLATION", "message": msg})

    return alerts_generated


def check_sentinel_patterns(output_text: str = "", exit_code: int = 0,
                             cmd: str = "") -> None:
    """Detects flatline, success loop, quota-exhausted, and token bloat; writes sentinel alerts."""
    check_model_rates_freshness()
    check_token_bloat()
    telemetry_file = ".synlynk/telemetry.json"
    data = []
    if os.path.exists(telemetry_file):
        try:
            with open(telemetry_file) as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError):
            pass

    execs = [e for e in data if e.get("type") == "exec"]

    if len(execs) >= 3:
        last3 = execs[-3:]
        if (all(e.get("exit_code", 0) != 0 for e in last3) and
                all(e.get("command") == last3[0].get("command") for e in last3)):
            fail_cmd = last3[0].get("command", "unknown")
            _write_sentinel_alert(
                "CRITICAL", "FLATLINE",
                f"`{fail_cmd}` failed 3 times in a row — possible hallucination loop."
            )
            print(f"\n  \U0001f6a8 [FLATLINE] `{fail_cmd}` failed 3x — consider manual intervention.")

    if len(execs) >= 5:
        last5 = execs[-5:]
        if (all(e.get("exit_code", 1) == 0 for e in last5) and
                all(e.get("command") == last5[0].get("command") for e in last5)):
            ts_first = last5[0].get("_ts", 0)
            ts_last = last5[-1].get("_ts", 0)
            window_min = (ts_last - ts_first) / 60 if ts_first else 999
            if window_min < 10:
                _write_sentinel_alert(
                    "WARN", "SUCCESS_LOOP",
                    f"Same command succeeded 5x in {window_min:.1f} min — "
                    "possible automated loop burning tokens."
                )
                print(f"\n  ⚠ [SUCCESS_LOOP] Same command 5x in {window_min:.1f} min.")

    if output_text:
        lower = output_text.lower()
        for phrase in QUOTA_PATTERNS:
            if phrase.lower() in lower:
                cli = cmd.split()[0] if cmd else "agent"
                _write_sentinel_alert(
                    "CRITICAL", "QUOTA_EXHAUSTED",
                    f"`{cli}` — matched \"{phrase}\". "
                    "Check plan limits or switch agent CLI."
                )
                print(f"\n  \U0001f6a8 [QUOTA_EXHAUSTED] Matched \"{phrase}\" in output.")
                try:
                    from synlynk import _get_db, _force_exhaust_quota
                    _quota_conn = _get_db()
                    try:
                        _force_exhaust_quota(_quota_conn, cli, "5h")
                    finally:
                        _quota_conn.close()
                except Exception:
                    pass
                break

    if output_text and exit_code == 0:
        tags = _extract_compliance_tags(output_text)
        if not tags["ran_tests"] and not tags["verify_before_commit"]:
            _write_sentinel_alert(
                "INFO", "VERIFY_SKIP",
                "Job exited 0 but no test or verify evidence found in output. "
                "Review before commit and capture verification signals next time."
            )
            print("  ℹ [VERIFY_SKIP] No test/verify evidence (informational — see sentinel.md)")


def sentinel_list() -> None:
    """Prints all active sentinel alerts."""
    alerts = _summarize_sentinel_alerts(_read_sentinel_alerts())
    if not alerts:
        print("  No active sentinel alerts.")
        return
    print(f"  {len(alerts)} active alert(s):")
    for a in alerts:
        print(f"    {a}")


def _clear_sentinel_alerts(severity: Optional[str] = None, code: Optional[str] = None,
                           agent: Optional[str] = None, sentinel_file: str = ".synlynk/sentinel.md") -> int:
    """Removes matching alerts from sentinel.md and returns the number removed."""
    if not os.path.exists(sentinel_file):
        return 0
    with open(sentinel_file) as f:
        lines = f.readlines()

    kept = []
    removed = 0
    wanted = _normalize_sentinel_severity(severity) if severity else None
    for line in lines:
        stripped = line.strip()
        alert = _parse_sentinel_alert(stripped)
        if alert is None:
            kept.append(line)
            continue
        if wanted and alert["severity"] != wanted:
            kept.append(line)
            continue
        if code and alert["code"] != code:
            kept.append(line)
            continue
        if agent and _extract_sentinel_agent(stripped) != agent:
            kept.append(line)
            continue
        removed += 1

    if removed > 0:
        with open(sentinel_file, "w") as f:
            f.writelines(kept)
    return removed


def sentinel_clear(severity: Optional[str] = None, code: Optional[str] = None,
                   agent: Optional[str] = None) -> None:
    """Removes matching alerts from sentinel.md. No args = clear all structured alerts."""
    sentinel_file = ".synlynk/sentinel.md"
    if not os.path.exists(sentinel_file):
        print("  No sentinel file found.")
        return
    removed = _clear_sentinel_alerts(severity=severity, code=code, agent=agent, sentinel_file=sentinel_file)
    print(f"  Cleared {removed} alert(s).")
