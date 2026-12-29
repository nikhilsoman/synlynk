"""T0 (gh:#6184) — quota coverage prerequisite.

Three deliverables, per docs/superpowers/plans/2026-12-29-quota-aware-scheduler.md:

1. Fresh polling for *every configured harness* — coverage is reported across the
   whole fleet, not only the harnesses that happen to have a capture recipe.
2. An *explicit* staleness TTL — one configurable source of truth, not a constant
   buried inside ``window_status``.
3. An ``unknown`` state *distinct from* ``degraded`` — "we have no trustworthy
   number" is machine-separable from "our measurement apparatus broke".

Verify criterion: every fleet harness has a snapshot newer than the TTL, or
reports ``unknown`` explicitly. Never silently absent.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone


def _snapshots_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    from synlynk.migrations.m0020_quota_snapshots import MIGRATION
    MIGRATION.up(conn)
    conn.execute(
        """CREATE TABLE harness_quotas (
            id INTEGER PRIMARY KEY,
            harness TEXT NOT NULL,
            track TEXT NOT NULL DEFAULT 'default',
            model TEXT NOT NULL DEFAULT 'unknown',
            quota_type TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'tokens',
            limit_tokens INTEGER NOT NULL,
            used_tokens INTEGER NOT NULL DEFAULT 0,
            reset_at TEXT,
            updated_at TEXT
        )"""
    )
    return conn


# ---------------------------------------------------------------------------
# 2. Explicit staleness TTL
# ---------------------------------------------------------------------------

def test_poll_interval_falls_back_to_the_default_without_an_overlay():
    from synlynk.quota_capture import (
        DEFAULT_POLL_INTERVAL_SECONDS, load_poll_interval_seconds,
    )

    missing = load_poll_interval_seconds(repo_path="/nonexistent/quota-ttl-repo")
    assert missing == DEFAULT_POLL_INTERVAL_SECONDS


def test_poll_interval_and_ttl_come_from_the_overlay(tmp_path):
    """`poll_interval_seconds` was accepted by the overlay and then never read."""
    from synlynk.quota_capture import (
        STALENESS_MULTIPLIER, load_poll_interval_seconds, staleness_ttl_seconds,
    )

    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "quota_capture.json").write_text(
        json.dumps({"poll_interval_seconds": 60, "staleness_ttl_seconds": 300})
    )

    assert load_poll_interval_seconds(repo_path=str(tmp_path)) == 60
    # An explicit TTL wins over the derived poll_interval * multiplier.
    assert staleness_ttl_seconds(repo_path=str(tmp_path)) == 300
    assert 300 != 60 * STALENESS_MULTIPLIER


def test_ttl_derives_from_poll_interval_when_not_set_explicitly(tmp_path):
    from synlynk.quota_capture import STALENESS_MULTIPLIER, staleness_ttl_seconds

    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "quota_capture.json").write_text(
        json.dumps({"poll_interval_seconds": 120})
    )

    assert staleness_ttl_seconds(repo_path=str(tmp_path)) == 120 * STALENESS_MULTIPLIER


def test_bad_ttl_values_fall_back_to_the_default(tmp_path):
    from synlynk.quota_capture import (
        DEFAULT_POLL_INTERVAL_SECONDS, STALENESS_MULTIPLIER,
        load_poll_interval_seconds, staleness_ttl_seconds,
    )

    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "quota_capture.json").write_text(
        json.dumps({"poll_interval_seconds": "soon", "staleness_ttl_seconds": -5})
    )

    assert load_poll_interval_seconds(repo_path=str(tmp_path)) == DEFAULT_POLL_INTERVAL_SECONDS
    assert staleness_ttl_seconds(repo_path=str(tmp_path)) == (
        DEFAULT_POLL_INTERVAL_SECONDS * STALENESS_MULTIPLIER
    )


def test_daemon_polls_on_the_configured_interval_not_a_hardcoded_900(tmp_path, monkeypatch):
    """A tighter configured interval must reach the daemon, or every snapshot
    is permanently stale against the TTL derived from that same interval."""
    from synlynk.daemon import _quota_poll_interval_seconds

    assert _quota_poll_interval_seconds() == 900

    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "quota_capture.json").write_text(
        json.dumps({"poll_interval_seconds": 300})
    )
    monkeypatch.chdir(tmp_path)

    assert _quota_poll_interval_seconds() == 300


def test_window_status_honours_an_explicit_ttl():
    """A snapshot's freshness is judged against the TTL passed in, not a constant."""
    from synlynk.quota_capture import WindowReading, insert_snapshots, window_status

    conn = _snapshots_db()
    insert_snapshots(
        conn, "claude",
        [WindowReading("weekly", 10.0, None, "2026-10-10T00:00:00Z")],
        source="poller", job_id=None,
        captured_at="2026-10-10T00:00:00+00:00",
        staleness_by_window={"weekly": 0},
    )
    now = datetime(2026, 10, 10, 1, 0, tzinfo=timezone.utc)  # 3600s old

    assert window_status(conn, "claude", "weekly", now=now, ttl_seconds=7200)["state"] == "known"
    tight = window_status(conn, "claude", "weekly", now=now, ttl_seconds=600)
    assert tight["state"] == "unknown"
    assert tight["reason"] == "stale"


