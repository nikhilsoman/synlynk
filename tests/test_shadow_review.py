import datetime as dt
import sqlite3

import pytest

from synlynk import capability_probe
from synlynk import shadow_review as sr
from synlynk.migrations.m0044_shadow_reviews import MIGRATION


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    MIGRATION.up(c)
    return c


def test_parse_verdict_line_requires_exact_token():
    body = "SHADOW (muse): looks fine\nVERDICT: WOULD-APPROVE\n"
    assert sr.parse_shadow_verdict(body) == "WOULD-APPROVE"
    assert sr.parse_shadow_verdict("no verdict here") is None
    assert sr.parse_shadow_verdict("VERDICT: LGTM") is None


def test_agreement_maps_would_approve_to_approve_only():
    assert sr.agrees("WOULD-APPROVE", "APPROVE") is True
    assert sr.agrees("WOULD-APPROVE", "REQUEST_CHANGES") is False
    assert sr.agrees("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES") is True


def test_false_approval_is_would_approve_when_binding_requested_changes():
    assert sr.is_false_approval("WOULD-APPROVE", "REQUEST_CHANGES") is True
    assert sr.is_false_approval("WOULD-APPROVE", "APPROVE") is False


def _rows(n_prs, per_pr, agree, false_approvals=0, cost=2.0):
    rows = []
    for i in range(n_prs):
        for j in range(per_pr):
            rows.append({"pr_number": 100 + i, "agreement": 1 if agree else 0,
                         "false_approval": 0, "cost_usd": cost,
                         "resolved_at": f"2026-12-{10 + (i % 5):02d}T00:00:00"})
    for k in range(false_approvals):
        rows[k]["false_approval"] = 1
    return rows


def test_upgrade_requires_ten_reviews_over_five_prs():
    assert sr.upgrade_decision(_rows(4, 3, True))["eligible"] is False          # 12 reviews, 4 PRs
    assert sr.upgrade_decision(_rows(5, 2, True))["eligible"] is True           # 10 reviews, 5 PRs


def test_upgrade_requires_90_percent_agreement():
    rows = _rows(5, 2, True)
    for r in rows[:2]:
        r["agreement"] = 0                                                       # 8/10 = 80%
    assert sr.upgrade_decision(rows)["eligible"] is False


def test_false_approval_is_never_diluted_by_later_agreement():
    rows = _rows(5, 20, True, false_approvals=1)         # 100 reviews, one false approval
    rows[0]["resolved_at"] = "2026-12-01T00:00:00"        # the oldest row
    result = sr.upgrade_decision(rows)
    assert result["eligible"] is False
    assert result["false_approvals"] == 1


def test_median_cost_over_three_dollars_blocks_upgrade():
    assert sr.upgrade_decision(_rows(5, 2, True, cost=3.5))["eligible"] is False


def test_spend_caps():
    now = dt.datetime(2026, 12, 14)
    assert sr.shadow_budget_ok(week_spend=24.0, job_estimate=0.9, consecutive_failures=0) is True
    assert sr.shadow_budget_ok(week_spend=24.5, job_estimate=0.9, consecutive_failures=0) is False  # over $25
    assert sr.shadow_budget_ok(week_spend=1.0, job_estimate=3.01, consecutive_failures=0) is False  # over $3/job
    assert sr.shadow_budget_ok(week_spend=1.0, job_estimate=1.0, consecutive_failures=2) is False   # stop after 2 failures


def test_cap_hit_before_evidence_is_reported_insufficient_not_pass_or_fail():
    result = sr.upgrade_decision(_rows(2, 2, True), cap_hit=True)
    assert result["status"] == "insufficient evidence"


def test_brief_excludes_binding_review_text():
    brief = sr.build_brief(pr_number=12, head_sha="abc123", diff="...", binding_review_text="LGTM, approve")
    assert "LGTM, approve" not in brief
    assert "VERDICT: WOULD-APPROVE" in brief          # the instruction shows the required format
    assert sr.SHADOW_PREFIX in brief


