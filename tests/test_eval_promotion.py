"""Tests for Phase 1 monitors, promotion report, cycle ledger, CLI, and status (Task 4)."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from synlynk.archetypes import ensure_archetype_schema
from synlynk.db import _migrate_db
from synlynk.evals.monitor import (
    detect_window_shifts,
    persist_cycle_ledger,
    promotion_report,
)
from synlynk.evals.schema import write_guard
from synlynk.evals.thresholds import calculate_cycle_score
from synlynk.status import cmd_status


@pytest.fixture()
def conn(tmp_path):
    with closing(sqlite3.connect(tmp_path / "state.db")) as connection:
        _migrate_db(connection)
        ensure_archetype_schema(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS flow_control_events (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT DEFAULT CURRENT_TIMESTAMP,
                   item TEXT,
                   kind TEXT,
                   detail TEXT
               )"""
        )
        connection.execute(
            """INSERT OR IGNORE INTO workspace_agents (
                   agent_id, workspace_id, role, archetype_id, autonomy_level
               ) VALUES ('tpm', 'default', 'tpm', 'orchestrator', 'L1_ADVISORY')"""
        )
        connection.commit()
        yield connection


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seed_gate_verdicts(
    conn,
    *,
    gate: str,
    now: datetime,
    passed_count: int,
    blocked_count: int,
    span_days: float,
    immature_tail: int = 0,
    escape_count: int = 0,
    false_block_count: int = 0,
    pr_base: int = 1000,
):
    total_mature = passed_count + blocked_count
    oldest_dt = now - timedelta(days=14 + span_days)
    verdicts = [("pass", i) for i in range(passed_count)] + [
        ("warn", passed_count + i) for i in range(blocked_count)
    ]
    for idx, (verdict, pr_num) in enumerate(verdicts):
        if total_mature > 1:
            offset = span_days * (idx / (total_mature - 1))
        else:
            offset = 0.0
        v_dt = oldest_dt + timedelta(days=offset)
        conn.execute(
            """INSERT INTO policy_gate_events (pr_number, gate, mode, verdict, detail, recorded_at)
               VALUES (?, ?, 'observe', ?, 'check', ?)""",
            (pr_base + pr_num, gate, verdict, _iso(v_dt)),
        )
        if verdict == "pass" and idx < escape_count:
            conn.execute(
                """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
                   VALUES (?, ?, 'pr_merged', ?, ?, ?)""",
                (
                    f"esc-{gate}-{pr_num}",
                    _iso(v_dt + timedelta(days=2)),
                    f"rev-{gate}-{pr_num}",
                    json.dumps({"reverts_pr": pr_base + pr_num}),
                    f"esc-{gate}-{pr_num}",
                ),
            )
        if verdict == "warn" and (idx - passed_count) < false_block_count:
            conn.execute(
                """INSERT INTO flow_control_events (ts, item, kind, detail)
                   VALUES (?, ?, 'override', ?)""",
                (_iso(v_dt + timedelta(hours=1)), gate, json.dumps({"pr_number": pr_base + pr_num})),
            )

    for k in range(immature_tail):
        # 1 hour short of 14-day follow-up
        imm_dt = now - timedelta(days=14) + timedelta(hours=1)
        conn.execute(
            """INSERT INTO policy_gate_events (pr_number, gate, mode, verdict, detail, recorded_at)
               VALUES (?, ?, 'observe', 'pass', 'check', ?)""",
            (pr_base + 4000 + k, gate, _iso(imm_dt)),
        )
    conn.commit()


