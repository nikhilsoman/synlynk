"""Subscription-quota capture. Dollars stay in cost_entries."""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger("synlynk.quota_capture")

DEFAULT_POLL_INTERVAL_SECONDS = 900
STALENESS_MULTIPLIER = 2
GROK_REFRESH_WAIT_SECONDS = 2.0

DEFAULT_REGISTRY: dict[str, dict] = {
    "claude": {
        "cli_usage_cmd": 'claude -p "/usage" --output-format text',
        "log_scrape": None,
        "has_5h_window": True,
        "interactive_pane_id": None,
    },
    "agy": {
        "cli_usage_cmd": 'agy -p "/usage" --output-format text',
        "log_scrape": None,
        "has_5h_window": True,
        "interactive_pane_id": None,
    },
    "codex": {
        "cli_usage_cmd": None,
        "log_scrape": {
            "path": "~/.codex/sessions/**/*.jsonl",
            "jq_filter": ".payload.rate_limits",
        },
        "has_5h_window": "unknown",
        "interactive_pane_id": None,
    },
    "grok": {
        "cli_usage_cmd": None,
        "log_scrape": {
            "path": "~/.grok/logs/unified.jsonl",
            "jq_filter": 'select(.msg == "billing: fetched credits config")',
        },
        "has_5h_window": False,
        "interactive_pane_id": None,
    },
}

_PERCENT_USED = re.compile(r"^\s*(\d+(?:\.\d+)?)%\s*used\s*$", re.IGNORECASE)
_INLINE_PERCENT_USED = re.compile(r"(\d+(?:\.\d+)?)%\s*used", re.IGNORECASE)
_PCT_ONLY = re.compile(r"^\s*(\d+(?:\.\d+)?)%\s*$")
_ISO_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})")
_NAMED_RESET = re.compile(
    r"\b([A-Za-z]{3,4})\s+(\d{1,2})\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*\(([^)]+)\)",
    re.IGNORECASE,
)
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
# Canonical replacements for legacy IANA links omitted when tzdata-legacy is absent.
_IANA_TZ_ALIASES = {
    "asia/calcutta": "Asia/Kolkata",
    "asia/katmandu": "Asia/Kathmandu",
    "asia/rangoon": "Asia/Yangon",
    "asia/saigon": "Asia/Ho_Chi_Minh",
    "europe/kiev": "Europe/Kyiv",
    "us/eastern": "America/New_York",
    "us/central": "America/Chicago",
    "us/mountain": "America/Denver",
    "us/pacific": "America/Los_Angeles",
    "etc/utc": "UTC",
    "etc/gmt": "UTC",
    "gmt": "UTC",
    "z": "UTC",
}
# Deterministic stdlib-only fallback offsets when system tzdata is missing or incomplete.
_FALLBACK_TZ_OFFSETS: dict[str, timedelta] = {
    "UTC": timedelta(0),
    "Etc/UTC": timedelta(0),
    "GMT": timedelta(0),
    "Etc/GMT": timedelta(0),
    "Z": timedelta(0),
    "Asia/Calcutta": timedelta(hours=5, minutes=30),
    "Asia/Kolkata": timedelta(hours=5, minutes=30),
    "Asia/Kathmandu": timedelta(hours=5, minutes=45),
    "Asia/Katmandu": timedelta(hours=5, minutes=45),
    "Asia/Colombo": timedelta(hours=5, minutes=30),
    "Asia/Dhaka": timedelta(hours=6),
    "Asia/Karachi": timedelta(hours=5),
    "Asia/Dubai": timedelta(hours=4),
    "Asia/Riyadh": timedelta(hours=3),
    "Asia/Jerusalem": timedelta(hours=2),
    "Asia/Bangkok": timedelta(hours=7),
    "Asia/Jakarta": timedelta(hours=7),
    "Asia/Ho_Chi_Minh": timedelta(hours=7),
    "Asia/Saigon": timedelta(hours=7),
    "Asia/Singapore": timedelta(hours=8),
    "Asia/Shanghai": timedelta(hours=8),
    "Asia/Hong_Kong": timedelta(hours=8),
    "Asia/Taipei": timedelta(hours=8),
    "Asia/Tokyo": timedelta(hours=9),
    "Asia/Seoul": timedelta(hours=9),
    "America/New_York": timedelta(hours=-5),
    "America/Toronto": timedelta(hours=-5),
    "America/Detroit": timedelta(hours=-5),
    "US/Eastern": timedelta(hours=-5),
    "America/Chicago": timedelta(hours=-6),
    "America/Mexico_City": timedelta(hours=-6),
    "US/Central": timedelta(hours=-6),
    "America/Denver": timedelta(hours=-7),
    "America/Phoenix": timedelta(hours=-7),
    "US/Mountain": timedelta(hours=-7),
    "America/Los_Angeles": timedelta(hours=-8),
    "America/Vancouver": timedelta(hours=-8),
    "US/Pacific": timedelta(hours=-8),
    "America/Anchorage": timedelta(hours=-9),
    "Pacific/Honolulu": timedelta(hours=-10),
    "America/Sao_Paulo": timedelta(hours=-3),
    "America/Argentina/Buenos_Aires": timedelta(hours=-3),
    "Europe/London": timedelta(0),
    "Europe/Dublin": timedelta(0),
    "Europe/Lisbon": timedelta(0),
    "Europe/Berlin": timedelta(hours=1),
    "Europe/Paris": timedelta(hours=1),
    "Europe/Amsterdam": timedelta(hours=1),
    "Europe/Zurich": timedelta(hours=1),
    "Europe/Madrid": timedelta(hours=1),
    "Europe/Rome": timedelta(hours=1),
    "Europe/Stockholm": timedelta(hours=1),
    "Europe/Warsaw": timedelta(hours=1),
    "Europe/Athens": timedelta(hours=2),
    "Europe/Helsinki": timedelta(hours=2),
    "Europe/Bucharest": timedelta(hours=2),
    "Europe/Kyiv": timedelta(hours=2),
    "Europe/Kiev": timedelta(hours=2),
    "Europe/Istanbul": timedelta(hours=3),
    "Europe/Moscow": timedelta(hours=3),
    "Australia/Perth": timedelta(hours=8),
    "Australia/Sydney": timedelta(hours=10),
    "Australia/Melbourne": timedelta(hours=10),
    "Pacific/Auckland": timedelta(hours=12),
}
_FALLBACK_TZ_OFFSETS_LOWER: dict[str, tuple[str, timedelta]] = {
    name.lower(): (name, offset) for name, offset in _FALLBACK_TZ_OFFSETS.items()
}


