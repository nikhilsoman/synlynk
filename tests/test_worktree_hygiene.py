"""Tests for L1/L2/L3 tiered worktree hygiene, digest, and zero-loss quarantine."""

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from synlynk.autonomy import AutonomyLevel
from synlynk.worktree_hygiene import (
    BOOKKEEPING_NOISE_FILES,
    build_l1_needs_review_digest,
    quarantine_worktree,
    run_tiered_worktree_hygiene,
)


def _init_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True, capture_output=True)
    (repo / "README.md").write_text("base\n")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
    return repo


def _commit_with_date(wt: Path, message: str, iso_date: str | None = None) -> None:
    env = os.environ.copy()
    if iso_date:
        env["GIT_AUTHOR_DATE"] = iso_date
        env["GIT_COMMITTER_DATE"] = iso_date
    subprocess.run(["git", "-C", str(wt), "commit", "-m", message], check=True, capture_output=True, env=env)


def test_quarantine_worktree_creates_bundle_and_patch(tmp_path):
    repo = _init_repo(tmp_path)

    wt = tmp_path / "wt1"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-test", str(wt), "main"],
        check=True,
        capture_output=True,
    )
    (wt / "feature.py").write_text("print('hi')\n")
    subprocess.run(["git", "-C", str(wt), "add", "feature.py"], check=True, capture_output=True)
    _commit_with_date(wt, "feat")
    (wt / "feature.py").write_text("print('dirty')\n")
    (wt / "notes" / "draft.txt").parent.mkdir(parents=True, exist_ok=True)
    (wt / "notes" / "draft.txt").write_text("untracked wip\n")

    q_root = tmp_path / "quarantine"
    receipt = quarantine_worktree(str(repo), str(wt), "dispatch/codex/job-test", str(q_root))
    assert receipt["bundle_exists"] is True
    assert receipt["patch_bytes"] > 0
    assert Path(receipt["bundle_path"]).exists()
    assert Path(receipt["patch_path"]).exists()
    assert "notes/draft.txt" in receipt["untracked_files"]
    assert (Path(receipt["untracked_dir"]) / "notes" / "draft.txt").read_text() == "untracked wip\n"
    manifest = json.loads(Path(receipt["manifest_path"]).read_text())
    assert manifest["branch"] == "dispatch/codex/job-test"
    assert manifest["bundle_exists"] is True
    verify = subprocess.run(
        ["git", "-C", str(repo), "bundle", "verify", receipt["bundle_path"]],
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify.returncode == 0


def test_quarantine_worktree_handles_zero_commits_ahead_with_untracked_only(tmp_path):
    repo = _init_repo(tmp_path)
    wt = tmp_path / "wt_untracked"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/agy/job-untracked", str(wt), "main"],
        check=True,
        capture_output=True,
    )
    (wt / "scratch.txt").write_text("only untracked\n")

    q_root = tmp_path / "quarantine"
    receipt = quarantine_worktree(str(repo), str(wt), "dispatch/agy/job-untracked", str(q_root))
    assert receipt["bundle_exists"] is False
    assert receipt["patch_bytes"] == 0
    assert Path(receipt["patch_path"]).exists()
    assert "scratch.txt" in receipt["untracked_files"]
    assert (Path(receipt["untracked_dir"]) / "scratch.txt").read_text() == "only untracked\n"


def test_build_l1_needs_review_digest_summarizes_dirty_and_nested():
    digest = build_l1_needs_review_digest([
        {"branch": "dispatch/codex/job-1", "category": "dirty_noise", "nested_children": 2},
        {"branch": "dispatch/agy/job-2", "category": "unpushed_dispatch", "age_days": 9.5},
    ])
    assert "dispatch/codex/job-1" in digest
    assert "dirty_noise" in digest
    assert "dispatch/agy/job-2" in digest
    assert "unpushed_dispatch" in digest

    empty_digest = build_l1_needs_review_digest([])
    assert "0" in empty_digest or "no " in empty_digest.lower()


