"""Protected sends, confirmation and reconciliation in the coordination ledger."""

from contextlib import closing
import json
import sqlite3
import subprocess

import pytest

from synlynk import _get_db, coordinator
from test_coordinator_reservations import running


@pytest.fixture
def ledger(tmp_path):
    with closing(_get_db(str(tmp_path / "ledger.db"))) as conn:
        yield conn


def effect(**overrides):
    from synlynk.effects_journal import Effect

    return Effect(**({"target": "owner/repo:pr:1", "kind": "merge", "expected_revision": "abc",
                      "paths": ("src/main.py",)} | overrides))


def test_pending_is_committed_before_send_and_verified_merge_releases(ledger):
    from synlynk.effects_journal import execute

    identity = running(ledger, "story-first")
    coordinator.reserve(ledger, identity[0], ["src/"])
    merged = False

    def send():
        nonlocal merged
        with closing(sqlite3.connect(ledger.execute("PRAGMA database_list").fetchone()[2])) as reader:
            assert reader.execute("SELECT status FROM managed_effects").fetchone()[0] == "pending"
        merged = True
        return 42

    def read():
        return {"revision": "abc", "state": "MERGED" if merged else "OPEN",
                "target": "owner/repo:pr:1",
                "paths": ("src/main.py",)}

    assert execute(ledger, *identity, effect(), read, send) == 42
    assert ledger.execute("SELECT status FROM managed_effects").fetchone()[0] == "confirmed"
    assert coordinator.compare_pr_paths(ledger, identity[0], ["src/main.py"]) == ["src/main.py"]


@pytest.mark.parametrize("reason", ["stale", "revision", "target"])
def test_protected_checks_refuse_send_in_observe_mode(ledger, reason):
    from synlynk.effects_journal import Refused, execute

    attempt, token = running(ledger, "story-first")
    if reason == "target":
        owner, _ = running(ledger, "story-other")
        assert coordinator.reserve_target(ledger, owner, effect().target)
    if reason == "stale":
        token = "stale"
    with pytest.raises(Refused):
        execute(ledger, attempt, token, effect(),
                lambda: {"state": "OPEN", "revision": "wrong" if reason == "revision" else "abc"},
                lambda: pytest.fail("sent a refused effect"))


@pytest.mark.parametrize("raises", [False, True])
@pytest.mark.parametrize(("planning", "actor"), [(False, "tpm"), (True, "pm")])
def test_uncertainty_retains_target_until_authorized_verification(ledger, raises, planning, actor):
    from synlynk.effects_journal import Refused, execute, reconcile

    identity = running(ledger, "story-first", "plan" if planning else "build")
    state = {"revision": "abc", "state": "OPEN", "paths": ("src/main.py",)}

    def send():
        if raises:
            raise OSError("lost response")

    with pytest.raises(OSError if raises else Refused):
        execute(ledger, *identity, effect(), lambda: state, send)
    row = ledger.execute("SELECT effect_id, status FROM managed_effects").fetchone()
    assert tuple(row)[1] == "uncertain"
    assert not coordinator.yield_attempt(ledger, *identity)
    other, _ = running(ledger, "story-second")
    assert not coordinator.reserve_target(ledger, other, effect().target)
    evidence = {"revision": "abc", "state": "MERGED", "target": "owner/repo:pr:1"}
    assert not reconcile(ledger, row[0], "pm" if actor == "tpm" else "tpm", evidence)
    assert reconcile(ledger, row[0], actor, evidence)
    assert coordinator.reserve_target(ledger, other, effect().target)


def test_read_only_scan_reports_head_and_path_drift(ledger):
    from synlynk.effects_journal import execute, scan

    identity = running(ledger, "story-first")
    publish = effect(kind="publish", target="owner/repo:branch:work")
    state = {"revision": "abc", "state": "ABSENT", "paths": publish.paths}
    execute(ledger, *identity, publish, lambda: state,
            lambda: state.update(state="OPEN", target="owner/repo:pr:1", source_target=publish.target))
    state.update(revision="new", paths=("src/extra.py",))
    changes = ledger.total_changes
    assert scan(ledger, "owner/repo:pr:1", state) == ["head_changed", "paths_changed"]
    assert ledger.total_changes == changes


