"""Unit tests for the STATUS_ALREADY_DONE outcome (gh:#6168 fix 2).

A no-commit gh_write/review job that explicitly reports its work is already
merged must not be flattened into STATUS_FAILED_NOOP_DENIED, and must not be
treated as a failure by the sentinel noop-alert path.
"""

import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from synlynk.jobs import (
    FAILURE_LOOKING_JOB_STATUSES,
    STATUS_ALREADY_DONE,
    STATUS_FAILED_NOOP_DENIED,
    TERMINAL_JOB_STATUSES,
)
from synlynk.verify_effects import (
    already_done_marker_resolved,
    extract_already_done_marker,
    verify_job_effects,
)


def test_extract_already_done_marker_parses_ref():
    assert extract_already_done_marker("done. ALREADY_DONE: #123 thanks") == "#123"
    assert extract_already_done_marker("ALREADY_DONE: abc1234f\n") == "abc1234f"
    assert extract_already_done_marker("no marker here") is None
    assert extract_already_done_marker(None) is None


def test_marker_with_merged_pr_resolves_true():
    with patch(
        "synlynk.verify_effects._already_done_pr_is_merged",
        return_value=True,
    ) as mocked:
        assert already_done_marker_resolved("#42") is True
        mocked.assert_called_once_with("42")


def test_marker_with_unmerged_or_unknown_pr_resolves_false():
    with patch(
        "synlynk.verify_effects._already_done_pr_is_merged",
        return_value=False,
    ):
        assert already_done_marker_resolved("#42") is False


def test_marker_with_non_pr_non_sha_text_resolves_false():
    assert already_done_marker_resolved("some-branch-name") is False
    assert already_done_marker_resolved(None) is False


def test_gh_write_job_with_resolved_already_done_marker_is_already_done():
    log_text = "exit 0\nALREADY_DONE: #777\n"
    with patch("synlynk.verify_effects.gh_write_verified", return_value=False), \
         patch("synlynk.verify_effects.already_done_marker_resolved", return_value=True):
        result = verify_job_effects(
            task_class="gh_write",
            expected_gh_effect="merged",
            gh_verify_kwargs={
                "target": "pr:777",
                "expect_author": "qa",
                "log_text": log_text,
            },
        )
    assert result.status == STATUS_ALREADY_DONE
    assert result.status != STATUS_FAILED_NOOP_DENIED
    assert result.evidence.get("already_done_marker") == "#777"


def test_gh_write_job_with_unresolved_marker_keeps_failed_noop_denied():
    log_text = "exit 0\nALREADY_DONE: totally-unknown-ref\n"
    with patch("synlynk.verify_effects.gh_write_verified", return_value=False):
        result = verify_job_effects(
            task_class="gh_write",
            expected_gh_effect="merged",
            gh_verify_kwargs={
                "target": "pr:777",
                "expect_author": "qa",
                "log_text": log_text,
            },
        )
    assert result.status == STATUS_FAILED_NOOP_DENIED


def test_gh_write_job_with_no_marker_keeps_failed_noop_denied():
    log_text = "exit 0\nNo changes needed.\n"
    with patch("synlynk.verify_effects.gh_write_verified", return_value=False):
        result = verify_job_effects(
            task_class="gh_write",
            expected_gh_effect="merged",
            gh_verify_kwargs={
                "target": "pr:777",
                "expect_author": "qa",
                "log_text": log_text,
            },
        )
    assert result.status == STATUS_FAILED_NOOP_DENIED


def test_mutating_task_class_with_marker_is_unaffected():
    """ALREADY_DONE is a gh_write/review-only outcome. A mutating task class
    must never be reclassified by it, even with a marker that would resolve
    true, since the generic `if not gh_ok` path this guards is specific to
    the gh_write/review branch (gh:#6173 review finding)."""
    log_text = "exit 0\nALREADY_DONE: #777\n"
    with patch("synlynk.verify_effects.already_done_marker_resolved", return_value=True):
        result = verify_job_effects(
            task_class="mutating",
            gh_verify_kwargs={"log_text": log_text},
        )
    assert result.status != STATUS_ALREADY_DONE


def test_gh_write_job_with_commits_and_resolved_marker_keeps_failed_noop_denied():
    """A job that produced local commits is not a noop, even if its
    transcript happens to also contain a (resolvable) ALREADY_DONE marker --
    the commits are the real effect to verify, not the marker (gh:#6173
    review finding)."""
    log_text = "exit 0\nALREADY_DONE: #777\n"
    with patch("synlynk.verify_effects.gh_write_verified", return_value=False), \
         patch("synlynk.verify_effects.already_done_marker_resolved", return_value=True):
        result = verify_job_effects(
            task_class="gh_write",
            expected_gh_effect="merged",
            git_state={"commits_ahead": 1},
            gh_verify_kwargs={
                "target": "pr:777",
                "expect_author": "qa",
                "log_text": log_text,
            },
        )
    assert result.status == STATUS_FAILED_NOOP_DENIED
    assert result.status != STATUS_ALREADY_DONE


def test_already_done_is_terminal_but_not_failure_looking():
    assert STATUS_ALREADY_DONE in TERMINAL_JOB_STATUSES
    assert STATUS_ALREADY_DONE not in FAILURE_LOOKING_JOB_STATUSES


def test_already_done_does_not_write_noop_sentinel_alert(tmp_path, monkeypatch):
    """The TASK_NOOP_DENIED sentinel alert (jobs.py effect-contract path) must
    not fire for an already_done finding the way it does for the two noop
    statuses it was built for."""
    import hashlib
    import subprocess

    monkeypatch.chdir(tmp_path)

    repo = tmp_path / "worktree"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@synlynk.dev"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test Committer"], cwd=repo, check=True)
    (repo / "README.md").write_text("# init\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    base_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()

    task_text = "Merge PR already merged by a prior job"
    task_digest = hashlib.sha256(task_text.encode("utf-8")).hexdigest()

    job_id = "job-already-done-test"
    log_dir = tmp_path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{job_id}.log"
    exit_file = log_dir / f"{job_id}.log.exit"
    log_file.write_text(
        f"SYNLYNK_TASK_RECEIVED: {task_digest}\nALREADY_DONE: #777\n"
    )
    exit_file.write_text("0")

    job = {
        "id": job_id,
        "agent": "grok",
        "task": task_text,
        "status": "running",
        "pid": 99999998,
        "worktree_path": str(repo),
        "worktree_branch": "feat/already-done",
        "base_sha": base_sha,
        "log_file": str(log_file),
        "started_at": "2026-12-25T12:00:00",
        "ended_at": None,
        "exit_code": None,
        "requires_gh_write": True,
        "task_type": "gh_write",
        "gh_write_expect": "merged",
        "gh_write_target": "pr:777",
    }

    import synlynk

    synlynk._save_jobs([job])

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))
    with patch("synlynk.verify_effects.gh_write_verified", return_value=False), \
         patch("synlynk.verify_effects.already_done_marker_resolved", return_value=True):
        synlynk._reconcile_jobs()

    sentinel_file = tmp_path / ".synlynk" / "sentinel.md"
    if sentinel_file.exists():
        content = sentinel_file.read_text()
        assert "TASK_NOOP_DENIED" not in content

    reconciled = synlynk._load_jobs()
    assert reconciled[0]["status"] == STATUS_ALREADY_DONE