def test_l1_advisory_keeps_dirty_noise_and_stale_unmerged_in_digest(tmp_path):
    repo = _init_repo(tmp_path)

    # Clean merged worktree (SAFE)
    wt_safe = tmp_path / "wt_safe"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/clean-merged", str(wt_safe), "main"],
        check=True,
        capture_output=True,
    )

    # Merged worktree with bookkeeping noise only
    wt_noise = tmp_path / "wt_noise"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/dirty-noise", str(wt_noise), "main"],
        check=True,
        capture_output=True,
    )
    (wt_noise / "GEMINI.md").write_text("noise\n")

    # Stale unmerged worktree
    wt_stale = tmp_path / "wt_stale"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-stale", str(wt_stale), "main"],
        check=True,
        capture_output=True,
    )
    (wt_stale / "wip.py").write_text("wip = 1\n")
    subprocess.run(["git", "-C", str(wt_stale), "add", "wip.py"], check=True, capture_output=True)
    _commit_with_date(wt_stale, "old wip", iso_date="2020-01-01T00:00:00Z")

    res = run_tiered_worktree_hygiene(
        str(repo),
        autonomy_level=AutonomyLevel.L1_ADVISORY,
        stale_ttl_days=7,
        quarantine_root=str(tmp_path / "quarantine"),
    )

    assert not wt_safe.exists()
    assert wt_noise.exists()
    assert wt_stale.exists()
    assert res["removed_l2_noise"] == []
    assert res["quarantined"] == []
    assert "feat/dirty-noise" in res["digest"]
    assert "dispatch/codex/job-stale" in res["digest"]


def test_l2_gated_discards_bookkeeping_noise_on_merged_only(tmp_path):
    assert "GEMINI.md" in BOOKKEEPING_NOISE_FILES
    repo = _init_repo(tmp_path)

    # Merged worktree with bookkeeping noise (tracked + untracked archive costs)
    wt_noise = tmp_path / "wt_noise"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/noise-merged", str(wt_noise), "main"],
        check=True,
        capture_output=True,
    )
    (wt_noise / "GEMINI.md").write_text("noise\n")
    (wt_noise / "project-docs" / "archive").mkdir(parents=True, exist_ok=True)
    (wt_noise / "project-docs" / "archive" / "costs-2026-H1.md").write_text("costs\n")

    # Merged worktree with real code dirty change -> MUST NOT be discarded
    wt_code = tmp_path / "wt_code"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/code-dirty", str(wt_code), "main"],
        check=True,
        capture_output=True,
    )
    (wt_code / "GEMINI.md").write_text("noise\n")
    (wt_code / "app.py").write_text("real code\n")

    # Stale unmerged worktree -> MUST NOT be quarantined in L2
    wt_unmerged = tmp_path / "wt_unmerged"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-wip", str(wt_unmerged), "main"],
        check=True,
        capture_output=True,
    )
    (wt_unmerged / "wip.py").write_text("wip\n")
    subprocess.run(["git", "-C", str(wt_unmerged), "add", "wip.py"], check=True, capture_output=True)
    _commit_with_date(wt_unmerged, "old wip", iso_date="2020-01-01T00:00:00Z")

    res = run_tiered_worktree_hygiene(
        str(repo),
        autonomy_level=AutonomyLevel.L2_GATED,
        stale_ttl_days=7,
        quarantine_root=str(tmp_path / "quarantine"),
    )

    assert not wt_noise.exists()
    assert "feat/noise-merged" in res["removed_l2_noise"]
    assert wt_code.exists()
    assert wt_unmerged.exists()
    assert res["quarantined"] == []
    assert "feat/code-dirty" in res["digest"]
    assert "dispatch/codex/job-wip" in res["digest"]


def test_l3_autonomous_quarantines_stale_unmerged_and_preserves_fresh(tmp_path):
    repo = _init_repo(tmp_path)

    # Stale unmerged worktree (> 7 days old)
    wt_stale = tmp_path / "wt_stale"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-old", str(wt_stale), "main"],
        check=True,
        capture_output=True,
    )
    (wt_stale / "stale.py").write_text("stale = True\n")
    subprocess.run(["git", "-C", str(wt_stale), "add", "stale.py"], check=True, capture_output=True)
    _commit_with_date(wt_stale, "stale commit", iso_date="2020-01-01T00:00:00Z")
    (wt_stale / "stale.py").write_text("stale = 'dirty'\n")

    # Fresh unmerged worktree (today -> should be kept)
    wt_fresh = tmp_path / "wt_fresh"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-fresh", str(wt_fresh), "main"],
        check=True,
        capture_output=True,
    )
    (wt_fresh / "fresh.py").write_text("fresh = True\n")
    subprocess.run(["git", "-C", str(wt_fresh), "add", "fresh.py"], check=True, capture_output=True)
    _commit_with_date(wt_fresh, "fresh commit")

    q_root = tmp_path / "quarantine"
    res = run_tiered_worktree_hygiene(
        str(repo),
        autonomy_level=AutonomyLevel.L3_AUTONOMOUS,
        stale_ttl_days=7,
        quarantine_root=str(q_root),
    )

    assert not wt_stale.exists()
    assert wt_fresh.exists()
    assert len(res["quarantined"]) == 1
    q_receipt = res["quarantined"][0]
    assert q_receipt["branch"] == "dispatch/codex/job-old"
    assert q_receipt["bundle_exists"] is True
    assert Path(q_receipt["bundle_path"]).exists()
    assert Path(q_receipt["patch_path"]).exists()
    assert "dispatch/codex/job-fresh" in res["digest"]


