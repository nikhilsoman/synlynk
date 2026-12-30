import sqlite3

import pytest

from synlynk import shadow_review
from synlynk.migrations.m0066_shadow_review_evidence import _up as evidence_schema
from synlynk.migrations.m0065_shadow_review_runs import _up as run_schema


@pytest.mark.parametrize("mode", ["off", "invalid", "enforce", "observe"])
def test_modes_refuse_before_spawn(monkeypatch, capsys, mode):
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_MODE", mode)
    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    expected = {"enforce": "unsupported", "observe": "isolation"}
    assert expected.get(mode, "off") in capsys.readouterr().out


def test_outbox_retries_and_deduplicates():
    from synlynk.shadow_review_budget import _pause

    with sqlite3.connect(":memory:") as conn:
        run_schema(conn)
        evidence_schema(conn)
        _pause(conn, "per-job budget breached")
        _pause(conn, "per-job budget breached")

    def fail(key, reason):
        raise RuntimeError("temporary failure")

    assert shadow_review.deliver_pause_tickets(conn, fail) == 0
    delivered = []

    def send(key, reason):
        delivered.append(key)

    assert shadow_review.deliver_pause_tickets(conn, send) == 1
    assert shadow_review.deliver_pause_tickets(conn, send) == 0
    assert delivered == ["shadow-review-pause:per-job budget breached"]
    assert conn.execute("SELECT COUNT(*) FROM shadow_review_pause").fetchone() == (1,)


@pytest.mark.parametrize("case", ["match", "stale", "wrong_repo", "ambiguous", "no_cost"])
def test_exact_head_comparison(case):
    head = "a" * 40
    review = dict(repository="owner/repo", pr_number=1, head_sha=head,
                  verdict="REQUEST_CHANGES", id=123, url="https://example.com/review/123",
                  reviewer="qa[bot]", job_id="binding-job")
    with sqlite3.connect(":memory:") as conn:
        run_schema(conn)
        evidence_schema(conn)
        conn.execute("""
            INSERT INTO shadow_reviews (
                repository, pr_number, head_sha, job_id, status, verdict_artifact_ref,
                actual_cost_usd, settled_at, muse_verdict, created_at
            ) VALUES ('owner/repo', 1, ?, 'shadow-job', 'verdict_recorded', 'private/ref',
                      ?, datetime('now'), 'WOULD-APPROVE', datetime('now'))
        """, (head, None if case == "no_cost" else 1.0))
    if case == "wrong_repo":
        review["repository"] = "other/repo"
    kwargs = dict(repository="owner/repo", pr_number=1,
                  current_head="b" * 40 if case == "stale" else head,
                  reviews=[review, dict(review, id=456)] if case == "ambiguous" else [review])
    assert shadow_review.settle_exact_head(conn, "shadow-job", **kwargs) is (case == "match")
    assert not shadow_review.settle_exact_head(conn, "shadow-job", **kwargs)
    status, review_id, job_id, false_approval = conn.execute(
        "SELECT status, binding_review_id, binding_job_id, false_approval FROM shadow_reviews"
    ).fetchone()
    if case == "match":
        assert (status, review_id, job_id, false_approval) == ("resolved", 123, "binding-job", 1)
    else:
        assert status == ("stale" if case == "stale" else "verdict_recorded")
        assert review_id is None


def test_diff_fetch_rejects_job_context(monkeypatch):
    monkeypatch.setenv("SYNLYNK_JOB_ID", "job-shadow")
    with pytest.raises(ValueError, match="outside job context"):
        shadow_review._read_pinned_diff(1)