# ---------------------------------------------------------------------------
# 1. Coverage across every configured harness
# ---------------------------------------------------------------------------

def test_fleet_harnesses_covers_more_than_the_capture_registry():
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES
    from synlynk.quota_capture import DEFAULT_REGISTRY, fleet_harnesses

    fleet = fleet_harnesses(registry=DEFAULT_REGISTRY)

    assert set(DEFAULT_REGISTRY) <= set(fleet)
    assert set(HARNESS_CAPABILITY_BASELINES) <= set(fleet)
    # muse is in the fleet but has no capture recipe — the exact silent gap T0 closes.
    assert "muse" in fleet
    assert "muse" not in DEFAULT_REGISTRY
    assert fleet == sorted(fleet)


def test_every_fleet_harness_is_covered_or_explicitly_unknown():
    """The T0 verify criterion, stated directly."""
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES
    from synlynk.quota_capture import WindowReading, coverage_rows, insert_snapshots

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)
    insert_snapshots(
        conn, "claude",
        [WindowReading("weekly", 10.0, None, "2026-10-10T00:00:00Z")],
        source="poller", job_id=None,
        captured_at=now.isoformat(), staleness_by_window={"weekly": 0},
    )

    rows = coverage_rows(conn, now=now, ttl_seconds=1800)
    by_harness = {row["harness"]: row for row in rows}

    # Nothing in the fleet is silently absent.
    assert set(HARNESS_CAPABILITY_BASELINES) <= set(by_harness)
    for harness, row in by_harness.items():
        assert row["state"] in {"fresh", "unknown", "exempt"}, harness
        if row["state"] == "unknown":
            assert row["reason"] in {"missing", "stale", "unpollable"}, harness
        assert row["ttl_seconds"] == 1800

    # claude has a weekly snapshot but no 5h one, so it is not fully covered.
    assert by_harness["claude"]["windows"]["weekly"]["state"] == "fresh"
    assert by_harness["claude"]["windows"]["5h"]["state"] == "unknown"
    assert by_harness["muse"]["state"] == "unknown"
    assert by_harness["muse"]["reason"] == "unpollable"


def test_a_harness_with_every_window_fresh_is_fresh():
    from synlynk.quota_capture import WindowReading, coverage_rows, insert_snapshots

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)
    insert_snapshots(
        conn, "claude",
        [WindowReading(window, 10.0, None, now.isoformat()) for window in ("weekly", "5h")],
        source="poller", job_id=None,
        captured_at=now.isoformat(), staleness_by_window={"weekly": 0, "5h": 0},
    )

    row = {r["harness"]: r for r in coverage_rows(conn, now=now, ttl_seconds=1800)}["claude"]
    assert row["state"] == "fresh"
    assert row["reason"] is None
    assert row["age_seconds"] == 0


def test_coverage_marks_a_snapshot_older_than_the_ttl_stale():
    from synlynk.quota_capture import WindowReading, coverage_rows, insert_snapshots

    conn = _snapshots_db()
    captured = datetime(2026, 10, 10, tzinfo=timezone.utc)
    # grok is weekly-only, so staleness is the sole reason in play.
    insert_snapshots(
        conn, "grok",
        [WindowReading("weekly", 10.0, None, captured.isoformat())],
        source="poller", job_id=None,
        captured_at=captured.isoformat(), staleness_by_window={"weekly": 0},
    )
    now = captured + timedelta(seconds=3601)

    row = {r["harness"]: r for r in coverage_rows(conn, now=now, ttl_seconds=3600)}["grok"]
    assert row["state"] == "unknown"
    assert row["reason"] == "stale"
    assert row["windows"]["weekly"]["state"] == "unknown"
    assert row["windows"]["weekly"]["age_seconds"] == 3601
    # A stale reading's number is withheld, not reported as if current.
    assert row["windows"]["weekly"]["used_percent"] is None


