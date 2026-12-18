import subprocess
from datetime import datetime, timezone

import pytest

from synlynk import review_fallback as rf


T0 = "2026-12-12T10:00:00Z"
T1 = "2026-12-12T10:05:00Z"
AUTHOR = "synlynk-synlynk-qa"
REVIEW = {
    "author": {"login": AUTHOR},
    "state": "APPROVED",
    "submittedAt": "2026-12-12T10:03:00Z",
    "commit": {"oid": "abc"},
}


@pytest.mark.parametrize(
    ("review", "overrides", "expected"),
    [
        (REVIEW, {}, "posted"),
        (REVIEW, {"head_oid": "old"}, "review_not_posted"),
        (REVIEW, {"head_oid": None}, "review_not_posted"),
        (REVIEW, {"started_at": "bad"}, "review_not_posted"),
        (REVIEW, {"expected_author": "other"}, "review_not_posted"),
        (dict(REVIEW, submittedAt="2026-12-12T11:00:00Z"), {}, "review_not_posted"),
        (REVIEW, {"completed_at": None, "next_attempt_started_at": T1}, "posted"),
        (REVIEW, {"next_attempt_started_at": REVIEW["submittedAt"]}, "review_not_posted"),
        (
            dict(REVIEW, submittedAt="2026-12-12T10:30:00Z"),
            {"completed_at": None, "next_attempt_started_at": T1},
            "review_not_posted",
        ),
        (
            dict(REVIEW, submittedAt="2026-12-12T10:30:00Z"),
            {
                "completed_at": None,
                "next_attempt_started_at": "bad",
                "now": datetime(2026, 12, 12, 10, 5, tzinfo=timezone.utc),
            },
            "review_not_posted",
        ),
    ],
)
def test_review_posted_for_attempt(review, overrides, expected):
    attempt = dict(head_oid="abc", expected_author=AUTHOR, started_at=T0, completed_at=T1)
    assert rf.review_posted_for_attempt([review], **(attempt | overrides)) == expected


@pytest.mark.parametrize(
    ("head", "statuses", "eligible", "expected"),
    [
        ("abc", [], [], ("escalate", "no_eligible")),
        ("abc", ["review_not_posted"], ["author", "h0", "other"], ("dispatch", "other")),
        ("abc", ["review_not_posted"] * 3, ["other"], ("escalate", "attempts_exhausted")),
        ("new", ["review_not_posted"] * 3, ["h0"], ("dispatch", "h0")),
        ("abc", ["quota"], ["h0", "other"], ("dispatch", "other")),
        ("abc", ["preflight_blocked"], ["h0"], ("dispatch", "h0")),
    ],
)
def test_next_attempt(monkeypatch, head, statuses, eligible, expected):
    monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {})
    state = {
        "head_oid": "abc",
        "attempts": [{"harness": f"h{i}", "status": status} for i, status in enumerate(statuses)],
    }
    assert rf.next_attempt(state, eligible=eligible, author_harness="author", head_oid=head) == expected


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    import sqlite3
    from synlynk.migrations.runner import run_pending_migrations

    path = tmp_path / "state.db"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 44")
    run_pending_migrations(conn)
    monkeypatch.setattr("synlynk._get_db", lambda: sqlite3.connect(path))
    yield conn
    conn.close()


def test_review_schema(ledger):
    columns = {row[1] for row in ledger.execute("PRAGMA table_info(review_attempts)")}
    assert {"pr_number", "head_oid", "job_id", "harness", "status", "reason",
            "started_at", "completed_at"} <= columns
    assert ledger.execute("PRAGMA user_version").fetchone()[0] >= 45


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_escalation_reports_only_actual_attempts(ledger, monkeypatch, count):
    calls = []
    monkeypatch.setattr(rf, "_gh", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {
        "flow_control": {"review": {"mode": "enforce", "exclusion_days": 2}}
    })
    outcomes = [
        {"job_id": f"job-{i}", "harness": f"harness-{i}", "status": "review_not_posted"}
        for i in range(count)
    ] + [{"job_id": "skipped", "harness": "quota-harness", "status": "quota"}]
    rf.escalate(12, outcomes, "no_eligible")
    assert calls[0] == ("pr", "edit", "12", "--add-label", "needs-human-review")
    comment = calls[1][-1]
    assert f"Attempts made: {count}" in comment
    assert "no_eligible" in comment
    assert comment.count("review_not_posted") == count
    assert "quota-harness" not in comment
    excluded_until, = ledger.execute(
        "SELECT excluded_until FROM review_sweep_exclusions WHERE pr_number=12"
    ).fetchone()
    assert 1.9 < (datetime.fromisoformat(excluded_until) - datetime.now(timezone.utc)).total_seconds() / 86400 <= 2