@pytest.mark.parametrize("repo", ["owner/repo", "different/repo"])
def test_managed_merge_binds_repository_and_sends_head_precondition(ledger, repo):
    from synlynk.effects_journal import Refused, run_managed_pr

    ledger.execute("INSERT INTO stories (story_id) VALUES ('story-review')")
    ledger.commit()
    attempt = coordinator.gate_dispatch(
        ledger, alias="story-review", purpose="review", owner_session="reviewer",
        request_key="review", role="qa", head_revision="abc", legacy_story=True,
        review_repository="owner/repo", pr_number=1,
    )
    identity = attempt["attempt_id"], attempt["token"]
    assert coordinator.record_launch_intent(ledger, *identity, "review")
    assert coordinator.start_worker(ledger, *identity, "review")
    state = "OPEN"

    def gh(args, *, capture_output=True):
        nonlocal state
        if args[:2] == ["repo", "view"]:
            payload = {"nameWithOwner": repo}
        elif args[:2] == ["pr", "view"]:
            payload = {"number": 1, "headRefOid": "abc", "state": state,
                       "files": [{"path": "src/main.py"}]}
        else:
            assert args == ["pr", "merge", "1", "--squash", "--repo", "owner/repo",
                            "--match-head-commit", "abc"]
            assert ledger.execute("SELECT status FROM managed_effects").fetchone()[0] == "pending"
            state = "MERGED"
            payload = None
        return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")

    command = ["pr", "merge", "1", "--squash"]
    if repo == "owner/repo":
        assert run_managed_pr(ledger, *identity, command, gh, role="qa") == 0
    else:
        with pytest.raises(Refused, match="Repository"):
            run_managed_pr(ledger, *identity, command, gh, role="qa")
        assert state == "OPEN"


def test_target_change_before_send_clears_unsent_effect(ledger):
    from synlynk.effects_journal import Refused, execute

    identity = running(ledger, "story-first")
    states = iter([{"state": "OPEN", "revision": "abc"}, {"state": "OPEN", "revision": "new"}])
    with pytest.raises(Refused, match="changed after journaling"):
        execute(ledger, *identity, effect(), lambda: next(states), lambda: pytest.fail("sent"))
    other, _ = running(ledger, "story-other")
    assert coordinator.reserve_target(ledger, other, effect().target)


def test_verified_nonpublication_allows_daemon_retry(ledger):
    from synlynk.effects_journal import Refused, execute, reconcile

    build = running(ledger, "story-first")
    assert coordinator.complete(ledger, *build)
    identity = coordinator.claim_publication(ledger, build[0])
    publish = effect(kind="publish", target="owner/repo:branch:work")
    state = {"state": "ABSENT", "revision": "abc", "source_target": publish.target}
    with pytest.raises(Refused, match="uncertain"):
        execute(ledger, *identity, publish, lambda: state, lambda: None)
    assert coordinator.complete(ledger, *identity)
    effect_id = ledger.execute("SELECT effect_id FROM managed_effects").fetchone()[0]
    assert reconcile(ledger, effect_id, "tpm", {**state, "disposition": "verified_not_applied"})
    assert coordinator.claim_publication(ledger, build[0]) is not None


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_pr_publish_compares_staged_paths_before_github_send(ledger, mode, monkeypatch):
    from synlynk.effects_journal import Refused, run_managed_pr

    first, _ = running(ledger, "story-first")
    identity = running(ledger, "story-second")
    coordinator.reserve(ledger, first, ["src/"])
    monkeypatch.setattr("synlynk.coordination_config.get", lambda key: mode)
    published = False

    def git(args):
        if args[:1] == ["rev-parse"]:
            return "abc\n"
        assert args[0] == "diff"
        return "src/staged.py\0" if "--cached" in args else ""

    def gh(args, *, capture_output=True):
        nonlocal published
        if args[:2] == ["repo", "view"]:
            payload = {"nameWithOwner": "owner/repo", "defaultBranchRef": {"name": "main"}}
        elif args[0] == "api":
            payload = {"commit": {"sha": "abc"}}
        elif args[:2] == ["pr", "list"]:
            payload = [{"number": 1, "headRefOid": "abc", "state": "OPEN"}] if published else []
        elif args[:2] == ["pr", "view"]:
            payload = {"number": 1, "headRefOid": "abc", "state": "OPEN", "files": [],
                       "headRepository": {"nameWithOwner": "owner/repo"}, "headRefName": "work"}
        else:
            assert args[:2] == ["pr", "create"]
            assert ledger.execute("SELECT mode FROM reservation_findings").fetchone()[0] == "observe"
            published = True
            payload = None
        return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")

    args = ["pr", "create", "--head", "work", "--base", "main"]
    if mode == "observe":
        assert run_managed_pr(ledger, *identity, args, gh, git=git) == 0
        assert published
    else:
        with pytest.raises(Refused, match="path reservation"):
            run_managed_pr(ledger, *identity, args, gh, git=git)
        assert not published


