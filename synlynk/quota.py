"""synlynk quota: per-harness quota headroom, upsert, and cost estimation."""

import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Optional

from synlynk._lazy import pkg as _pkg

try:
    from datetime import UTC  # Python 3.11+
except ImportError:  # pragma: no cover
    UTC = timezone.utc  # type: ignore[misc,assignment]


# Plan-driven quota windows. Harnesses reset on different cadences — not a
# fixed shared shape. "5h" covers Claude Max/Team rolling plan windows.
QUOTA_TYPES = ("5h", "hourly", "daily", "weekly", "monthly")
QUOTA_UNITS = ("tokens", "requests")

# T0 (gh:#6184): the freshness of the quota signal, reported separately from
# the `degraded` boolean. `degraded` has always meant "do not trust this
# number"; it could not say *why*, so a harness we simply have no data for was
# indistinguishable from one whose quota table failed to read. These three
# states make that distinction machine-readable without changing `degraded`.
QUOTA_STATE_FRESH = "fresh"        # a quota row inside the staleness TTL
QUOTA_STATE_UNKNOWN = "unknown"    # no row, a stale row, or an expired window
QUOTA_STATE_DEGRADED = "degraded"  # the read itself failed
# Capability scores within this gap are considered ties → break on cost (#140).
_CAPABILITY_COST_TIE_GAP = 0.15

# Rolling window lengths used for telemetry aggregation (#291).
# "monthly" is approximated as 30 days — provider calendars vary.
_QUOTA_WINDOW_SECONDS = {
    "5h": 5 * 3600,
    "hourly": 3600,
    "daily": 86400,
    "weekly": 7 * 86400,
    "monthly": 30 * 86400,
}

# Default capacity when providers don't expose a usage/limits API.
# These are synlynk-proxy ceilings (telemetry-derived usage vs config limits),
# not live Anthropic/OpenAI plan meters. Override via
# .synlynk/config.json → budget.quota_limits.
_DEFAULT_QUOTA_LIMITS = {
    "5h": {"tokens": 200_000, "requests": 100},
    "hourly": {"tokens": 100_000, "requests": 30},
    "daily": {"tokens": 500_000, "requests": 200},
    "weekly": {"tokens": 2_000_000, "requests": 1_000},
    "monthly": {"tokens": 5_000_000, "requests": 3_000},
}

# Harness binary names we attribute telemetry to (first token of command).
_KNOWN_AGENT_BINARIES = frozenset({
    "claude", "agy", "codex", "grok", "gemini", "local",
})


def _quota_headroom(limit_tokens: int, used_tokens: int) -> int:
    """Return remaining capacity for a quota row (never negative)."""
    try:
        return max(0, int(limit_tokens) - int(used_tokens or 0))
    except (TypeError, ValueError):
        return 0


