import json
import os
import socket
import sqlite3
import subprocess

import pytest

from synlynk import _get_db
from synlynk.cycle_sla import latest_sweep_run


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


def _setup_cli_workspace(tmp_path, monkeypatch):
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
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    (repo / ".synlynk").mkdir(exist_ok=True)
    (repo / ".synlynk" / "config.json").write_text(
        json.dumps({"github_repo": "owner/repo"}),
        encoding="utf-8",
    )
    db_path = repo / ".synlynk" / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.chdir(repo)

    conn = _get_db(db_path=str(db_path))
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness, gh_issue) "
        "VALUES ('story-cli-done', 'CLI Delivered', 'in_progress', 'in_progress', '601')"
    )
    conn.execute(
        "INSERT INTO backlog_items (item_id, title, issue_number, acceptance_criteria, story_id) "
        "VALUES ('item-601', 'CLI Delivered', 601, ?, 'story-cli-done')",
        (json.dumps(["Deliver CLI"]),),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, enqueued_at) "
        "VALUES ('job-cli-1', 'codex', 'CLI Delivered', 'story-cli-done', 'completed', 'dispatch/codex/job-cli-1', '2027-01-02T00:00:00Z')",
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status, readiness) "
        "VALUES ('story-cli-unk', 'CLI Unknown', 'in_progress', 'in_progress')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, worktree_branch, enqueued_at) "
        "VALUES ('job-cli-2', 'codex', 'CLI Unknown', 'story-cli-unk', 'completed', 'dispatch/codex/job-cli-2', '2027-01-02T00:00:00Z')",
    )
    conn.commit()
    conn.close()
    return db_path


def _fake_cli_gh(args, **kwargs):
    if "dispatch/codex/job-cli-1" in args:
        return subprocess.CompletedProcess(
            args,
            0,
            stdout=json.dumps([
                {
                    "number": 601,
                    "state": "MERGED",
                    "title": "CLI Delivered",
                    "body": "Closes #601",
                    "covered_criteria": ["Deliver CLI"],
                    "url": "https://github.com/owner/repo/pull/601",
                    "headRefName": "dispatch/codex/job-cli-1",
                    "headRefOid": "abc601",
                    "headRepository": {"name": "repo"},
                    "headRepositoryOwner": {"login": "owner"},
                    "isCrossRepository": False,
                    "closingIssuesReferences": [{"number": 601}],
                }
            ]),
            stderr="",
        )
    return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")


def test_cli_story_reconcile_report_only_default(tmp_path, monkeypatch, capsys):
    from synlynk.cli import main

    db_path = _setup_cli_workspace(tmp_path, monkeypatch)
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _fake_cli_gh)

    main(["story", "reconcile"])
    out = capsys.readouterr().out

    assert "delivered: 1" in out
    assert "live: 0" in out
    assert "failed_or_stranded: 0" in out
    assert "unknown: 1" in out
    assert "story-cli-done" in out
    assert "story-cli-unk" in out
    assert "terminal_success_without_delivery" in out

    conn = _get_db(db_path=str(db_path))
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-cli-done'").fetchone()[0] == "in_progress"
    assert conn.execute("SELECT COUNT(*) FROM sweep_runs").fetchone()[0] == 0
    conn.close()


def test_cli_story_reconcile_apply_updates_state_and_records_ledger(tmp_path, monkeypatch, capsys):
    from synlynk.cli import main

    db_path = _setup_cli_workspace(tmp_path, monkeypatch)
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _fake_cli_gh)

    main(["story", "reconcile", "--apply"])
    out = capsys.readouterr().out

    assert "Applied (1)" in out
    assert "Skipped (0)" in out
    assert "Failed (0)" in out
    assert "story-cli-done" in out
    assert "owner/repo#601" in out

    conn = _get_db(db_path=str(db_path))
    conn.row_factory = sqlite3.Row
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-cli-done'").fetchone()[0] == "done"
    assert conn.execute("SELECT status FROM stories WHERE story_id='story-cli-unk'").fetchone()[0] == "in_progress"
    sweep_row = latest_sweep_run(conn, role="tpm")
    assert sweep_row is not None
    assert sweep_row["outcome"] == "completed"
    assert sweep_row["effect_count"] == 1
    conn.close()


def test_cli_story_reconcile_apply_exits_nonzero_when_move_fails(tmp_path, monkeypatch, capsys):
    from synlynk.cli import main

    _setup_cli_workspace(tmp_path, monkeypatch)
    monkeypatch.setattr("synlynk.story_reconcile._gh_runner", _fake_cli_gh)
    monkeypatch.setattr("synlynk.db.cmd_story_update", lambda *a, **kw: 1)

    with pytest.raises(SystemExit) as exc_info:
        main(["story", "reconcile", "--apply"])

    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    assert "Applied (0)" in out
    assert "Failed (1)" in out
    assert "story-cli-done" in out