def load_registry(repo_path: str | None = None) -> dict[str, dict]:
    """Return the spec default, with a per-harness replace from quota_capture.json."""
    registry = json.loads(json.dumps(DEFAULT_REGISTRY))
    root = Path(repo_path) if repo_path is not None else Path.cwd()
    overlay_path = root / ".synlynk" / "quota_capture.json"
    if not overlay_path.is_file():
        return registry
    try:
        overlay = json.loads(overlay_path.read_text())
    except (OSError, json.JSONDecodeError):
        logger.exception("ignoring unreadable quota capture overlay %s", overlay_path)
        return registry
    if not isinstance(overlay, dict):
        return registry
    for harness, entry in overlay.items():
        if harness == "poll_interval_seconds" or not isinstance(entry, dict):
            continue
        registry[harness] = entry
    return registry


@dataclass(frozen=True)
class WindowReading:
    window: str
    used_percent: float
    resets_at: str | None
    observed_at: str


def _resolve_timezone(tz_name: str, *, harness: str = "unknown") -> tzinfo:
    """Resolve an IANA timezone name with canonical-alias and fixed-offset fallbacks."""
    candidates = [tz_name]
    alias = _IANA_TZ_ALIASES.get(tz_name.lower())
    if alias and alias not in candidates:
        candidates.append(alias)
    for candidate in candidates:
        try:
            return ZoneInfo(candidate)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            continue
    fallback = _FALLBACK_TZ_OFFSETS_LOWER.get(tz_name.lower())
    if fallback is not None:
        canonical_name, offset = fallback
        return timezone(offset, canonical_name)
    logger.warning("unknown timezone %r in %s reset stamp; falling back to UTC", tz_name, harness or "unknown")
    return timezone.utc


