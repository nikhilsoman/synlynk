import json

import pytest

from test_eval_trace import conn


@pytest.mark.parametrize("status,expected", [
    ("completed_without_changes", "mismatch"),
    ("failed_noop_denied", "mismatch"),
    ("unpushed_branch", "mismatch"),
    ("completed", "match"),
    ("pending_verification", None),
    ("succeeded_gh_write_failed", "unknown"),
])
def test_terminal_label_eval(conn, status, expected):
    from synlynk.label_eval import evaluate_terminal_jobs

    conn.execute(
        """INSERT INTO daemon_jobs
           (job_id, agent, task, status, enqueued_at, completed_at, worktree_branch,
            process_state)
           VALUES ('job-1', 'worker', 'task', ?, datetime('now', '-2 days'),
                   datetime('now', '-1 day'),
                   'feature', 'stopped_verified')""",
        (status,),
    )
    conn.commit()

    def read(*args, cwd):
        if args[:3] == ("gh", "pr", "list"):
            return '[{"number": 1, "state": "MERGED", "commits": [{}]}]'
        if args[:2] == ("git", "ls-remote"):
            return "abc refs/heads/feature"
        pytest.fail(f"unexpected command {args}")

    for _ in range(2):
        results = evaluate_terminal_jobs(conn, ".", read=read)
        assert [row["verdict"] for row in results] == ([expected] if expected else [])
    assert conn.execute("SELECT status FROM daemon_jobs").fetchone()[0] == status
    findings = conn.execute("SELECT evidence_json FROM eval_finding").fetchall()
    assert len(findings) == (1 if expected == "mismatch" else 0)
    if findings:
        outcome = json.loads(findings[0][0])["verified_outcome"]
        assert outcome == dict(pr_exists=True, pr_state="MERGED", branch_pushed=True,
                               commits_present=True, review_posted=None, process_exited=True)


def test_review_and_process_evidence():
    from synlynk.label_eval import process_exited, review_posted

    reviews = [
        {"author": {"login": "reviewer"}, "commit": {"oid": "old"},
         "submittedAt": "2026-12-25T12:02:00Z"},
        {"author": {"login": "reviewer"}, "commit": {"oid": "new"},
         "submittedAt": "2026-12-25T12:04:00Z"},
    ]
    start = "2026-12-25T12:00:00Z"
    assert review_posted(reviews, "reviewer", start, "2026-12-25T12:03:00Z", "new") is False
    assert review_posted(reviews, "reviewer", start, "2026-12-25T12:05:00Z", "new") is True
    assert review_posted(None, "reviewer", start, "2026-12-25T12:05:00Z", "new") is None
    assert process_exited(True, "one", "one", "stopped_verified") is False
    assert process_exited(True, "one", "two", "unknown") is True
    assert process_exited(None, None, None, "unknown") is None


def test_failed_probes_do_not_create_mismatch(conn):
    from synlynk.label_eval import evaluate_terminal_jobs

    conn.execute(
        """INSERT INTO daemon_jobs
           (job_id, agent, task, status, enqueued_at, worktree_branch)
           VALUES ('job-1', 'worker', 'task', 'unpushed_branch',
                   datetime('now', '-1 day'), 'feature')"""
    )
    conn.commit()
    result, = evaluate_terminal_jobs(conn, ".", read=lambda *args, cwd: None)
    assert result["verdict"] == "unknown"
    assert all(value is None for value in result["verified_outcome"].values())
    assert conn.execute("SELECT count(*) FROM eval_finding").fetchone()[0] == 0
