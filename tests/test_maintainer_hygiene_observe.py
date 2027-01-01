"""S6: MAINTAINER hygiene observe -- report-only fetch, stale-branch and
main-alignment findings written to the shared sweep run record.

Observe-only contract for v0.41.3: these checks read git state, never fetch,
never prune, never delete and never push. The tests below assert both the
findings themselves and the fact that no mutating git verb is ever invoked.
"""

import json
import os
import sqlite3

import pytest

from synlynk.cycle_sla import (
    SWEEP_OUTCOME_NO_CHANGE,
    ensure_sweep_runs_schema,
    latest_sweep_run,
)
from synlynk.maintainer_hygiene import (
    HYGIENE_CHECK_FETCH,
    HYGIENE_CHECK_MAIN_ALIGNMENT,
    HYGIENE_CHECK_STALE_BRANCH,
    HYGIENE_FETCH_NEVER,
    HYGIENE_FETCH_STALE,
    HYGIENE_MAIN_BEHIND,
    HYGIENE_MAIN_DIVERGED,
    HYGIENE_STALE_BRANCH_MERGED,
    HYGIENE_STALE_BRANCH_UNMERGED,
    MutatingGitCommand,
    check_fetch_currency,
    check_main_alignment,
    check_stale_branches,
    collect_hygiene_findings,
    run_hygiene_observe,
    run_read_only_git,
)

DAY = 86_400.0


@pytest.fixture()
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    ensure_sweep_runs_schema(connection)
    try:
        yield connection
    finally:
        connection.close()


class FakeGit:
    """Records every git invocation and replays canned output."""

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls: list = []

    def __call__(self, args, repo_root):  # noqa: ARG002 - signature parity
        key = tuple(args)
        self.calls.append(key)
        return self.responses.get(key, (1, ""))

    @property
    def verbs(self) -> list:
        return [call[0] for call in self.calls]


_FOR_EACH_REF = (
    "for-each-ref",
    "--format=%(refname:short)\t%(committerdate:unix)",
    "refs/heads",
)
_AHEAD_BEHIND = ("rev-list", "--left-right", "--count", "main...origin/main")
_GIT_DIR = ("rev-parse", "--git-common-dir")