def _seed_role_cycles(
    conn,
    *,
    role: str,
    now: datetime,
    cycles: int,
    accepted_per_cycle: int = 1,
    ignored_per_cycle: int = 0,
    reverted_total: int = 0,
    cost_per_job: float = 1.0,
    pr_base: int = 2000,
):
    pr_counter = pr_base
    rev_remaining = reverted_total
    for day_idx in range(cycles):
        dt = now - timedelta(days=cycles - day_idx)
        day_s = dt.strftime("%Y-%m-%d")
        ts_s = _iso(dt)
        for item_idx in range(accepted_per_cycle + ignored_per_cycle):
            pr_counter += 1
            job_id = f"job-{role}-{day_idx}-{item_idx}"
            sid = f"story-{role}-{day_idx}-{item_idx}"
            conn.execute(
                "INSERT INTO stories (story_id, title, created_at) VALUES (?, ?, ?)",
                (sid, sid, ts_s),
            )
            conn.execute(
                """INSERT INTO daemon_jobs (
                       job_id, agent, role, task, story_id, status,
                       enqueued_at, dispatch_context
                   ) VALUES (?, 'codex', ?, 'sweep', ?, 'completed', ?, ?)""",
                (job_id, role, sid, ts_s, f"sweep:{role}"),
            )
            conn.execute(
                """INSERT INTO cost_entries (
                       session_date, agent, story_id, job_id, pr_number,
                       total_cost_usd, cost_source
                   ) VALUES (?, 'codex', ?, ?, ?, ?, 'actual')""",
                (day_s, sid, job_id, pr_counter, cost_per_job),
            )
            if item_idx < accepted_per_cycle:
                conn.execute(
                    """INSERT INTO eval_stage_event (story_id, pr_number, stage, ts, source, initiator)
                       VALUES (?, ?, 'merged', ?, 'github', ?)""",
                    (sid, pr_counter, ts_s, f"sweep:{role}"),
                )
                if rev_remaining > 0:
                    rev_remaining -= 1
                    conn.execute(
                        """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
                           VALUES (?, ?, 'pr_merged', ?, ?, ?)""",
                        (
                            f"rrev-{role}-{pr_counter}",
                            _iso(dt + timedelta(hours=2)),
                            f"r-{role}-{pr_counter}",
                            json.dumps({"reverts_pr": pr_counter}),
                            f"rrev-{role}-{pr_counter}",
                        ),
                    )
    conn.commit()


def test_capability_evidence_floor_4_vs_5_merged_samples(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    for i in range(4):
        base = now - timedelta(days=2 + i)
        conn.executemany(
            """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator)
               VALUES (?, ?, ?, 'daemon_jobs', 'daemon')""",
            [
                (f"s-{i}", "dispatched", _iso(base)),
                (f"s-{i}", "merged", _iso(base + timedelta(minutes=10))),
            ],
        )
    conn.commit()

    # 4 merged samples -> ineligible for shift monitor even with prior window
    prior_base = now - timedelta(days=10)
    for i in range(5):
        conn.executemany(
            """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator)
               VALUES (?, ?, ?, 'daemon_jobs', 'daemon')""",
            [
                (f"p-{i}", "dispatched", _iso(prior_base - timedelta(hours=i))),
                (f"p-{i}", "merged", _iso(prior_base - timedelta(hours=i) + timedelta(minutes=1))),
            ],
        )
    conn.commit()
    assert detect_window_shifts(conn, window="7d", now=now, persist=False) == []

    # 5th merged sample in recent window crosses floor -> shift detected
    conn.executemany(
        """INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator)
           VALUES (?, ?, ?, 'daemon_jobs', 'daemon')""",
        [
            ("s-4", "dispatched", _iso(now - timedelta(days=1))),
            ("s-4", "merged", _iso(now - timedelta(days=1) + timedelta(minutes=10))),
        ],
    )
    conn.commit()
    shifts = detect_window_shifts(conn, window="7d", now=now, persist=False)
    assert len(shifts) >= 1


def test_gate_promotion_floors_span_followup_and_zero_denominator(conn, monkeypatch):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "synlynk.autonomy.promote_agent_autonomy",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must never call promote_agent_autonomy")),
    )

    # 19 mature verdicts + 1 verdict 1 hour short of 14-day follow-up -> hold
    _seed_gate_verdicts(
        conn, gate="g_imm", now=now, passed_count=15, blocked_count=4, span_days=15.0, immature_tail=1
    )
    with write_guard(conn, allowlist=frozenset()):
        rep_imm = promotion_report(conn, gate="g_imm", now=now)
    assert rep_imm["recommendation"] == "hold"
    assert rep_imm["evidence"]["mature_count"] == 19
    assert rep_imm["evidence"]["immature_count"] == 1
    assert any("mature_verdicts" in s for s in rep_imm["shortfalls"])

    # Advance clock by 1 hour -> 20th verdict becomes mature -> promote
    with write_guard(conn, allowlist=frozenset()):
        rep_mat = promotion_report(conn, gate="g_imm", now=now + timedelta(hours=1))
    assert rep_mat["evidence"]["mature_count"] == 20
    assert rep_mat["evidence"]["immature_count"] == 0
    assert rep_mat["recommendation"] == "promote"

    # 20 mature verdicts spanning just below 14 days (13.9d) -> hold
    _seed_gate_verdicts(
        conn, gate="g_short_span", now=now, passed_count=15, blocked_count=5, span_days=13.9
    )
    with write_guard(conn, allowlist=frozenset()):
        rep_short = promotion_report(conn, gate="g_short_span", now=now)
    assert rep_short["recommendation"] == "hold"
    assert any("verdict_span_days" in s for s in rep_short["shortfalls"])

    # Zero blocked denominator (20 passed, 0 blocked) -> hold
    _seed_gate_verdicts(
        conn, gate="g_zero_den", now=now, passed_count=20, blocked_count=0, span_days=15.0
    )
    with write_guard(conn, allowlist=frozenset()):
        rep_zero = promotion_report(conn, gate="g_zero_den", now=now)
    assert rep_zero["recommendation"] == "hold"
    assert rep_zero["evidence"]["false_block_rate"] is None
    assert any("false_block_denominator" in s for s in rep_zero["shortfalls"])