def test_record_and_resolve_round_trip(conn):
    rid = sr.record_shadow_review(conn, pr_number=12, head_sha="abc", implementer=("codex", "gpt-6.1-terra"),
                                  muse_verdict="WOULD-APPROVE", review_url="u", cost_usd=1.5, job_id="job-1")
    sr.resolve_shadow_review(conn, rid, binding_verdict="REQUEST_CHANGES", binding_reviewer="claude")
    row = conn.execute("SELECT agreement, false_approval FROM shadow_reviews WHERE id=?", (rid,)).fetchone()
    assert tuple(row) == (0, 1)


def test_shadow_review_refuses_muse_authored_pr(conn):
    with pytest.raises(ValueError, match="muse-authored"):
        sr.assert_reviewable(implementer_harness="muse")


def test_capability_probe_records_muse_review_as_shadow():
    # The 2026-12-23 owner exception flips muse's CAP_REVIEW profile bit to True,
    # but capability_policy.shadow_only_harnesses still governs reported status.
    assert capability_probe.capability_status("muse", capability_probe.CAP_REVIEW) == "shadow"


def test_resolve_requires_explicit_verdict_and_never_shells_out_to_gh(monkeypatch, capsys):
    import subprocess

    from synlynk import shadow_review

    def boom(*a, **k):
        raise AssertionError("shadow_review must not call a subprocess/gh")

    monkeypatch.setattr(subprocess, "run", boom)
    assert shadow_review.cmd_shadow_review_resolve(1) == 1
    assert "required" in capsys.readouterr().out


def test_run_never_dispatches_even_when_enabled(monkeypatch, capsys, conn):
    from synlynk import shadow_review

    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_ENABLED", "1")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_run(1) == 1
    assert "not wired" in capsys.readouterr().out


# ---- boundaries and review fixes --------------------------------------------------

def test_verdict_with_two_lines_is_rejected():
    assert sr.parse_shadow_verdict("VERDICT: WOULD-APPROVE\nVERDICT: WOULD-REQUEST-CHANGES\n") is None
    assert sr.parse_shadow_verdict("VERDICT: WOULD-APPROVE\nVERDICT: WOULD-APPROVE\n") is None
    assert sr.parse_shadow_verdict("VERDICT: LGTM\nVERDICT: WOULD-APPROVE\n") is None
    assert sr.parse_shadow_verdict("x\nVERDICT: WOULD-NOT-MERGE\n") == "WOULD-NOT-MERGE"


def test_review_count_boundary_nine_vs_ten():
    # 9 reviews over 5 PRs is short; 10 is enough
    nine = _rows(5, 2, True)[:9]
    assert sr.upgrade_decision(nine)["eligible"] is False
    assert sr.upgrade_decision(_rows(5, 2, True))["eligible"] is True


def test_distinct_pr_boundary_four_vs_five():
    assert sr.upgrade_decision(_rows(4, 3, True))["distinct_prs"] == 4
    assert sr.upgrade_decision(_rows(4, 3, True))["eligible"] is False
    assert sr.upgrade_decision(_rows(5, 2, True))["distinct_prs"] == 5


def test_agreement_boundary_89_vs_90_percent():
    def with_disagreements(total_prs, per_pr, n_disagree):
        rows = _rows(total_prs, per_pr, True)
        for r in rows[:n_disagree]:
            r["agreement"] = 0
        return rows

    assert sr.upgrade_decision(with_disagreements(5, 2, 1))["eligible"] is True     # 9/10 = 90%
    assert sr.upgrade_decision(with_disagreements(5, 2, 2))["eligible"] is False    # 8/10 = 80%
    # 9 agree of 10 is exactly the threshold; 89/100 is below it
    assert sr.upgrade_decision(with_disagreements(10, 10, 11))["eligible"] is False
    assert sr.upgrade_decision(with_disagreements(10, 10, 10))["eligible"] is True