def _load_telemetry_events(telemetry_path: Optional[str] = None) -> list:
    """Load .synlynk/telemetry.json events; return [] on missing/unreadable."""
    path = telemetry_path or os.path.join(".synlynk", "telemetry.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError, TypeError):
        return []


def _event_epoch(event: dict) -> Optional[float]:
    """Best-effort epoch seconds from a telemetry event."""
    ts = event.get("_ts")
    if ts is not None:
        try:
            return float(ts)
        except (TypeError, ValueError):
            pass
    raw = event.get("timestamp")
    if not raw or not isinstance(raw, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(raw, fmt)
            if fmt.endswith("Z") or "T" in fmt:
                dt = dt.replace(tzinfo=UTC)
            else:
                # Naive local timestamps — treat as local wall clock via time.mktime.
                return time.mktime(dt.timetuple())
            return dt.timestamp()
        except ValueError:
            continue
    return None


def _agent_from_telemetry_event(event: dict) -> Optional[str]:
    """Resolve harness name from an explicit field or the command's first token."""
    agent = event.get("agent")
    if isinstance(agent, str) and agent.strip():
        name = agent.strip().lower()
        # Normalize common aliases
        if name == "gemini":
            return "agy"
        return name
    cmd = event.get("command") or ""
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    first = cmd.strip().split()[0]
    # Strip path components: /usr/local/bin/claude → claude
    first = os.path.basename(first).lower()
    if first == "gemini":
        return "agy"
    if first in _KNOWN_AGENT_BINARIES:
        return first
    return None


def _quota_limits_from_config() -> dict:
    """Merge config budget.quota_limits over defaults.

    Expected shape (all optional)::

        "budget": {
          "quota_limits": {
            "5h": {"tokens": 200000, "requests": 100},
            ...
          }
        }
    """
    limits = {
        qtype: dict(vals) for qtype, vals in _DEFAULT_QUOTA_LIMITS.items()
    }
    try:
        config = _pkg("load_config")()
        overrides = (config or {}).get("budget", {}).get("quota_limits") or {}
    except Exception:
        return limits
    if not isinstance(overrides, dict):
        return limits
    for qtype, vals in overrides.items():
        if qtype not in limits or not isinstance(vals, dict):
            continue
        for unit_key in ("tokens", "requests"):
            if unit_key in vals:
                try:
                    limits[qtype][unit_key] = int(vals[unit_key])
                except (TypeError, ValueError):
                    pass
    return limits


def _window_reset_at_iso(now: float, window_seconds: int) -> str:
    """ISO-8601 UTC timestamp for when the current rolling window ends."""
    # Rolling window: reset is "now + remaining time until window rolls fully"
    # For a simple rolling proxy, report end of current window as now + full length
    # from the oldest event's alignment is complex; use now + window as horizon.
    # More useful for operators: next full-window expiry from now.
    reset_epoch = now + window_seconds
    return datetime.fromtimestamp(reset_epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _aggregate_usage_from_telemetry(
    events: list,
    *,
    now: Optional[float] = None,
) -> dict:
    """Aggregate per-harness token and request usage inside each quota window.

    Returns::

        {
          "claude": {
            "5h": {"tokens": 1200, "requests": 3},
            "hourly": {...},
            ...
          },
          ...
        }

    Only harnesses observed in telemetry are included. Events without a parseable
    timestamp are skipped (cannot attribute to a window).
    """
    now_ts = float(now if now is not None else time.time())
    usage: dict = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        # Count exec + completed dispatch-related token rows; skip pure markers
        # without usage when type is unknown. Prefer type=="exec" (has tokens).
        etype = event.get("type")
        if etype not in (None, "exec", "dispatch"):
            # Still allow bare events that carry tokens/harness without type
            if event.get("in_tokens") is None and event.get("out_tokens") is None:
                if etype not in ("exec",):
                    continue
        agent = _agent_from_telemetry_event(event)
        if not agent:
            continue
        epoch = _event_epoch(event)
        if epoch is None:
            continue
        try:
            in_tok = int(event.get("in_tokens") or 0)
            out_tok = int(event.get("out_tokens") or 0)
        except (TypeError, ValueError):
            in_tok, out_tok = 0, 0
        total_tok = max(0, in_tok) + max(0, out_tok)
        # Request-count proxy: every exec (and token-bearing dispatch) counts as 1
        is_request = etype == "exec" or total_tok > 0 or event.get("command")
        if not is_request and total_tok <= 0:
            continue
        route = event.get("accounting_route")
        usage_key = tuple(route) if route else agent
        agent_usage = usage.setdefault(usage_key, {
            q: {"tokens": 0, "requests": 0} for q in QUOTA_TYPES
        })
        for qtype, window_s in _QUOTA_WINDOW_SECONDS.items():
            if epoch >= now_ts - window_s:
                agent_usage[qtype]["tokens"] += total_tok
                if etype == "exec" or total_tok > 0:
                    agent_usage[qtype]["requests"] += 1
    return usage


def refresh_agent_quotas_from_telemetry(
    conn=None,
    *,
    telemetry_path: Optional[str] = None,
    now: Optional[float] = None,
) -> int:
    """Populate harness_quotas from exec telemetry and attributed dispatch costs.

    Provider CLIs rarely expose a durable usage/limits API, so synlynk uses its
    own recorded usage with config/default ceilings. Attributed dispatches
    use the effective cost row so reconciliation retries do not double-count.

    Returns the number of harness_quotas rows written/updated.
    """
    events = _load_telemetry_events(telemetry_path)
    now_ts = float(now if now is not None else time.time())
    limits = _quota_limits_from_config()
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    written = 0
    try:
        if "accounting_route" in {
            row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")
        }:
            for route, timestamp, input_tokens, output_tokens in conn.execute(
                """SELECT dj.accounting_route, strftime('%s', ce.recorded_at),
                          ce.input_tokens, ce.output_tokens
                   FROM cost_entries_effective ce JOIN daemon_jobs dj USING (job_id)
                   WHERE dj.accounting_route IS NOT NULL
                     AND ce.cost_source IN ('actual', 'estimated_token_rate')
                     AND ce.recorded_at >= datetime(?, 'unixepoch')""",
                (now_ts - max(_QUOTA_WINDOW_SECONDS.values()),),
            ):
                key = json.loads(route)
                events.append({
                    "agent": key[0], "accounting_route": key, "_ts": timestamp,
                    "in_tokens": input_tokens, "out_tokens": output_tokens,
                })
        usage = _aggregate_usage_from_telemetry(events, now=now_ts)
        for key, windows in usage.items():
            agent, gateway, model = key if isinstance(key, tuple) else (key, "native", "unknown")
            track = f"gateway:{gateway}" if gateway != "native" else "default"
            route_fields = {"gateway": gateway, "track": track} if isinstance(key, tuple) else {}
            for qtype in QUOTA_TYPES:
                w = windows.get(qtype) or {"tokens": 0, "requests": 0}
                window_s = _QUOTA_WINDOW_SECONDS[qtype]
                reset_at = _window_reset_at_iso(now_ts, window_s)
                qlimits = limits.get(qtype) or _DEFAULT_QUOTA_LIMITS[qtype]
                token_limit = int(qlimits.get("tokens") or 0)
                req_limit = int(qlimits.get("requests") or 0)
                if token_limit > 0:
                    _upsert_agent_quota(
                        agent,
                        qtype,
                        limit_tokens=token_limit,
                        used_tokens=int(w.get("tokens") or 0),
                        model=model,
                        unit="tokens",
                        reset_at=reset_at,
                        conn=conn,
                        **route_fields,
                    )
                    written += 1
                if req_limit > 0:
                    _upsert_agent_quota(
                        agent,
                        qtype,
                        limit_tokens=req_limit,
                        used_tokens=int(w.get("requests") or 0),
                        model=model,
                        unit="requests",
                        reset_at=reset_at,
                        conn=conn,
                        **route_fields,
                    )
                    written += 1
        # Always commit quota rows so stage-2 / CLI see durable headroom even when
        # the caller passed an open connection (SQLite same-conn visibility alone
        # is not enough once that conn closes without commit).
        if written:
            conn.commit()
    finally:
        if own_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return written


# Back-compat private alias used by package re-exports / tests.
_refresh_agent_quotas_from_telemetry = refresh_agent_quotas_from_telemetry


def cmd_quota(agent: Optional[str] = None, json_output: bool = False) -> None:
    """Report per-harness quota headroom and reset times (synlynk quota).

    Refreshes harness_quotas from telemetry first so the table is never a
    permanent empty shell when usage data exists.
    """
    # Refresh proxy usage before read so CLI and stage-2 share one pipeline.
    refresh_agent_quotas_from_telemetry()

    conn = _pkg("_get_db")()
    try:
        if agent:
            agents = [agent]
        else:
            rows = conn.execute(
                "SELECT DISTINCT harness FROM harness_quotas ORDER BY harness"
            ).fetchall()
            agents = [r[0] for r in rows]
            if not agents:
                # Also surface known fleet agents with no signal yet
                baselines = _pkg("HARNESS_CAPABILITY_BASELINES") or {}
                agents = sorted(baselines.keys()) if baselines else []

        report = []
        for name in agents:
            rows = _read_agent_quota_rows(conn, name) or []
            status = _quota_status_for_agent(conn, name)
            report.append({
                "agent": name,
                "status": status.get("status"),
                "degraded": status.get("degraded"),
                "reason": status.get("reason"),
                "min_headroom": status.get("headroom"),
                "unit": status.get("unit"),
                "windows": [
                    {
                        "quota_type": r["quota_type"],
                        "unit": r["unit"],
                        "limit": r["limit_tokens"],
                        "used": r["used_tokens"],
                        "headroom": r["headroom"],
                        "reset_at": r["reset_at"],
                        "updated_at": r["updated_at"],
                    }
                    for r in rows
                ],
            })
    finally:
        conn.close()

    if json_output:
        print(json.dumps({"agents": report, "source": "telemetry_proxy"}, indent=2))
        return

    if not report or all(not a["windows"] for a in report):
        print("  No agent quota data yet.")
        print("  Run synlynk exec / dispatch so telemetry accumulates, then re-run")
        print("  `synlynk quota`. Limits come from budget.quota_limits (or defaults).")
        return

    print("  Agent quota headroom  (source: telemetry proxy + config limits)")
    print("  " + "─" * 72)
    for entry in report:
        name = entry["agent"]
        windows = entry["windows"]
        if not windows:
            print(f"  {name:10s}  (no rows — degraded/unknown for stage-2 gate)")
            continue
        st = entry["status"]
        deg = " degraded" if entry.get("degraded") else ""
        mh = entry.get("min_headroom")
        unit = entry.get("unit") or ""
        mh_s = f"{mh:,} {unit}" if mh is not None else "—"
        print(f"  {name:10s}  status={st}{deg}  min_headroom={mh_s}")
        # Group by quota_type for a compact table
        by_type: dict = {}
        for w in windows:
            by_type.setdefault(w["quota_type"], []).append(w)
        for qtype in QUOTA_TYPES:
            if qtype not in by_type:
                continue
            parts = []
            reset_at = None
            for w in by_type[qtype]:
                parts.append(
                    f"{w['unit']}: {w['used']:,}/{w['limit']:,} "
                    f"(headroom {w['headroom']:,})"
                )
                reset_at = w.get("reset_at") or reset_at
            reset_s = f"  reset≈{reset_at}" if reset_at else ""
            print(f"    {qtype:8s}  " + "  ·  ".join(parts) + reset_s)
    print()
    print("  Note: usage is summed from .synlynk/telemetry.json within each rolling")
    print("  window; limits are config defaults, not live provider plan meters.")


def cmd_quota_tpm_view() -> None:
    """Read-only CLI wrapper around tpm_observe_reservations()."""
    from synlynk.tpm_hooks import tpm_observe_reservations

    conn = _pkg("_get_db")()
    try:
        reservations = tpm_observe_reservations(conn)
    finally:
        conn.close()

    if not reservations:
        print("  No open reservations")
        return

    print(
        f"\n  {'Harness':<10} {'Tokens':>10} {'Scope':<10} "
        f"{'Scope ID':<14} {'Job ID':<14} {'Headroom':>10}"
    )
    print("  " + "-" * 72)
    for reservation in reservations:
        headroom = (
            "unknown"
            if reservation["current_headroom"] is None
            else f"{reservation['current_headroom']:,}"
        )
        print(
            f"  {reservation['harness']:<10} {reservation['tokens']:>10,} "
            f"{reservation['scope']:<10} "
            f"{(reservation['scope_id'] or '-'):<14} "
            f"{(reservation['job_id'] or '-'):<14} {headroom:>10}"
        )


def resolve_harness_track(harness: str, model: Optional[str] = None) -> str:
    """Resolve the quota track for a given harness and model.
    
    Antigravity (Google AI Pro) provides multi-track quotas:
    - 'claude_proxy': Claude models proxied via Antigravity
    - 'gpt_oss': GPT and Open Source models (e.g. DeepSeek, Qwen)
    - 'gemini': Native Gemini models
    Other harnesses default to 'default'.
    """
    if harness == "agy":
        mod_lower = (model or "").lower()
        if "claude" in mod_lower:
            return "claude_proxy"
        if any(k in mod_lower for k in ("gpt", "oss", "deepseek", "qwen", "llama", "mistral")):
            return "gpt_oss"
        return "gemini"
    return "default"


_BURN_RATE_MIN_SAMPLES = 5
_BURN_RATE_MULTIPLIER_MIN = 0.5
_BURN_RATE_MULTIPLIER_MAX = 2.0


def resolve_burn_rate_multiplier(harness: str, model: str, conn=None) -> float:
    """Predicts how much faster/slower `model` burns `harness`'s pooled quota
    window compared to that harness's own average across all models.

    1.0 is neutral: returned whenever the (harness, model) pair has fewer
    than _BURN_RATE_MIN_SAMPLES completed cost_entries rows, so an unseen
    model/harness pair never gets an untrusted weighting applied to it.
    Reuses the same >=5-sample threshold as the Empirical Capability
    Assessment Policy rather than introducing a second magic number.
    """
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        pair_row = conn.execute(
            "SELECT COUNT(*), AVG(COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0)) "
            "FROM cost_entries_effective WHERE lower(harness) = lower(?) AND model = ?",
            (harness, model),
        ).fetchone()
        pair_count = pair_row[0] if pair_row else 0
        if pair_count < _BURN_RATE_MIN_SAMPLES:
            return 1.0
        pair_avg = float(pair_row[1] or 0.0)

        harness_row = conn.execute(
            "SELECT AVG(COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0)) "
            "FROM cost_entries_effective WHERE lower(harness) = lower(?)",
            (harness,),
        ).fetchone()
        harness_avg = float(harness_row[0] or 0.0) if harness_row else 0.0
        if harness_avg <= 0.0:
            return 1.0
        # Govern learned values so one pathological model or a short-lived
        # telemetry skew cannot make a reservation effectively unbounded (or
        # under-reserve enough to defeat the quota gate).
        return max(
            _BURN_RATE_MULTIPLIER_MIN,
            min(_BURN_RATE_MULTIPLIER_MAX, pair_avg / harness_avg),
        )
    finally:
        if own_conn:
            conn.close()


def refresh_burn_rate_weights(conn=None) -> int:
    """Recomputes and caches resolve_burn_rate_multiplier() for every
    (harness, model) pair with enough samples. Returns the number of rows
    written. Called from the daemon's quota calibration tick (Task 7).
    """
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        pairs = conn.execute(
            "SELECT harness, model, COUNT(*) FROM cost_entries_effective "
            "WHERE harness IS NOT NULL AND model IS NOT NULL "
            "GROUP BY lower(harness), model "
            "HAVING COUNT(*) >= ?",
            (_BURN_RATE_MIN_SAMPLES,),
        ).fetchall()
        written = 0
        for harness, model, sample_count in pairs:
            multiplier = resolve_burn_rate_multiplier(harness, model, conn=conn)
            conn.execute(
                "INSERT INTO quota_burn_rate_weights (harness, model, multiplier, sample_count, updated_at) "
                "VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(harness, model) DO UPDATE SET "
                "multiplier=excluded.multiplier, sample_count=excluded.sample_count, "
                "updated_at=excluded.updated_at",
                (harness, model, multiplier, sample_count),
            )
            written += 1
        conn.commit()
        return written
    finally:
        if own_conn:
            conn.close()


def cached_burn_rate_multiplier(harness: str, model: Optional[str], conn) -> float:
    """Reads the cached multiplier for dispatch-time use (no live recompute,
    since dispatch is latency-sensitive). 1.0 if no cached row exists yet.
    """
    if not model:
        return 1.0
    row = conn.execute(
        "SELECT multiplier FROM quota_burn_rate_weights WHERE lower(harness) = lower(?) AND model = ?",
        (harness, model),
    ).fetchone()
    return float(row[0]) if row else 1.0


def _upsert_agent_quota(
    agent: str,
    quota_type: str,
    limit_tokens: int,
    used_tokens: int = 0,
    *,
    track: str = "default",
    gateway: str = "native",
    model: str = "unknown",
    unit: str = "tokens",
    reset_at: Optional[str] = None,
    conn=None,
) -> None:
    """Insert or update an harness_quotas row. Validates quota_type and unit."""
    if quota_type not in QUOTA_TYPES:
        raise ValueError(
            f"Invalid quota_type {quota_type!r}. Allowed: {', '.join(QUOTA_TYPES)}"
        )
    if unit not in QUOTA_UNITS:
        raise ValueError(
            f"Invalid unit {unit!r}. Allowed: {', '.join(QUOTA_UNITS)}"
        )
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_quotas)")}
        has_track = "track" in cols

        if has_track and gateway != "native":
            conn.execute(
                """
                INSERT INTO harness_quotas
                    (harness, gateway, track, model, quota_type, unit, limit_tokens,
                     used_tokens, reset_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(harness, track, model, quota_type, unit) DO UPDATE SET
                    limit_tokens = excluded.limit_tokens,
                    used_tokens = excluded.used_tokens,
                    reset_at = excluded.reset_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (agent, gateway, track, model, quota_type, unit, int(limit_tokens),
                 int(used_tokens or 0), reset_at),
            )
        elif has_track:
            conn.execute(
                """
                INSERT INTO harness_quotas
                    (harness, track, model, quota_type, unit, limit_tokens, used_tokens,
                     reset_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(harness, track, model, quota_type, unit) DO UPDATE SET
                    limit_tokens = excluded.limit_tokens,
                    used_tokens  = excluded.used_tokens,
                    reset_at     = excluded.reset_at,
                    updated_at   = CURRENT_TIMESTAMP
                """,
                (
                    agent,
                    track or "default",
                    model or "unknown",
                    quota_type,
                    unit,
                    int(limit_tokens),
                    int(used_tokens or 0),
                    reset_at,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO harness_quotas
                    (harness, model, quota_type, unit, limit_tokens, used_tokens,
                     reset_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(harness, model, quota_type, unit) DO UPDATE SET
                    limit_tokens = excluded.limit_tokens,
                    used_tokens  = excluded.used_tokens,
                    reset_at     = excluded.reset_at,
                    updated_at   = CURRENT_TIMESTAMP
                """,
                (
                    agent,
                    model or "unknown",
                    quota_type,
                    unit,
                    int(limit_tokens),
                    int(used_tokens or 0),
                    reset_at,
                ),
            )
        conn.commit()
    finally:
        if own_conn:
            conn.close()


_RESERVATION_EXPIRY_SECONDS = 24 * 3600  # comfortably > longest QUOTA_TYPES window (5h)


def _open_reservation(
    conn=None,
    harness: str = None,
    tokens: int = 0,
    scope: str = None,
    scope_id: Optional[str] = None,
    job_id: Optional[str] = None,
    track: Optional[str] = None,
) -> int:
    """Opens an harness_reservations row. Returns the new reservation id.

    scope is one of 'plan' | 'session' | 'adhoc'; callers are internal and
    already constrained by the design's dispatch-time flow.
    """
    if not harness:
        raise ValueError("harness is required")
    if not isinstance(tokens, int) or tokens <= 0:
        raise ValueError("tokens must be a positive integer")
    if not scope:
        raise ValueError("scope is required")

    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_reservations)")}
        if "track" in cols:
            cur = conn.execute(
                "INSERT INTO harness_reservations "
                "(harness, tokens, scope, scope_id, job_id, status, track) "
                "VALUES (?, ?, ?, ?, ?, 'open', ?)",
                (harness, int(tokens), scope, scope_id, job_id, track),
            )
        else:
            cur = conn.execute(
                "INSERT INTO harness_reservations (harness, tokens, scope, scope_id, job_id, status) "
                "VALUES (?, ?, ?, ?, ?, 'open')",
                (harness, int(tokens), scope, scope_id, job_id),
            )
        conn.commit()
        return cur.lastrowid
    finally:
        if own_conn and conn is not None:
            conn.close()


def _release_reservation(conn, reservation_id: int) -> None:
    """Marks a reservation released. Idempotent -- releasing twice is a no-op
    on the second call since the WHERE clause only matches status='open'."""
    conn.execute(
        "UPDATE harness_reservations SET status='released', released_at=CURRENT_TIMESTAMP "
        "WHERE id=? AND status='open'",
        (reservation_id,),
    )
    conn.commit()


def _open_reservations_sum(conn, harness: str, track: Optional[str] = None) -> int:
    """Sums tokens from open, non-expired reservations for one harness.

    Lazy expiry: a reservation older than _RESERVATION_EXPIRY_SECONDS is
    excluded from the sum on read, not physically mutated -- avoids an extra
    write on every dispatch just to sweep abandoned reservations.
    """
    cutoff = datetime.now(UTC).timestamp() - _RESERVATION_EXPIRY_SECONDS
    cutoff_iso = datetime.fromtimestamp(cutoff, UTC).strftime("%Y-%m-%d %H:%M:%S")
    cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_reservations)")}
    if track and "track" in cols:
        # Older rows have no track and still commit the whole harness.
        # A track-scoped row counts only against that provider pool.
        row = conn.execute(
            "SELECT COALESCE(SUM(tokens), 0) FROM harness_reservations "
            "WHERE harness=? AND status='open' AND created_at >= ? "
            "AND (track IS NULL OR track=?)",
            (harness, cutoff_iso, track),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COALESCE(SUM(tokens), 0) FROM harness_reservations "
            "WHERE harness=? AND status='open' AND created_at >= ?",
            (harness, cutoff_iso),
        ).fetchone()
    return int(row[0] or 0)


def _force_exhaust_quota(conn, harness: str, window: str) -> None:
    """Reactive correction: zeroes `harness`'s headroom for `window` immediately,
    from a real observed rejection signal (see sentinel.py QUOTA_EXHAUSTED).

    Never touches daemon_jobs -- running jobs keep running (wait/resume policy).
    If no harness_quotas row exists yet for this harness/window, creates a
    zero-headroom placeholder row so the next _quota_status_for_agent() call
    sees it as exhausted rather than "unknown" (degraded, non-blocking).
    """
    if window not in QUOTA_TYPES:
        window = "5h"
    rows = conn.execute(
        "SELECT model, unit, limit_tokens FROM harness_quotas WHERE harness=? AND quota_type=?",
        (harness, window),
    ).fetchall()
    if not rows:
        _upsert_agent_quota(
            harness, window, limit_tokens=0, used_tokens=0, unit="tokens", conn=conn
        )
        return
    for model, unit, limit_tokens in rows:
        conn.execute(
            "UPDATE harness_quotas SET used_tokens=?, updated_at=CURRENT_TIMESTAMP "
            "WHERE harness=? AND model=? AND quota_type=? AND unit=?",
            (int(limit_tokens), harness, model, window, unit),
        )
    conn.commit()


def _project_request_quota_from_config() -> Optional[dict]:
    """Unify project-level budget.limit_requests with harness_quotas request unit.

    Returns a synthetic quota dict, or None if config cannot be read.
    This is the bridge between .synlynk/config.json limit_requests and the
    per-harness request-unit rows in harness_quotas — not a substitute for
    per-harness plan quotas, but a workspace floor when no harness-level request
    row exists.
    """
    try:
        config = _pkg("load_config")()
        limit_reqs = int(config.get("budget", {}).get("limit_requests") or 0)
    except Exception:
        return None
    if limit_reqs <= 0:
        return None
    used = 0
    telemetry_file = ".synlynk/telemetry.json"
    if __import__("os").path.exists(telemetry_file):
        try:
            with open(telemetry_file) as f:
                data = json.load(f)
            used = sum(1 for e in data if e.get("type") == "exec")
        except (json.JSONDecodeError, IOError, TypeError):
            # Degraded: cannot read usage this cycle — treat used as 0 so we
            # don't hard-block on a missing signal (conservative headroom).
            used = 0
    return {
        "agent": "*",
        "model": "project",
        "quota_type": "monthly",
        "unit": "requests",
        "limit_tokens": limit_reqs,
        "used_tokens": used,
        "headroom": _quota_headroom(limit_reqs, used),
        "source": "config.budget.limit_requests",
    }


def _read_agent_quota_rows(conn, agent: str, track: Optional[str] = None) -> Optional[list]:
    """Read harness_quotas rows for a harness.

    Returns:
      - list of row dicts on success (may be empty — empty means no signal)
      - None if the table/query failed (degraded: quota unreadable this cycle)

    Degraded-mode contract (#141): callers must not hard-block when this
    returns None or an empty list. Route conservatively (prefer agents with
    known headroom) but keep the agent eligible.
    """
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_quotas)")}
        has_track = "track" in cols
        if has_track and track is not None:
            rows = conn.execute(
                """
                SELECT harness, model, quota_type, unit, limit_tokens, used_tokens,
                       reset_at, updated_at, track
                FROM harness_quotas
                WHERE harness = ? AND track = ?
                """,
                (agent, track),
            ).fetchall()
        elif has_track:
            rows = conn.execute(
                """
                SELECT harness, model, quota_type, unit, limit_tokens, used_tokens,
                       reset_at, updated_at, track
                FROM harness_quotas
                WHERE harness = ?
                """,
                (agent,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT harness, model, quota_type, unit, limit_tokens, used_tokens,
                       reset_at, updated_at
                FROM harness_quotas
                WHERE harness = ?
                """,
                (agent,),
            ).fetchall()
    except Exception:
        return None
    result = []
    for r in rows:
        limit_v = r[4]
        used_v = r[5]
        row_track = r[8] if len(r) > 8 else "default"
        result.append({
            "agent": r[0],
            "track": row_track,
            "model": r[1],
            "quota_type": r[2],
            "unit": r[3] or "tokens",
            "limit_tokens": limit_v,
            "used_tokens": used_v,
            "headroom": _quota_headroom(limit_v, used_v),
            "reset_at": r[6],
            "updated_at": r[7],
            "source": "harness_quotas",
        })
    return result


def _parse_quota_timestamp(value) -> Optional[datetime]:
    """Parse a `harness_quotas` timestamp. None when absent or unparseable."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    # SQLite's CURRENT_TIMESTAMP writes "YYYY-MM-DD HH:MM:SS" (UTC, no offset).
    text = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _quota_staleness_ttl_seconds() -> int:
    """The shared staleness TTL (T0). Falls back if the capture module moves."""
    try:
        from synlynk.quota_capture import staleness_ttl_seconds
        return staleness_ttl_seconds()
    except Exception:  # pragma: no cover - defensive
        return 1800


def _quota_row_freshness(row: dict, now: datetime, ttl_seconds: int) -> Optional[str]:
    """None if the row is trustworthy, else why it is not.

    Two ways a row stops being evidence:
      * `updated_at` is older than the TTL (or missing) — the number is stale.
      * `reset_at` has already passed — the window it measured has rolled over,
        so both its usage figure *and* any exhaustion it implies are void.

    The second matters as much as the first: without it a stale exhausted row
    would keep a harness blocked forever, long after its quota reset.
    """
    updated = _parse_quota_timestamp(row.get("updated_at"))
    if updated is None or (now - updated).total_seconds() > ttl_seconds:
        return "quota_stale"
    reset = _parse_quota_timestamp(row.get("reset_at"))
    if reset is not None and now >= reset:
        return "quota_window_expired"
    return None


def _quota_status_for_agent(
    conn,
    agent: str,
    estimated_tokens: Optional[int] = None,
    estimated_requests: int = 1,
    track: Optional[str] = None,
    now: Optional[datetime] = None,
    ttl_seconds: Optional[int] = None,
) -> dict:
    """Stage-2 quota gate for one harness.

    Returns dict with keys:
      status: "ok" | "exhausted" | "unknown"
      state: "fresh" | "unknown" | "degraded"  (T0, gh:#6184)
      headroom: int | None  (min headroom across binding windows, tokens unit)
      unit: "tokens" | "requests" | None
      degraded: bool  True when signal unavailable — do not hard-block

    Degraded-mode behavior (documented + implemented, #141):
      If quota rows cannot be read this cycle, or no rows exist for the harness,
      status="unknown" and degraded=True. The routing engine keeps the harness
      eligible (does not hard-block) but ranks known-headroom harnesses first.

    Freshness (T0, gh:#6184): rows older than the staleness TTL, and rows whose
    window has already reset, are not evidence. They yield status="unknown" and
    state="unknown" rather than a confidently wrong "ok" — D5's "unknown stays
    neutral, never blocking". `state` reports *why* there is no number;
    `degraded` keeps its original "do not trust this number" meaning so existing
    callers (scheduler.py, jobs.py) rank candidates exactly as before.
    """
    now = now or datetime.now(timezone.utc)
    ttl = ttl_seconds if ttl_seconds is not None else _quota_staleness_ttl_seconds()
    read_fn = _pkg("_read_agent_quota_rows") or _read_agent_quota_rows
    try:
        rows = read_fn(conn, agent, track=track)
    except TypeError:
        rows = read_fn(conn, agent)
    if rows is None:
        return {
            "status": "unknown",
            "state": QUOTA_STATE_DEGRADED,
            "headroom": None,
            "unit": None,
            "degraded": True,
            "reason": "quota_unreadable",
        }

    # Drop rows that are no longer evidence before any gating decision.
    stale_reason = None
    fresh_rows = []
    for row in rows:
        reason = _quota_row_freshness(row, now, ttl)
        if reason is None:
            fresh_rows.append(row)
        elif stale_reason is None:
            stale_reason = reason
    if rows and not fresh_rows:
        return {
            "status": "unknown",
            "state": QUOTA_STATE_UNKNOWN,
            "headroom": None,
            "unit": None,
            "degraded": True,
            "reason": stale_reason or "quota_stale",
        }
    rows = fresh_rows

    if not rows:
        # No per-harness signal. Optionally fold in project request budget so
        # limit_requests is not an orphan field relative to the quota matrix.
        project_req = _pkg("_project_request_quota_from_config")()
        if project_req is None:
            return {
                "status": "unknown",
                "state": QUOTA_STATE_UNKNOWN,
                "headroom": None,
                "unit": None,
                "degraded": True,
                "reason": "no_quota_rows",
            }
        # Project-level requests only — still a real gate when present.
        need = max(1, int(estimated_requests or 1))
        if project_req["headroom"] < need:
            return {
                "status": "exhausted",
                "headroom": project_req["headroom"],
                "unit": "requests",
                "state": QUOTA_STATE_FRESH,
                "degraded": False,
                "reason": "project_request_budget",
            }
        return {
            "status": "ok",
            "headroom": project_req["headroom"],
            "unit": "requests",
            "state": QUOTA_STATE_FRESH,
            "degraded": False,
            "reason": "project_request_budget",
        }

    need_tokens = int(estimated_tokens) if estimated_tokens else 0
    need_requests = max(1, int(estimated_requests or 1))
    sum_fn = _pkg("_open_reservations_sum") or _open_reservations_sum
    try:
        reserved = sum_fn(conn, agent, track)
    except TypeError:
        reserved = sum_fn(conn, agent)
    min_token_headroom = None
    min_request_headroom = None

    for row in rows:
        unit = row["unit"]
        headroom = row["headroom"]
        if unit == "tokens":
            headroom = max(0, headroom - reserved)
            min_token_headroom = (
                headroom if min_token_headroom is None
                else min(min_token_headroom, headroom)
            )
            if need_tokens > 0 and headroom < need_tokens:
                return {
                    "status": "exhausted",
                    "headroom": headroom,
                    "unit": "tokens",
                    "state": QUOTA_STATE_FRESH,
                    "degraded": False,
                    "reason": f"{row['quota_type']}_tokens",
                }
            if need_tokens <= 0 and headroom <= 0:
                return {
                    "status": "exhausted",
                    "headroom": 0,
                    "unit": "tokens",
                    "state": QUOTA_STATE_FRESH,
                    "degraded": False,
                    "reason": f"{row['quota_type']}_tokens_zero",
                }
        elif unit == "requests":
            min_request_headroom = (
                headroom if min_request_headroom is None
                else min(min_request_headroom, headroom)
            )
            if headroom < need_requests:
                return {
                    "status": "exhausted",
                    "headroom": headroom,
                    "unit": "requests",
                    "state": QUOTA_STATE_FRESH,
                    "degraded": False,
                    "reason": f"{row['quota_type']}_requests",
                }

    # Prefer reporting token headroom when present; else request headroom.
    if min_token_headroom is not None:
        return {
            "status": "ok",
            "headroom": min_token_headroom,
            "unit": "tokens",
            "state": QUOTA_STATE_FRESH,
            "degraded": False,
            "reason": "harness_quotas",
        }
    if min_request_headroom is not None:
        return {
            "status": "ok",
            "headroom": min_request_headroom,
            "unit": "requests",
            "state": QUOTA_STATE_FRESH,
            "degraded": False,
            "reason": "harness_quotas",
        }
    return {
        "status": "unknown",
        "state": QUOTA_STATE_UNKNOWN,
        "headroom": None,
        "unit": None,
        "degraded": True,
        "reason": "empty_after_filter",
    }


def _unexpired_credit_remaining(conn, agent: str) -> Optional[float]:
    """Sum unexpired credit_grants for one harness.

    None means no grant rows exist for the harness. Zero means a pool was
    configured and nothing unexpired remains. A read failure is also None so
    a missing table does not hard-block dispatch.
    """
    try:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='credit_grants'"
        ).fetchone()
        if not table:
            return None
        any_row = conn.execute(
            "SELECT 1 FROM credit_grants WHERE agent=? LIMIT 1",
            (agent,),
        ).fetchone()
        if not any_row:
            return None
        row = conn.execute(
            "SELECT COALESCE(SUM(remaining_usd), 0) FROM credit_grants "
            "WHERE agent=? AND remaining_usd > 0 "
            "AND (expires_at IS NULL OR expires_at > datetime('now'))",
            (agent,),
        ).fetchone()
        return float(row[0] or 0)
    except sqlite3.Error:
        return None


def provider_pool_preflight(
    conn,
    harness: str,
    model: Optional[str],
    estimated_tokens: Optional[int],
    estimated_requests: int = 1,
) -> dict:
    """Check the resolved model track, open reservations, and credit pool.

    Subscription headroom is read for the harness track of ``model`` (gh:#5012).
    An empty or expired credit pool blocks even when the token window still
    has headroom. Unknown quota with no credit rows stays degraded.
    """
    track = resolve_harness_track(harness, model)
    status_fn = _pkg("_quota_status_for_agent") or _quota_status_for_agent
    try:
        status = status_fn(
            conn,
            harness,
            estimated_tokens=estimated_tokens,
            estimated_requests=estimated_requests,
            track=track,
        )
    except TypeError:
        status = status_fn(conn, harness, estimated_tokens=estimated_tokens)
    status = dict(status)
    status["track"] = track
    if status.get("status") == "exhausted":
        return status

    remaining = _unexpired_credit_remaining(conn, harness)
    mode = "pay_as_you_go"
    try:
        from synlynk.costs import _payment_model_config_for_agent

        mode = (_payment_model_config_for_agent(harness) or {}).get("mode") or mode
    except Exception:
        mode = "pay_as_you_go"
    pool_empty = (mode == "credit_grant" and (remaining is None or remaining <= 0)) or (
        remaining is not None and remaining <= 0
    )
    if pool_empty:
        status["status"] = "exhausted"
        status["degraded"] = False
        status["reason"] = "credit_pool_exhausted"
        status["unit"] = "usd"
        status["credit_remaining_usd"] = 0.0 if remaining is None else remaining
    else:
        status["credit_remaining_usd"] = remaining
    return status


def _estimate_story_cost_usd(
    model_version: Optional[str],
    estimated_tokens: Optional[int],
    agent: Optional[str] = None,
) -> float:
    """Rough USD cost for stage-3 routing (capability → quota → cost)."""
    tokens = int(estimated_tokens or 0)
    if tokens <= 0:
        tokens = 1000  # nominal unit for ranking when estimate missing
    rates = _pkg("_model_rate_for_version")(model_version or "unknown", agent=agent)
    # Assume ~70% input / 30% output for ranking purposes only.
    in_tok = int(tokens * 0.7)
    out_tok = tokens - in_tok
    return (in_tok / 1000 * rates["input"]) + (out_tok / 1000 * rates["output"])


def parse_cli_usage_output(harness: str, text: str) -> dict[str, Any]:
    """Parse output from harness-specific /usage CLI commands into normalized quota structures."""
    windows: dict[str, Any] = {}
    tracks: dict[str, Any] = {}
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]

    for line in lines:
        line_lower = line.lower()
        track_detected = None
        if "gemini" in line_lower:
            track_detected = "gemini"
        elif "claude" in line_lower and harness == "agy":
            track_detected = "claude_proxy"
        elif any(k in line_lower for k in ("gpt", "oss", "deepseek", "qwen")) and harness == "agy":
            track_detected = "gpt_oss"

        pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
        if not pct_match:
            continue
        pct_val = float(pct_match.group(1))

        reset_match = re.search(r"resets?\s+(?:in|on)\s+([^)]+)", line, re.IGNORECASE)
        reset_str = reset_match.group(1).strip() if reset_match else None

        win_type = None
        if any(w in line_lower for w in ("5-hour", "5 hour", "5h", "5-hr")):
            win_type = "5h"
        elif any(w in line_lower for w in ("weekly", "week", "1w", "7-day")):
            win_type = "weekly"
        elif any(w in line_lower for w in ("daily", "day", "24h")):
            win_type = "daily"
        elif any(w in line_lower for w in ("monthly", "month", "30-day")):
            win_type = "monthly"

        if win_type:
            entry = {"pct_used": pct_val, "resets_in": reset_str, "track": track_detected or "default"}
            if track_detected:
                if track_detected not in tracks:
                    tracks[track_detected] = {}
                tracks[track_detected][win_type] = entry
            else:
                windows[win_type] = entry

    return {
        "harness": harness,
        "raw_text": text,
        "windows": windows,
        "tracks": tracks,
    }