def _parse_named_reset(
    line: str, *, now: datetime | None = None, harness: str = "unknown",
) -> str | None:
    match = _NAMED_RESET.search(line)
    if not match:
        return None
    month = _MONTH_MAP.get(match.group(1).lower())
    if month is None:
        return None
    day = int(match.group(2))
    hour = int(match.group(3))
    minute = int(match.group(4) or 0)
    ampm = match.group(5).lower()
    tz_name = match.group(6).strip()
    if not (1 <= hour <= 12 and 0 <= minute <= 59):
        return None
    hour = (0 if hour == 12 else hour) if ampm == "am" else (12 if hour == 12 else hour + 12)
    tz = _resolve_timezone(tz_name, harness=harness)
    if now is None:
        now_utc = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now_utc = now.replace(tzinfo=timezone.utc)
    else:
        now_utc = now.astimezone(timezone.utc)
    base_year = now_utc.astimezone(tz).year
    for offset in range(0, 9):
        try:
            candidate_local = datetime(base_year + offset, month, day, hour, minute, tzinfo=tz)
        except ValueError:
            continue
        candidate_utc = candidate_local.astimezone(timezone.utc)
        if candidate_utc >= now_utc:
            return candidate_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _resets_from_line(
    line: str, *, now: datetime | None = None, harness: str = "unknown",
) -> str | None:
    match = _ISO_STAMP.search(line)
    if match:
        return match.group(0)
    return _parse_named_reset(line, now=now, harness=harness)


def _record_reading(
    found: dict[str, WindowReading],
    window: str,
    used: float,
    resets_at: str | None,
    *,
    collapse_max: bool,
) -> None:
    previous = found.get(window)
    if previous is None:
        found[window] = WindowReading(window, used, resets_at, "")
        return
    if not collapse_max:
        found[window] = WindowReading(
            window, used, resets_at if resets_at is not None else previous.resets_at, "",
        )
        return
    if used > previous.used_percent or (
        used == previous.used_percent and resets_at is not None and previous.resets_at is None
    ):
        found[window] = WindowReading(
            window, used, resets_at if resets_at is not None else previous.resets_at, "",
        )


def _warn_unrecognised(harness: str, text: str) -> None:
    stripped = (text or "").strip()
    if not stripped:
        return
    compact = " ".join(stripped.split())
    if len(compact) > 120:
        compact = compact[:117] + "..."
    logger.warning("unrecognised %s /usage output: %s", harness, compact)


def _parse_headed_usage(
    text: str,
    *,
    collapse_max: bool,
    weekly_requires_all_models: bool,
    now: datetime | None = None,
    harness: str = "unknown",
) -> list[WindowReading]:
    current: str | None = None
    found: dict[str, WindowReading] = {}
    for raw in text.splitlines():
        line = raw.strip()
        lowered = line.lower()
        if lowered.startswith("current session"):
            current = "5h"
        elif lowered.startswith("current week"):
            if weekly_requires_all_models and "all models" not in lowered:
                current = None
                continue
            current = "weekly"
        else:
            if current is None:
                continue
            percent = _PERCENT_USED.match(line)
            if percent:
                used = float(percent.group(1))
                previous = found.get(current)
                _record_reading(
                    found,
                    current,
                    used,
                    previous.resets_at if previous and not collapse_max else None,
                    collapse_max=collapse_max,
                )
                continue
            if lowered.startswith("resets"):
                stamp = _resets_from_line(line, now=now, harness=harness)
                if current in found and stamp:
                    prev = found[current]
                    found[current] = WindowReading(prev.window, prev.used_percent, stamp, prev.observed_at)
            continue

        inline = _INLINE_PERCENT_USED.search(line)
        if inline:
            used = float(inline.group(1))
            stamp = _resets_from_line(line, now=now, harness=harness)
            _record_reading(found, current, used, stamp, collapse_max=collapse_max)
    return list(found.values())


def _agy_tsv_window(label: str) -> str | None:
    lowered = label.strip().lower()
    if "weekly" in lowered:
        return "weekly"
    if "five hour" in lowered or "5 hour" in lowered or "5h" in lowered:
        return "5h"
    return None