def test_false_approval_blocks_even_with_perfect_agreement_elsewhere():
    rows = _rows(6, 3, True, false_approvals=1)
    rows[0]["resolved_at"] = "2026-12-14T00:00:00"                     # the false approval is the newest
    result = sr.upgrade_decision(rows)
    assert result["eligible"] is False and result["reviews"] == 18


def test_median_cost_tie_at_threshold_is_allowed_and_above_is_not():
    assert sr.upgrade_decision(_rows(5, 2, True, cost=3.0))["eligible"] is True
    assert sr.upgrade_decision(_rows(5, 2, True, cost=3.01))["eligible"] is False


def test_median_cost_even_count_averages_the_middle_pair():
    rows = _rows(5, 2, True)
    for r, c in zip(rows, [1, 1, 1, 1, 2.9, 3.1, 9, 9, 9, 9]):
        r["cost_usd"] = c                                              # median = (2.9+3.1)/2 = 3.0
    assert sr.upgrade_decision(rows)["eligible"] is True


def test_no_data_is_not_eligible():
    result = sr.upgrade_decision([])
    assert result["eligible"] is False and result["reviews"] == 0


def test_week_spend_counts_only_trailing_seven_days(conn):
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)

    def insert(days_ago, cost, job):
        when = (now - dt.timedelta(days=days_ago)).isoformat()
        conn.execute(
            "INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
            " VALUES (1, 'a', ?, ?, ?)", (cost, job, when))

    insert(1, 4.0, "j1")
    insert(6, 6.0, "j2")
    insert(8, 50.0, "j3")                                              # outside the window
    assert sr.shadow_week_spend(conn, now=now) == pytest.approx(10.0)


def test_week_spend_accepts_sqlite_default_timestamp_format(conn):
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 2.5, 'j', '2026-12-13 10:00:00')")
    assert sr.shadow_week_spend(conn, now=now) == pytest.approx(2.5)


def test_run_enforces_the_weekly_cap_from_recorded_spend(monkeypatch, capsys, conn):
    from synlynk import shadow_review

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 24.5, 'j', ?)", (now,))
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_ENABLED", "1")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_run(2, job_estimate=1.0) == 1
    assert "budget exceeded" in capsys.readouterr().out


def test_shadow_status_follows_the_policy_key_not_a_second_constant(tmp_path, monkeypatch):
    (tmp_path / ".synlynk").mkdir()
    policy = tmp_path / ".synlynk" / "policy.json"
    monkeypatch.chdir(tmp_path)
    policy.write_text('{"capability_policy": {"shadow_only_harnesses": []}}')
    # Owner exception (2026-12-23): the muse profile now carries CAP_REVIEW True, so
    # clearing the shadow-only key reports "capable" rather than "incapable".
    assert capability_probe.capability_status("muse", capability_probe.CAP_REVIEW) == "capable"
    policy.write_text('{"capability_policy": {"shadow_only_harnesses": ["muse"]}}')
    assert capability_probe.capability_status("muse", capability_probe.CAP_REVIEW) == "shadow"
    assert capability_probe.capability_status("claude", capability_probe.CAP_REVIEW) == "capable"
    assert not hasattr(capability_probe, "SHADOW_CAPABILITIES")


# ---- #5831 re-review fixes ---------------------------------------------------------

