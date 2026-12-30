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
    ("eligible", "eligibility=eligible"),
])
def test_preview_eligibility(pinned_input, capsys, case, message):
    """Budget and provenance gates, over the offline revision a dry run must use."""
    conn, inputs, _, _ = pinned_input
    if case == "budget":
        inputs["spend"] = shadow_review.WEEKLY_CAP
    elif case == "missing":
        conn.execute("DELETE FROM daemon_jobs")
    elif case == "stale":
        inputs["head"] = "c" * 40
    elif case == "muse":
        conn.execute("UPDATE daemon_jobs SET actual_harness='muse'")

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == (0 if case == "eligible" else 1)
    assert message in capsys.readouterr().out


@pytest.mark.parametrize(("case", "message"), [
    ("closed", "PR must be open"),
    ("oversized", "exceeds its size limit"),
    ("open", "isolation"),
])
def test_observe_validates_the_live_revision(preview, monkeypatch, capsys, case, message):
    """``observe`` reaches GitHub, so the live fetch keeps its own lifecycle gates."""
    _, inputs = preview
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_MODE", "observe")
    monkeypatch.delenv("SYNLYNK_SHADOW_TICKET_ROLE", raising=False)
    if case == "closed":
        inputs["pr"]["state"] = "closed"
    elif case == "oversized":
        inputs["diff"] = b"x" * (128 * 1024 + 1)

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert message in capsys.readouterr().out


# --- Review finding 3: a dry run can qualify a revision without the network ---