def _parse_agy_tsv(
    text: str, *, now: datetime | None = None, harness: str = "agy",
) -> list[WindowReading]:
    found: dict[str, WindowReading] = {}
    for raw in text.splitlines():
        if "\t" not in raw:
            continue
        parts = [part.strip() for part in raw.split("\t")]
        if len(parts) < 3:
            continue
        window = _agy_tsv_window(parts[1])
        if window is None:
            continue
        pct_match = _PCT_ONLY.match(parts[2])
        if not pct_match:
            continue
        pct = float(pct_match.group(1))
        used = round(100.0 - pct, 6) if "remaining" in parts[1].lower() else pct
        stamp = _resets_from_line(parts[3], now=now, harness=harness) if len(parts) >= 4 else None
        _record_reading(found, window, used, stamp, collapse_max=True)
    return list(found.values())


def parse_claude_usage_text(text: str, *, now: datetime | None = None) -> list[WindowReading]:
    readings = _parse_headed_usage(
        text, collapse_max=False, weekly_requires_all_models=True, now=now, harness="claude",
    )
    if not readings:
        _warn_unrecognised("claude", text)
    return readings


def parse_agy_usage_text(text: str, *, now: datetime | None = None) -> list[WindowReading]:
    readings = _parse_agy_tsv(text, now=now, harness="agy")
    if not readings:
        readings = _parse_headed_usage(
            text, collapse_max=True, weekly_requires_all_models=False, now=now, harness="agy",
        )
    if not readings:
        _warn_unrecognised("agy", text)
    return readings


def _unix_to_iso(value: object) -> str | None:
    if not isinstance(value, (int, float)):
        return None
    return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_codex_rate_limits(rate_limits: dict, observed_at: str) -> list[WindowReading]:
    readings: list[WindowReading] = []
    if not isinstance(rate_limits, dict):
        return readings
    for bucket_name in ("primary", "secondary"):
        bucket = rate_limits.get(bucket_name)
        if not isinstance(bucket, dict):
            continue
        minutes = bucket.get("window_minutes")
        if minutes == 10080:
            window = "weekly"
        elif minutes == 300:
            window = "5h"
        else:
            continue
        used = bucket.get("used_percent")
        if used is None:
            continue
        readings.append(
            WindowReading(window, float(used), _unix_to_iso(bucket.get("resets_at")), observed_at)
        )
    return readings


def parse_grok_billing_line(obj: dict) -> list[WindowReading]:
    if not isinstance(obj, dict) or obj.get("msg") != "billing: fetched credits config":
        return []
    config = (obj.get("ctx") or {}).get("config") or {}
    period = config.get("currentPeriod") or {}
    if period.get("type") != "USAGE_PERIOD_TYPE_WEEKLY":
        return []
    used = config.get("creditUsagePercent")
    observed = obj.get("ts")
    if used is None or not isinstance(observed, str):
        return []
    end = period.get("end")
    resets = end if isinstance(end, str) else None
    return [WindowReading("weekly", float(used), resets, observed)]


