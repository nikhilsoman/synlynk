"""Tests for the durable autonomy tick (GA autonomy ladder T8).

The tick used to live in a session-only cron that expired after seven days.
These tests pin the behaviour it must keep once it runs from the daemon's
wake cycle: opt-in, observe by default, role tokens only, gate-respecting,
cost-capped, idempotent across restarts, and auditable per cycle.

No network: every `gh` and `synlynk dispatch` call is routed through the
module's injected runners.
"""

import json
import sqlite3
import subprocess
from contextlib import closing

import pytest

from synlynk import daemon_tick


# --------------------------------------------------------------------------
# fakes
# --------------------------------------------------------------------------


class FakeRunner:
    """Record argv lists and replay canned CompletedProcess results."""

    def __init__(self, responses=None, default_stdout=""):
        self.calls = []
        self.responses = responses or {}
        self.default_stdout = default_stdout

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        for key, stdout in self.responses.items():
            if key in " ".join(str(a) for a in argv):
                return subprocess.CompletedProcess(argv, 0, stdout, "")
        return subprocess.CompletedProcess(argv, 0, self.default_stdout, "")

    def argv_strings(self):
        return [" ".join(str(a) for a in call) for call in self.calls]


def _pr(number=1, head="sha-1", merge_state="CLEAN", ci="SUCCESS",
        approved=True, draft=False, labels=None):
    return {
        "number": number,
        "headRefOid": head,
        "mergeStateStatus": merge_state,
        "ci": ci,
        "approved": approved,
        "isDraft": draft,
        "labels": list(labels or []),
    }


@pytest.fixture
def conn():
    from synlynk import _get_db

    with closing(_get_db()) as connection:
        # Name-indexed rows keep the ledger assertions readable; the module
        # itself selects columns explicitly and never relies on a row factory.
        connection.row_factory = sqlite3.Row
        daemon_tick._ensure_tick_schema(connection)
        yield connection


@pytest.fixture(autouse=True)
def _no_real_subprocess(monkeypatch):
    """Fail loudly if a test forgets to inject a runner."""

    def _boom(*args, **kwargs):  # pragma: no cover - guard
        raise AssertionError("daemon_tick attempted a real subprocess call")

    monkeypatch.setattr(daemon_tick, "_gh_runner", _boom)
    monkeypatch.setattr(daemon_tick, "_dispatch_runner", _boom)


# --------------------------------------------------------------------------
# config: opt-in, observe-first, fail closed
# --------------------------------------------------------------------------


def test_tick_is_disabled_by_default():
    assert daemon_tick.load_tick_config({})["enabled"] is False


def test_default_mode_is_observe():
    assert daemon_tick.load_tick_config({"daemon_tick": {"enabled": True}})["mode"] == "observe"


def test_act_mode_must_be_set_explicitly_in_config():
    cfg = daemon_tick.load_tick_config({"daemon_tick": {"enabled": True, "mode": "act"}})
    assert cfg["mode"] == "act"


def test_unknown_mode_falls_back_to_observe():
    cfg = daemon_tick.load_tick_config({"daemon_tick": {"enabled": True, "mode": "yolo"}})
    assert cfg["mode"] == "observe"


def test_config_keeps_default_cost_caps():
    cfg = daemon_tick.load_tick_config({"daemon_tick": {"enabled": True}})
    assert cfg["max_cost_per_job_usd"] == pytest.approx(3.0)
    assert cfg["max_cost_per_day_usd"] == pytest.approx(60.0)


# --------------------------------------------------------------------------
# classification (pure)
# --------------------------------------------------------------------------


def test_behind_pr_is_classified_for_update_branch():
    assert daemon_tick.classify_pr(_pr(merge_state="BEHIND")) == "update_branch"


def test_dirty_pr_is_classified_for_update_branch():
    assert daemon_tick.classify_pr(_pr(merge_state="DIRTY")) == "update_branch"


def test_update_branch_retries_stop_at_the_cap_and_escalate():
    pr = _pr(merge_state="BEHIND")
    assert daemon_tick.classify_pr(pr, update_cycles=2, max_update_cycles=2) == "escalate"


def test_pending_ci_waits_instead_of_reviewing():
    assert daemon_tick.classify_pr(_pr(ci="PENDING", approved=False)) == "wait_ci"


