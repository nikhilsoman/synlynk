import json
import os
import socket
import sqlite3
import subprocess
from pathlib import Path

import pytest

from synlynk.story_reconcile import (
    BranchObservation,
    CLASS_DELIVERED,
    CLASS_FAILED_OR_STRANDED,
    CLASS_LIVE,
    CLASS_UNKNOWN,
    ClaimEvidence,
    JobEvidence,
    PullRequestEvidence,
    StoryDecision,
    StoryEvidence,
    classify_story,
    collect_story_evidence,
)


@pytest.fixture(autouse=True)
def _block_outbound_network(monkeypatch):
    """Disable outbound networking at the test runner boundary."""

    def _deny_connect(self, *args, **kwargs):
        if getattr(self, "family", None) == getattr(socket, "AF_UNIX", object()):
            raise RuntimeError("Unexpected unix socket connect in offline test")
        raise RuntimeError("Outbound networking is disabled in offline tests")

    def _deny_create_connection(*args, **kwargs):
        raise RuntimeError("Outbound networking is disabled in offline tests")

    monkeypatch.setattr(socket, "create_connection", _deny_create_connection)
    monkeypatch.setattr(socket.socket, "connect", _deny_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _deny_connect)


def _make_evidence(**overrides) -> StoryEvidence:
    defaults = dict(
        story_id="story-100",
        story_exists=True,
        story_status="in_progress",
        readiness="in_progress",
        title="Implement reconciliation",
        gh_issue="100",
        repo_id="synlynk",
        target_repo="owner/repo",
        approved_criteria=("Collect evidence", "Add tests"),
        jobs=(),
        branches=(),
        claims=(),
        pull_requests=(),
        lookup_errors=(),
        github_lookup_failed=False,
        github_truncated=False,
        branch_history_missing=False,
        ambiguous_reasons=(),
    )
    defaults.update(overrides)
    return StoryEvidence(**defaults)


@pytest.mark.parametrize(
    ("case_name", "evidence", "want_class", "want_status", "want_review"),
    [
        (
            "full_scope_merged",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-1",
                        status="completed",
                        worktree_branch="dispatch/codex/job-1",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-1",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=42,
                        identifier="owner/repo#42",
                        state="MERGED",
                        head_ref="dispatch/codex/job-1",
                        head_sha="abc123",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=True,
                        scope_status="complete",
                        covered_criteria=("Add tests", "Collect evidence"),
                    ),
                ),
            ),
            CLASS_DELIVERED,
            "done",
            False,
        ),
        (
            "running_job",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-2",
                        status="running",
                        worktree_branch="dispatch/codex/job-2",
                        pid=12345,
                        pid_alive=True,
                        is_live=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-2",
                        local_exists=True,
                        commits_ahead=1,
                        recoverable_work=True,
                    ),
                ),
            ),
            CLASS_LIVE,
            None,
            False,
        ),
        (
            "active_claim",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-3",
                        status="failed",
                        worktree_branch="dispatch/codex/job-3",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                claims=(
                    ClaimEvidence(
                        claim_id="lease-3",
                        source="task_lease",
                        status="active",
                        leased_by="claude:host:999",
                        expires_at="2099-01-01T00:00:00Z",
                        is_live=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-3",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
            ),
            CLASS_LIVE,
            None,
            False,
        ),
        (
            "open_pr",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-4",
                        status="completed",
                        worktree_branch="dispatch/codex/job-4",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-4",
                        remote_exists=True,
                        remote_commits_ahead=2,
                        recoverable_work=True,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=44,
                        identifier="owner/repo#44",
                        state="OPEN",
                        head_ref="dispatch/codex/job-4",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=True,
                    ),
                ),
            ),
            CLASS_LIVE,
            None,
            False,
        ),
        (
            "confirmed_failed_or_abandoned",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-5",
                        status="failed",
                        worktree_branch="dispatch/codex/job-5",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-5",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                claims=(
                    ClaimEvidence(
                        claim_id="lease-5",
                        source="task_lease",
                        status="expired",
                        is_live=False,
                        is_abandoned=True,
                    ),
                ),
            ),
            CLASS_FAILED_OR_STRANDED,
            "ready",
            False,
        ),
        (
            "terminal_success_without_delivery_evidence",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-6",
                        status="completed",
                        worktree_branch="dispatch/codex/job-6",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-6",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "unrelated_branch",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-7",
                        status="completed",
                        worktree_branch="dispatch/codex/job-7",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-7",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=47,
                        identifier="owner/repo#47",
                        state="MERGED",
                        head_ref="feat/unrelated-branch",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=False,
                        scope_status="complete",
                        covered_criteria=("Add tests", "Collect evidence"),
                    ),
                ),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "reused_branch",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-7b",
                        status="completed",
                        worktree_branch="dispatch/codex/shared-branch",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/shared-branch",
                        attributable=False,
                        reused_by_stories=("story-100", "story-999"),
                        recoverable_work=False,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=48,
                        identifier="owner/repo#48",
                        state="MERGED",
                        head_ref="dispatch/codex/shared-branch",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=False,
                        scope_status="complete",
                    ),
                ),
                ambiguous_reasons=("reused_branch:dispatch/codex/shared-branch",),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "partial_scope",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-8",
                        status="completed",
                        worktree_branch="dispatch/codex/job-8",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-8",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=49,
                        identifier="owner/repo#49",
                        state="MERGED",
                        head_ref="dispatch/codex/job-8",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=True,
                        scope_status="partial",
                        covered_criteria=("Collect evidence",),
                        missing_criteria=("Add tests",),
                        unchecked_items=("Add tests",),
                    ),
                ),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "conflicting_scope",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-9",
                        status="completed",
                        worktree_branch="dispatch/codex/job-9",
                        is_terminal_success=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-9",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                pull_requests=(
                    PullRequestEvidence(
                        number=50,
                        identifier="owner/repo#50",
                        state="MERGED",
                        head_ref="dispatch/codex/job-9",
                        target_repo="owner/repo",
                        source_repo="owner/repo",
                        matches_target_repo=True,
                        matches_source_repo=True,
                        matches_attributable_branch=True,
                        scope_status="conflict",
                        conflict_reasons=("closes_different_issue:999",),
                    ),
                ),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "missing_branch_history",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-10",
                        status="failed",
                        worktree_branch="dispatch/codex/job-10",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-10",
                        recoverable_work=None,
                        history_missing=True,
                        error="missing_base_history",
                    ),
                ),
                branch_history_missing=True,
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "failed_github_lookup",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-11",
                        status="failed",
                        worktree_branch="dispatch/codex/job-11",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-11",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                github_lookup_failed=True,
                lookup_errors=("gh_pr_list_failed",),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "truncated_github_lookup",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-12",
                        status="failed",
                        worktree_branch="dispatch/codex/job-12",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                branches=(
                    BranchObservation(
                        branch="dispatch/codex/job-12",
                        local_exists=False,
                        remote_exists=False,
                        recoverable_work=False,
                    ),
                ),
                github_truncated=True,
                lookup_errors=("gh_pr_list_truncated",),
            ),
            CLASS_UNKNOWN,
            None,
            True,
        ),
        (
            "live_claim_retains_ambiguity",
            _make_evidence(
                jobs=(
                    JobEvidence(
                        job_id="job-13",
                        status="failed",
                        worktree_branch="dispatch/codex/job-13",
                        is_terminal_failure_or_abandoned=True,
                    ),
                ),
                claims=(
                    ClaimEvidence(
                        claim_id="lease-13",
                        source="task_lease",
                        status="active",
                        expires_at="2099-01-01T00:00:00Z",
                        is_live=True,
                    ),
                ),
                github_lookup_failed=True,
                lookup_errors=("gh_pr_list_failed",),
            ),
            CLASS_LIVE,
            None,
            True,
        ),
    ],
)
def test_classify_story_cases(case_name, evidence, want_class, want_status, want_review):
    decision = classify_story(evidence)
    assert isinstance(decision, StoryDecision), case_name
    assert decision.story_id == evidence.story_id, case_name
    assert decision.classification == want_class, case_name
    assert decision.proposed_status == want_status, case_name
    assert decision.needs_human_review is want_review, case_name
    assert decision.reason_code, case_name
    assert list(decision.job_ids) == sorted(decision.job_ids), case_name
    assert list(decision.branch_refs) == sorted(decision.branch_refs), case_name
    assert list(decision.pr_identifiers) == sorted(decision.pr_identifiers), case_name