def calibrate_quota_window(delta_tokens: int, p1_pct: float, p2_pct: float) -> dict[str, Any]:
    """Correlate delta executed tokens against delta reported % to compute calculated ceiling."""
    delta_pct = p2_pct - p1_pct
    if delta_pct <= 0 or delta_tokens <= 0:
        return {
            "valid": False,
            "delta_tokens": delta_tokens,
            "delta_pct": delta_pct,
            "calculated_ceiling": None,
            "reason": "non_positive_delta",
        }
    ceiling = int(round((delta_tokens * 100.0) / delta_pct))
    return {
        "valid": True,
        "delta_tokens": delta_tokens,
        "delta_pct": round(delta_pct, 4),
        "calculated_ceiling": ceiling,
    }


def calculate_burn_runway(remaining_tokens: int, burn_rate_tokens_per_hr: float) -> dict[str, Any]:
    """Calculate projected burn runway in hours based on remaining headroom and burn rate."""
    if burn_rate_tokens_per_hr <= 0:
        return {
            "remaining_tokens": remaining_tokens,
            "burn_rate_per_hr": burn_rate_tokens_per_hr,
            "runway_hours": None,
            "status": "idle",
        }
    hours = max(0.0, float(remaining_tokens) / float(burn_rate_tokens_per_hr))
    status = "healthy"
    if hours < 1.0:
        status = "critical"
    elif hours < 3.0:
        status = "warning"

    return {
        "remaining_tokens": remaining_tokens,
        "burn_rate_per_hr": burn_rate_tokens_per_hr,
        "runway_hours": round(hours, 2),
        "status": status,
    }