def test_fetch_currency_flags_a_stale_fetch_head(tmp_path):
    fetch_head = tmp_path / "FETCH_HEAD"
    fetch_head.write_text("", encoding="utf-8")
    os.utime(fetch_head, (1_000_000.0 - 3 * DAY, 1_000_000.0 - 3 * DAY))
    git = FakeGit({_GIT_DIR: (0, str(tmp_path))})

    findings = check_fetch_currency(
        repo_root=".", max_age_hours=24, now=lambda: 1_000_000.0, runner=git
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding["check"] == HYGIENE_CHECK_FETCH
    assert finding["kind"] == HYGIENE_FETCH_STALE
    assert finding["age_hours"] == pytest.approx(72.0, abs=0.5)
    assert finding["action"] == "none"


def test_fetch_currency_is_quiet_when_the_fetch_is_recent(tmp_path):
    fetch_head = tmp_path / "FETCH_HEAD"
    fetch_head.write_text("", encoding="utf-8")
    os.utime(fetch_head, (1_000_000.0 - 600.0, 1_000_000.0 - 600.0))
    git = FakeGit({_GIT_DIR: (0, str(tmp_path))})

    assert check_fetch_currency(
        repo_root=".", max_age_hours=24, now=lambda: 1_000_000.0, runner=git
    ) == []


def test_fetch_currency_reports_a_checkout_that_never_fetched(tmp_path):
    git = FakeGit({_GIT_DIR: (0, str(tmp_path))})

    findings = check_fetch_currency(
        repo_root=".", max_age_hours=24, now=lambda: 1_000_000.0, runner=git
    )

    assert [f["kind"] for f in findings] == [HYGIENE_FETCH_NEVER]
    assert findings[0]["age_hours"] is None


def test_main_alignment_reports_behind_and_diverged_separately():
    behind = FakeGit({_AHEAD_BEHIND: (0, "0\t4")})
    diverged = FakeGit({_AHEAD_BEHIND: (0, "2\t4")})
    aligned = FakeGit({_AHEAD_BEHIND: (0, "0\t0")})

    behind_findings = check_main_alignment(repo_root=".", runner=behind)
    assert [f["kind"] for f in behind_findings] == [HYGIENE_MAIN_BEHIND]
    assert behind_findings[0]["check"] == HYGIENE_CHECK_MAIN_ALIGNMENT
    assert behind_findings[0]["behind"] == 4
    assert behind_findings[0]["ahead"] == 0
    assert behind_findings[0]["action"] == "none"

    diverged_findings = check_main_alignment(repo_root=".", runner=diverged)
    assert [f["kind"] for f in diverged_findings] == [HYGIENE_MAIN_DIVERGED]
    assert diverged_findings[0]["ahead"] == 2

    assert check_main_alignment(repo_root=".", runner=aligned) == []


def test_stale_branches_separate_merged_candidates_from_unmerged():
    now = 1_000_000.0
    listing = "\n".join(
        [
            "feat/old-merged\t%d" % int(now - 40 * DAY),
            "feat/old-unmerged\t%d" % int(now - 40 * DAY),
            "feat/fresh\t%d" % int(now - 1 * DAY),
            "main\t%d" % int(now - 90 * DAY),
        ]
    )
    git = FakeGit(
        {
            _FOR_EACH_REF: (0, listing),
            ("merge-base", "--is-ancestor", "feat/old-merged", "origin/main"): (0, ""),
            ("merge-base", "--is-ancestor", "feat/old-unmerged", "origin/main"): (1, ""),
        }
    )

    findings = check_stale_branches(
        repo_root=".", ttl_days=30, now=lambda: now, runner=git
    )

    by_branch = {f["branch"]: f for f in findings}
    assert set(by_branch) == {"feat/old-merged", "feat/old-unmerged"}
    assert by_branch["feat/old-merged"]["kind"] == HYGIENE_STALE_BRANCH_MERGED
    assert by_branch["feat/old-unmerged"]["kind"] == HYGIENE_STALE_BRANCH_UNMERGED
    assert by_branch["feat/old-merged"]["check"] == HYGIENE_CHECK_STALE_BRANCH
    # report-only: v0.41.3 never proposes a deletion
    assert {f["action"] for f in findings} == {"none"}


def test_hygiene_observe_refuses_to_run_a_mutating_git_command():
    def mutating(args, repo_root):  # noqa: ARG001 - never reached
        raise AssertionError("runner should not be invoked")

    for mutation in (
        ["fetch", "--all"],
        ["push", "origin", "main"],
        ["branch", "-D", "feat/x"],
        ["worktree", "remove", "wt"],
    ):
        with pytest.raises(MutatingGitCommand):
            run_read_only_git(mutation, repo_root=".", runner=mutating)


def test_collect_hygiene_findings_uses_only_read_only_verbs(tmp_path):
    git = FakeGit(
        {
            _GIT_DIR: (0, str(tmp_path)),
            _AHEAD_BEHIND: (0, "0\t3"),
            _FOR_EACH_REF: (0, ""),
        }
    )

    findings = collect_hygiene_findings(
        repo_root=".", now=lambda: 1_000_000.0, runner=git
    )

    kinds = {f["kind"] for f in findings}
    assert HYGIENE_MAIN_BEHIND in kinds
    assert HYGIENE_FETCH_NEVER in kinds
    assert set(git.verbs) <= {"rev-parse", "rev-list", "for-each-ref", "merge-base"}


def test_run_hygiene_observe_writes_findings_to_the_sweep_run_record(conn, tmp_path):
    git = FakeGit(
        {
            _GIT_DIR: (0, str(tmp_path)),
            _AHEAD_BEHIND: (0, "1\t2"),
            _FOR_EACH_REF: (0, ""),
        }
    )

    result = run_hygiene_observe(
        repo_root=".",
        conn=conn,
        cycle_id="cycle-hygiene-1",
        now=lambda: 1_000_000.0,
        runner=git,
        sentinel_path=str(tmp_path / "sentinel.md"),
    )

    assert result["mode"] == "observe"
    assert result["effect_count"] == 0
    assert result["recorded"] is True

    row = latest_sweep_run(conn, role="maintainer")
    assert row["cycle_id"] == "cycle-hygiene-1"
    # observe-only work is never an effect, so the cycle records no change
    assert row["outcome"] == SWEEP_OUTCOME_NO_CHANGE
    assert row["effect_count"] == 0
    recorded = json.loads(row["findings"])
    assert {f["kind"] for f in recorded} == {
        HYGIENE_FETCH_NEVER,
        HYGIENE_MAIN_DIVERGED,
    }
    assert {f["action"] for f in recorded} == {"none"}


def test_run_hygiene_observe_without_a_connection_still_returns_findings(tmp_path):
    git = FakeGit(
        {
            _GIT_DIR: (0, str(tmp_path)),
            _AHEAD_BEHIND: (0, "0\t0"),
            _FOR_EACH_REF: (0, ""),
        }
    )

    result = run_hygiene_observe(
        repo_root=".",
        conn=None,
        cycle_id="cycle-hygiene-2",
        now=lambda: 1_000_000.0,
        runner=git,
    )

    assert result["recorded"] is False
    assert [f["kind"] for f in result["findings"]] == [HYGIENE_FETCH_NEVER]


def test_wake_cycle_runs_hygiene_observe_and_keeps_its_findings(tmp_path):
    from unittest.mock import patch

    from synlynk.autonomy import AutonomyLevel
    from synlynk.maintainer import run_maintainer_wake_cycle

    observed = {
        "mode": "observe",
        "cycle_id": "cycle-wake",
        "findings": [{"check": HYGIENE_CHECK_FETCH, "kind": HYGIENE_FETCH_STALE, "action": "none"}],
        "finding_count": 1,
        "effect_count": 0,
        "recorded": True,
    }

    (tmp_path / ".git").mkdir()
    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L1_ADVISORY), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed": 0}), \
         patch("synlynk.maintainer.enforce_cycle_slas", return_value=[]), \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}), \
         patch("synlynk.maintainer.run_hygiene_observe", return_value=observed) as hygiene, \
         patch("synlynk.maintainer.run_hygiene_act", return_value={"deleted": 0}) as act:
        result = run_maintainer_wake_cycle(str(tmp_path))

    assert hygiene.called
    assert result["hygiene_observe"]["finding_count"] == 1
    assert result["hygiene_observe"]["effect_count"] == 0
    # the wake cycle hands hygiene the same cycle id it uses for everything else
    assert hygiene.call_args.kwargs["cycle_id"].startswith("cycle-")
    assert result["hygiene_act"]["deleted"] == 0
    assert act.call_args.kwargs["recorder"] is hygiene.call_args.kwargs["recorder"]
    assert act.call_args.kwargs["dry_run"] is True