def insert_snapshots(
    conn,
    harness: str,
    readings: list[WindowReading],
    *,
    source: str,
    job_id: str | None,
    captured_at: str,
    staleness_by_window: dict[str, int],
) -> int:
    by_window: dict[str, WindowReading] = {}
    for reading in readings:
        if reading.window not in {"5h", "weekly"}:
            continue
        by_window[reading.window] = reading
    for window, reading in by_window.items():
        staleness = None if source == "task_boundary" else int(staleness_by_window.get(window, 0))
        conn.execute(
            """INSERT INTO quota_snapshots
               (harness, window, used_percent, resets_at, captured_at, source, staleness_seconds, job_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (harness, window, reading.used_percent, reading.resets_at, captured_at, source, staleness, job_id),
        )
    return len(by_window)


def _parse_iso(value: str) -> datetime:
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def effective_age_seconds(row, now: datetime) -> float:
    if isinstance(row, (tuple, list)):
        captured_val = row[4]
        extra = row[6]
    else:
        captured_val = row["captured_at"]
        extra = row["staleness_seconds"]
    captured = _parse_iso(captured_val)
    age = (now - captured).total_seconds()
    if extra is None:
        return max(0.0, age)
    return max(0.0, age, float(extra))


def _latest_snapshot(conn, harness: str, window: str):
    try:
        if getattr(conn, "row_factory", None) is None:
            import sqlite3
            conn.row_factory = sqlite3.Row
        return conn.execute(
            """SELECT harness, window, used_percent, resets_at, captured_at, source, staleness_seconds, job_id
                 FROM quota_snapshots
                WHERE lower(harness) = lower(?) AND window = ?
                ORDER BY captured_at DESC, id DESC
                LIMIT 1""",
            (harness, window),
        ).fetchone()
    except Exception:
        return None


def _calibrate_percent(conn, harness: str, window: str) -> float | None:
    try:
        if getattr(conn, "row_factory", None) is None:
            import sqlite3
            conn.row_factory = sqlite3.Row
        row = conn.execute(
            """SELECT used_tokens, limit_tokens FROM harness_quotas
                WHERE lower(harness) = lower(?) AND quota_type = ? AND unit = 'tokens'
                  AND limit_tokens > 0
                ORDER BY updated_at DESC
                LIMIT 1""",
            (harness, window),
        ).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    if isinstance(row, (tuple, list)):
        used, limit = row[0], row[1]
    else:
        used, limit = row["used_tokens"], row["limit_tokens"]
    return (float(used) / float(limit)) * 100.0


def window_status(conn, harness: str, window: str, *, now: datetime, registry: dict | None = None) -> dict:
    del registry
    threshold = DEFAULT_POLL_INTERVAL_SECONDS * STALENESS_MULTIPLIER
    row = _latest_snapshot(conn, harness, window)
    if row is not None and effective_age_seconds(row, now) <= threshold:
        return {
            "state": "known",
            "used_percent": float(row["used_percent"]),
            "reason": None,
            "source": row["source"],
            "resets_at": row["resets_at"],
            "captured_at": row["captured_at"],
        }
    calibrated = _calibrate_percent(conn, harness, window)
    if calibrated is not None:
        return {
            "state": "known",
            "used_percent": calibrated,
            "reason": None,
            "source": "calibrate",
            "resets_at": None,
            "captured_at": None,
        }
    reason = "stale" if row is not None else "missing"
    return {
        "state": "unknown",
        "used_percent": None,
        "reason": reason,
        "source": None,
        "resets_at": None,
        "captured_at": None,
    }


def weekly_cost_usd(conn, harness: str, *, now: datetime) -> float:
    cutoff = (now.date() - timedelta(days=6)).isoformat()
    try:
        row = conn.execute(
            """SELECT COALESCE(SUM(total_cost_usd), 0)
                 FROM cost_entries_effective
                WHERE session_date >= ?
                  AND (lower(COALESCE(harness, agent)) = lower(?))""",
            (cutoff, harness),
        ).fetchone()
    except Exception:
        return 0.0
    if row is None or row[0] is None:
        return 0.0
    return float(row[0])


def federated_rows(conn, *, now: datetime | None = None, registry: dict | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    registry = registry if registry is not None else load_registry()
    rows = []
    for harness in registry:
        cost = weekly_cost_usd(conn, harness, now=now)
        for window in ("weekly", "5h"):
            status = window_status(conn, harness, window, now=now, registry=registry)
            rows.append({
                "harness": harness,
                "window": window,
                "state": status["state"],
                "used_percent": status["used_percent"],
                "source": status["source"],
                "resets_at": status["resets_at"],
                "captured_at": status["captured_at"],
                "cost_7d_usd": cost,
                "reason": status["reason"],
            })
    return rows


def format_federated_text(rows: list[dict]) -> str:
    lines = ["harness  window  status   used_percent  source  cost_7d_usd  captured_at"]
    for row in rows:
        used = "—" if row["used_percent"] is None else f"{row['used_percent']:.1f}"
        source = row["source"] or "—"
        captured = row["captured_at"] or "—"
        lines.append(
            f"{row['harness']:<8} {row['window']:<7} {row['state']:<8} {used:<13} {source:<7} "
            f"{row['cost_7d_usd']:<11.2f} {captured}"
        )
    return "\n".join(lines)


def _open_db():
    from synlynk.db import _get_db
    return _get_db()


def _default_runner(argv: list[str], timeout: float) -> str:
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"exit {proc.returncode}")
    return proc.stdout


def _now_iso(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    return current.astimezone(timezone.utc).isoformat()


def _reading_age_seconds(observed_at: str, now: datetime) -> int:
    try:
        observed = _parse_iso(observed_at)
    except ValueError:
        return 0
    return max(0, int((now - observed).total_seconds()))


def capture_cli_text(command: str, *, runner=None, timeout: float = 20) -> str:
    run = runner or _default_runner
    return run(shlex.split(command), timeout)


def _newest_codex_rate_limits(sessions_root: Path) -> tuple[dict, str] | None:
    if not sessions_root.is_dir():
        return None
    files = sorted(sessions_root.rglob("rollout-*.jsonl"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in files:
        last_payload = None
        last_ts = None
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            logger.exception("codex quota log unreadable: %s", path)
            continue
        for line in lines:
            line = line.strip()
            if not line or "rate_limits" not in line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = obj.get("payload") if isinstance(obj, dict) else None
            rate_limits = payload.get("rate_limits") if isinstance(payload, dict) else None
            if isinstance(rate_limits, dict):
                last_payload = rate_limits
                last_ts = obj.get("timestamp")
        if last_payload is not None:
            observed = last_ts if isinstance(last_ts, str) else _now_iso()
            return last_payload, observed
    return None


def _newest_grok_billing(log_path: Path) -> dict | None:
    if not log_path.is_file():
        return None
    last = None
    try:
        lines = log_path.read_text(errors="replace").splitlines()
    except OSError:
        logger.exception("grok quota log unreadable: %s", log_path)
        return None
    for line in lines:
        if "billing: fetched credits config" not in line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("msg") == "billing: fetched credits config":
            last = obj
    return last


def _codex_sessions_root(entry: dict) -> Path:
    scrape = entry.get("log_scrape") or {}
    configured = os.path.expanduser(scrape.get("path") or "")
    if "**" in configured:
        return Path(configured.split("**")[0]).expanduser()
    if configured:
        return Path(configured).expanduser()
    return Path(os.path.expanduser("~/.codex/sessions"))


def capture_harness(
    harness: str,
    *,
    source: str,
    job_id: str | None,
    conn,
    registry: dict | None = None,
    now: datetime | None = None,
    runner=None,
) -> int:
    registry = registry if registry is not None else load_registry()
    name = (harness or "").strip().lower()
    if name == "gemini":
        name = "agy"
    entry = registry.get(name)
    if entry is None or conn is None:
        return 0
    current = now or datetime.now(timezone.utc)
    readings: list[WindowReading] = []
    staleness: dict[str, int] = {}
    try:
        if entry.get("cli_usage_cmd"):
            text = capture_cli_text(entry["cli_usage_cmd"], runner=runner)
            if name == "agy":
                readings = parse_agy_usage_text(text, now=current)
            else:
                readings = parse_claude_usage_text(text, now=current)
            staleness = {item.window: 0 for item in readings}
        elif name == "codex":
            found = _newest_codex_rate_limits(_codex_sessions_root(entry))
            if found is None:
                return 0
            payload, observed = found
            readings = parse_codex_rate_limits(payload, observed)
            age = _reading_age_seconds(observed, current)
            staleness = {item.window: age for item in readings}
        elif name == "grok":
            scrape = entry.get("log_scrape") or {}
            log_path = Path(os.path.expanduser(scrape.get("path") or "~/.grok/logs/unified.jsonl"))
            obj = _newest_grok_billing(log_path)
            if obj is None:
                return 0
            readings = parse_grok_billing_line(obj)
            if readings:
                age = _reading_age_seconds(readings[0].observed_at, current)
                staleness = {item.window: age for item in readings}
        else:
            return 0
    except Exception:
        logger.exception("quota capture failed for %s", name)
        return 0
    if entry.get("has_5h_window") is False:
        readings = [item for item in readings if item.window != "5h"]
    if not readings:
        return 0
    return insert_snapshots(
        conn,
        name,
        readings,
        source=source,
        job_id=job_id,
        captured_at=_now_iso(current),
        staleness_by_window=staleness,
    )


def schedule_boundary_capture(harness: str, job_id: str | None) -> threading.Thread:
    def _run() -> None:
        conn = None
        try:
            conn = _open_db()
            capture_harness(harness, source="task_boundary", job_id=job_id, conn=conn)
            if conn is not None:
                conn.commit()
        except Exception:
            logger.exception("boundary quota capture failed for %s", harness)
        finally:
            if conn is not None:
                conn.close()

    thread = threading.Thread(target=_run, name=f"quota-boundary-{harness}", daemon=True)
    thread.start()
    return thread


def _normalize_harness_name(harness: str) -> str:
    name = os.path.basename(str(harness or "")).strip().lower()
    if name == "gemini":
        return "agy"
    return name


def on_exec_finished(cmd_args: list) -> None:
    if not cmd_args:
        return
    name = _normalize_harness_name(cmd_args[0])
    if name not in load_registry():
        return
    schedule_boundary_capture(name, None)


def on_job_terminal(harness: str, job_id: str, status: str) -> None:
    if status != "done":
        return
    name = _normalize_harness_name(harness)
    if name not in load_registry():
        return
    schedule_boundary_capture(name, job_id)


def note_exec_return(cmd_args: list, exit_code: int) -> int:
    try:
        on_exec_finished(cmd_args)
    except Exception:
        logger.exception("quota boundary schedule failed")
    return exit_code


def note_job_settled(*, settled: bool, harness: str | None, job_id: str, status: str) -> None:
    if not settled or not harness or status != "done":
        return
    try:
        on_job_terminal(harness, job_id, status)
    except Exception:
        logger.exception("quota boundary schedule failed for job %s", job_id)


def refresh_grok_pane(pane_id: str, *, runner=None, sleeper=None) -> None:
    run = runner or _default_runner
    pause = sleeper or time.sleep
    run(["herdr", "pane", "send-text", pane_id, "/usage"], 10)
    run(["herdr", "pane", "send-keys", pane_id, "Enter"], 10)
    pause(GROK_REFRESH_WAIT_SECONDS)


def _grok_line_age(obj: dict | None, now: datetime) -> float | None:
    if obj is None:
        return None
    readings = parse_grok_billing_line(obj)
    if not readings:
        return None
    return float(_reading_age_seconds(readings[0].observed_at, now))


def poll_once(
    *,
    conn=None,
    registry: dict | None = None,
    now: datetime | None = None,
    runner=None,
    sleeper=None,
) -> int:
    owns_conn = conn is None
    if owns_conn:
        conn = _open_db()
    current = now or datetime.now(timezone.utc)
    registry = registry if registry is not None else load_registry()
    written = 0
    try:
        for harness, entry in registry.items():
            try:
                if harness == "grok":
                    scrape = entry.get("log_scrape") or {}
                    log_path = Path(os.path.expanduser(scrape.get("path") or "~/.grok/logs/unified.jsonl"))
                    existing = _newest_grok_billing(log_path)
                    age = _grok_line_age(existing, current)
                    pane_id = entry.get("interactive_pane_id")
                    if pane_id and (age is None or age > DEFAULT_POLL_INTERVAL_SECONDS):
                        try:
                            refresh_grok_pane(pane_id, runner=runner, sleeper=sleeper)
                        except Exception:
                            logger.exception("grok pane refresh failed for %s", pane_id)
                written += capture_harness(
                    harness, source="poller", job_id=None, conn=conn,
                    registry=registry, now=current, runner=runner,
                )
            except Exception:
                logger.exception("quota poll failed for %s", harness)
        if conn is not None:
            conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()
    return written


def cmd_quota_federated(json_output: bool = False) -> None:
    conn = _open_db()
    try:
        rows = federated_rows(conn)
    finally:
        if conn is not None:
            conn.close()
    if json_output:
        print(json.dumps(rows, indent=2))
    else:
        print(format_federated_text(rows))


def prefer_harness_by_weekly_headroom(
    incumbent: str,
    fallbacks: list[str],
    conn,
    now: datetime | None = None,
    registry: dict | None = None,
) -> str:
    current = now or datetime.now(timezone.utc)
    registry = registry if registry is not None else load_registry()
    order = [incumbent]
    for name in fallbacks:
        if name and name not in order:
            order.append(name)
    eligible: list[tuple[float, int, str]] = []
    for harness in order:
        try:
            five = window_status(conn, harness, "5h", now=current, registry=registry)
            weekly = window_status(conn, harness, "weekly", now=current, registry=registry)
        except Exception:
            logger.exception("quota routing skipped %s", harness)
            continue
        if five["state"] == "known" and five["used_percent"] is not None and five["used_percent"] >= 100:
            continue
        if weekly["state"] != "known" or weekly["used_percent"] is None:
            continue
        tie = 0 if harness == incumbent else 1
        eligible.append((float(weekly["used_percent"]), tie, harness))
    if not eligible:
        return incumbent
    eligible.sort()
    return eligible[0][2]