def calibrate_and_update_quota(
    harness: str,
    window: str,
    p1_pct: float,
    p2_pct: float,
    delta_tokens: int,
    track: str = "default",
    conn=None,
) -> dict[str, Any]:
    """Calibrate quota limit from delta telemetry and update harness_quotas table."""
    cal = calibrate_quota_window(delta_tokens, p1_pct, p2_pct)
    if not cal["valid"] or cal["calculated_ceiling"] is None:
        return cal
    ceiling = cal["calculated_ceiling"]
    used = int(round(ceiling * (p2_pct / 100.0)))
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        _upsert_agent_quota(
            harness,
            window,
            limit_tokens=ceiling,
            used_tokens=used,
            track=track,
            unit="tokens",
            conn=conn,
        )
        if own_conn:
            conn.commit()
    finally:
        if own_conn and conn is not None:
            conn.close()
    return cal


def is_quota_calibration_stale(conn, threshold_hours: int = 24) -> bool:
    """Mirrors capability_watch.is_probe_stale's pattern for the new column."""
    row = conn.execute(
        "SELECT last_quota_calibration_at FROM capability_watch WHERE id = 1"
    ).fetchone()
    last_raw = row[0] if row else None
    if not last_raw:
        return True
    try:
        last = datetime.fromisoformat(last_raw.replace("Z", "+00:00"))
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
    except ValueError:
        return True
    return (datetime.now(UTC) - last).total_seconds() > threshold_hours * 3600


