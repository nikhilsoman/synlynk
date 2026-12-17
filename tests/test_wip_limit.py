import json
import sqlite3
import subprocess

import pytest

from synlynk import flow_control
from synlynk.dispatch import _preflight_dispatch, dispatch_agent


REST_PR = {"user": {"login": "synlynk-synlynk-dev[bot]"}, "draft": False, "labels": []}


def test_counts_only_role_app_non_draft_unlabelled():
    from synlynk import wip_limit

    prs = [
        REST_PR,
        {**REST_PR, "draft": True},
        {**REST_PR, "user": {"login": "nikhilsoman"}},
        *[{**REST_PR, "labels": [{"name": label}]} for label in
          ("parked", "Held", "release", "keep-open")],
        {"author": {"login": "app/synlynk-synlynk-dev"}, "isDraft": False, "labels": []},
    ]
    assert wip_limit.count_open_dispatch_prs(prs) == 2


@pytest.mark.parametrize(("count", "task_type", "decision"), [
    (14, "implement", "allow"),
    (15, "implement", "defer"),
    (29, "implement", "defer"),
    (30, "implement", "refuse"),
    (99, "review", "allow"),
    (99, "fix", "allow"),
    (99, "docs", "allow"),
    (99, "merge", "allow"),
])
def test_decide(count, task_type, decision):
    from synlynk import wip_limit

    assert wip_limit.decide(count, task_type) == decision


@pytest.fixture
def clock(monkeypatch, tmp_path):
    from synlynk import wip_limit

    now = [10000]
    db_path = tmp_path / "state.db"
    monkeypatch.setattr(flow_control, "_get_db", lambda: sqlite3.connect(db_path))
    monkeypatch.setattr(flow_control, "_load_config", dict)
    monkeypatch.setattr(wip_limit, "_now", lambda: now[0])
    return now


def _write_count():
    from synlynk import wip_limit

    def gh(args, **kwargs):
        assert args == [
            "synlynk", "gh", "--role", "qa", "--", "api", "--paginate", "--slurp",
            "repos/nikhilsoman/synlynk/pulls?state=open&per_page=100",
        ]
        excluded = {**REST_PR, "draft": True}
        pages = [[excluded] * 100, [excluded] * 100, [REST_PR]]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(pages))

    assert wip_limit.current_count(gh_runner=gh) == 1


def test_counts_all_pages_and_reuses_fresh_cache(clock):
    from synlynk import wip_limit

    _write_count()
    clock[0] += 299

    def unexpected(*args, **kwargs):
        pytest.fail("Fresh cache should avoid GitHub")

    assert wip_limit.current_count(gh_runner=unexpected) == 1


@pytest.mark.parametrize(("age", "expected"), [(300, 1), (1799, 1), (1800, None)])
def test_failed_refresh_uses_cache_only_while_under_30_minutes(clock, age, expected):
    from synlynk import wip_limit

    _write_count()
    clock[0] += age
    attempts = []

    def unavailable(args, **kwargs):
        attempts.append(args)
        raise subprocess.TimeoutExpired(args, 20)

    assert wip_limit.current_count(gh_runner=unavailable) == expected
    assert len(attempts) == 1


def test_missing_cache_and_github_failure_warn_and_fail_open(clock, capsys):
    from synlynk import wip_limit

    assert wip_limit.current_count() is None
    assert "WIP" in capsys.readouterr().err


def test_count_still_works_when_database_is_unavailable(monkeypatch):
    from synlynk import wip_limit

    monkeypatch.setattr(flow_control, "_get_db", lambda: None)

    def gh(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps([[REST_PR]]))

    assert wip_limit.current_count(gh_runner=gh) == 1


@pytest.fixture
def preflight(monkeypatch, tmp_path):
    from synlynk import wip_limit

    db_path = tmp_path / "events.db"
    monkeypatch.setattr(flow_control, "_get_db", lambda: sqlite3.connect(db_path))
    monkeypatch.setattr("synlynk.policy_gates.gate_mode", lambda *_: "observe")

    def run(*, count=30, task_type="implement", override_wip=None,
            task="Build the feature", skip_preflight=False, **settings):
        monkeypatch.setattr(flow_control, "_load_config", lambda: {"flow_control": {"wip": settings}})

        def gh(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps([[REST_PR] * count]))

        monkeypatch.setattr(wip_limit, "_gh_runner", gh)
        if skip_preflight:
            monkeypatch.chdir(tmp_path)
            return dispatch_agent(
                "claude", task, task_type=task_type, override_wip=override_wip,
                skip_preflight=True, context_mode="none",
            )
        return _preflight_dispatch(
            "unknown", [], _task_hint=task, root=str(tmp_path),
            task_type=task_type, override_wip=override_wip,
        )

    def events():
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute("SELECT item, kind, detail FROM flow_control_events")
            return [(item, kind, json.loads(detail)) for item, kind, detail in rows]

    return run, events


def test_default_observe_preflight_records_would_refuse(preflight):
    run, events = preflight
    assert run()["passed"]
    assert events() == [("wip", "would_refuse", {"count": 30, "hard": 30, "task_type": "implement"})]


def test_untyped_implementation_with_tests_is_subject_to_preflight_limit(preflight):
    run, _ = preflight
    assert not run(task_type=None, task="Build the feature and add tests", mode="enforce")["passed"]


def test_skip_harness_preflight_still_enforces_wip_limit(preflight):
    run, _ = preflight

    with pytest.raises(RuntimeError, match="WIP limit reached"):
        run(mode="enforce", skip_preflight=True)


def test_enforce_preflight_refuses_at_configured_hard_limit(preflight):
    run, _ = preflight
    result = run(count=31, mode="enforce", hard=31)
    assert not result["passed"]
    assert result["sentinel"] == "PREFLIGHT_BLOCKED"
    assert "31 open" in result["reason"]
    assert "hard limit 31" in result["reason"]


@pytest.mark.parametrize(("count", "task_type"), [(29, "implement"), (40, "review")])
def test_preflight_allows_soft_limit_and_exempt_work(preflight, count, task_type):
    run, _ = preflight
    assert run(count=count, task_type=task_type, mode="enforce")["passed"]


def test_override_bypasses_hard_limit_and_is_audited(preflight):
    run, events = preflight
    assert run(mode="enforce", override_wip=" production recovery ")["passed"]
    assert events() == [("wip", "override", {"reason": "production recovery"})]


@pytest.mark.parametrize("reason", ["", "   "])
def test_preflight_refuses_empty_override_reason(preflight, reason):
    run, _ = preflight
    result = run(override_wip=reason)
    assert not result["passed"]
    assert "--override-wip requires a non-empty reason" in result["reason"]


def test_cli_threads_override_reason_to_dispatch(monkeypatch):
    import synlynk
    from synlynk import cli

    requests = []

    def dispatch(*args, override_wip, **kwargs):
        requests.append(override_wip)
        return {"id": "job-wip", "pid": 1234}

    monkeypatch.setattr(synlynk, "dispatch_agent", dispatch)
    monkeypatch.setattr(synlynk, "_reconcile_jobs", lambda: None)
    cli.main(["dispatch", "codex", "--task", "Build it", "--override-wip", "urgent fix"])
    assert requests == ["urgent fix"]
