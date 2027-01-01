"""Unit tests for Phase 1 deterministic graders (Task 3)."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from synlynk.db import _migrate_db
from synlynk.evals.graders import (
    GraderResult,
    autonomy,
    dwell,
    gate_quality,
    loops,
    metric_health,
    role_yield,
    status_fidelity,
)
from synlynk.evals.schema import write_guard


@pytest.fixture()
def conn(tmp_path):
    with closing(sqlite3.connect(tmp_path / "state.db")) as connection:
        _migrate_db(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS flow_control_events (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT DEFAULT CURRENT_TIMESTAMP,
                   item TEXT,
                   kind TEXT,
                   detail TEXT
               )"""
        )
        connection.commit()
        yield connection


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_graders_empty_and_single_sample_inputs(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    with write_guard(conn, allowlist=frozenset()):
        d0 = dwell(conn, window="28d", now=now)
        l0 = loops(conn, window="28d", now=now)
        a0 = autonomy(conn, window="28d", now=now)
        g0 = gate_quality(conn, "qa_gate", now=now)
        r0 = role_yield(conn, "tpm", window="28d", now=now)
        s0 = status_fidelity(conn, window="28d", now=now)

    for res in (d0, l0, a0, g0, r0, s0):
        assert isinstance(res, GraderResult)
        assert res.n == 0
        assert res.ineligible is True
        assert res.confidence == "estimated"
    assert d0.data["queue_seconds"]["median"] is None
    assert "paired_escape_rate" in d0.data
    assert l0.data["happy_path_share"] is None
    assert a0.data["unknown_share"] is None
    assert g0.data["escape_rate"] is None
    assert g0.data["false_block_rate"] is None
    assert r0.data["precision"] is None
    assert "rework_count" in r0.data and "cost_usd" in r0.data
    assert s0.data["fidelity_rate"] is None

    # Single story sample
    t0 = datetime(2026, 12, 29, 10, 0, 0, tzinfo=timezone.utc)
    conn.executemany(
        """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator, pr_number)
           VALUES (?, ?, ?, 'daemon_jobs', ?, ?)""",
        [
            ("s-1", "dispatched", _iso(t0), "daemon", 1),
            ("s-1", "job_started", _iso(t0 + timedelta(seconds=60)), "daemon", 1),
            ("s-1", "job_terminal", _iso(t0 + timedelta(seconds=360)), "daemon", 1),
            ("s-1", "merged", _iso(t0 + timedelta(seconds=660)), "daemon", 1),
        ],
    )
    conn.commit()
    with write_guard(conn, allowlist=frozenset()):
        d1 = dwell(conn, window="28d", now=now)
    assert d1.n == 1
    assert d1.ineligible is True  # below 5-sample floor
    assert d1.data["queue_seconds"]["median"] == 60.0
    assert d1.data["queue_seconds"]["p90"] == 60.0
    assert d1.data["active_seconds"]["median"] == 300.0
    assert d1.data["stages"]["dispatched"]["median"] == 60.0
    assert d1.data["stages"]["job_started"]["median"] == 300.0
    assert d1.data["stages"]["job_terminal"]["median"] == 300.0


def test_dwell_loops_and_autonomy_synthetic_traces(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    # 5 merged stories with known dwell, loop counts, and initiators
    queue_secs = [10, 20, 30, 40, 50]
    active_secs = [100, 200, 300, 400, 500]
    for i in range(5):
        sid = f"s-{i}"
        base = now - timedelta(days=2 + i)
        events = [
            (sid, "story_created", _iso(base), "stories", "unknown", None, None),
            (sid, "dispatched", _iso(base + timedelta(seconds=100)), "daemon_jobs", "daemon", 200 + i, f"j-{i}-a"),
            (sid, "job_started", _iso(base + timedelta(seconds=100 + queue_secs[i])), "daemon_jobs", "daemon", 200 + i, f"j-{i}-a"),
            (sid, "job_terminal", _iso(base + timedelta(seconds=100 + queue_secs[i] + active_secs[i])), "daemon_jobs", "daemon", 200 + i, f"j-{i}-a"),
            (sid, "pr_opened", _iso(base + timedelta(seconds=1000)), "github", "daemon", 200 + i, None),
            (sid, "merged", _iso(base + timedelta(seconds=1600)), "github", "daemon", 200 + i, None),
        ]
        if i == 0:
            # Story 0 has 1 changes_requested, 1 update_branch, and 1 dispatch retry
            events.append((sid, "changes_requested", _iso(base + timedelta(seconds=1100)), "github", "human", 200 + i, None))
            events.append((sid, "update_branch", _iso(base + timedelta(seconds=1200)), "flow_control_events", "sweep:tpm", 200 + i, None))
            events.append((sid, "dispatched", _iso(base + timedelta(seconds=1250)), "daemon_jobs", "interactive:codex", 200 + i, f"j-{i}-b"))
        conn.executemany(
            """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator, pr_number, job_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            events,
        )
    # Story 99 is NOT merged -> excluded from autonomy
    conn.execute(
        """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator)
           VALUES ('s-unmerged', 'dispatched', ?, 'daemon_jobs', 'human')""",
        (_iso(now - timedelta(days=1)),),
    )
    conn.commit()

    with write_guard(conn, allowlist=frozenset()):
        d = dwell(conn, window="28d", now=now)
        lp = loops(conn, window="28d", now=now)
        au = autonomy(conn, window="28d", now=now)

    assert d.n == 6
    assert d.data["merged_count"] == 5
    assert d.ineligible is False
    assert d.data["queue_seconds"]["median"] == 30.0
    assert d.data["active_seconds"]["median"] == 300.0
    assert d.data["open_to_merge_seconds"]["median"] == 600.0
    assert d.data["merges_per_week"] == pytest.approx(5 / 4.0)

    # 6 stories in trace (5 merged + 1 unmerged), 5 are happy path
    assert lp.n == 6
    assert lp.data["total_changes_requested"] == 1
    assert lp.data["total_update_branch"] == 1
    assert lp.data["total_retries"] == 1
    assert lp.data["happy_path_count"] == 5
    assert lp.data["happy_path_share"] == pytest.approx(5 / 6)

    # Autonomy over 5 merged stories: stories 1..4 are unattended (4/5 = 0.8), story 0 has human + interactive:codex
    assert au.n == 5
    assert au.ineligible is False
    assert au.data["unattended_count"] == 4
    assert au.data["unattended_share"] == pytest.approx(0.8)
    assert au.data["unknown_share"] > 0.0  # story_created has initiator='unknown'


def test_gate_quality_maturity_false_block_and_escape_dedup(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    mature_ts = _iso(now - timedelta(days=15))
    exact_14d_ts = _iso(now - timedelta(days=14))
    immature_ts = _iso(now - timedelta(days=14) + timedelta(hours=1))

    # 2 passed mature (PR 1 escaped via BOTH revert and fix -> counted ONCE),
    # 2 blocked mature (PR 3 overridden -> false block, PR 4 merged defect-free -> false block, PR 5 reverted -> NOT false block),
    # 1 immature passed verdict (1h short of 14d follow-up -> reported immature only).
    conn.executemany(
        """INSERT INTO policy_gate_events (pr_number, gate, mode, verdict, detail, recorded_at)
           VALUES (?, 'governs_authority', 'observe', ?, ?, ?)""",
        [
            (1, "pass", "ok", mature_ts),
            (2, "pass", "ok", exact_14d_ts),
            (3, "warn", "blocked", mature_ts),
            (4, "warn", "blocked", mature_ts),
            (5, "warn", "blocked", mature_ts),
            (6, "pass", "ok", immature_ts),
        ],
    )
    # PR 1 both reverted AND fixed within 14d -> escape counts ONCE
    conn.executemany(
        """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
           VALUES (?, ?, 'pr_merged', ?, ?, ?)""",
        [
            ("c1", _iso(now - timedelta(days=10)), "rev1", '{"reverts_pr": 1}', "k1"),
            ("c2", _iso(now - timedelta(days=9)), "fix1", '{"fixes_pr": 1}', "k2"),
            ("c3", _iso(now - timedelta(days=12)), "rev5", '{"reverts_pr": 5}', "k3"),
            # PR 6 reverted early while verdict is still immature -> must NOT affect mature escape rate
            ("c4", _iso(now - timedelta(days=1)), "rev6", '{"reverts_pr": 6}', "k4"),
        ],
    )
    # PR 3 overridden; PR 4 merged without defect; PR 5 merged with defect (reverted above)
    conn.execute(
        """INSERT INTO flow_control_events (ts, item, kind, detail)
           VALUES (?, 'governs_authority', 'override', '{"pr_number": 3}')""",
        (_iso(now - timedelta(days=14)),),
    )
    conn.executemany(
        """INSERT INTO eval_stage_event (story_id, pr_number, stage, ts, source, initiator)
           VALUES (?, ?, 'merged', ?, 'github', 'daemon')""",
        [
            ("s4", 4, _iso(now - timedelta(days=13))),
            ("s5", 5, _iso(now - timedelta(days=13))),
        ],
    )
    conn.commit()

    with write_guard(conn, allowlist=frozenset()):
        gq = gate_quality(conn, "governs_authority", now=now)

    assert gq.data["mature_count"] == 5
    assert gq.data["immature_count"] == 1
    assert gq.data["escape_numerator"] == 1
    assert gq.data["escape_denominator"] == 2
    assert gq.data["escape_rate"] == pytest.approx(0.5)
    assert gq.data["false_block_numerator"] == 2
    assert gq.data["false_block_denominator"] == 3
    assert gq.data["false_block_rate"] == pytest.approx(2 / 3)
    assert gq.data["followup_coverage"] == pytest.approx(5 / 6)


def test_role_yield_status_fidelity_and_metric_health(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    day1 = "2026-12-28T10:00:00Z"
    day2 = "2026-12-29T10:00:00Z"
    conn.executemany(
        "INSERT INTO stories (story_id, title, created_at) VALUES (?, ?, ?)",
        [("st-1", "S1", day1), ("st-2", "S2", day1), ("st-3", "S3", day2)],
    )
    conn.executemany(
        """INSERT INTO daemon_jobs (job_id, agent, role, task, story_id, status, enqueued_at, dispatch_context)
           VALUES (?, 'codex', 'tpm', 't', ?, 'completed', ?, 'sweep:tpm')""",
        [("j1", "st-1", day1), ("j2", "st-2", day1), ("j3", "st-3", day2)],
    )
    conn.executemany(
        """INSERT INTO cost_entries (session_date, agent, story_id, job_id, pr_number, total_cost_usd, cost_source)
           VALUES (?, 'codex', ?, ?, ?, ?, 'actual')""",
        [
            ("2026-12-28", "st-1", "j1", 301, 1.5),
            ("2026-12-28", "st-2", "j2", 302, 0.5),
            ("2026-12-29", "st-3", "j3", 303, 2.0),
        ],
    )
    conn.executemany(
        """INSERT INTO eval_stage_event (story_id, pr_number, stage, ts, source, initiator)
           VALUES (?, ?, ?, ?, 'github', 'sweep:tpm')""",
        [
            ("st-1", 301, "merged", day1),
            ("st-2", 302, "merged", day1),
            ("st-1", 301, "changes_requested", day1),
        ],
    )
    conn.execute(
        """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
           VALUES ('rev302', '2026-12-29T01:00:00Z', 'pr_merged', 'r', '{"reverts_pr": 302}', 'rk1')"""
    )
    conn.executemany(
        """INSERT INTO job_effect_contract (
               contract_id, job_id, kind, target, expect, local_change_policy,
               receipt_policy, contract_version
           ) VALUES (?, ?, 'pr_open', 'main', 'pr_exists', 'allow', 'none', 1)""",
        [("c1", "j1"), ("c2", "j2"), ("c3", "j3")],
    )
    conn.executemany(
        """INSERT INTO job_terminal_decision (
               job_id, status, exit_code, verification_state, effect_state,
               decision_reason, decided_at, decided_by, revision, contract_version
           ) VALUES (?, ?, 0, ?, ?, 'check', ?, 'verifier', 1, 1)""",
        [
            ("j1", "completed", "verified", "verified", day1),
            ("j2", "succeeded_gh_write_failed", "failed_verification", "not_verified", day1),
            ("j3", "completed_without_changes", "failed", "not_verified", day2),
        ],
    )
    conn.commit()

    with write_guard(conn, allowlist=frozenset()):
        ry = role_yield(conn, "tpm", window="28d", now=now)
        sf = status_fidelity(conn, window="28d", now=now)

    assert ry.n == 2  # 2 UTC days
    assert ry.data["cycle_granularity"] == "utc_day"
    assert ry.data["surfaced"] == 3
    assert ry.data["accepted"] == 2
    assert ry.data["reverted"] == 1
    assert ry.data["ignored"] == 1
    assert ry.data["precision"] == pytest.approx(2 / 3)
    assert ry.data["rework_count"] == 1
    assert ry.data["cost_usd"] == pytest.approx(4.0)

    assert sf.n == 3
    assert sf.data["faithful_count"] == 1
    assert sf.data["succeeded_gh_write_failed_count"] == 1
    assert sf.data["silent_exit_count"] == 1
    assert sf.data["mismatch_count"] == 2


def test_metric_health_marks_sparse_pr_review_cycles_ineligible(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    ts_str = _iso(now - timedelta(hours=1))
    conn.execute(
        "INSERT INTO stories (story_id, title) VALUES ('s-bulk', 'Bulk')"
    )
    # 5,604 rows, only 2 non-zero pr_review_cycles (spec §3 & §8)
    rows = [
        ("s-bulk", "codex", 0.9, 1 if i < 2 else 0, ts_str)
        for i in range(5604)
    ]
    conn.executemany(
        """INSERT INTO capability_ratings (story_id, agent, quality, pr_review_cycles, ts)
           VALUES (?, ?, ?, ?, ?)""",
        rows,
    )
    conn.executemany(
        """INSERT INTO cost_entries (session_date, agent, total_cost_usd, cost_source, recorded_at)
           VALUES ('2026-12-30', 'codex', ?, 'actual', ?)""",
        [(0.5 + i * 0.1, ts_str) for i in range(10)],
    )
    conn.commit()

    with write_guard(conn, allowlist=frozenset()):
        mh = metric_health(conn, now=now)

    metrics = mh.data["metrics"]
    assert metrics["capability_ratings.pr_review_cycles"]["row_count"] == 5604
    assert metrics["capability_ratings.pr_review_cycles"]["non_zero_count"] == 2
    assert metrics["capability_ratings.pr_review_cycles"]["ineligible"] is True
    assert "capability_ratings.pr_review_cycles" in mh.data["ineligible_metrics"]

    assert metrics["capability_ratings.quality"]["ineligible"] is False
    assert metrics["cost_entries.total_cost_usd"]["ineligible"] is False
    assert metrics["job_lifecycle_event"]["row_count"] == 0
    assert metrics["job_lifecycle_event"]["ineligible"] is True
    assert metrics["rsi_evaluations"]["ineligible"] is True
    assert metrics["flow_control_events"]["ineligible"] is True