@pytest.mark.parametrize("body", [
    "```\nVERDICT: WOULD-APPROVE\n```\n",                                   # sole verdict in a fence
    "~~~\nVERDICT: WOULD-APPROVE\n~~~",
    "> VERDICT: WOULD-APPROVE\n",                                            # quoted
    "- VERDICT: WOULD-APPROVE\n",                                            # bulleted
    "VERDICT: WOULD-APPROVE\nverdict: WOULD-REQUEST-CHANGES\n",             # lower-case competitor
    "Verdict: WOULD-APPROVE\n",                                              # wrong case
    "VERDICT: WOULD-APPROVE\n```\nVERDICT: WOULD-REQUEST-CHANGES\n```\n",  # fenced competitor
    "VERDICT: WOULD-APPROVE\n> VERDICT: WOULD-REQUEST-CHANGES\n",           # quoted competitor
])
def test_adversarial_verdict_bodies_are_rejected(body):
    assert sr.parse_shadow_verdict(body) is None


def test_clean_verdict_after_an_unrelated_fence_is_accepted():
    body = "```python\nx = 1\n```\nlooks fine\nVERDICT: WOULD-REQUEST-CHANGES\n"
    assert sr.parse_shadow_verdict(body) == "WOULD-REQUEST-CHANGES"


@pytest.mark.parametrize("estimate", [0, 0.0, -1.0, float("nan"), float("inf"), None, True])
def test_budget_rejects_invalid_estimates(estimate):
    assert sr.shadow_budget_ok(week_spend=0.0, job_estimate=estimate, consecutive_failures=0) is False


def test_record_rejects_a_non_positive_cost_estimate(conn):
    with pytest.raises(ValueError, match="positive"):
        sr.record_shadow_review(conn, pr_number=1, head_sha="a", implementer=("codex", "m"),
                                muse_verdict="WOULD-APPROVE", review_url="u", cost_usd=0, job_id="j")


def test_week_spend_uses_authoritative_job_cost_over_an_understated_estimate(conn):
    conn.execute("CREATE TABLE cost_entries (job_id TEXT, total_cost_usd REAL)")
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    when = (now - dt.timedelta(days=1)).isoformat()
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 0.0, 'job-x', ?)", (when,))             # failed job, zero estimate
    conn.execute("INSERT INTO cost_entries VALUES ('job-x', 2.5)")
    conn.execute("INSERT INTO cost_entries VALUES ('job-x', 1.0)")
    assert sr.shadow_week_spend(conn, now=now) == pytest.approx(3.5)


def test_week_spend_keeps_a_larger_estimate_over_a_smaller_captured_cost(conn):
    conn.execute("CREATE TABLE cost_entries (job_id TEXT, total_cost_usd REAL)")
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 2.0, 'job-y', ?)", ((now - dt.timedelta(days=1)).isoformat(),))
    conn.execute("INSERT INTO cost_entries VALUES ('job-y', 0.5)")
    assert sr.shadow_week_spend(conn, now=now) == pytest.approx(2.0)


def test_week_spend_prefers_the_effective_cost_view_over_raw_ledger_rows(conn):
    """Superseded/duplicate raw rows must not inflate spend; the effective view wins."""
    conn.execute("CREATE TABLE cost_entries (job_id TEXT, total_cost_usd REAL)")
    conn.execute("INSERT INTO cost_entries VALUES ('job-z', 2.0)")
    conn.execute("INSERT INTO cost_entries VALUES ('job-z', 2.0)")          # duplicate row
    conn.execute("CREATE VIEW cost_entries_effective AS "
                 "SELECT job_id, MAX(total_cost_usd) AS total_cost_usd FROM cost_entries GROUP BY job_id")
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 0.0, 'job-z', ?)", ((now - dt.timedelta(days=1)).isoformat(),))
    assert sr.shadow_week_spend(conn, now=now) == pytest.approx(2.0)


def test_shadow_policy_takes_precedence_over_a_static_capable_profile(tmp_path, monkeypatch):
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk" / "policy.json").write_text(
        '{"capability_policy": {"shadow_only_harnesses": ["claude"]}}')
    assert capability_probe.capability_status("claude", capability_probe.CAP_REVIEW) == "shadow"
    assert capability_probe.capability_status("codex", capability_probe.CAP_REVIEW) == "capable"