def test_gate_demotion_boundary_exactly_4pct_vs_above(conn, monkeypatch):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "synlynk.autonomy.promote_agent_autonomy",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must never call promote_agent_autonomy")),
    )

    # Exactly 4% escape rate (1 of 25 passed = 0.04) -> must NOT demote (holds because > 2% clean bar)
    _seed_gate_verdicts(
        conn, gate="g_4pct", now=now, passed_count=25, blocked_count=5, span_days=15.0, escape_count=1
    )
    with write_guard(conn, allowlist=frozenset()):
        rep_4 = promotion_report(conn, gate="g_4pct", now=now)
    assert rep_4["evidence"]["escape_rate"] == pytest.approx(0.04)
    assert rep_4["recommendation"] == "hold"

    # Above 4% escape rate (2 of 25 passed = 0.08) -> demote (advisory, changes nothing)
    _seed_gate_verdicts(
        conn, gate="g_8pct", now=now, passed_count=25, blocked_count=5, span_days=15.0, escape_count=2, pr_base=6000
    )
    with write_guard(conn, allowlist=frozenset()):
        rep_8 = promotion_report(conn, gate="g_8pct", now=now)
    assert rep_8["evidence"]["escape_rate"] == pytest.approx(0.08)
    assert rep_8["recommendation"] == "demote"


def test_role_promotion_9_vs_10_cycles_and_10pct_revert_boundary(conn, monkeypatch):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "synlynk.autonomy.promote_agent_autonomy",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must never call promote_agent_autonomy")),
    )

    # 9 cycles -> hold naming role_cycles shortfall
    _seed_role_cycles(conn, role="pm", now=now, cycles=9, accepted_per_cycle=1)
    with write_guard(conn, allowlist=frozenset()):
        rep_9 = promotion_report(conn, role="pm", now=now)
    assert rep_9["recommendation"] == "hold"
    assert any("role_cycles" in s for s in rep_9["shortfalls"])

    # 10 cycles with 1 of 10 reverted (exactly 10%) -> does NOT demote!
    _seed_role_cycles(conn, role="tpm", now=now, cycles=10, accepted_per_cycle=1, reverted_total=1, pr_base=3000)
    with write_guard(conn, allowlist=frozenset()):
        rep_10pct = promotion_report(conn, role="tpm", now=now)
    assert rep_10pct["evidence"]["revert_rate"] == pytest.approx(0.10)
    assert rep_10pct["recommendation"] == "promote"

    # 10 cycles with 2 of 10 reverted (20% > 10%) -> demote
    _seed_role_cycles(conn, role="maintainer", now=now, cycles=10, accepted_per_cycle=1, reverted_total=2, pr_base=4000)
    with write_guard(conn, allowlist=frozenset()):
        rep_20pct = promotion_report(conn, role="maintainer", now=now)
    assert rep_20pct["evidence"]["revert_rate"] == pytest.approx(0.20)
    assert rep_20pct["recommendation"] == "demote"