def test_wake_cycle_fails_loudly_when_hygiene_observe_fails(tmp_path):
    from unittest.mock import patch

    from synlynk.autonomy import AutonomyLevel
    from synlynk.maintainer import run_maintainer_wake_cycle

    (tmp_path / ".git").mkdir()
    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L1_ADVISORY), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed": 0}), \
         patch("synlynk.maintainer.enforce_cycle_slas", return_value=[]), \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}), \
         patch("synlynk.maintainer.run_hygiene_observe", side_effect=RuntimeError("git unavailable")):
        with pytest.raises(RuntimeError, match="git unavailable"):
            run_maintainer_wake_cycle(str(tmp_path))


def test_run_hygiene_observe_records_a_failed_run_when_collection_raises(
    conn, tmp_path, monkeypatch
):
    import synlynk.maintainer_hygiene as mh

    def boom(*args, **kwargs):
        raise RuntimeError("git exploded")

    monkeypatch.setattr(mh, "collect_hygiene_findings", boom)
    sentinel = tmp_path / "sentinel.md"

    with pytest.raises(RuntimeError, match="git exploded"):
        run_hygiene_observe(
            repo_root=".",
            conn=conn,
            cycle_id="cycle-hygiene-fail",
            now=lambda: 1_000_000.0,
            sentinel_path=str(sentinel),
        )

    row = latest_sweep_run(conn, role="maintainer")
    assert row["cycle_id"] == "cycle-hygiene-fail"
    assert row["outcome"] != SWEEP_OUTCOME_NO_CHANGE
    assert "SWEEP_CYCLE_FAILED" in sentinel.read_text()


def _git_runner(for_each_ref_code=0, merge_base_code=0):
    def runner(args, repo_root):
        if args[0] == "for-each-ref":
            return for_each_ref_code, "old-branch\t1"
        if args[0] == "merge-base":
            return merge_base_code, ""
        return 0, ""

    return runner


def test_stale_branches_raise_when_for_each_ref_fails():
    import synlynk.maintainer_hygiene as mh

    with pytest.raises(mh.HygieneGitError):
        mh.check_stale_branches(".", now=lambda: 10_000_000.0, runner=_git_runner(for_each_ref_code=128))


def test_stale_branches_raise_on_fatal_merge_base_exit():
    import synlynk.maintainer_hygiene as mh

    with pytest.raises(mh.HygieneGitError):
        mh.check_stale_branches(".", now=lambda: 10_000_000.0, runner=_git_runner(merge_base_code=128))


def test_stale_branches_treat_merge_base_exit_1_as_unmerged():
    import synlynk.maintainer_hygiene as mh

    findings = mh.check_stale_branches(".", now=lambda: 10_000_000.0, runner=_git_runner(merge_base_code=1))
    assert len(findings) == 1 and findings[0]["merged"] is False


@pytest.mark.parametrize("verb", ["rev-parse", "rev-list"])
def test_run_hygiene_observe_records_failed_run_on_nonzero_git_exit(conn, tmp_path, verb):
    def runner(args, repo_root):
        return (128, "") if args[0] == verb else (0, "")

    sentinel = tmp_path / "sentinel.md"
    with pytest.raises(Exception, match="exited 128"):
        run_hygiene_observe(
            repo_root=".",
            conn=conn,
            cycle_id=f"cycle-{verb}",
            now=lambda: 1_000_000.0,
            sentinel_path=str(sentinel),
            runner=runner,
        )
    row = latest_sweep_run(conn, role="maintainer")
    assert row["cycle_id"] == f"cycle-{verb}"
    assert row["outcome"] != SWEEP_OUTCOME_NO_CHANGE
    assert "SWEEP_CYCLE_FAILED" in sentinel.read_text()