@pytest.mark.parametrize(
    ("mode", "available", "expected", "dispatches"),
    [
        ("observe", True, "review_not_posted", 0),
        ("enforce", True, "review_not_posted", 1),
        ("enforce", False, "review_check_unavailable", 0),
    ],
)
def test_terminal_review(ledger, monkeypatch, mode, available, expected, dispatches):
    events, calls = [], []
    monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {
        "flow_control": {"review": {"mode": mode}}
    })
    monkeypatch.setattr("synlynk.flow_control.record_event", lambda *args: events.append(args))
    monkeypatch.setattr(rf, "_pr", lambda number, **kwargs: {
        "headRefOid": "new", "state": "OPEN", "reviews": [REVIEW],
    } if available else None)
    monkeypatch.setattr(rf, "_eligible", lambda *args: {"other": "model"})
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *args, **kwargs: (
        calls.append((args, kwargs)) or {"pid": 100}
    ))
    ledger.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, completed_at TEXT, gh_write_author TEXT)"
    )
    ledger.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'completed', ?, ?)", (T1, AUTHOR))
    rf.record_attempt(ledger, 12, "old", "job-1", "first", started_at=T0)
    ledger.commit()

    rf.reconcile_attempts(ledger)
    rf.reconcile_attempts(ledger)

    assert ledger.execute("SELECT status FROM review_attempts").fetchone()[0] == expected
    assert [event[1] for event in events] == [expected]
    assert len(calls) == dispatches
    if available:
        assert events[0][2]["next_harness"] == "other"
    if calls:
        assert calls[0][1]["review_head"] == "new"


def test_api_error_is_distinct_from_empty_reviews(monkeypatch):
    def failed_request(*args):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(rf, "_gh", failed_request)
    assert rf._pr(12) is None
    monkeypatch.setattr(rf, "_gh", lambda *args: '{"headRefOid":"abc","state":"OPEN","reviews":[]}')
    assert rf._pr(12)["reviews"] == []


def test_next_dispatch_on_different_head_bounds_attribution(ledger, monkeypatch):
    monkeypatch.setattr(rf, "_pr", lambda number: {
        "headRefOid": "new", "state": "OPEN", "reviews": [REVIEW],
    })
    monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {})
    ledger.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, completed_at TEXT, gh_write_author TEXT)"
    )
    ledger.execute("INSERT INTO daemon_jobs VALUES ('first', 'completed', ?, ?)", (T1, AUTHOR))
    rf.record_attempt(ledger, 12, "abc", "first", "h1", started_at=T0)
    rf.record_attempt(ledger, 12, "new", "second", "h2", started_at="2026-12-12T10:02:00Z")
    ledger.commit()

    rf.reconcile_attempts(ledger)

    assert ledger.execute("SELECT status FROM review_attempts WHERE job_id='first'").fetchone() == (
        "review_not_posted",
    )


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_initial_empty_pool(ledger, monkeypatch, mode):
    from synlynk import dispatch

    monkeypatch.setattr(dispatch, "_eligible_harnesses_for_task_type", lambda task_type: ["sole"])
    monkeypatch.setattr(dispatch, "_filter_review_collision_harnesses", lambda *args, **kw: [])
    monkeypatch.setattr(rf, "dispatch_head", lambda number: "abc")
    monkeypatch.setattr(rf, "_eligible", lambda *args: {})
    monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {
        "flow_control": {"review": {"mode": mode}}
    })
    calls = []
    monkeypatch.setattr(rf, "_gh", lambda *args: calls.append(args))

    with pytest.raises(RuntimeError, match="No eligible review harness"):
        dispatch._resolve_dispatch_agent(
            "auto", "review", ledger, task="Review PR #12", requires_gh_write=True,
        )

    if mode == "enforce":
        assert len(calls) == 2
        assert "Attempts made: 0" in calls[-1][-1]
    else:
        assert calls == []