def test_promotion_report_refuses_to_cite_ineligible_pr_review_cycles(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    conn.execute("INSERT INTO stories (story_id, title) VALUES ('s-cap', 'Cap')")
    conn.executemany(
        "INSERT INTO capability_ratings (story_id, agent, quality, pr_review_cycles, ts) VALUES ('s-cap', 'codex', 0.9, ?, ?)",
        [(1 if i < 2 else 0, _iso(now)) for i in range(100)],
    )
    conn.commit()
    with write_guard(conn, allowlist=frozenset()):
        rep = promotion_report(conn, role="tpm", now=now)
    assert "capability_ratings.pr_review_cycles" in rep["ineligible_metrics"]
    assert "pr_review_cycles" not in json.dumps(rep["evidence"]).lower()


def test_monitor_shift_attributes_nearest_policy_change_and_persists_finding(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    recent_start = now - timedelta(days=7)

    # Policy change 2 hours before the recent window starts
    conn.execute(
        """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
           VALUES ('pol-1', ?, 'policy_changed', 'abc999', '{"file": ".synlynk/policy.json"}', 'pol-1')""",
        (_iso(recent_start - timedelta(hours=2)),),
    )

    # Prior window [now-14d, now-7d]: 5 stories with 60s queue/stage dwell
    for i in range(5):
        t = recent_start - timedelta(days=1 + i * 0.5)
        conn.executemany(
            "INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator) VALUES (?, ?, ?, 'daemon_jobs', 'daemon')",
            [(f"prior-{i}", "dispatched", _iso(t)), (f"prior-{i}", "job_started", _iso(t + timedelta(seconds=60)))],
        )

    # Recent window [now-7d, now]: 5 stories with 600s queue/stage dwell (10x jump)
    for i in range(5):
        t = now - timedelta(days=1 + i * 0.5)
        conn.executemany(
            "INSERT INTO eval_stage_event (story_id, stage, ts, source, initiator) VALUES (?, ?, ?, 'daemon_jobs', 'daemon')",
            [(f"rec-{i}", "dispatched", _iso(t)), (f"rec-{i}", "job_started", _iso(t + timedelta(seconds=600)))],
        )
    conn.commit()

    findings = detect_window_shifts(conn, window="7d", now=now, persist=True)
    assert len(findings) >= 1
    dispatched_finding = next(f for f in findings if f["subject"] == "stage:dispatched:median")
    change_refs = [c["ref"] for c in dispatched_finding["evidence"]["nearest_changes"]]
    assert "abc999" in change_refs

    stored = conn.execute("SELECT kind, subject, evidence_json FROM eval_finding").fetchall()
    assert len(stored) >= 1
    assert any("abc999" in row[2] for row in stored)


def test_persist_cycle_ledger_writes_rsi_evaluations_with_audited_formula(conn):
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    _seed_role_cycles(conn, role="tpm", now=now, cycles=2, accepted_per_cycle=2, ignored_per_cycle=1, cost_per_job=1.0)

    assert calculate_cycle_score(2, 0, 3.0) == pytest.approx(2 / 3)
    assert calculate_cycle_score(5, 0, 1.0) == 1.0
    assert calculate_cycle_score(0, 2, 1.0) == 0.0

    written = persist_cycle_ledger(conn, role="tpm", window="28d", now=now)
    assert len(written) == 2

    rows = conn.execute(
        "SELECT agent_id, proposals_count, proposals_accepted, rework_count, actual_cost, calculated_score "
        "FROM rsi_evaluations ORDER BY cycle_timestamp"
    ).fetchall()
    assert len(rows) == 2
    for agent_id, prop_count, accepted, rework, actual_cost, score in rows:
        assert agent_id == "tpm"
        assert prop_count == 3
        assert accepted == 2
        assert rework == 0
        assert actual_cost == pytest.approx(3.0)
        assert score == pytest.approx(2 / 3)

    # Re-running is idempotent (still 2 rows)
    persist_cycle_ledger(conn, role="tpm", window="28d", now=now)
    assert conn.execute("SELECT COUNT(*) FROM rsi_evaluations").fetchone()[0] == 2


def test_cli_commands_and_status_json_eval_block(tmp_path, monkeypatch, capsys):
    from synlynk import cli as cli_mod

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    db_path = tmp_path / ".synlynk" / "state.db"
    with closing(sqlite3.connect(db_path)) as c:
        _migrate_db(c)
        c.execute("INSERT INTO stories (story_id, title, created_at) VALUES ('s-cli', 'CLI', '2026-12-29T10:00:00Z')")
        c.commit()

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    cli_mod.main(["eval", "collect", "--json"])
    collect_out = json.loads(capsys.readouterr().out)
    assert collect_out["stories"] == 1

    cli_mod.main(["eval", "report", "--window", "28d", "--json"])
    report_out = json.loads(capsys.readouterr().out)
    assert "dwell" in report_out and "loops" in report_out and "autonomy" in report_out

    cli_mod.main(["eval", "promotion", "--role", "tpm", "--json"])
    promo_out = json.loads(capsys.readouterr().out)
    assert promo_out["recommendation"] == "hold"

    cli_mod.main(["eval", "health", "--json"])
    health_out = json.loads(capsys.readouterr().out)
    assert "capability_ratings.pr_review_cycles" in health_out["data"]["metrics"]

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro_conn:
        cmd_status(db_conn=ro_conn, json_output=True, include_worktree_hint=False)
    status_payload = json.loads(capsys.readouterr().out)
    assert "eval" in status_payload
    assert status_payload["eval"]["trace_events"] == 1

    # Human-readable CLI outputs + --story + combined promotion (includes muse_shadow & sweeps)
    cli_mod.main(["eval", "report", "--story", "s-cli"])
    assert "story s-cli" in capsys.readouterr().out
    cli_mod.main(["eval", "promotion"])
    promo_text = capsys.readouterr().out
    assert "muse_shadow" in promo_text
    assert "role:tpm" in promo_text
    cli_mod.main(["eval", "health"])
    assert "capability_ratings.pr_review_cycles: INELIGIBLE" in capsys.readouterr().out


def test_autonomy_pass_runs_eval_collect_offline(tmp_path, monkeypatch):
    from synlynk import _DB_SCHEMA
    from synlynk import scheduler as scheduler_mod

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    with open(tmp_path / ".synlynk" / "config.json", "w", encoding="utf-8") as fh:
        json.dump({"autonomy_mode": "manual"}, fh)
    db_path = tmp_path / ".synlynk" / "state.db"
    with closing(sqlite3.connect(db_path)) as c:
        c.executescript(_DB_SCHEMA)
        _migrate_db(c)
        c.execute("INSERT INTO stories (story_id, title, created_at) VALUES ('s-tick', 'Tick', '2026-12-29T10:00:00Z')")
        c.commit()

    monkeypatch.setattr("synlynk._get_db", lambda: sqlite3.connect(db_path))
    monkeypatch.setattr(scheduler_mod, "ingest_backlog", lambda *a, **kw: None)
    monkeypatch.setattr(scheduler_mod, "triage_backlog", lambda *a, **kw: None)
    monkeypatch.setattr(scheduler_mod, "auto_promote_backlog", lambda *a, **kw: [])
    monkeypatch.setattr(scheduler_mod, "_run_maintainer_triage_pass", lambda: None)
    monkeypatch.setattr(scheduler_mod, "_poll_proposal_comments_pass", lambda **kw: None)
    monkeypatch.setattr(scheduler_mod, "_run_daily_label_eval_pass", lambda **kw: None)

    scheduler_mod._autonomy_pass()

    with closing(sqlite3.connect(db_path)) as c:
        rows = c.execute(
            "SELECT story_id, stage FROM eval_stage_event WHERE story_id = 's-tick'"
        ).fetchall()
    assert rows == [("s-tick", "story_created")]