def test_failing_ci_is_reported_not_merged():
    assert daemon_tick.classify_pr(_pr(ci="FAILURE")) == "report_ci_failure"


def test_green_unapproved_pr_is_classified_for_review_dispatch():
    assert daemon_tick.classify_pr(_pr(approved=False)) == "dispatch_review"


def test_green_approved_clean_pr_is_classified_for_merge():
    assert daemon_tick.classify_pr(_pr()) == "merge"


def test_draft_pr_is_skipped():
    assert daemon_tick.classify_pr(_pr(draft=True)) == "skip"


def test_held_pr_is_skipped():
    assert daemon_tick.classify_pr(_pr(labels=["needs-user-review"])) == "skip"


# --------------------------------------------------------------------------
# observe mode
# --------------------------------------------------------------------------


def _run(conn, monkeypatch, prs, *, mode="observe", gh=None, dispatch=None,
         config=None, now=1_000_000.0):
    monkeypatch.setattr(daemon_tick, "list_open_prs", lambda **kw: prs)
    if gh is not None:
        monkeypatch.setattr(daemon_tick, "_gh_runner", gh)
    if dispatch is not None:
        monkeypatch.setattr(daemon_tick, "_dispatch_runner", dispatch)
    cfg = {"daemon_tick": {"enabled": True, "mode": mode, **(config or {})}}
    return daemon_tick.run_daemon_tick(conn=conn, config=cfg, now=now, repo="o/r")


def test_disabled_tick_does_nothing(conn, monkeypatch):
    monkeypatch.setattr(daemon_tick, "list_open_prs",
                        lambda **kw: pytest.fail("must not query GitHub when disabled"))
    result = daemon_tick.run_daemon_tick(conn=conn, config={}, now=1.0, repo="o/r")
    assert result["ran"] is False
    assert result["reason"] == "disabled"


def test_observe_mode_plans_a_merge_but_does_not_perform_it(conn, monkeypatch):
    gh = FakeRunner()
    result = _run(conn, monkeypatch, [_pr()], gh=gh)
    assert result["ran"] is True
    assert [p["action"] for p in result["planned"]] == ["merge"]
    assert result["applied"] == []
    assert gh.calls == []


def test_observe_mode_does_not_dispatch_reviews(conn, monkeypatch):
    dispatch = FakeRunner()
    result = _run(conn, monkeypatch, [_pr(approved=False)], dispatch=dispatch)
    assert [p["action"] for p in result["planned"]] == ["dispatch_review"]
    assert dispatch.calls == []


# --------------------------------------------------------------------------
# act mode
# --------------------------------------------------------------------------


def test_act_mode_never_merges_directly(conn, monkeypatch):
    """Merging stays with the qa/dev role flow; the tick only reports it."""
    gh = FakeRunner()
    result = _run(conn, monkeypatch, [_pr()], mode="act", gh=gh)
    assert [p["action"] for p in result["planned"]] == ["merge"]
    assert result["applied"] == []
    assert gh.calls == []


def test_act_mode_never_updates_a_behind_branch_directly(conn, monkeypatch):
    """Branch updates stay with the qa/dev role flow; the tick only reports it."""
    gh = FakeRunner()
    result = _run(conn, monkeypatch, [_pr(merge_state="BEHIND")], mode="act", gh=gh)
    assert [p["action"] for p in result["planned"]] == ["update_branch"]
    assert result["applied"] == []
    assert gh.calls == []


def test_act_mode_never_uses_host_github_auth_for_review_dispatch(conn, monkeypatch):
    captured = {}

    def runner(argv, **kwargs):
        captured["env"] = kwargs.get("env") or {}
        return subprocess.CompletedProcess(argv, 0, "", "")

    _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=runner)
    assert captured["env"].get("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH") == "0"


def test_act_mode_dispatches_a_cross_harness_review(conn, monkeypatch):
    dispatch = FakeRunner()
    result = _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch)
    assert [a["action"] for a in result["applied"]] == ["dispatch_review"]
    assert "dispatch" in " ".join(dispatch.argv_strings())


def test_review_dispatch_prompt_does_not_instruct_a_merge(conn, monkeypatch):
    dispatch = FakeRunner()
    _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch)
    task_text = " ".join(dispatch.argv_strings())
    assert "merge" not in task_text.lower()