def test_quota_race_repicks_with_fresh_eligibility(ledger, monkeypatch):
    monkeypatch.setattr("synlynk.flow_control.mode", lambda item: "enforce")
    monkeypatch.setattr(rf, "dispatch_head", lambda number: "abc")
    pools = iter([{"one": "m1", "two": "m2"}, {"one": "m1", "three": "m3"}])
    monkeypatch.setattr(rf, "_eligible", lambda *args: next(pools))
    calls = []

    def dispatch(harness, task, **kwargs):
        calls.append(harness)
        if harness == "one":
            with ledger:
                rf.record_attempt(ledger, 12, "abc", "job-1", harness, started_at=T0, status="quota")
            return {"review_quota": True}
        return {"pid": 100}

    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", dispatch)
    rf.enforce_fallback(ledger, 12)

    assert calls == ["one", "three"]


def test_fallback_remains_pending_after_transient_preflight_block(ledger, monkeypatch):
    monkeypatch.setattr("synlynk.flow_control.mode", lambda item: "enforce")
    monkeypatch.setattr(rf, "_pr", lambda number, **kwargs: {
        "headRefOid": "abc", "state": "OPEN", "reviews": [],
    })
    monkeypatch.setattr(rf, "_eligible", lambda *args: {"next": "model"})
    results = iter([{"status": "blocked"}, {"pid": 100}])
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *args, **kwargs: next(results))
    ledger.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, completed_at TEXT, gh_write_author TEXT)"
    )
    ledger.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'timed_out', NULL, ?)", (AUTHOR,))
    rf.record_attempt(ledger, 12, "abc", "job-1", "first", started_at=T0)
    ledger.commit()

    rf.reconcile_attempts(ledger)
    assert ledger.execute("SELECT status, fallback_pending FROM review_attempts").fetchone() == (
        "review_not_posted", 1,
    )
    rf.reconcile_attempts(ledger)
    assert ledger.execute("SELECT fallback_pending FROM review_attempts").fetchone() == (0,)


def test_launch_lock_serializes_attempt_admission(ledger):
    with rf.review_lock(ledger, 12, "launch") as acquired:
        assert acquired
        with rf.review_lock(ledger, 12, "launch") as duplicate:
            assert not duplicate
        with rf.review_lock(ledger, 13, "launch") as other_pr:
            assert other_pr


def test_missing_main_database_path_uses_unlocked_path():
    class Connection:
        def execute(self, query):
            return []

    with rf.review_lock(Connection(), 12, "launch") as acquired:
        assert acquired


def test_missing_author_is_distinct_and_allows_another_attempt(ledger, monkeypatch):
    monkeypatch.setattr("synlynk.flow_control.mode", lambda item: "observe")
    monkeypatch.setattr(rf, "_pr", lambda number, **kwargs: {
        "headRefOid": "abc", "state": "OPEN", "reviews": [],
    })
    monkeypatch.setattr(rf, "_eligible", lambda *args: {"other": "model"})
    ledger.execute("CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, completed_at TEXT, gh_write_author TEXT)")
    ledger.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'completed', ?, NULL)", (T1,))
    rf.record_attempt(ledger, 12, "abc", "job-1", "first", started_at=T0)
    ledger.commit()
    rf.reconcile_attempts(ledger)
    assert ledger.execute("SELECT status FROM review_attempts").fetchone() == ("author_unrecorded",)
    assert rf._decision(ledger, 12, "abc")[:2] == ("dispatch", "other")


def test_dispatch_head_accepts_injected_runner():
    calls = []
    def runner(*args):
        calls.append(args)
        return '{"headRefOid":"abc","state":"OPEN"}'
    assert rf.dispatch_head(12, gh_runner=runner) == "abc"
    assert calls
