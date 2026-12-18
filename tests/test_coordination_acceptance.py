"""Stage-one acceptance for the coordination pilot (PR-7)."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from threading import Barrier, Thread

import pytest

from synlynk import _get_db, coordinator
from synlynk import planning_overlap
from synlynk.effects_journal import Effect, Refused, journal
from synlynk.release_approval import ApprovalResult, Candidate, evaluate_approval, short_digest
from synlynk.session import get_active_sessions, register_session


@pytest.fixture
def ledger(tmp_path):
    with closing(_get_db(str(tmp_path / "ledger.db"))) as conn:
        yield conn


def _story(conn, story_id, title, issue=None):
    conn.execute(
        """INSERT INTO stories (story_id, title, role, gh_issue, readiness, status)
           VALUES (?, ?, 'dev', ?, 'ready', 'open')""",
        (story_id, title, issue),
    )
    conn.commit()


def _ready(conn, story_id, revision="rev-approved"):
    coordinator.record_readiness(
        conn, alias=story_id, approved_revision=revision, ready_revision=revision,
        role="dev", budget_grant="pilot",
    )


def _launch(conn, alias, owner, key, purpose="build"):
    admitted = coordinator.gate_dispatch(
        conn, alias=alias, owner_session=owner, request_key=key, role="dev",
        purpose=purpose, harness="grok", legacy_story=True,
    )
    assert admitted["admitted"] is True, admitted
    assert coordinator.record_launch_intent(conn, admitted["attempt_id"], admitted["token"], key)
    assert coordinator.start_worker(conn, admitted["attempt_id"], admitted["token"], key)
    return admitted


def test_visibility_two_sessions_one_host(ledger):
    first = register_session("claude", role="pm", session_id="sess-human", conn=ledger)
    second = register_session("grok", role="dev", session_id="sess-automation", conn=ledger)
    sessions = get_active_sessions(ledger)
    by_id = {row["session_id"]: row for row in sessions}
    assert first["session_id"] in by_id and second["session_id"] in by_id
    host = os.uname().nodename
    stored = {
        row[0]: row[1]
        for row in ledger.execute("SELECT session_id, hostname FROM session_registry")
    }
    assert stored["sess-human"] == host and stored["sess-automation"] == host
    assert by_id["sess-human"]["role"] == "pm"
    assert by_id["sess-automation"]["role"] == "dev"
    assert by_id["sess-human"]["expires_at"] > by_id["sess-human"]["heartbeat_at"]


def test_ownership_race_recovery_and_protected_effects(ledger):
    _story(ledger, "story-pilot", "Pilot build", "99001")
    _story(ledger, "story-other", "Independent")
    _story(ledger, "story-after", "After spawn")
    _story(ledger, "story-take", "Takeover")
    _story(ledger, "story-restore", "Restore")
    _ready(ledger, "story-pilot")
    assert coordinator._resolve_item(ledger, "story-pilot")
    ledger.commit()
    barrier = Barrier(2)
    results = []
    db_path = ledger.execute("PRAGMA database_list").fetchone()[2]

    def claim(alias, owner, key):
        try:
            barrier.wait(timeout=5)
            with closing(sqlite3.connect(db_path)) as conn:
                aliases = conn.execute("SELECT alias, work_item_id FROM work_item_aliases").fetchall()
                results.append({
                    "db": db_path,
                    "aliases": aliases,
                    "gate": coordinator.gate_dispatch(
                        conn, alias=alias, owner_session=owner, request_key=key, role="dev",
                        purpose="build", harness="grok", legacy_story=True,
                    ),
                })
        except Exception as exc:
            results.append({"admitted": False, "reason": "error", "detail": repr(exc)})

    threads = [
        Thread(target=claim, args=("story-pilot", "sweep", "sweep-key")),
        Thread(target=claim, args=("gh:#99001", "interactive", "interactive-key")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    admitted = [row["gate"] for row in results if row["gate"].get("admitted")]
    queued = [row["gate"] for row in results if not row["gate"].get("admitted")]
    assert len(admitted) == 1 and len(queued) == 1, results
    assert queued[0]["reason"] == "queued"
    winner = admitted[0]
    assert coordinator.record_launch_intent(
        ledger, winner["attempt_id"], winner["token"], winner["request_key"], branch="feat/pilot",
    )
    assert coordinator.start_worker(
        ledger, winner["attempt_id"], winner["token"], winner["request_key"],
    ) is True
    assert coordinator.start_worker(
        ledger, winner["attempt_id"], winner["token"], winner["request_key"],
    ) is False

    # Heartbeat loss lets a replacement proceed. The lost worker cannot write.
    ledger.execute(
        "UPDATE attempts SET heartbeat_at=?, expires_at=? WHERE attempt_id=?",
        ("2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z", winner["attempt_id"]),
    )
    ledger.commit()
    assert coordinator.check_protected_write(ledger, winner["attempt_id"], winner["token"]) is False
    replacement = _launch(ledger, "story-pilot", "replacement", "after-heartbeat")
    assert replacement["attempt_id"] != winner["attempt_id"]

    # Crash before spawn keeps the branch and abandons the intent.
    crashed = coordinator.gate_dispatch(
        ledger, alias="story-other", owner_session="s", request_key="crash-before",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert crashed["admitted"]
    assert coordinator.record_launch_intent(
        ledger, crashed["attempt_id"], crashed["token"], crashed["request_key"], branch="feat/kept",
    )
    ledger.execute(
        "UPDATE attempts SET expires_at=? WHERE attempt_id=?",
        ("2000-01-01T00:00:00Z", crashed["attempt_id"]),
    )
    ledger.commit()
    coordinator.recover(ledger)
    row = ledger.execute(
        "SELECT status, branch FROM attempts WHERE attempt_id=?", (crashed["attempt_id"],),
    ).fetchone()
    assert row == ("abandoned", "feat/kept")

    # Crash after spawn: the running token dies with the lease and cannot write.
    running = _launch(ledger, "story-after", "worker", "crash-after")
    ledger.execute(
        "UPDATE attempts SET expires_at=? WHERE attempt_id=?",
        ("2000-01-01T00:00:00Z", running["attempt_id"]),
    )
    ledger.commit()
    assert coordinator.check_protected_write(ledger, running["attempt_id"], running["token"]) is False

    # Stale token after takeover.
    current = _launch(ledger, "story-take", "owner", "take-key")
    taken = coordinator.takeover(ledger, current["attempt_id"], "new-owner")
    assert taken
    assert coordinator.start_worker(
        ledger, current["attempt_id"], current["token"], current["request_key"],
    ) is False
    assert coordinator.check_protected_write(ledger, current["attempt_id"], current["token"]) is False

    # Stale token after ledger restore, until reconciliation.
    restored = _launch(ledger, "story-restore", "owner", "restore-key")
    coordinator.new_incarnation(ledger)
    assert coordinator.token_valid(ledger, restored["token"]) is False
    blocked = coordinator.gate_dispatch(
        ledger, alias="story-restore", owner_session="later", request_key="after-restore",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert blocked["admitted"] is False and blocked["reason"] == "queued"
    assert coordinator.reconcile_uncertain(ledger) is True

    unauthorized = 0
    try:
        journal(
            ledger, current["attempt_id"], current["token"],
            Effect("repo#1", "merge", "abc", ("README.md",)),
            {"revision": "abc", "state": "OPEN"},
        )
    except Refused:
        unauthorized += 1
    assert unauthorized == 1


def test_planning_overlap_supersession_promotion_and_commission(ledger):
    ledger.row_factory = sqlite3.Row
    epic = "gh:#5821"
    planning_overlap.record_draft(
        ledger, epic=epic, draft_id="d1", revision="r1", source_role="architect", source_session="s1",
    )
    planning_overlap.record_draft(
        ledger, epic=epic, draft_id="d2", revision="r2", source_role="architect", source_session="s2",
    )
    visible = planning_overlap.list_drafts_for_epic(ledger, epic, caller_role="pm")
    assert {row["draft_id"] for row in visible} == {"d1", "d2"}
    assert {row["revision"] for row in visible} == {"r1", "r2"}
    planning_overlap.record_overlap(
        ledger, draft_id_1="d1", draft_id_2="d2", kind="explicit_link", reason="shared epic",
    )
    assert planning_overlap.list_active_overlap_alerts(ledger, epic)
    assert planning_overlap.can_read_draft(ledger, "d1", "stranger") is False
    assert planning_overlap.list_drafts_for_epic(ledger, epic, caller_role="stranger") == []
    planning_overlap.supersede_draft(ledger, draft_id="d1", superseding_draft_id="d2")
    assert planning_overlap.list_active_overlap_alerts(ledger, epic) == []
    kept = ledger.execute("SELECT status, superseded_by FROM plan_drafts WHERE draft_id='d1'").fetchone()
    assert kept["status"] == "superseded" and kept["superseded_by"] == "d2"
    stale = planning_overlap.promote(ledger, draft_id="d1", expected_head="missing")
    assert stale["promoted"] is False and stale["reason"] == "stale_head"
    before = planning_overlap.list_overlaps_for_epic(ledger, epic)
    planning_overlap.replay(ledger, epic)
    assert planning_overlap.list_overlaps_for_epic(ledger, epic) == before

    commission = planning_overlap.commission_design(ledger, epic=epic, architect_role="architect")
    approved = planning_overlap.approve_commission(ledger, commission["commission_id"], "rev-approved")
    assert approved["approved_revision"] == "rev-approved"
    _story(ledger, "story-linked", "Linked [gh:#5821]")
    coordinator.record_readiness(
        ledger, alias="story-linked", approved_revision=approved["approved_revision"],
        ready_revision=approved["approved_revision"], role="dev", budget_grant="pilot",
    )
    opened = coordinator.gate_dispatch(
        ledger, alias="story-linked", owner_session="tpm", request_key="linked",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert opened["admitted"] is True
    coordinator.record_readiness(
        ledger, alias="story-linked", approved_revision="rev-approved", ready_revision="other",
        role="dev", budget_grant="pilot",
    )
    stale_ready = coordinator.gate_dispatch(
        ledger, alias="story-linked", owner_session="tpm2", request_key="linked-stale",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert stale_ready["admitted"] is False


def test_ordering_observe_then_enforce_and_release_gates(ledger):
    _story(ledger, "story-first", "First")
    _story(ledger, "story-later", "Later")
    _story(ledger, "story-free", "Free")
    first = _launch(ledger, "story-first", "a", "ord-1")
    later = _launch(ledger, "story-later", "b", "ord-2")
    free = _launch(ledger, "story-free", "c", "ord-3")
    coordinator.reserve(ledger, first["attempt_id"], ["src/lib/"], mode="observe")
    coordinator.reserve(ledger, later["attempt_id"], ["src/lib/main.py"], mode="observe")
    observed = coordinator.check_write_paths(
        ledger, later["attempt_id"], ["src/lib/main.py"], mode="observe",
    )
    assert observed["allowed"] is True and observed["overlaps"]
    enforced = coordinator.check_write_paths(
        ledger, later["attempt_id"], ["src/lib/main.py"], mode="enforce",
    )
    assert enforced["allowed"] is False
    expansion = coordinator.compare_pr_paths(ledger, first["attempt_id"], ["docs/new.md"])
    assert expansion == ["docs/new.md"]
    assert coordinator.yield_attempt(ledger, later["attempt_id"], later["token"]) is True
    assert coordinator.overlaps(ledger, free["attempt_id"]) == []
    coordinator.release_reservations(ledger, first["attempt_id"], "verified_merge")
    ledger.execute("UPDATE stories SET priority=? WHERE story_id=?", (1, "story-free"))
    ledger.commit()

    now = datetime(2026, 12, 19, tzinfo=timezone.utc)
    digest = "a" * 64
    candidate = Candidate("1.2.3", "b" * 40, digest)
    comment = {
        "id": 1, "body": f"approve v1.2.3 {short_digest(candidate)}",
        "user": {"login": "reviewer", "type": "User"},
        "created_at": "2026-12-19T00:00:00Z", "updated_at": "2026-12-19T00:00:00Z",
    }
    approved = evaluate_approval(
        candidate, [comment], approvers=["reviewer"], requester="author",
        ttl_hours=24, now=now, claim=None, done=False,
    )
    assert isinstance(approved, ApprovalResult) and approved.approved is True
    changed = Candidate("1.2.3", "b" * 40, "c" * 64)
    invalidated = evaluate_approval(
        changed, [comment], approvers=["reviewer"], requester="author",
        ttl_hours=24, now=now, claim=None, done=False,
    )
    assert invalidated.approved is False
    from synlynk.pr_check import check_pr_roadmap_gate, check_pr_constitution_gate
    assert callable(check_pr_roadmap_gate) and callable(check_pr_constitution_gate)


def test_concurrent_wakes_admit_one_and_spawn_once(ledger, monkeypatch):
    _story(ledger, "story-wake", "Wake [gh:#5821]")
    _ready(ledger, "story-wake")
    spawned = []

    def fake_dispatch(*args, **kwargs):
        supplied = kwargs.get("admission")
        assert supplied and supplied["admitted"] is True
        spawned.append(supplied["attempt_id"])
        return {"status": "spawned", "passed": True}

    monkeypatch.setattr("synlynk.tpm_sweep.dispatch_agent", fake_dispatch)
    from synlynk.tpm_sweep import route_ready_story

    barrier = Barrier(2)
    outcomes = []
    db = ledger.execute("PRAGMA database_list").fetchone()[2]

    def wake(owner, key):
        barrier.wait(timeout=5)
        with closing(_get_db(db)) as conn:
            outcomes.append(route_ready_story(
                {"story_id": "story-wake", "title": "Wake [gh:#5821]", "role": "dev"},
                "grok", "implement", conn=conn, owner_session=owner, request_key=key,
            ))

    threads = [Thread(target=wake, args=("tpm-a", "wake-a")), Thread(target=wake, args=("tpm-b", "wake-b"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(row["admitted"] for row in outcomes) == [False, True]
    assert sum(1 for row in outcomes if row["queued"]) == 1
    assert spawned and len(spawned) == 1


def test_supplied_admission_is_not_admitted_again(ledger, monkeypatch):
    _story(ledger, "story-once", "Once")
    _ready(ledger, "story-once")
    admission = coordinator.gate_dispatch(
        ledger, alias="story-once", owner_session="tpm", request_key="once",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert admission["admitted"] is True

    def explode(*args, **kwargs):
        raise AssertionError("gate_dispatch must not run when admission is supplied")

    monkeypatch.setattr(coordinator, "gate_dispatch", explode)
    monkeypatch.setattr("synlynk.dispatch._dispatch_wip_preflight", lambda *a, **k: None)
    monkeypatch.setattr("synlynk.dispatch.subprocess.Popen", lambda *a, **k: (_ for _ in ()).throw(SystemExit("spawn")))
    from synlynk.dispatch import dispatch_agent

    with pytest.raises(SystemExit, match="spawn"):
        dispatch_agent(
            "grok", "implement the story", story_id="story-once", task_type="implement",
            skip_preflight=True, skip_permissions=True, admission=admission,
            db_conn=ledger, job_id="job-once",
        )
    count = ledger.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    assert count == 1


def test_workspace_template_leaves_epic_unset_and_observes(tmp_path, monkeypatch):
    from synlynk import _apply_workspace_defaults

    defaults = _apply_workspace_defaults({})
    assert "epic" not in defaults["coordination"]
    assert defaults["coordination"]["reservations"]["mode"] == "observe"
    assert defaults["coordination"]["overlap"]["mode"] == "observe"
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "workspace.json").write_text(
        '{"coordination": {"reservations": {"mode": "observe"}, "overlap": {"mode": "observe"}}}'
    )
    from synlynk import coordination_config
    assert coordination_config.get("reservations.mode") == "observe"
    assert coordination_config.get("overlap.mode") == "observe"


def test_approve_commission_before_commission_design_does_not_raise(ledger):
    """Regression for PR #6023 review finding 1: approve_commission must not
    depend on commission_design having already run in this database."""
    result = planning_overlap.approve_commission(ledger, "commission-never-created", "rev-x")
    assert result == {"approved": False, "commission_id": "commission-never-created"}


def test_route_ready_story_declines_pre_admission_for_review_task(ledger, monkeypatch):
    """Regression for PR #6023 review finding 2: a swept architect/review story
    must not be pre-admitted under purpose="build" — that bypasses the review
    admission gate (review assignment metadata, head/PR binding) inside
    dispatch_agent's own gate_dispatch call. route_ready_story must decline to
    pre-admit for task_type == "review" and let dispatch's own gate handle it.
    """
    _story(ledger, "story-review", "Review [gh:#5821]")
    captured = {}

    def fake_dispatch(*args, **kwargs):
        captured["admission"] = kwargs.get("admission")
        return {"status": "spawned", "passed": True}

    monkeypatch.setattr("synlynk.tpm_sweep.dispatch_agent", fake_dispatch)
    from synlynk.tpm_sweep import route_ready_story

    result = route_ready_story(
        {"story_id": "story-review", "title": "Review [gh:#5821]", "role": "architect"},
        "grok", "review", conn=ledger, owner_session="tpm", request_key="review-key",
    )
    assert "admission" in captured
    assert captured["admission"] is None
    assert result["spawned"] is True
    count = ledger.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    assert count == 0


def test_supplied_admission_abandoned_when_capability_gate_fails(ledger, monkeypatch):
    """Regression for PR #6023 review finding 3: a supplied admission must be
    released when dispatch_agent exits via the capability gate, before the
    verification block that would otherwise abandon it ever runs.
    """
    _story(ledger, "story-capgate", "Capgate")
    admission = coordinator.gate_dispatch(
        ledger, alias="story-capgate", owner_session="tpm", request_key="capgate",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert admission["admitted"] is True

    monkeypatch.setattr(
        "synlynk._dispatch_capability_preflight",
        lambda *a, **k: {"passed": False, "status": "blocked", "reason": "no capability"},
    )
    from synlynk.dispatch import dispatch_agent

    result = dispatch_agent(
        "grok", "implement the story", story_id="story-capgate", task_type="implement",
        skip_permissions=True, admission=admission, db_conn=ledger, job_id="job-capgate",
    )
    assert result.get("passed") is False
    row = ledger.execute(
        "SELECT status FROM attempts WHERE attempt_id=?", (admission["attempt_id"],)
    ).fetchone()
    assert row[0] == "abandoned"


def test_supplied_admission_abandoned_when_preflight_fails(ledger, monkeypatch):
    """Regression for PR #6023 review finding 3: a supplied admission must be
    released when preflight fails, since the admission block that would
    otherwise abandon it is skipped entirely when preflight did not pass.
    """
    _story(ledger, "story-preflight", "Preflight")
    admission = coordinator.gate_dispatch(
        ledger, alias="story-preflight", owner_session="tpm", request_key="preflight",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert admission["admitted"] is True

    monkeypatch.setattr(
        "synlynk._dispatch_capability_preflight",
        lambda *a, **k: {"passed": True, "status": "ok"},
    )
    monkeypatch.setattr(
        "synlynk._preflight_dispatch",
        lambda *a, **k: {"passed": False, "sentinel": "HARNESS_PREFLIGHT_FAIL", "reason": "blocked"},
    )
    from synlynk.dispatch import dispatch_agent

    with pytest.raises(RuntimeError):
        dispatch_agent(
            "grok", "implement the story", story_id="story-preflight", task_type="implement",
            skip_permissions=True, admission=admission, db_conn=ledger, job_id="job-preflight",
        )
    row = ledger.execute(
        "SELECT status FROM attempts WHERE attempt_id=?", (admission["attempt_id"],)
    ).fetchone()
    assert row[0] == "abandoned"


def test_stale_admission_releases_capacity_reservation(ledger, monkeypatch):
    """Regression for PR #6023 review finding 4: the stale_admission exit must
    release capacity_reservation_id the same way the adjacent not-admitted
    exit already does.
    """
    _story(ledger, "story-stale", "Stale")
    admission = coordinator.gate_dispatch(
        ledger, alias="story-stale", owner_session="tpm", request_key="stale",
        role="dev", purpose="build", harness="grok", legacy_story=True,
    )
    assert admission["admitted"] is True
    # Invalidate the admission so verify_admission fails inside dispatch_agent.
    coordinator.abandon_dispatch(ledger, admission["token"])

    monkeypatch.setattr("synlynk.dispatch._dispatch_wip_preflight", lambda *a, **k: None)
    from synlynk.dispatch import dispatch_agent

    result = dispatch_agent(
        "grok", "implement the story", story_id="story-stale", task_type="implement",
        skip_preflight=True, skip_permissions=True, admission=admission,
        db_conn=ledger, job_id="job-stale",
    )
    assert result.get("coordination_reason") == "stale_admission"
    open_reservations = ledger.execute(
        "SELECT COUNT(*) FROM harness_reservations WHERE job_id=? AND status='open'",
        ("job-stale",),
    ).fetchone()[0]
    assert open_reservations == 0