# --------------------------------------------------------------------------
# cost caps
# --------------------------------------------------------------------------


def _log_cost(conn, usd, session_date):
    conn.execute(
        "INSERT INTO cost_entries (session_date, total_cost_usd, cost_source) VALUES (?, ?, ?)",
        (session_date, usd, "test"),
    )
    conn.commit()


def test_daily_spend_sums_only_todays_entries(conn):
    _log_cost(conn, 5.0, "2026-12-26")
    _log_cost(conn, 7.0, "2026-12-26")
    _log_cost(conn, 99.0, "2026-12-25")
    assert daemon_tick.daily_spend_usd(conn, today="2026-12-26") == pytest.approx(12.0)


def test_daily_cap_blocks_a_review_dispatch(conn, monkeypatch):
    _log_cost(conn, 61.0, daemon_tick._today(1_000_000.0))
    dispatch = FakeRunner()
    result = _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch)
    assert result["applied"] == []
    assert result["planned"][0]["blocked"] == "daily_cost_cap"
    assert dispatch.calls == []


def test_per_job_cap_blocks_a_review_dispatch(conn, monkeypatch):
    dispatch = FakeRunner()
    result = _run(
        conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch,
        config={"max_cost_per_job_usd": 0.01},
    )
    assert result["applied"] == []
    assert result["planned"][0]["blocked"] == "per_job_cost_cap"


def test_cost_cap_does_not_block_a_non_spending_action(conn, monkeypatch):
    """The cost cap only gates spending actions; merge/update_branch aren't one."""
    _log_cost(conn, 999.0, daemon_tick._today(1_000_000.0))
    result = _run(conn, monkeypatch, [_pr()], mode="act")
    assert result["planned"][0]["action"] == "merge"
    assert result["planned"][0]["blocked"] is None


def test_cost_unavailable_blocks_a_review_dispatch_instead_of_defaulting_to_zero(
    conn, monkeypatch
):
    def _boom(*args, **kwargs):
        raise daemon_tick.CostUnavailableError("cost_entries_effective missing")

    monkeypatch.setattr(daemon_tick, "daily_spend_usd", _boom)
    dispatch = FakeRunner()
    result = _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch)
    assert result["applied"] == []
    assert result["planned"][0]["blocked"] == "cost_unavailable"
    assert dispatch.calls == []


def test_daily_spend_usd_fails_closed_when_the_ledger_cannot_be_read():
    """A query failure must raise, never silently report zero spend."""
    raw = sqlite3.connect(":memory:")
    try:
        with pytest.raises(daemon_tick.CostUnavailableError):
            daemon_tick.daily_spend_usd(raw, today="2026-12-26")
    finally:
        raw.close()


def test_two_review_dispatches_in_one_cycle_share_the_daily_cap(conn, monkeypatch):
    """A second candidate must see the first one's committed spend this cycle."""
    dispatch = FakeRunner()
    result = _run(
        conn, monkeypatch,
        [_pr(number=1, approved=False, head="sha-1"),
         _pr(number=2, approved=False, head="sha-2")],
        mode="act", dispatch=dispatch,
        config={"max_cost_per_day_usd": 1.0, "review_cost_estimate_usd": 1.0},
    )
    assert [a["action"] for a in result["applied"]] == ["dispatch_review"]
    assert len(dispatch.calls) == 1
    assert [p["blocked"] for p in result["planned"]] == [None, "daily_cost_cap"]


# --------------------------------------------------------------------------
# idempotence across restarts
# --------------------------------------------------------------------------


def test_second_tick_inside_the_interval_is_skipped(conn, monkeypatch):
    _run(conn, monkeypatch, [_pr()], now=1_000_000.0)
    again = _run(conn, monkeypatch, [_pr()], now=1_000_060.0)
    assert again["ran"] is False
    assert again["reason"] == "interval"


def test_tick_runs_again_once_the_interval_elapses(conn, monkeypatch):
    _run(conn, monkeypatch, [_pr()], now=1_000_000.0)
    again = _run(conn, monkeypatch, [_pr()], now=1_000_000.0 + 1_000)
    assert again["ran"] is True