def test_nested_worktree_blocker_behavior(tmp_path):
    repo = _init_repo(tmp_path)

    parent = tmp_path / "parent"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/parent", str(parent), "main"],
        check=True,
        capture_output=True,
    )
    child = parent / "worktrees" / "job-child"
    child.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-child", str(child), "main"],
        check=True,
        capture_output=True,
    )
    (child / "wip.py").write_text("fresh wip\n")

    res = run_tiered_worktree_hygiene(
        str(repo),
        autonomy_level=AutonomyLevel.L2_GATED,
        stale_ttl_days=7,
        quarantine_root=str(tmp_path / "quarantine"),
    )

    # Child is dirty code, so neither child nor parent can be removed
    assert child.exists()
    assert parent.exists()
    assert "feat/parent" in res["digest"]
    assert "nested_parent_blocker" in res["digest"]


def test_l3_quarantine_failure_preserves_worktree_zero_loss(tmp_path):
    repo = _init_repo(tmp_path)
    wt_stale = tmp_path / "wt_stale_err"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-err", str(wt_stale), "main"],
        check=True,
        capture_output=True,
    )
    (wt_stale / "wip.py").write_text("wip = 1\n")
    subprocess.run(["git", "-C", str(wt_stale), "add", "wip.py"], check=True, capture_output=True)
    _commit_with_date(wt_stale, "old", iso_date="2020-01-01T00:00:00Z")

    with patch("synlynk.worktree_hygiene.quarantine_worktree", side_effect=RuntimeError("bundle failed")):
        res = run_tiered_worktree_hygiene(
            str(repo),
            autonomy_level=AutonomyLevel.L3_AUTONOMOUS,
            stale_ttl_days=7,
            quarantine_root=str(tmp_path / "quarantine"),
        )

    assert wt_stale.exists()
    assert res["quarantined"] == []
    assert any(item["category"] == "quarantine_failed" for item in res["needs_review"])


def test_remove_worktree_and_branch_preserves_log_before_removal(tmp_path):
    """gh:#6168: a dispatch worktree's raw job log must be copied to the main
    workspace before the tiered-hygiene sweep force-removes the worktree."""
    from synlynk.worktree import WorktreeEntry
    from synlynk.worktree_hygiene import _remove_worktree_and_branch

    repo = _init_repo(tmp_path)
    wt = tmp_path / "wt_job"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-abc123", str(wt), "main"],
        check=True,
        capture_output=True,
    )
    log_dir = wt / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-abc123.log").write_text("hygiene raw log\n", encoding="utf-8")

    entry = WorktreeEntry(path=str(wt), branch="dispatch/codex/job-abc123")
    assert _remove_worktree_and_branch(str(repo), entry) is True
    assert not wt.exists()
    durable = repo / ".synlynk" / "logs" / "job-abc123.log"
    assert durable.exists()
    assert durable.read_text(encoding="utf-8") == "hygiene raw log\n"


def test_remove_worktree_and_branch_ignores_non_dispatch_branches(tmp_path):
    """A non-dispatch branch has no job id to resolve a log for -- no copy attempted, removal still works."""
    from synlynk.worktree import WorktreeEntry
    from synlynk.worktree_hygiene import _remove_worktree_and_branch

    repo = _init_repo(tmp_path)
    wt = tmp_path / "wt_feat"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", "feat/something", str(wt), "main"],
        check=True,
        capture_output=True,
    )

    entry = WorktreeEntry(path=str(wt), branch="feat/something")
    assert _remove_worktree_and_branch(str(repo), entry) is True
    assert not wt.exists()


def test_run_tiered_hygiene_defaults_autonomy_via_maintainer_lookup(tmp_path):
    repo = _init_repo(tmp_path)
    with patch("synlynk.worktree_hygiene.get_agent_autonomy_level", return_value=AutonomyLevel.L1_ADVISORY) as mock_lvl:
        res = run_tiered_worktree_hygiene(str(repo))
    mock_lvl.assert_called_once_with("maintainer")
    assert res["autonomy_level"] == "L1_ADVISORY"