def maybe_calibrate_quota(conn=None) -> list[dict[str, Any]]:
    """Automatically re-calibrates quota ceilings for every harness/window
    that has at least two quota_snapshots rows, deriving delta_tokens from cost_entries_effective actual usage between those two snapshot timestamps instead
    of requiring a human to supply p1_pct/p2_pct/delta_tokens by hand.

    Also refreshes the quota_burn_rate_weights cache (Task 3) in the same
    pass, and stamps capability_watch.last_quota_calibration_at so
    is_quota_calibration_stale() reflects this run. Returns one result dict
    per harness/window pair attempted.
    """
    own_conn = conn is None
    if own_conn:
        conn = _pkg("_get_db")()
    try:
        pairs = conn.execute(
            "SELECT DISTINCT harness, window FROM quota_snapshots"
        ).fetchall()
        results: list[dict[str, Any]] = []
        for harness, window in pairs:
            snaps = conn.execute(
                "SELECT used_percent, captured_at FROM quota_snapshots "
                "WHERE harness = ? AND window = ? ORDER BY captured_at DESC, id DESC LIMIT 2",
                (harness, window),
            ).fetchall()
            if len(snaps) < 2:
                continue
            p2_pct, p2_at = snaps[0]
            p1_pct, p1_at = snaps[1]
            delta_row = conn.execute(
                "SELECT COALESCE(SUM(COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0)), 0) "
                "FROM cost_entries_effective WHERE lower(harness) = lower(?) "
                "AND recorded_at > ? AND recorded_at <= ?",
                (harness, p1_at, p2_at),
            ).fetchone()
            delta_tokens = int(delta_row[0] or 0)
            if delta_tokens <= 0:
                continue
            cal = calibrate_and_update_quota(
                harness, window, p1_pct=p1_pct, p2_pct=p2_pct,
                delta_tokens=delta_tokens, conn=conn,
            )
            results.append({"harness": harness, "window": window, **cal})

        refresh_burn_rate_weights(conn=conn)

        conn.execute(
            "UPDATE capability_watch SET last_quota_calibration_at = ? WHERE id = 1",
            (datetime.now(UTC).isoformat(),)
        )
        if conn.execute("SELECT changes()").fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO capability_watch (id, last_quota_calibration_at) VALUES (1, ?)",
                (datetime.now(UTC).isoformat(),)
            )
        conn.commit()
        return results
    finally:
        if own_conn:
            conn.close()