def test_read_pr_fails_closed_on_malformed_gh_stdout():
    """A stall-check diagnostic mixed into gh's stdout must not crash the gate.

    If gh's stdout is not valid JSON at all, read_pr must raise Refused
    (fail closed) rather than letting json.JSONDecodeError escape.
    """
    from synlynk.effects_journal import Refused, read_pr

    def gh(args, *, capture_output=True):
        return subprocess.CompletedProcess(
            args, 0, "Stall check: job-abc123 still running\n", ""
        )

    with pytest.raises(Refused, match="malformed JSON"):
        read_pr(gh, "owner/repo", selector=501)


def test_read_pr_fails_closed_on_json_missing_expected_fields():
    """Valid JSON that is missing the fields gh normally returns must also fail closed.

    This covers the case where gh's stdout parses successfully but the
    payload isn't the expected PR-view shape (e.g. it got clobbered by
    another command's JSON output sharing the same stdout stream).
    """
    from synlynk.effects_journal import Refused, read_pr

    def gh(args, *, capture_output=True):
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"reviews": []}), ""
        )

    with pytest.raises(Refused, match="missing expected field"):
        read_pr(gh, "owner/repo", selector=501)


@pytest.fixture
def enforced_pr_check(ledger, monkeypatch):
    from synlynk import coordination_config, db

    attempt_id, *_ = running(ledger, "story-pr-check")
    coordinator.reserve(ledger, attempt_id, ["src/"], mode="enforce")
    monkeypatch.setenv("SYNLYNK_ATTEMPT_ID", attempt_id)
    monkeypatch.setattr(db, "detect_remote_owner_repo", lambda: ("owner", "repo"))
    monkeypatch.setattr(coordination_config, "get", lambda key: "enforce")

    def check(returncode, stdout):
        def gh(args, **kwargs):
            assert args[:6] == ["gh", "pr", "view", "1", "--repo", "owner/repo"]
            return subprocess.CompletedProcess(args, returncode, stdout, "")

        monkeypatch.setattr(db.subprocess, "run", gh)
        return db._check_pr_reservations(ledger, 1)

    return check


@pytest.fixture
def pr_payload():
    return json.dumps({
        "number": 1, "state": "OPEN", "headRefOid": "abc",
        "files": [{"path": "src/main.py"}],
    }, indent=2)


@pytest.mark.parametrize("prepend", [True, False])
def test_qa_reservation_gate_accepts_pr_with_stall_diagnostic(
    enforced_pr_check, pr_payload, prepend,
):
    diagnostic = "  Stall check extended for job job-abc123: git activity detected."
    lines = [diagnostic, pr_payload] if prepend else [pr_payload, diagnostic]
    assert enforced_pr_check(0, "\n".join(lines))


def test_qa_reservation_gate_blocks_failed_gh_command(enforced_pr_check, pr_payload):
    assert not enforced_pr_check(1, pr_payload)


@pytest.mark.parametrize("stdout", ["", "{malformed", '{"reviews": []}'])
def test_qa_reservation_gate_blocks_unusable_pr_response(enforced_pr_check, stdout):
    assert not enforced_pr_check(0, stdout)