# ---- round-4 review fixes ---------------------------------------------------------

def test_week_spend_fails_closed_when_the_effective_view_exists_but_errors(conn):
    """A broken view must not silently fall back to raw rows and undercount spend."""
    conn.execute("CREATE TABLE cost_entries (job_id TEXT, total_cost_usd REAL)")
    conn.execute("INSERT INTO cost_entries VALUES ('job-q', 9.0)")
    conn.execute("CREATE VIEW cost_entries_effective AS SELECT nope FROM missing_table")
    now = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, job_id, created_at)"
                 " VALUES (1, 'a', 0.0, 'job-q', ?)", ((now - dt.timedelta(days=1)).isoformat(),))
    with pytest.raises(sqlite3.Error):
        sr.shadow_week_spend(conn, now=now)


def _resolved_review(conn, pr, job, estimate, binding="APPROVE"):
    rid = sr.record_shadow_review(conn, pr_number=pr, head_sha=f"sha{pr}", implementer=("codex", "m"),
                                  muse_verdict="WOULD-APPROVE", review_url="u", cost_usd=estimate, job_id=job)
    sr.resolve_shadow_review(conn, rid, binding_verdict=binding, binding_reviewer="claude")


def test_qualification_median_uses_captured_cost_not_the_dispatch_estimate(conn):
    """Ten reviews estimated at $1 but really costing $4 must not qualify."""
    conn.execute("CREATE TABLE cost_entries (job_id TEXT, total_cost_usd REAL)")
    for i in range(10):
        _resolved_review(conn, pr=i // 2 + 1, job=f"job-{i}", estimate=1.0)
        conn.execute("INSERT INTO cost_entries VALUES (?, 4.0)", (f"job-{i}",))
    decision = sr.upgrade_decision(sr._resolved_rows(conn))
    assert decision["median_cost"] == pytest.approx(4.0)
    assert decision["eligible"] is False


def test_qualification_median_keeps_the_estimate_when_no_cost_was_captured(conn):
    for i in range(10):
        _resolved_review(conn, pr=i // 2 + 1, job=f"job-{i}", estimate=1.0)
    decision = sr.upgrade_decision(sr._resolved_rows(conn))
    assert decision["median_cost"] == pytest.approx(1.0)
    assert decision["eligible"] is True


def _record(conn, pr, sha, verdict, job):
    return sr.record_shadow_review(conn, pr_number=pr, head_sha=sha, implementer=("codex", "m"),
                                   muse_verdict=verdict, review_url="u", cost_usd=1.0, job_id=job)


def test_resolve_only_touches_rows_for_the_reviewed_head_sha(monkeypatch, capsys, conn):
    """A binding verdict on one revision must not be applied to a different revision's review."""
    from synlynk import shadow_review

    old = _record(conn, 7, "aaa1111", "WOULD-APPROVE", "job-old")
    new = _record(conn, 7, "bbb2222", "WOULD-APPROVE", "job-new")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="bbb2222") == 0
    rows = dict(conn.execute("SELECT id, resolved_at IS NOT NULL FROM shadow_reviews"))
    assert rows[new] == 1 and rows[old] == 0
    assert conn.execute("SELECT false_approval FROM shadow_reviews WHERE id=?", (new,)).fetchone()[0] == 0


def test_resolve_requires_a_head_sha(monkeypatch, capsys, conn):
    from synlynk import shadow_review

    _record(conn, 7, "aaa1111", "WOULD-APPROVE", "job-old")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(7, verdict="APPROVE", reviewer="claude") == 1
    assert "head-sha" in capsys.readouterr().out
    assert conn.execute("SELECT COUNT(*) FROM shadow_reviews WHERE resolved_at IS NOT NULL").fetchone()[0] == 0


def test_resolve_accepts_an_abbreviated_head_sha(monkeypatch, conn):
    from synlynk import shadow_review

    rid = _record(conn, 7, "bbb222ccc333", "WOULD-APPROVE", "job-new")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="bbb222c") == 0
    assert conn.execute("SELECT resolved_at IS NOT NULL FROM shadow_reviews WHERE id=?", (rid,)).fetchone()[0] == 1