def _init_reconcile_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE stories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id TEXT NOT NULL UNIQUE,
            title TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            readiness TEXT NOT NULL DEFAULT 'draft',
            gh_issue TEXT,
            goal_id TEXT,
            fingerprint TEXT,
            repo_id TEXT,
            superseded_by TEXT DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE backlog_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id TEXT UNIQUE,
            title TEXT NOT NULL,
            body TEXT,
            issue_number INTEGER,
            gh_issue TEXT,
            fingerprint TEXT UNIQUE,
            acceptance_criteria TEXT DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'promoted',
            story_id TEXT
        );
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY,
            agent TEXT NOT NULL,
            harness TEXT,
            role TEXT,
            task TEXT NOT NULL,
            story_id TEXT,
            status TEXT NOT NULL DEFAULT 'queued',
            pid INTEGER,
            enqueued_at TEXT,
            started_at TEXT,
            completed_at TEXT,
            exit_code INTEGER,
            log_path TEXT,
            worktree_path TEXT,
            worktree_branch TEXT,
            base_sha TEXT,
            purpose TEXT,
            gh_write_target TEXT,
            cross_branch_pr TEXT,
            lineage_root TEXT,
            superseded_by TEXT
        );
        CREATE TABLE task_leases (
            lease_id TEXT PRIMARY KEY,
            story_id TEXT NOT NULL,
            leased_by TEXT NOT NULL,
            pid INTEGER,
            harness TEXT,
            acquired_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            heartbeat_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        );
        """
    )
    conn.commit()
    return conn


def _init_local_git_repo(tmp_path: Path) -> tuple[Path, Path, str]:
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test User"], check=True, capture_output=True)
    (repo / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "branch", "-M", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", "main"], check=True, capture_output=True)
    base_sha = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    (repo / ".synlynk").mkdir()
    (repo / ".synlynk" / "config.json").write_text(
        json.dumps({"github_repo": "owner/repo"}), encoding="utf-8"
    )
    return repo, origin, base_sha


@pytest.mark.parametrize("verified", [True, False])
def test_collect_and_classify_full_scope_merged_from_db_and_git(tmp_path, monkeypatch, verified):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-full', 'Collect evidence', 'in_progress', 'in_progress', '101')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-1', 'Collect evidence', 101, ?, 'story-full')",
        (json.dumps(["Implement collector in `synlynk/story_reconcile.py`", "Add unit tests"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha, purpose) "
        "VALUES ('job-full', 'codex', 'Collect evidence', 'story-full', 'completed', 'dispatch/codex/job-full', ?, 'implementation')",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        payload = [
            {
                "number": 201,
                "state": "MERGED",
                "title": "Collect evidence",
                "body": (
                    "Closes #101\n- [x] Implement collector in `synlynk/story_reconcile.py`\n- [x] Add unit tests\n"
                    if verified else
                    "Closes #101\n- [x] Document that we did not implement Implement collector in `synlynk/story_reconcile.py`\n"
                    "- [x] Explain why we did not Add unit tests\n"
                ),
                "files": [{"path": "synlynk/story_reconcile.py"}] if verified else [{"path": "README.md"}],
                "covered_criteria": ["Add unit tests"] if verified else [],
                "url": "https://github.com/owner/repo/pull/201",
                "headRefName": "dispatch/codex/job-full",
                "headRefOid": "deadbeef",
                "headRepository": {"name": "repo"},
                "headRepositoryOwner": {"login": "owner"},
                "isCrossRepository": False,
                "baseRefName": "main",
                "mergedAt": "2027-01-02T01:00:00Z",
                "closingIssuesReferences": [{"number": 101}],
            }
        ]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    evidence = collect_story_evidence("story-full", conn=conn, repo_root=str(repo))
    decision = classify_story(evidence)
    conn.close()

    if not verified:
        assert decision.classification == CLASS_UNKNOWN
        assert decision.proposed_status is None
        return

    assert decision.classification == CLASS_DELIVERED
    assert decision.proposed_status == "done"
    assert decision.needs_human_review is False
    assert decision.job_ids == ("job-full",)
    assert decision.branch_refs == ("dispatch/codex/job-full",)
    assert decision.pr_numbers == (201,)
    assert decision.pr_identifiers == ("owner/repo#201",)


def test_collect_rejects_title_mention_or_branch_match_without_criteria_coverage(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-mention', 'Implement feature X', 'in_progress', 'in_progress', '102')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-2', 'Implement feature X', 102, ?, 'story-mention')",
        (json.dumps(["Verify edge case alpha", "Verify edge case beta"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-mention', 'codex', 'Implement feature X', 'story-mention', 'completed', 'dispatch/codex/job-mention', ?)",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        payload = [
            {
                "number": 202,
                "state": "MERGED",
                "title": "Implement feature X",
                "body": "Implements story-mention. Closes #102.",
                "url": "https://github.com/owner/repo/pull/202",
                "headRefName": "dispatch/codex/job-mention",
                "headRefOid": "cafebabe",
                "headRepository": {"name": "repo"},
                "headRepositoryOwner": {"login": "owner"},
                "isCrossRepository": False,
                "closingIssuesReferences": [{"number": 102}],
            }
        ]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    evidence = collect_story_evidence("story-mention", conn=conn, repo_root=str(repo))
    decision = classify_story(evidence)
    conn.close()

    assert decision.classification == CLASS_UNKNOWN
    assert decision.proposed_status is None
    assert decision.needs_human_review is True


def test_collect_rejects_fork_owned_and_reused_branches(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-fork', 'Fork test', 'in_progress', 'in_progress', '103')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-3', 'Fork test', 103, ?, 'story-fork')",
        (json.dumps(["Criterion A"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-fork', 'codex', 'Fork test', 'story-fork', 'completed', 'dispatch/codex/job-fork', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-reuse-a', 'Reuse A', 'in_progress', 'in_progress', '104')"
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-reuse-b', 'Reuse B', 'done', 'done', '105')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-4', 'Reuse A', 104, ?, 'story-reuse-a')",
        (json.dumps(["Criterion B"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-ra', 'codex', 'Reuse A', 'story-reuse-a', 'completed', 'dispatch/codex/shared', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-rb', 'codex', 'Reuse B', 'story-reuse-b', 'completed', 'dispatch/codex/shared', ?)",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-fork" in args:
            payload = [
                {
                    "number": 203,
                    "state": "MERGED",
                    "title": "Fork test",
                    "body": "- [x] Criterion A",
                    "url": "https://github.com/owner/repo/pull/203",
                    "headRefName": "dispatch/codex/job-fork",
                    "headRefOid": "111111",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "external-fork"},
                    "isCrossRepository": True,
                    "closingIssuesReferences": [{"number": 103}],
                }
            ]
        else:
            payload = [
                {
                    "number": 204,
                    "state": "MERGED",
                    "title": "Reuse A",
                    "body": "- [x] Criterion B",
                    "url": "https://github.com/owner/repo/pull/204",
                    "headRefName": "dispatch/codex/shared",
                    "headRefOid": "222222",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 104}],
                }
            ]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    fork_decision = classify_story(collect_story_evidence("story-fork", conn=conn, repo_root=str(repo)))
    reuse_decision = classify_story(collect_story_evidence("story-reuse-a", conn=conn, repo_root=str(repo)))
    conn.close()

    assert fork_decision.classification == CLASS_UNKNOWN
    assert fork_decision.proposed_status is None
    assert fork_decision.needs_human_review is True

    assert reuse_decision.classification == CLASS_UNKNOWN
    assert reuse_decision.proposed_status is None
    assert reuse_decision.needs_human_review is True


def test_collect_protects_recoverable_branch_work_from_requeue(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(repo), "checkout", "-b", "dispatch/codex/job-recov"],
        check=True, capture_output=True,
    )
    (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "feature.py"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "wip"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "main"], check=True, capture_output=True)

    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-recov', 'Recoverable work', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-recov', 'codex', 'Recoverable work', 'story-recov', 'failed', 'dispatch/codex/job-recov', ?)",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    evidence = collect_story_evidence("story-recov", conn=conn, repo_root=str(repo))
    decision = classify_story(evidence)
    conn.close()

    assert evidence.branches[0].recoverable_work is True
    assert decision.classification == CLASS_UNKNOWN
    assert decision.proposed_status is None
    assert decision.needs_human_review is True


@pytest.mark.parametrize("remote_available", [True, False])
def test_collect_confirmed_failed_with_dead_pid_and_clean_branch(tmp_path, monkeypatch, remote_available):
    repo, origin, base_sha = _init_local_git_repo(tmp_path)
    if not remote_available:
        origin.rename(tmp_path / "unavailable.git")
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-stranded', 'Stranded job', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, pid, worktree_branch, base_sha) "
        "VALUES ('job-dead', 'codex', 'Stranded job', 'story-stranded', 'running', 99999999, 'dispatch/codex/job-dead', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO task_leases (lease_id, story_id, leased_by, pid, expires_at, status) "
        "VALUES ('lease-old', 'story-stranded', 'codex:host:99999999', 99999999, '2020-01-01T00:00:00Z', 'active')"
    )
    conn.commit()

    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: False)
    monkeypatch.setattr(
        "synlynk.story_reconcile._gh_runner",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout="[]", stderr=""),
    )

    evidence = collect_story_evidence("story-stranded", conn=conn, repo_root=str(repo))
    decision = classify_story(evidence)
    conn.close()

    if not remote_available:
        assert evidence.branches[0].remote_exists is None
        assert evidence.branches[0].error == "remote_branch_unavailable"
        assert decision.classification == CLASS_UNKNOWN
        assert decision.proposed_status is None
        return

    assert decision.classification == CLASS_FAILED_OR_STRANDED
    assert decision.proposed_status == "ready"
    assert decision.needs_human_review is False


def test_collect_sorts_evidence_and_decisions_by_stable_identifiers(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-sorted', 'Sorted evidence', 'in_progress', 'in_progress', '109')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-9', 'Sorted evidence', 109, ?, 'story-sorted')",
        (json.dumps(["Criterion Z", "Criterion A"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-z', 'codex', 'Task', 'story-sorted', 'failed', 'dispatch/codex/job-z', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-a', 'codex', 'Task', 'story-sorted', 'completed', 'dispatch/codex/job-a', ?)",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-z" in args:
            payload = [
                {
                    "number": 302,
                    "state": "CLOSED",
                    "title": "Old attempt",
                    "body": "",
                    "url": "https://github.com/owner/repo/pull/302",
                    "headRefName": "dispatch/codex/job-z",
                    "headRefOid": "aaa",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                }
            ]
        else:
            payload = [
                {
                    "number": 301,
                    "state": "MERGED",
                    "title": "Sorted evidence",
                    "body": "Closes #109\n- [x] Criterion Z\n- [x] Criterion A",
                    "covered_criteria": ["Criterion Z", "Criterion A"],
                    "url": "https://github.com/owner/repo/pull/301",
                    "headRefName": "dispatch/codex/job-a",
                    "headRefOid": "bbb",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 109}],
                }
            ]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    evidence = collect_story_evidence("story-sorted", conn=conn, repo_root=str(repo))
    decision = classify_story(evidence)
    conn.close()

    assert [j.job_id for j in evidence.jobs] == ["job-a", "job-z"]
    assert [b.branch for b in evidence.branches] == ["dispatch/codex/job-a", "dispatch/codex/job-z"]
    assert [p.number for p in evidence.pull_requests] == [301, 302]
    assert evidence.approved_criteria == ("Criterion A", "Criterion Z")
    assert decision.classification == CLASS_DELIVERED
    assert decision.job_ids == ("job-a", "job-z")
    assert decision.branch_refs == ("dispatch/codex/job-a", "dispatch/codex/job-z")
    assert decision.pr_numbers == (301,)
    assert decision.pr_identifiers == ("owner/repo#301",)


def test_collect_partial_and_conflicting_scope_via_pr_body(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    for sid, issue, bid, branch in (
        ("story-part", "110", "item-110", "dispatch/codex/job-part"),
        ("story-conf", "111", "item-111", "dispatch/codex/job-conf"),
    ):
        conn.execute(
            "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
            "VALUES (?, ?, 'in_progress', 'in_progress', ?)",
            (sid, sid, issue),
        )
        conn.execute(
            "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (bid, sid, int(issue), json.dumps(["AC One", "AC Two"]), sid),
        )
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
            "VALUES (?, 'codex', 'Task', ?, 'completed', ?, ?)",
            (f"job-{sid}", sid, branch, base_sha),
        )
    conn.commit()

    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-part" in args:
            payload = [
                {
                    "number": 401,
                    "state": "MERGED",
                    "title": "Partial",
                    "body": "Closes #110\n- [x] AC One\n- [ ] AC Two\n",
                    "url": "https://github.com/owner/repo/pull/401",
                    "headRefName": "dispatch/codex/job-part",
                    "headRefOid": "123abc",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 110}],
                }
            ]
        else:
            payload = [
                {
                    "number": 402,
                    "state": "MERGED",
                    "title": "Conflict",
                    "body": "Closes #999\n- [x] AC One\n- [x] AC Two\n",
                    "url": "https://github.com/owner/repo/pull/402",
                    "headRefName": "dispatch/codex/job-conf",
                    "headRefOid": "456def",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 999}],
                }
            ]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    part_decision = classify_story(collect_story_evidence("story-part", conn=conn, repo_root=str(repo)))
    conf_decision = classify_story(collect_story_evidence("story-conf", conn=conn, repo_root=str(repo)))
    conn.close()

    assert part_decision.classification == CLASS_UNKNOWN
    assert part_decision.proposed_status is None
    assert part_decision.needs_human_review is True
    assert part_decision.reason_code == "partial_scope"

    assert conf_decision.classification == CLASS_UNKNOWN
    assert conf_decision.proposed_status is None
    assert conf_decision.needs_human_review is True
    assert conf_decision.reason_code == "conflicting_scope"


def test_collect_remote_branch_work_and_open_pr_protect_from_requeue(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(repo), "checkout", "-b", "dispatch/codex/job-remote"],
        check=True, capture_output=True,
    )
    (repo / "remote_wip.py").write_text("wip = True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "remote_wip.py"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "remote wip"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "push", "origin", "dispatch/codex/job-remote"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "branch", "-D", "dispatch/codex/job-remote"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "update-ref", "-d", "refs/remotes/origin/dispatch/codex/job-remote"],
        check=True, capture_output=True,
    )

    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-remote', 'Remote WIP', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-remote', 'codex', 'Remote WIP', 'story-remote', 'failed', 'dispatch/codex/job-remote', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-openpr', 'Open PR', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-openpr', 'codex', 'Open PR', 'story-openpr', 'failed', 'dispatch/codex/job-openpr', ?)",
        (base_sha,),
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-openpr" in args:
            payload = [
                {
                    "number": 501,
                    "state": "OPEN",
                    "title": "Open PR",
                    "body": "",
                    "url": "https://github.com/owner/repo/pull/501",
                    "headRefName": "dispatch/codex/job-openpr",
                    "headRefOid": "789abc",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                }
            ]
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(payload), stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    remote_evidence = collect_story_evidence("story-remote", conn=conn, repo_root=str(repo))
    remote_decision = classify_story(remote_evidence)
    open_decision = classify_story(collect_story_evidence("story-openpr", conn=conn, repo_root=str(repo)))
    conn.close()

    assert remote_evidence.branches[0].remote_exists is True
    assert remote_decision.classification == CLASS_UNKNOWN
    assert remote_decision.proposed_status is None
    assert remote_decision.reason_code == "recoverable_branch_work"

    assert open_decision.classification == CLASS_LIVE
    assert open_decision.proposed_status is None
    assert open_decision.reason_code == "open_pr"


def test_collect_github_failure_truncation_and_missing_history(tmp_path, monkeypatch):
    repo, _, base_sha = _init_local_git_repo(tmp_path)
    conn = _init_reconcile_db(repo / ".synlynk" / "state.db")
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-gh-fail', 'GH Fail', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-gh-fail', 'codex', 'GH Fail', 'story-gh-fail', 'failed', 'dispatch/codex/job-gh-fail', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-gh-trunc', 'GH Trunc', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-gh-trunc', 'codex', 'GH Trunc', 'story-gh-trunc', 'failed', 'dispatch/codex/job-gh-trunc', ?)",
        (base_sha,),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-missing-hist', 'Missing Hist', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, base_sha) "
        "VALUES ('job-missing-hist', 'codex', 'Missing Hist', 'story-missing-hist', 'failed', NULL, NULL)"
    )
    conn.commit()

    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-gh-fail" in args:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="network disabled")
        if "dispatch/codex/job-gh-trunc" in args:
            rows = [
                {
                    "number": i + 1,
                    "state": "CLOSED",
                    "title": f"Closed {i}",
                    "body": "",
                    "url": f"https://github.com/owner/repo/pull/{i + 1}",
                    "headRefName": "dispatch/codex/job-gh-trunc",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                }
                for i in range(50)
            ]
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(rows), stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", fake_gh)

    fail_dec = classify_story(collect_story_evidence("story-gh-fail", conn=conn, repo_root=str(repo)))
    trunc_dec = classify_story(collect_story_evidence("story-gh-trunc", conn=conn, repo_root=str(repo)))
    hist_dec = classify_story(collect_story_evidence("story-missing-hist", conn=conn, repo_root=str(repo)))
    conn.close()

    assert fail_dec.classification == CLASS_UNKNOWN
    assert fail_dec.proposed_status is None
    assert fail_dec.reason_code == "github_lookup_failed"

    assert trunc_dec.classification == CLASS_UNKNOWN
    assert trunc_dec.proposed_status is None
    assert trunc_dec.reason_code == "github_lookup_truncated"

    assert hist_dec.classification == CLASS_UNKNOWN
    assert hist_dec.proposed_status is None
    assert hist_dec.reason_code == "missing_branch_history"


def test_collect_story_evidence_default_db_entrypoint(project_dir, monkeypatch):
    import synlynk

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-default-db', 'Default DB', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, pid, enqueued_at, worktree_branch) "
        "VALUES ('job-run', 'codex', 'Default DB', 'story-default-db', 'running', ?, '2027-01-02T00:00:00Z', 'dispatch/codex/job-run')",
        (os.getpid(),),
    )
    conn.commit()
    conn.close()

    (project_dir / ".synlynk" / "config.json").write_text(
        json.dumps({"github_repo": "owner/repo"}), encoding="utf-8"
    )
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())
    monkeypatch.setattr(
        "synlynk.story_reconcile._gh_runner",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout="[]", stderr=""),
    )

    evidence = collect_story_evidence("story-default-db")
    decision = classify_story(evidence)

    assert decision.classification == CLASS_LIVE
    assert decision.proposed_status is None
    assert decision.reason_code == "running_job"


def _seed_full_reconcile_db(
    db_path: Path,
    repo_root: Path,
    base_sha: str,
    *,
    reverse_insert: bool = False,
):
    from synlynk import _get_db

    conn = _get_db(db_path=str(db_path))
    stories = [
        ("story-a-deliv", "Delivered story", "in_progress", "in_progress", "201", ["AC one", "AC two"]),
        ("story-b-live", "Live story", "in_progress", "in_progress", "202", ["AC live"]),
        ("story-c-strand", "Stranded story", "in_progress", "in_progress", "203", ["AC strand"]),
        ("story-d-unk", "Unknown story", "in_progress", "in_progress", "204", ["AC unk"]),
        ("story-e-ready", "Already ready", "ready", "ready", "205", ["AC skip"]),
    ]
    if reverse_insert:
        stories = list(reversed(stories))

    for sid, title, status, readiness, issue, criteria in stories:
        conn.execute(
            "INSERT INTO stories (story_id, title, status, readiness, gh_issue) VALUES (?, ?, ?, ?, ?)",
            (sid, title, status, readiness, issue),
        )
        conn.execute(
            "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (f"item-{sid}", title, int(issue), json.dumps(criteria), sid),
        )

    jobs = [
        ("job-a1", "codex", "Delivered", "story-a-deliv", "completed", None, "dispatch/codex/job-a1", "2027-01-02T00:00:00Z"),
        ("job-b1", "codex", "Live", "story-b-live", "running", os.getpid(), "dispatch/codex/job-b1", "2027-01-02T00:00:00Z"),
        ("job-c1", "codex", "Stranded", "story-c-strand", "failed", None, "dispatch/codex/job-c1", "2027-01-02T00:00:00Z"),
        ("job-d1", "codex", "Unknown", "story-d-unk", "completed", None, "dispatch/codex/job-d1", "2027-01-02T00:00:00Z"),
    ]
    if reverse_insert:
        jobs = list(reversed(jobs))
    for jid, agent, task, sid, jstatus, pid, branch, enqueued in jobs:
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, pid, worktree_branch, enqueued_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (jid, agent, task, sid, jstatus, pid, branch, enqueued),
        )

    # Expired lease on stranded story should be cleaned up on transition, not treated as live.
    conn.execute(
        "INSERT INTO task_leases (lease_id, story_id, leased_by, pid, expires_at, status) "
        "VALUES ('lease-c-old', 'story-c-strand', 'codex:host:99999', 99999, '2020-01-01T00:00:00Z', 'active')"
    )
    conn.commit()
    conn.close()


def _make_standard_gh_fake(*, reverse_prs: bool = False):
    def fake_gh(args, **kwargs):
        if "dispatch/codex/job-a1" in args:
            prs = [
                {
                    "number": 901,
                    "state": "MERGED",
                    "title": "Delivered story",
                    "body": "Closes #201\n- [x] AC one\n- [x] AC two",
                    "covered_criteria": ["AC one", "AC two"],
                    "url": "https://github.com/owner/repo/pull/901",
                    "headRefName": "dispatch/codex/job-a1",
                    "headRefOid": "sha901",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 201}],
                },
                {
                    "number": 900,
                    "state": "CLOSED",
                    "title": "Earlier closed attempt",
                    "body": "",
                    "url": "https://github.com/owner/repo/pull/900",
                    "headRefName": "dispatch/codex/job-a1",
                    "headRefOid": "sha900",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                },
            ]
            if reverse_prs:
                prs = list(reversed(prs))
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(prs), stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")

    return fake_gh


def test_reconcile_stories_counts_zero_buckets_and_no_writes_by_default(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.story_reconcile import ReconcileReport, format_reconcile_report, reconcile_stories

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)

    conn = _get_db(db_path=str(db_path))
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-only-deliv', 'Delivered only', 'in_progress', 'in_progress', '301')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-301', 'Delivered only', 301, ?, 'story-only-deliv')",
        (json.dumps(["AC A"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, enqueued_at) "
        "VALUES ('job-301', 'codex', 'Delivered only', 'story-only-deliv', 'completed', 'dispatch/codex/job-301', '2027-01-02T00:00:00Z')",
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "synlynk.story_reconcile._gh_runner",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args,
            0,
            stdout=json.dumps([
                {
                    "number": 301,
                    "state": "MERGED",
                    "title": "Delivered only",
                    "body": "Closes #301",
                    "covered_criteria": ["AC A"],
                    "url": "https://github.com/owner/repo/pull/301",
                    "headRefName": "dispatch/codex/job-301",
                    "headRefOid": "sha301",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 301}],
                }
            ]),
            stderr="",
        ),
    )

    report = reconcile_stories()
    assert isinstance(report, ReconcileReport)
    assert report.apply is False
    assert report.scanned == 1
    assert report.counts == {
        CLASS_DELIVERED: 1,
        CLASS_LIVE: 0,
        CLASS_FAILED_OR_STRANDED: 0,
        CLASS_UNKNOWN: 0,
    }
    assert len(report.proposals) == 1
    assert report.proposals[0].story_id == "story-only-deliv"
    assert report.proposals[0].proposed_status == "done"
    assert report.applied == ()
    assert report.skipped == ()
    assert report.failed == ()

    rendered = format_reconcile_report(report)
    assert "delivered: 1" in rendered
    assert "live: 0" in rendered
    assert "failed_or_stranded: 0" in rendered
    assert "unknown: 0" in rendered
    assert "story-only-deliv" in rendered

    check_conn = _get_db(db_path=str(db_path))
    status_row = check_conn.execute(
        "SELECT status, readiness FROM stories WHERE story_id='story-only-deliv'"
    ).fetchone()
    events_count = check_conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    sweep_count = check_conn.execute("SELECT COUNT(*) FROM sweep_runs").fetchone()[0]
    check_conn.close()

    assert status_row == ("in_progress", "in_progress")
    assert events_count == 0
    assert sweep_count == 0


def test_reconcile_stories_stable_output_under_reordered_input(tmp_path, monkeypatch):
    from synlynk.story_reconcile import format_reconcile_report, reconcile_stories

    repo1, _, base1 = _init_local_git_repo(tmp_path / "run1")
    db1 = repo1 / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db1, repo1, base1, reverse_insert=False)

    repo2, _, base2 = _init_local_git_repo(tmp_path / "run2")
    db2 = repo2 / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db2, repo2, base2, reverse_insert=True)

    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db1))
    monkeypatch.chdir(repo1)
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake(reverse_prs=False))
    report1 = reconcile_stories()
    text1 = format_reconcile_report(report1)

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db2))
    monkeypatch.chdir(repo2)
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake(reverse_prs=True))
    report2 = reconcile_stories()
    text2 = format_reconcile_report(report2)

    assert report1.counts == {
        CLASS_DELIVERED: 1,
        CLASS_LIVE: 1,
        CLASS_FAILED_OR_STRANDED: 1,
        CLASS_UNKNOWN: 1,
    }
    assert report1.counts == report2.counts
    assert report1.decisions == report2.decisions
    assert report1.proposals == report2.proposals
    assert report1.human_review == report2.human_review
    assert text1 == text2
    assert "terminal_success_without_delivery" in text1


def test_reconcile_stories_apply_transitions_and_ledger_events(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.cycle_sla import latest_sweep_run
    from synlynk.story_reconcile import reconcile_stories

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db_path, repo, base_sha)

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake())

    report = reconcile_stories(apply=True)

    assert [m.story_id for m in report.applied] == ["story-a-deliv", "story-c-strand"]
    assert report.applied[0].previous_status == "in_progress"
    assert report.applied[0].proposed_status == "done"
    assert report.applied[0].pr_numbers == (901,)
    assert report.applied[0].pr_identifiers == ("owner/repo#901",)
    assert report.applied[1].previous_status == "in_progress"
    assert report.applied[1].proposed_status == "ready"
    assert report.skipped == ()
    assert report.failed == ()

    conn = _get_db(db_path=str(db_path))
    conn.row_factory = sqlite3.Row
    statuses = dict(conn.execute("SELECT story_id, status FROM stories").fetchall())
    assert statuses["story-a-deliv"] == "done"
    assert statuses["story-b-live"] == "in_progress"
    assert statuses["story-c-strand"] == "ready"
    assert statuses["story-d-unk"] == "in_progress"
    assert statuses["story-e-ready"] == "ready"

    lease_status = conn.execute(
        "SELECT status FROM task_leases WHERE lease_id='lease-c-old'"
    ).fetchone()[0]
    assert lease_status == "released"

    sweep_row = latest_sweep_run(conn, role="tpm")
    assert sweep_row is not None
    assert sweep_row["outcome"] == "completed"
    assert sweep_row["effect_count"] == 2
    findings = json.loads(sweep_row["findings"])
    applied_findings = [f for f in findings if f.get("outcome") == "applied"]
    assert len(applied_findings) == 2
    done_finding = next(f for f in applied_findings if f["story_id"] == "story-a-deliv")
    assert done_finding["previous_status"] == "in_progress"
    assert done_finding["proposed_status"] == "done"
    assert done_finding["pr_numbers"] == [901]
    assert done_finding["job_ids"] == ["job-a1"]
    assert done_finding["branch_refs"] == ["dispatch/codex/job-a1"]
    assert done_finding["transition_key"] == report.applied[0].transition_key

    event_rows = conn.execute(
        "SELECT event_type, payload_json FROM events ORDER BY id ASC"
    ).fetchall()
    conn.close()

    done_events = [json.loads(p) for t, p in event_rows if t == "story_done"]
    reconcile_events = [json.loads(p) for t, p in event_rows if t == "story_reconciled"]
    assert len(done_events) == 1
    assert done_events[0]["story_id"] == "story-a-deliv"
    assert done_events[0]["pr_number"] == 901
    assert len(reconcile_events) == 2


def test_reconcile_stories_aborts_when_transition_or_audit_fails(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.cycle_sla import SweepRunRecorder
    from synlynk.story_reconcile import reconcile_stories

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db_path, repo, base_sha)

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake())

    # 1) Unpersisted recorder (checkpoint raises RuntimeError) -> audit path unavailable
    unpersisted = SweepRunRecorder(role="tpm", cycle_id="no-checkpoint")
    report_no_audit = reconcile_stories(apply=True, recorder=unpersisted)
    assert report_no_audit.applied == ()
    assert len(report_no_audit.failed) == 2
    assert all(m.reason == "audit_unavailable" for m in report_no_audit.failed)

    conn = _get_db(db_path=str(db_path))
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "in_progress"
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-c-strand'").fetchone()[0] == "in_progress"
    assert conn.execute("SELECT status FROM task_leases WHERE lease_id='lease-c-old'").fetchone()[0] == "active"

    # 2) Story API transition failure -> story and lease stay untouched, failure surfaced
    monkeypatch.setattr("synlynk.db.cmd_story_update", lambda *a, **kw: 1)
    report_fail_api = reconcile_stories(apply=True)
    assert report_fail_api.applied == ()
    assert [m.story_id for m in report_fail_api.failed] == ["story-a-deliv", "story-c-strand"]
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "in_progress"
    assert conn.execute("SELECT status FROM task_leases WHERE lease_id='lease-c-old'").fetchone()[0] == "active"
    conn.close()


def test_reconcile_stories_skips_stale_snapshot_and_competing_claim(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.cycle_sla import latest_sweep_run
    from synlynk.story_reconcile import reconcile_stories

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db_path, repo, base_sha)

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())

    gh_calls = {"count": 0}
    base_fake = _make_standard_gh_fake()

    def mutating_gh(args, **kwargs):
        gh_calls["count"] += 1
        # During the pre-move refresh calls (after initial scan of 4 stories):
        # 1. story-a-deliv moved externally to 'ready' (stale snapshot)
        # 2. story-c-strand gained a live competing claim (competing claim)
        if gh_calls["count"] > 4 and "dispatch/codex/job-a1" in args:
            conn_m = _get_db(db_path=str(db_path))
            conn_m.execute("UPDATE stories SET status='ready', readiness='ready' WHERE story_id='story-a-deliv'")
            conn_m.commit()
            conn_m.close()
        if gh_calls["count"] > 4 and "dispatch/codex/job-c1" in args:
            conn_m = _get_db(db_path=str(db_path))
            conn_m.execute(
                "INSERT INTO task_leases (lease_id, story_id, leased_by, pid, expires_at, status) "
                "VALUES ('lease-c-new', 'story-c-strand', 'claude:host:1', ?, '2099-01-01T00:00:00Z', 'active')",
                (os.getpid(),),
            )
            conn_m.commit()
            conn_m.close()
        return base_fake(args, **kwargs)

    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", mutating_gh)

    report = reconcile_stories(apply=True)
    assert report.applied == ()
    assert report.failed == ()
    assert [(m.story_id, m.reason) for m in report.skipped] == [
        ("story-a-deliv", "stale_snapshot"),
        ("story-c-strand", "competing_claim"),
    ]

    conn = _get_db(db_path=str(db_path))
    conn.row_factory = sqlite3.Row
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "ready"
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-c-strand'").fetchone()[0] == "in_progress"
    sweep_row = latest_sweep_run(conn, role="tpm")
    assert sweep_row["outcome"] == "completed_without_changes"
    assert sweep_row["effect_count"] == 0
    conn.close()


def test_reconcile_stories_duplicate_apply_and_interrupted_audit_recovery(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.cycle_sla import SweepRunRecorder, latest_sweep_run, sweep_cycle
    from synlynk.story_reconcile import reconcile_stories

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db_path, repo, base_sha)

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake())

    # Simulate interruption right after DB transition commits (checkpoint fails on post-commit audit)
    conn = _get_db(db_path=str(db_path))
    conn.row_factory = sqlite3.Row
    checkpoints = {"calls": 0}

    def flaky_checkpoint():
        checkpoints["calls"] += 1
        # 1st checkpoint (before story-a-deliv) succeeds; 2nd checkpoint (post-commit audit) crashes
        if checkpoints["calls"] == 2:
            raise RuntimeError("simulated audit crash after commit")

    flaky_recorder = SweepRunRecorder(role="tpm", cycle_id="interrupted-1", checkpoint=flaky_checkpoint)
    with pytest.raises(RuntimeError, match="simulated audit crash after commit"):
        reconcile_stories(apply=True, recorder=flaky_recorder)

    # story-a-deliv committed to 'done', receipt is pending audit
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "done"
    receipt = conn.execute(
        "SELECT audit_status, pr_numbers_json FROM story_reconcile_transitions WHERE story_id='story-a-deliv'"
    ).fetchone()
    assert receipt[0] == "applied_pending_audit"
    assert json.loads(receipt[1]) == [901]

    # Next apply run recovers interrupted audit for story-a-deliv without reapplying story_done,
    # and applies story-c-strand.
    with sweep_cycle(conn, role="tpm", cycle_id="recovery-2") as rec:
        report2 = reconcile_stories(apply=True, recorder=rec, conn=conn, repo_root=str(repo))

    assert [m.story_id for m in report2.applied] == ["story-c-strand"]
    assert any(
        ev.get("story_id") == "story-a-deliv" and ev.get("outcome") == "audit_recovered"
        for ev in report2.events
    )
    assert conn.execute(
        "SELECT audit_status FROM story_reconcile_transitions WHERE story_id='story-a-deliv'"
    ).fetchone()[0] == "audited"
    done_event_count = conn.execute(
        "SELECT COUNT(*) FROM events WHERE event_type='story_done'"
    ).fetchone()[0]
    assert done_event_count == 1

    # Duplicate apply run does nothing and does not duplicate transitions
    with sweep_cycle(conn, role="tpm", cycle_id="duplicate-3") as rec3:
        report3 = reconcile_stories(apply=True, recorder=rec3, conn=conn, repo_root=str(repo))

    assert report3.applied == ()
    assert report3.skipped == ()
    assert report3.failed == ()
    assert latest_sweep_run(conn, role="tpm")["cycle_id"] == "duplicate-3"
    assert latest_sweep_run(conn, role="tpm")["effect_count"] == 0
    assert conn.execute("SELECT COUNT(*) FROM events WHERE event_type='story_done'").fetchone()[0] == 1

    # Even if story-a-deliv is manually forced back to in_progress with identical evidence,
    # the stable transition_key prevents duplicate apply.
    conn.execute("UPDATE stories SET status='in_progress', readiness='in_progress' WHERE story_id='story-a-deliv'")
    conn.commit()
    with sweep_cycle(conn, role="tpm", cycle_id="replay-4") as rec4:
        report4 = reconcile_stories(apply=True, recorder=rec4, conn=conn, repo_root=str(repo))
    assert report4.applied == ()
    assert [(m.story_id, m.reason) for m in report4.skipped] == [("story-a-deliv", "duplicate_transition")]
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "in_progress"
    conn.close()


def test_story_api_conditional_transition_rolls_back_atomically(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.db import cmd_story_update

    db_path = str(tmp_path / "atomic.db")
    conn = _get_db(db_path=db_path)
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-atom', 'Atomic', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO task_leases (lease_id, story_id, leased_by, pid, expires_at, status) "
        "VALUES ('lease-atom', 'story-atom', 'codex:host:1', 1, '2020-01-01T00:00:00Z', 'active')"
    )
    # Trigger a failure when writing the transition receipt to prove story + lease roll back together
    conn.execute(
        "CREATE TABLE IF NOT EXISTS story_reconcile_transitions ("
        "transition_key TEXT PRIMARY KEY, story_id TEXT NOT NULL, previous_status TEXT NOT NULL, "
        "proposed_status TEXT NOT NULL, classification TEXT NOT NULL, reason TEXT NOT NULL, "
        "job_ids_json TEXT NOT NULL DEFAULT '[]', branch_refs_json TEXT NOT NULL DEFAULT '[]', "
        "pr_numbers_json TEXT NOT NULL DEFAULT '[]', pr_ids_json TEXT NOT NULL DEFAULT '[]', "
        "audit_status TEXT NOT NULL DEFAULT 'pending', cycle_id TEXT, created_at TEXT NOT NULL, "
        "applied_at TEXT, audited_at TEXT)"
    )
    conn.execute(
        "CREATE TRIGGER fail_receipt BEFORE INSERT ON story_reconcile_transitions "
        "BEGIN SELECT RAISE(ABORT, 'receipt failure'); END;"
    )
    conn.commit()

    outcome = {}
    rc = cmd_story_update(
        "story-atom",
        status="done",
        conn=conn,
        expected_status="in_progress",
        reject_active_claim=True,
        transition_key="reconcile:story-atom:test",
        transition_reason="verified_full_scope_merge",
        sync_github=False,
        outcome_out=outcome,
    )
    assert rc == 1
    assert outcome["outcome"] == "failed"
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-atom'").fetchone()[0] == "in_progress"
    assert conn.execute("SELECT status FROM task_leases WHERE lease_id='lease-atom'").fetchone()[0] == "active"
    conn.close()


def test_reconcile_stories_with_caller_recorder_observe_and_sanitized_reason(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.cycle_sla import latest_sweep_run, sweep_cycle
    from synlynk.story_reconcile import reconcile_stories, sanitize_reason

    assert "Bearer [redacted]" in sanitize_reason("Bearer secret-token-123\napi_key=mysecret")
    assert "api_key=[redacted]" in sanitize_reason("Bearer secret-token-123\napi_key=mysecret")

    repo, _, base_sha = _init_local_git_repo(tmp_path)
    db_path = repo / ".synlynk" / "state.db"
    _seed_full_reconcile_db(db_path, repo, base_sha)
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)
    monkeypatch.setattr("synlynk.jobs._pid_is_alive", lambda pid: pid == os.getpid())
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _make_standard_gh_fake())

    conn = _get_db(db_path=str(db_path))
    conn.row_factory = sqlite3.Row
    with sweep_cycle(conn, role="tpm", cycle_id="tpm-observe-1") as run:
        report = reconcile_stories(apply=False, recorder=run, conn=conn, repo_root=str(repo))

    assert report.applied == ()
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-a-deliv'").fetchone()[0] == "in_progress"
    sweep_row = latest_sweep_run(conn, role="tpm")
    assert sweep_row["cycle_id"] == "tpm-observe-1"
    assert sweep_row["effect_count"] == 0
    assert sweep_row["outcome"] == "completed_without_changes"
    findings = json.loads(sweep_row["findings"])
    assert len(findings) >= 4
    conn.close()


def test_story_api_guards_against_stale_status_competing_claim_and_newer_job(tmp_path, monkeypatch):
    from synlynk import _get_db
    from synlynk.db import cmd_story_update

    db_path = str(tmp_path / "guards.db")
    conn = _get_db(db_path=db_path)
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-g1', 'Guard 1', 'ready', 'ready')"
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-g2', 'Guard 2', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO task_leases (lease_id, story_id, leased_by, pid, expires_at, status) "
        "VALUES ('lease-live', 'story-g2', 'claude:host:1', ?, '2099-01-01T00:00:00Z', 'active')",
        (os.getpid(),),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-g3', 'Guard 3', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, enqueued_at) "
        "VALUES ('job-old', 'codex', 'Task', 'story-g3', 'failed', '2027-01-02T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, enqueued_at) "
        "VALUES ('job-newer', 'codex', 'Task', 'story-g3', 'failed', '2027-01-02T01:00:00Z')"
    )
    conn.commit()

    out1 = {}
    assert cmd_story_update(
        "story-g1", status="done", conn=conn, expected_status="in_progress", outcome_out=out1
    ) == 1
    assert out1["reason"] == "stale_snapshot"

    out2 = {}
    assert cmd_story_update(
        "story-g2", status="done", conn=conn, expected_status="in_progress",
        reject_active_claim=True, outcome_out=out2,
    ) == 1
    assert out2["reason"] == "competing_claim"

    out3 = {}
    assert cmd_story_update(
        "story-g3", status="ready", conn=conn, expected_status="in_progress",
        known_job_ids=("job-old",), outcome_out=out3,
    ) == 1
    assert out3["reason"] == "newer_work"
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-g3'").fetchone()[0] == "in_progress"
    conn.close()
