import json
import sqlite3
from types import SimpleNamespace

import pytest

from synlynk import shadow_review
from synlynk.migrations.m0018_job_provenance_attestations import _up as provenance_schema
from synlynk.migrations.m0066_shadow_review_evidence import _up as evidence_schema
from synlynk.migrations.m0065_shadow_review_runs import _up as run_schema


@pytest.mark.parametrize("mode", ["off", "invalid", "enforce", "observe"])
def test_modes_refuse_before_spawn(monkeypatch, capsys, mode, preview):
    monkeypatch.delenv("SYNLYNK_SHADOW_TICKET_ROLE", raising=False)
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_MODE", mode)
    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    expected = {"enforce": "unsupported", "observe": "isolation"}
    assert expected.get(mode, "off") in capsys.readouterr().out


@pytest.fixture
def preview(monkeypatch, tmp_path):
    import synlynk

    conn = sqlite3.connect(tmp_path / "state.db")
    run_schema(conn)
    evidence_schema(conn)
    provenance_schema(conn)
    conn.executescript("""
        CREATE TABLE daemon_jobs (job_id, purpose, worktree_branch, worktree_path,
                                  status, harness, agent, actual_harness);
    """)
    conn.execute("INSERT INTO daemon_jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 ("job-1", "implementation", "dispatch/codex/job-1", str(tmp_path),
                  "done", "codex", "codex", "codex"))
    pr = {"state": "open", "base": {"sha": "b" * 40},
          "head": {"sha": "a" * 40, "ref": "dispatch/codex/job-1",
                   "repo": {"full_name": "owner/repo"}}}
    inputs = {"pr": pr, "diff": b"diff", "head": "a" * 40, "spend": 0}

    def urlopen(request, timeout):
        from io import BytesIO

        return BytesIO(json.dumps(pr).encode() if "/pulls/" in request.full_url
                       else inputs["diff"])

    def run(command, **kwargs):
        assert command[0] == "git"
        value = ("https://github.com/owner/repo.git" if "remote.origin.url" in command
                 else inputs["head"])
        return SimpleNamespace(stdout=value + "\n")

    monkeypatch.setattr(synlynk, "_get_db", lambda: conn)
    monkeypatch.setattr(shadow_review, "shadow_week_spend", lambda conn: inputs["spend"])
    monkeypatch.setattr(shadow_review, "urlopen", urlopen)
    monkeypatch.setattr(shadow_review.subprocess, "run", run)
    monkeypatch.delenv("SYNLYNK_JOB_ID", raising=False)
    monkeypatch.setenv("SYNLYNK_SHADOW_REPOSITORY", "owner/repo")
    monkeypatch.setenv("SYNLYNK_SHADOW_READ_APP_TOKEN", "test-read-token")
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_MODE", "dry_run")
    yield conn, inputs
    conn.close()


@pytest.mark.parametrize(("case", "message"), [
    ("budget", "budget exceeded"),
    ("missing", "missing or ambiguous implementer provenance"),
    ("stale", "stale implementer provenance"),
    ("muse", "muse-authored PR"),
    ("closed", "PR must be open"),
    ("oversized", "exceeds its size limit"),
    ("eligible", "eligibility=eligible"),
])
def test_preview_eligibility(preview, capsys, case, message):
    conn, inputs = preview
    if case == "budget":
        inputs["spend"] = shadow_review.WEEKLY_CAP
    elif case == "missing":
        conn.execute("DELETE FROM daemon_jobs")
    elif case == "stale":
        inputs["head"] = "c" * 40
    elif case == "muse":
        conn.execute("UPDATE daemon_jobs SET actual_harness='muse'")
    elif case == "closed":
        inputs["pr"]["state"] = "closed"
    elif case == "oversized":
        inputs["diff"] = b"x" * (128 * 1024 + 1)

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == (0 if case == "eligible" else 1)
    assert message in capsys.readouterr().out


def test_outbox_releases_write_lock_during_send(tmp_path):
    from contextlib import closing
    from synlynk.shadow_review_budget import _pause

    path = tmp_path / "state.db"
    with closing(sqlite3.connect(path)) as conn, closing(sqlite3.connect(path, timeout=0)) as other:
        with conn:
            run_schema(conn)
            evidence_schema(conn)
            _pause(conn, "per-job budget breached")

        def send(key, reason):
            with other:
                other.execute("BEGIN IMMEDIATE")
            assert shadow_review.deliver_pause_tickets(other, lambda *_: pytest.fail("duplicate send")) == 0

        assert shadow_review.deliver_pause_tickets(conn, send) == 1


@pytest.mark.parametrize("already_delivered", [False, True])
def test_pause_ticket_uses_bounded_marker_lookup(monkeypatch, already_delivered):
    from synlynk import dispatch

    monkeypatch.delenv("SYNLYNK_JOB_ID", raising=False)
    monkeypatch.delenv("SYNLYNK_SHADOW_READ_APP_TOKEN", raising=False)
    monkeypatch.setenv("SYNLYNK_SHADOW_REPOSITORY", "owner/repo")
    monkeypatch.setenv("SYNLYNK_SHADOW_TICKET_ROLE", "qa")
    monkeypatch.setattr(dispatch, "_resolve_dispatch_gh_token", lambda role: "ticket-token")
    monkeypatch.setattr(dispatch, "_isolated_gh_config_dir", lambda: "/unused")
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command[:3] == ["gh", "issue", "list"]:
            assert "in:body" in command[command.index("--search") + 1]
            assert command[command.index("--limit") + 1] == "5"
            assert kwargs["timeout"] <= 10
        issue = {"number": 1, "body": "breach\n\n<!-- shadow-review-pause:breach -->"}
        return SimpleNamespace(stdout=json.dumps([issue] if already_delivered else []))

    monkeypatch.setattr(shadow_review.subprocess, "run", run)
    shadow_review._send_pause_ticket("shadow-review-pause:breach", "breach")
    assert commands[0][:3] == ["gh", "issue", "list"]
    assert len(commands) == (1 if already_delivered else 2)


def test_pause_ticket_refuses_job_context(monkeypatch):
    from synlynk import dispatch

    monkeypatch.setenv("SYNLYNK_JOB_ID", "job-shadow")
    monkeypatch.setenv("SYNLYNK_SHADOW_REPOSITORY", "owner/repo")
    monkeypatch.setenv("SYNLYNK_SHADOW_TICKET_ROLE", "qa")
    monkeypatch.setattr(dispatch, "_resolve_dispatch_gh_token", lambda role: pytest.fail("token lookup"))
    with pytest.raises(RuntimeError, match="external coordinator"):
        shadow_review._send_pause_ticket("key", "reason")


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
    assert conn.execute(
        "SELECT delivery_state, attempt_count FROM shadow_review_pause_outbox"
    ).fetchone() == ("pending", 1)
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