def test_a_missing_window_outranks_a_stale_one_in_the_stated_reason():
    """codex has both windows in scope: a fresh-but-incomplete harness says
    `missing`, the blunter fact, rather than hiding it behind `stale`."""
    from synlynk.quota_capture import WindowReading, coverage_rows, insert_snapshots

    conn = _snapshots_db()
    captured = datetime(2026, 10, 10, tzinfo=timezone.utc)
    insert_snapshots(
        conn, "codex",
        [WindowReading("weekly", 10.0, None, captured.isoformat())],
        source="poller", job_id=None,
        captured_at=captured.isoformat(), staleness_by_window={"weekly": 0},
    )
    now = captured + timedelta(seconds=3601)

    row = {r["harness"]: r for r in coverage_rows(conn, now=now, ttl_seconds=3600)}["codex"]
    assert row["state"] == "unknown"
    assert row["reason"] == "missing"
    assert row["windows"]["weekly"]["reason"] == "stale"
    assert row["windows"]["5h"]["reason"] == "missing"


def test_coverage_skips_the_5h_window_for_a_weekly_only_harness():
    """grok has no 5h window; a missing 5h snapshot is not a coverage gap."""
    from synlynk.quota_capture import WindowReading, coverage_rows, insert_snapshots

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)
    insert_snapshots(
        conn, "grok",
        [WindowReading("weekly", 10.0, None, now.isoformat())],
        source="poller", job_id=None,
        captured_at=now.isoformat(), staleness_by_window={"weekly": 0},
    )

    row = {r["harness"]: r for r in coverage_rows(conn, now=now, ttl_seconds=1800)}["grok"]
    assert row["state"] == "fresh"
    assert row["windows"]["weekly"]["state"] == "fresh"
    assert "5h" not in row["windows"]


def test_capacity_bounded_harnesses_are_exempt_not_gaps():
    """local and openrouter have no resetting token window to poll (spec s.4).

    Listing them as gaps forever would make the gap list noise, so it would
    stop being read — the failure mode T0 exists to prevent.
    """
    from synlynk.quota_capture import coverage_gaps, coverage_rows

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)

    rows = {r["harness"]: r for r in coverage_rows(conn, now=now, ttl_seconds=1800)}
    for name in ("local", "openrouter"):
        assert rows[name]["state"] == "exempt"
        assert rows[name]["reason"] == "capacity_bounded"

    gaps = {g["harness"] for g in coverage_gaps(coverage_rows(conn, now=now, ttl_seconds=1800))}
    assert "local" not in gaps
    assert "openrouter" not in gaps
    # muse has no recipe but *is* quota-bounded, so it stays a real gap.
    assert "muse" in gaps


def test_coverage_gaps_names_every_uncovered_harness():
    from synlynk.quota_capture import QUOTA_EXEMPT_HARNESSES, coverage_gaps, coverage_rows

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)

    rows = coverage_rows(conn, now=now, ttl_seconds=1800)
    gaps = coverage_gaps(rows)

    # Empty DB: every non-exempt fleet harness is a gap, and each says why.
    assert {g["harness"] for g in gaps} == {
        r["harness"] for r in rows if r["harness"] not in QUOTA_EXEMPT_HARNESSES
    }
    assert all(g["reason"] in {"missing", "stale", "unpollable"} for g in gaps)


def test_format_coverage_text_never_prints_a_zero_for_unknown():
    from synlynk.quota_capture import coverage_rows, format_coverage_text

    conn = _snapshots_db()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)

    text = format_coverage_text(coverage_rows(conn, now=now, ttl_seconds=1800))

    assert "muse" in text
    assert "unknown" in text
    assert "0.0%" not in text
    assert "100%" not in text


# ---------------------------------------------------------------------------
# 3. `unknown` as a state distinct from `degraded`
# ---------------------------------------------------------------------------

def _quota_db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """CREATE TABLE harness_quotas (
            id INTEGER PRIMARY KEY,
            harness TEXT NOT NULL,
            track TEXT NOT NULL DEFAULT 'default',
            model TEXT NOT NULL DEFAULT 'unknown',
            quota_type TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'tokens',
            limit_tokens INTEGER NOT NULL,
            used_tokens INTEGER NOT NULL DEFAULT 0,
            reset_at TEXT,
            updated_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE harness_reservations (
            id INTEGER PRIMARY KEY,
            harness TEXT NOT NULL,
            tokens INTEGER NOT NULL,
            scope TEXT NOT NULL,
            scope_id TEXT,
            job_id TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT,
            released_at TEXT,
            track TEXT
        )"""
    )
    return conn


def test_no_rows_is_unknown_state_not_degraded_state(monkeypatch):
    """Today both no-rows and an unreadable table are `unknown` + degraded=True.

    T0 separates them: `state` says which, while `degraded` keeps its existing
    "do not trust this number" meaning for current callers.
    """
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)

    status = quota._quota_status_for_agent(conn, "muse")
    assert status["status"] == "unknown"
    assert status["state"] == "unknown"
    assert status["reason"] == "no_quota_rows"
    assert status["degraded"] is True  # unchanged contract for existing callers