def test_the_same_review_dispatch_is_not_applied_twice_across_restarts(conn, monkeypatch):
    dispatch = FakeRunner()
    first = _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch,
                 now=1_000_000.0)
    assert [a["action"] for a in first["applied"]] == ["dispatch_review"]

    # A restart loses in-memory state; the ledger in state.db must not.
    second = _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=dispatch,
                  now=1_000_000.0 + 1_000)
    assert second["applied"] == []
    assert second["planned"][0]["blocked"] == "already_applied"
    assert len(dispatch.calls) == 1


def test_a_new_head_sha_is_actionable_again(conn, monkeypatch):
    dispatch = FakeRunner()
    _run(conn, monkeypatch, [_pr(approved=False, head="sha-1")], mode="act", dispatch=dispatch,
         now=1_000_000.0)
    second = _run(conn, monkeypatch, [_pr(approved=False, head="sha-2")], mode="act",
                  dispatch=dispatch, now=1_000_000.0 + 1_000)
    assert [a["action"] for a in second["applied"]] == ["dispatch_review"]


def test_update_branch_is_reported_every_cycle_since_the_tick_never_applies_it(
    conn, monkeypatch
):
    """Without the tick performing update-branch itself, the retry-cap counter
    it feeds (derived from *applied* history) never advances -- the retry
    cap lives in the qa/dev role flow now, not here."""
    for index in range(3):
        result = _run(conn, monkeypatch, [_pr(merge_state="BEHIND", head=f"sha-{index}")],
                       mode="act", now=1_000_000.0 + index * 1_000)
        assert [p["action"] for p in result["planned"]] == ["update_branch"]
        assert result["applied"] == []


# --------------------------------------------------------------------------
# auditable record per cycle
# --------------------------------------------------------------------------


def test_each_cycle_writes_one_sweep_run_record(conn, monkeypatch):
    from synlynk.cycle_sla import list_sweep_runs

    _run(conn, monkeypatch, [_pr()], now=1_000_000.0)
    rows = list_sweep_runs(conn, role=daemon_tick.TICK_ROLE)
    assert len(rows) == 1


def test_the_cycle_record_carries_the_planned_actions(conn, monkeypatch):
    from synlynk.cycle_sla import latest_sweep_run

    _run(conn, monkeypatch, [_pr(number=42)], now=1_000_000.0)
    row = latest_sweep_run(conn, role=daemon_tick.TICK_ROLE)
    findings = json.loads(row["findings"])
    assert findings[0]["pr"] == 42
    assert findings[0]["action"] == "merge"
    assert findings[0]["mode"] == "observe"


def test_observe_cycle_records_no_effects(conn, monkeypatch):
    from synlynk.cycle_sla import latest_sweep_run

    _run(conn, monkeypatch, [_pr()], now=1_000_000.0)
    assert latest_sweep_run(conn, role=daemon_tick.TICK_ROLE)["effect_count"] == 0


def test_act_cycle_records_its_effects(conn, monkeypatch):
    from synlynk.cycle_sla import latest_sweep_run

    _run(conn, monkeypatch, [_pr(approved=False)], mode="act", dispatch=FakeRunner(),
         now=1_000_000.0)
    assert latest_sweep_run(conn, role=daemon_tick.TICK_ROLE)["effect_count"] == 1


# --------------------------------------------------------------------------
# the daemon hook
# --------------------------------------------------------------------------


def test_wake_hook_swallows_failures(monkeypatch):
    def _raise(**kwargs):
        raise RuntimeError("state.db is locked")

    monkeypatch.setattr(daemon_tick, "run_daemon_tick", _raise)
    assert daemon_tick.tick_wake_hook()["ran"] is False


def test_maintainer_wake_cycle_invokes_the_tick_hook(monkeypatch):
    import synlynk.daemon as daemon_mod

    seen = {}

    def _hook(**kwargs):
        seen["called"] = True
        return {"ran": False}

    monkeypatch.setattr(daemon_tick, "tick_wake_hook", _hook)
    monkeypatch.setattr("synlynk.heal.cmd_heal", lambda **kw: None)
    monkeypatch.setattr("synlynk.tpm_sweep.run_tpm_wake_cycle", lambda: {})
    monkeypatch.setattr(daemon_mod, "log_telemetry_event", lambda payload: None)

    daemon_mod.SynlynkDaemon()._autonomous_tick()
    assert seen.get("called") is True
