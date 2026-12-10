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


def test_false_approval_resets_the_window():
    rows = _rows(5, 3, True, false_approvals=1)
    rows[0]["resolved_at"] = "2026-12-12T00:00:00"
    result = sr.upgrade_decision(rows)
    assert result["eligible"] is False        # only reviews after the false approval count
    assert result["window_reset_at"] == "2026-12-12T00:00:00"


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
    assert capability_probe.capability_status("muse", capability_probe.CAP_REVIEW) == "shadow"


def test_resolve_requires_explicit_verdict_and_never_shells_out_to_gh(monkeypatch, capsys):
    import subprocess

    from synlynk import shadow_review

    def boom(*a, **k):
        raise AssertionError("shadow_review must not call a subprocess/gh")

    monkeypatch.setattr(subprocess, "run", boom)
    assert shadow_review.cmd_shadow_review_resolve(1) == 1
    assert "required" in capsys.readouterr().out


def test_run_never_dispatches_even_when_enabled(monkeypatch, capsys):
    from synlynk import shadow_review

    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_ENABLED", "1")
    assert shadow_review.cmd_shadow_review_run(1) == 1
    assert "not wired" in capsys.readouterr().out