def test_resolve_refuses_a_prefix_that_matches_two_different_heads(monkeypatch, capsys, conn):
    """A short prefix shared by two commits must not resolve either of them."""
    from synlynk import shadow_review

    a = _record(conn, 7, "abcdef0123456789", "WOULD-APPROVE", "job-a")
    b = _record(conn, 7, "abcdef0fedcba987", "WOULD-APPROVE", "job-b")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0") == 1
    assert "ambiguous" in capsys.readouterr().out
    assert conn.execute("SELECT COUNT(*) FROM shadow_reviews WHERE resolved_at IS NOT NULL").fetchone()[0] == 0
    # A longer SHA that identifies one revision resolves only that one.
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0123") == 0
    rows = dict(conn.execute("SELECT id, resolved_at IS NOT NULL FROM shadow_reviews"))
    assert rows[a] == 1 and rows[b] == 0


def test_resolve_refuses_when_a_stored_abbreviation_and_a_full_sha_share_the_prefix(monkeypatch, capsys, conn):
    """An abbreviated stored SHA cannot prove it is the same commit as a longer one."""
    from synlynk import shadow_review

    short = _record(conn, 7, "abcdef0", "WOULD-APPROVE", "job-s")
    full = _record(conn, 7, "abcdef0123456789", "WOULD-APPROVE", "job-f")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0") == 1
    assert "ambiguous" in capsys.readouterr().out
    assert conn.execute("SELECT COUNT(*) FROM shadow_reviews WHERE resolved_at IS NOT NULL").fetchone()[0] == 0
    # A longer supplied SHA resolves only the full row; the abbreviation stays unresolved.
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0123456789") == 0
    rows = dict(conn.execute("SELECT id, resolved_at IS NOT NULL FROM shadow_reviews"))
    assert rows[full] == 1 and rows[short] == 0


def test_resolve_strips_whitespace_on_stored_shas(monkeypatch, conn):
    from synlynk import shadow_review

    rid = _record(conn, 7, " abcdef0123 ", "WOULD-APPROVE", "job-w")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    assert shadow_review.cmd_shadow_review_resolve(
        7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0") == 0
    assert conn.execute("SELECT resolved_at IS NOT NULL FROM shadow_reviews WHERE id=?", (rid,)).fetchone()[0] == 1


def test_resolve_does_not_let_a_stub_stored_sha_match_every_head(monkeypatch, conn):
    from synlynk import shadow_review

    stub = _record(conn, 7, "a", "WOULD-APPROVE", "job-stub")
    monkeypatch.setattr("synlynk._get_db", lambda: conn)
    shadow_review.cmd_shadow_review_resolve(7, verdict="APPROVE", reviewer="claude", head_sha="abcdef0123")
    assert conn.execute("SELECT resolved_at IS NOT NULL FROM shadow_reviews WHERE id=?", (stub,)).fetchone()[0] == 0


# ---- 2026-12-23 owner exception: forced Muse review dispatch ----------------------

def test_forced_muse_review_dispatch_passes_gate_while_auto_routing_excludes_muse(monkeypatch):
    """Owner exception 2026-12-23: an explicit forced review dispatch to muse is allowed.

    Auto-routing (force_agent False) must still exclude muse from review work, since
    muse stays in capability_policy.shadow_only_harnesses.
    """
    import os

    monkeypatch.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    assert capability_probe.resolve_capable_dispatch_harness(
        "muse", "review the diff", task_type="review", force_agent=True
    ) == "muse"

    assert capability_probe.resolve_capable_dispatch_harness(
        "muse", "review the diff", task_type="review"
    ) != "muse"