@pytest.fixture
def pinned_input(preview, monkeypatch, tmp_path):
    """Dry run from a pre-fetched pinned revision: no read token, no network.

    Any socket use or ``urlopen`` call fails loudly, so a passing test is
    positive evidence that the pinned path reaches its verdict offline.
    """
    import socket

    conn, inputs = preview
    payload = {"repository": "owner/repo", "pr_number": 1, "state": "open",
               "head_sha": "a" * 40, "branch": "dispatch/codex/job-1",
               "diff": "diff --git a/x b/x\n",
               "reviews": [{"repository": "owner/repo", "pr_number": 1,
                            "head_sha": "a" * 40, "verdict": "APPROVE", "id": 123,
                            "url": "https://example.com/review/123",
                            "reviewer": "qa[bot]"}]}
    path = tmp_path / "pinned.json"
    path.write_text(json.dumps(payload))

    def no_network(*args, **kwargs):
        raise AssertionError("a pinned dry run must not touch the network")

    # The pinned path must not need the coordinator's read App token either.
    monkeypatch.delenv("SYNLYNK_SHADOW_READ_APP_TOKEN", raising=False)
    monkeypatch.setenv("SYNLYNK_SHADOW_PINNED_INPUT", str(path))
    monkeypatch.setattr(shadow_review, "urlopen", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    return conn, inputs, path, payload


def test_pinned_dry_run_qualifies_a_revision_offline(pinned_input, monkeypatch, capsys):
    from synlynk import shadow_review_budget

    conn, _, _, payload = pinned_input
    monkeypatch.setattr(shadow_review_budget, "reserve", lambda *a, **k: pytest.fail(
        "a dry run must perform no spend operation"))

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 0
    out = capsys.readouterr().out
    assert "eligibility=eligible" in out
    assert f"head={payload['head_sha']}" in out
    assert f"diff_bytes={len(payload['diff'].encode('utf-8'))}" in out
    # No reservation, no shadow row, nothing spent.
    assert conn.execute("SELECT COUNT(*) FROM shadow_reviews").fetchone()[0] == 0


def test_pinned_dry_run_still_requires_same_head_provenance(pinned_input, capsys):
    """The pinned head must match the implementer worktree's verified revision."""
    _, inputs, _, _ = pinned_input
    inputs["head"] = "c" * 40  # local implementer HEAD moved off the pinned revision

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert "stale implementer provenance" in capsys.readouterr().out


@pytest.mark.parametrize(("overrides", "message"), [
    ({"repository": "not-a-repo"}, "owner/name repository"),
    ({"head_sha": "a" * 7}, "40-character head SHA"),
    ({"head_sha": "z" * 40}, "40-character head SHA"),
    ({"branch": ""}, "branch and a diff"),
    ({"diff": None}, "branch and a diff"),
    ({"diff": "x" * (128 * 1024 + 1)}, "exceeds its size limit"),
])
def test_pinned_input_refuses_a_malformed_revision(pinned_input, capsys, overrides, message):
    _, _, path, payload = pinned_input
    path.write_text(json.dumps({**payload, **overrides}))

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert message in capsys.readouterr().out


# --- Review finding 1: a dry run may never fall back to the live fetch ---

@pytest.mark.parametrize("unset", [True, False])
def test_dry_run_without_a_fixture_fails_closed(preview, monkeypatch, capsys, unset):
    """A missing or empty fixture refuses; it must not reach GitHub instead.

    Falling back to the live fetch would make a dry run silently network- and
    token-dependent, which is exactly what pinning the revision removes.
    """
    def no_fetch(*args, **kwargs):
        raise AssertionError("a dry run must never call the live fetch")

    if unset:
        monkeypatch.delenv("SYNLYNK_SHADOW_PINNED_INPUT", raising=False)
    else:
        monkeypatch.setenv("SYNLYNK_SHADOW_PINNED_INPUT", "")
    monkeypatch.setattr(shadow_review, "_read_pinned_diff", no_fetch)
    monkeypatch.setattr(shadow_review, "urlopen", no_fetch)

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert "requires an offline pinned revision" in capsys.readouterr().out


# --- Review finding 2: the fixture must prove the revision it claims ---

@pytest.mark.parametrize(("overrides", "message"), [
    # The fixture must name the PR it is a revision of, so a revision of some
    # other PR cannot be previewed as this one.
    ({"pr_number": 2}, "must name PR #1"),
    ({"pr_number": None}, "must name PR #1"),
    ({"pr_number": "1"}, "must name PR #1"),
    ({"pr_number": True}, "must name PR #1"),  # ``True == 1``, but names no PR
    # Closed and merged PRs are rejected by the lifecycle, so they can never
    # produce an eligibility result.
    ({"state": "closed"}, "PR must be open"),
    ({"state": None}, "PR must be open"),
    # Eligibility needs a binding review of this exact revision to compare against.
    ({"reviews": []}, "eligible binding review"),
    ({"reviews": None}, "eligible binding review"),
])
def test_pinned_input_refuses_an_unproven_revision(pinned_input, capsys, overrides, message):
    _, _, path, payload = pinned_input
    path.write_text(json.dumps({**payload, **overrides}))

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert message in capsys.readouterr().out


@pytest.mark.parametrize("override", [
    {"head_sha": "c" * 40},          # a review of a different revision
    {"pr_number": 2},                # a review of a different PR
    {"repository": "other/repo"},    # a review in a different repository
    {"verdict": "COMMENTED"},        # not a binding verdict
    {"reviewer": ""},                # unattributable
    {"url": ""},                     # no artifact to link
])
def test_pinned_input_refuses_a_non_binding_review(pinned_input, capsys, override):
    """Only a binding verdict on *this* head counts as the comparison baseline."""
    _, _, path, payload = pinned_input
    reviews = [{**payload["reviews"][0], **override}]
    path.write_text(json.dumps({**payload, "reviews": reviews}))

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert "eligible binding review" in capsys.readouterr().out


@pytest.mark.parametrize("second", [
    {"id": 456, "url": "https://example.com/review/456", "reviewer": "qa2[bot]"},
    # Same verdict, different reviewer: still ambiguous, settlement still rejects.
    {"id": 456, "url": "https://example.com/review/456", "reviewer": "qa2[bot]",
     "verdict": "REQUEST_CHANGES"},
])
def test_pinned_input_refuses_ambiguous_binding_reviews(pinned_input, capsys, second):
    """gh:#5821 QA finding 2: eligibility and settlement must agree on the count.

    ``settle_exact_head`` resolves only when exactly one binding review matches
    the head. A fixture carrying two would previously print
    ``eligibility=eligible`` for a comparison that settlement rejects outright.
    """
    _, _, path, payload = pinned_input
    reviews = [payload["reviews"][0], {**payload["reviews"][0], **second}]
    path.write_text(json.dumps({**payload, "reviews": reviews}))

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert "exactly one eligible binding review" in capsys.readouterr().out


def test_sole_binding_review_is_the_one_cardinality_rule():
    """Eligibility and settlement share one definition of "the" binding review.

    ``test_exact_head_comparison[ambiguous]`` covers settlement's refusal; this
    pins the helper both call sites now route through, so the fixture reader
    cannot drift back to accepting what settlement rejects.
    """
    head = "a" * 40
    review = dict(repository="owner/repo", pr_number=1, head_sha=head,
                  verdict="APPROVE", id=123, url="https://example.com/review/123",
                  reviewer="qa[bot]")
    coordinate = dict(repository="owner/repo", pr_number=1, head_sha=head)

    assert shadow_review.sole_binding_review_on_head([review], **coordinate) == review
    assert shadow_review.sole_binding_review_on_head([], **coordinate) is None
    # Two eligible matches resolve to no sole review, exactly as settlement reads it.
    assert shadow_review.sole_binding_review_on_head(
        [review, dict(review, id=456)], **coordinate) is None
    # A non-binding extra does not make an otherwise-sole review ambiguous.
    assert shadow_review.sole_binding_review_on_head(
        [review, dict(review, id=456, verdict="COMMENTED")], **coordinate) == review


def test_pinned_input_refuses_job_context(pinned_input, monkeypatch, capsys):
    """Only a coordinator outside a job may read a pinned revision."""
    _, _, path, _ = pinned_input
    monkeypatch.setenv("SYNLYNK_JOB_ID", "job-shadow")

    with pytest.raises(ValueError, match="outside job context"):
        shadow_review._read_pinned_fixture(str(path), 1)


def test_pinned_input_is_ignored_outside_dry_run(preview, monkeypatch, tmp_path):
    """``observe`` keeps fetching the live revision; the fixture is dry-run only."""
    path = tmp_path / "pinned.json"
    path.write_text(json.dumps({"repository": "owner/repo", "head_sha": "a" * 40,
                                "branch": "dispatch/codex/job-1", "diff": "d\n"}))
    monkeypatch.setenv("SYNLYNK_SHADOW_PINNED_INPUT", str(path))
    monkeypatch.setenv("SYNLYNK_SHADOW_REVIEW_MODE", "observe")
    monkeypatch.delenv("SYNLYNK_SHADOW_TICKET_ROLE", raising=False)
    fetched = []
    monkeypatch.setattr(shadow_review, "_read_pinned_fixture",
                        lambda path: pytest.fail("observe must not use the fixture"))
    real_read = shadow_review._read_pinned_diff
    monkeypatch.setattr(shadow_review, "_read_pinned_diff",
                        lambda pr: (fetched.append(pr), real_read(pr))[1])

    assert shadow_review.cmd_shadow_review_run(1, force_harness="muse") == 1
    assert fetched == [1]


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