def test_unreadable_quota_table_is_the_degraded_state(monkeypatch):
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_read_agent_quota_rows", lambda *_a, **_k: None)

    status = quota._quota_status_for_agent(conn, "claude")
    assert status["status"] == "unknown"
    assert status["state"] == "degraded"
    assert status["reason"] == "quota_unreadable"
    assert status["degraded"] is True


def test_a_fresh_row_is_the_fresh_state():
    from synlynk import quota

    conn = _quota_db()
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " updated_at) VALUES ('claude', 'weekly', 'tokens', 1000, 100, ?)",
        (datetime.now(timezone.utc).isoformat(),),
    )

    status = quota._quota_status_for_agent(conn, "claude")
    assert status["status"] == "ok"
    assert status["state"] == "fresh"
    assert status["degraded"] is False
    assert status["headroom"] == 900


def test_a_row_older_than_the_ttl_is_not_trusted_as_ok(monkeypatch):
    """A month-old `harness_quotas` row reads as a fresh `ok` on main today."""
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)
    stale = datetime.now(timezone.utc) - timedelta(days=30)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " updated_at) VALUES ('claude', 'weekly', 'tokens', 1000, 100, ?)",
        (stale.isoformat(),),
    )

    status = quota._quota_status_for_agent(conn, "claude")
    assert status["status"] == "unknown"
    assert status["state"] == "unknown"
    assert status["reason"] == "quota_stale"
    assert status["headroom"] is None
    assert status["degraded"] is True


def test_a_stale_exhausted_row_stops_blocking(monkeypatch):
    """D5: unknown stays neutral, never blocking.

    A stale row showing zero headroom must not keep an agent blocked forever —
    the window it measured has long since rolled over.
    """
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)
    stale = datetime.now(timezone.utc) - timedelta(days=30)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " reset_at, updated_at) VALUES ('grok', 'weekly', 'tokens', 1000, 1000, ?, ?)",
        (stale.isoformat(), stale.isoformat()),
    )

    status = quota._quota_status_for_agent(conn, "grok")
    assert status["status"] != "exhausted"
    assert status["state"] == "unknown"
    assert status["degraded"] is True


def test_a_fresh_exhausted_row_still_blocks():
    from synlynk import quota

    conn = _quota_db()
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " reset_at, updated_at) VALUES ('grok', 'weekly', 'tokens', 1000, 1000, ?, ?)",
        ((now + timedelta(days=2)).isoformat(), now.isoformat()),
    )

    status = quota._quota_status_for_agent(conn, "grok")
    assert status["status"] == "exhausted"
    assert status["state"] == "fresh"
    assert status["degraded"] is False


def test_an_expired_window_is_unknown_even_when_the_row_is_fresh(monkeypatch):
    """`updated_at` young but `reset_at` already past: the measured window rolled."""
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " reset_at, updated_at) VALUES ('claude', '5h', 'tokens', 1000, 990, ?, ?)",
        ((now - timedelta(minutes=5)).isoformat(), now.isoformat()),
    )

    status = quota._quota_status_for_agent(conn, "claude")
    assert status["status"] == "unknown"
    assert status["state"] == "unknown"
    assert status["reason"] == "quota_window_expired"


def test_a_row_with_no_updated_at_is_unknown_not_fresh(monkeypatch):
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " updated_at) VALUES ('agy', 'weekly', 'tokens', 1000, 100, NULL)"
    )

    status = quota._quota_status_for_agent(conn, "agy")
    assert status["state"] == "unknown"
    assert status["reason"] == "quota_stale"


def test_existing_degraded_consumers_keep_their_ordering(monkeypatch):
    """jobs.py prefers non-degraded candidates; an unknown harness must not
    jump the queue just because `state` now distinguishes it."""
    import synlynk as sl
    from synlynk import quota

    conn = _quota_db()
    monkeypatch.setattr(sl, "_project_request_quota_from_config", lambda: None)
    conn.execute(
        "INSERT INTO harness_quotas (harness, quota_type, unit, limit_tokens, used_tokens,"
        " updated_at) VALUES ('claude', 'weekly', 'tokens', 1000, 100, ?)",
        (datetime.now(timezone.utc).isoformat(),),
    )

    known = quota._quota_status_for_agent(conn, "claude")
    unknown = quota._quota_status_for_agent(conn, "muse")

    gated = [("claude", known), ("muse", unknown)]
    preferred = [name for name, st in gated if not st.get("degraded")]
    assert preferred == ["claude"]
