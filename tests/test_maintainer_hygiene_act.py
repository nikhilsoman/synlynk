"""Exercise branch pruning in disposable Git repositories."""

import sqlite3
import subprocess

import pytest

from synlynk.cycle_sla import SweepRunRecorder, latest_sweep_run, sweep_cycle
from synlynk import maintainer_hygiene_act as act


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path / "repo"

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE
        ).strip()

    root.mkdir()
    git("init", "-b", "main")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "--allow-empty", "-m", "initial")
    tip = git("rev-parse", "HEAD")
    for branch in ("merged", "exact", "held", "open", "release/one", "unknown"):
        git("branch", branch)
    git("worktree", "add", str(tmp_path / "held"), "held")
    git("switch", "-c", "unmerged")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "--allow-empty", "-m", "diverged")
    git("switch", "main")
    monkeypatch.setattr(act, "_live_main", lambda root: tip)
    monkeypatch.setattr(act, "_origin_repository", lambda root: "test/repo")
    prs = [
        {"number": i, "state": "closed", "merged_at": "timestamp",
         "head": {"ref": name, "sha": "other", "repo": {"full_name": "test/repo"}}}
        for i, name in enumerate(("merged", "held", "open", "release/one", "unmerged"), 1)
    ]
    prs.extend([
        {"number": 6, "state": "open",
         "head": {"ref": "open", "sha": "other", "repo": {"full_name": "test/repo"}}},
        {"number": 7, "state": "closed", "merged_at": "timestamp",
         "head": {"ref": "fork-name", "sha": tip, "repo": None}},
    ])
    # Use a distinct reachable tip for the exact-head case.
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "--allow-empty", "-m", "next")
    exact_tip = git("rev-parse", "HEAD")
    git("branch", "-f", "exact", exact_tip)
    prs[-1]["head"]["sha"] = exact_tip
    monkeypatch.setattr(act, "_live_main", lambda root: exact_tip)
    monkeypatch.setattr(act, "_pull_requests", lambda root, repo: prs)
    return root, git


def test_supervised_exact_approval_and_audit(checkout, monkeypatch):
    root, git = checkout
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    def run(cycle, **kwargs):
        with sweep_cycle(conn, role="maintainer", cycle_id=cycle) as recorder:
            return act.run_hygiene_act(root, recorder=recorder, **kwargs)

    result = run("proposal", dry_run=False)
    proposal = result["proposal"]
    assert [item["branch"] for item in proposal["branches"]] == ["exact"]
    reasons = {event["branch"]: event["reason"] for event in result["events"]}
    assert reasons == {
        "exact": "approval_required", "held": "checked_out", "main": "protected",
        "merged": "no_merged_pr", "open": "open_pr", "release/one": "protected",
        "unknown": "no_merged_pr", "unmerged": "not_ancestor",
    }
    approval = {"approved": True, **proposal}
    assert act.prune_approval_matches(approval, proposal)
    assert not act.prune_approval_matches(
        {**approval, "branches": []}, proposal
    )
    assert run("dry", approval=approval)["deleted"] == 0
    command = act._command

    def verify_record_before_delete(root, *args):
        if args[:3] == ("git", "branch", "-D"):
            row = latest_sweep_run(conn, "maintainer")
            assert row["cycle_id"] == "approved"
            assert "recorded_before_delete" in row["findings"]
        return command(root, *args)

    monkeypatch.setattr(act, "_command", verify_record_before_delete)
    assert run("approved", dry_run=False, approval=approval)["deleted"] == 1
    assert latest_sweep_run(conn, "maintainer")["effect_count"] == 1
    assert "exact" not in git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
    assert run("replay", dry_run=False, approval=approval)["deleted"] == 0
    assert not (root / "docs/archive/pruned-branches").exists()


def test_name_only_merged_pr_is_refused(checkout):
    root, git = checkout
    result = act.run_hygiene_act(root, recorder=SweepRunRecorder("maintainer", "name-only"))
    assert any(
        event["branch"] == "merged" and event["reason"] == "no_merged_pr"
        for event in result["events"]
    )
    assert "merged" not in [item["branch"] for item in result["proposal"]["branches"]]
    assert git("rev-parse", "--verify", "refs/heads/merged")


def test_proposal_caps_deletions_and_audits_overflow(checkout, monkeypatch):
    root, git = checkout
    assert act.MAX_DELETIONS == 200
    monkeypatch.setattr(act, "MAX_DELETIONS", 1)
    git("branch", "overflow", "exact")
    recorder = SweepRunRecorder("maintainer", "cap")
    result = act.run_hygiene_act(root, recorder=recorder)
    assert [item["branch"] for item in result["proposal"]["branches"]] == ["exact"]
    assert any(
        event["branch"] == "overflow" and event["reason"] == "run_limit"
        for event in result["events"]
    )
    assert git("rev-parse", "--verify", "refs/heads/overflow")
