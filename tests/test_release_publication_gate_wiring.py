import sqlite3
import subprocess
import json
from datetime import datetime, timezone

import pytest

from synlynk import policy, release_approval_github, release_publish, release_sop, tpm_sweep
from synlynk.release_approval import ApprovalResult, build_candidate, short_digest
from test_release_publish_worktree import mock_tag_api


@pytest.fixture
def release_repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-qb", "main", str(root)], check=True)
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    (root / "VERSION").write_text("1.2.3\n")
    (root / "CHANGELOG.md").write_text("## [v1.2.3]\n\n- Release notes\n")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "Release"],
        cwd=root, check=True,
    )
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=root, check=True)
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        policy, "check_authority", lambda *a, **k: policy.AuthorityResult(True, True, "named_release"),
    )
    monkeypatch.setattr(release_publish, "_validate_release_closeout", lambda version: None)
    monkeypatch.setattr(release_publish, "_mark_roadmap_arc_shipped", lambda version: False)
    monkeypatch.setattr(release_sop, "_approval_repo", lambda root: "example/project")
    return root, remote


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize("entry", ["sop", "cli"])
def test_rehearsal_verifies_approval_without_writing_refs(release_repo, monkeypatch, capsys, approved, entry):
    root, remote = release_repo
    monkeypatch.setattr(policy, "load_policy", lambda *a, **k: {"release_authority": {
        "approval_gate_mode": "dry_run", "approvers": ["owner"],
    }})
    candidate = build_candidate(str(root))
    stamp = datetime.now(timezone.utc).isoformat()
    calls = []

    def api(args):
        calls.append(args)
        assert args[0] == "api" and all(flag not in args for flag in ("-X", "--method", "-f", "-F"))
        endpoint = args[-1]
        if "issues?" in endpoint:
            data = [[{"title": "[RELEASE-APPROVAL] v1.2.3", "number": 10,
                      "state": "open", "user": {"login": "requester"}}]]
        elif "comments?" in endpoint:
            data = [[{"id": 42, "body": f"approve v1.2.3 {short_digest(candidate)}",
                      "user": {"login": "owner", "type": "User"},
                      "created_at": stamp, "updated_at": stamp}]] if approved else [[]]
        else:
            return subprocess.CompletedProcess(args, 1, "", "gh: missing (HTTP 404)\n")
        return subprocess.CompletedProcess(args, 0, json.dumps(data), "")

    monkeypatch.setattr(release_approval_github, "_run_api", api)
    before = subprocess.check_output(["git", "show-ref"], cwd=root, text=True)
    if entry == "sop":
        result = release_sop.execute_post_release_sop(repo_root=str(root), dry_run=True, skip_marketing=True)
        output = str(result)
    else:
        monkeypatch.setattr(release_publish, "_prepare_release", lambda *a, **k: None)
        release_publish.cmd_release(auto_publish=True, dry_run=True)
        output = capsys.readouterr().out
    assert ("approved-but-blocked" if approved else "not approved") in output
    if not approved:
        assert "no valid approval" in output
    assert calls
    assert subprocess.check_output(["git", "show-ref"], cwd=root, text=True) == before
    assert subprocess.run(["git", "show-ref"], cwd=remote, capture_output=True).stdout == b""


@pytest.mark.parametrize("mode", [None, "dry_run"])
@pytest.mark.parametrize("entry", ["cli", "tag", "github", "sop"])
def test_publication_stays_closed(release_repo, monkeypatch, mode, entry):
    root, remote = release_repo
    authority = {} if mode is None else {"approval_gate_mode": mode}
    monkeypatch.setattr(policy, "load_policy", lambda *a, **k: {"release_authority": authority})
    calls = {
        "cli": lambda: release_publish.cmd_release(auto_publish=True),
        "tag": lambda: release_sop.create_and_push_git_tag("1.2.3", repo_root=str(root)),
        "github": lambda: release_sop.publish_github_release("1.2.3", "notes", repo_root=str(root)),
        "sop": lambda: release_sop.execute_post_release_sop(repo_root=str(root)),
    }
    with pytest.raises(release_sop.ReleasePublicationBlocked, match="#5706" if mode is None else "dry_run"):
        calls[entry]()
    assert subprocess.check_output(["git", "tag"], cwd=root, text=True) == ""
    assert subprocess.check_output(["git", "tag"], cwd=remote, text=True) == ""


@pytest.mark.parametrize("mode", ["off", "dry_run", "enforce"])
def test_tpm_reports_publication_denial(release_repo, monkeypatch, mode):
    root, remote = release_repo
    monkeypatch.setattr(policy, "load_policy", lambda *a, **k: {"release_authority": {
        "approval_gate_mode": mode, "approvers": ["owner"],
    }})
    monkeypatch.setattr(release_approval_github, "verify_release_approval", lambda *a, **k: (
        ApprovalResult(False, "approval revoked")
    ))
    with sqlite3.connect(":memory:") as conn:
        conn.executescript("""
            CREATE TABLE approval_tickets (
                id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT
            );
            CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT);
            INSERT INTO stories VALUES ('story-1', 'done');
            INSERT INTO approval_tickets VALUES (1, 'v1.2.3', 'release_proposal', 'approved', '["story-1"]');
        """)
        result = tpm_sweep.check_and_trigger_post_release(conn=conn, repo_root=str(root))
        assert result["status"] == "blocked"
        assert conn.execute("SELECT status FROM approval_tickets").fetchone() == ("approved",)
    assert subprocess.check_output(["git", "tag"], cwd=remote, text=True) == ""


@pytest.mark.parametrize("failure", ["claim", "collision", "release", None])
def test_auto_publish_claim_and_release_order(release_repo, monkeypatch, failure):
    root, remote = release_repo
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=root, check=True, capture_output=True)
    monkeypatch.setattr(policy, "load_policy", lambda *a, **k: {"release_authority": {
        "approval_gate_mode": "enforce", "approvers": ["owner"],
    }})
    events = []
    mock_tag_api(monkeypatch, remote)

    def remote_tags():
        return subprocess.check_output(["git", "tag"], cwd=remote, text=True)

    def verify(candidate, **kwargs):
        assert candidate.version == "1.2.3"
        return ApprovalResult(True, "approved", 23, "resume" if "claim" in events else "unclaimed")

    def claim(*args):
        assert remote_tags() == ""
        events.append("claim")
        if failure == "claim":
            raise RuntimeError("claim failed")
        if failure == "collision":
            return release_approval_github.ClaimExists

    def gh_release(args):
        if args[:2] == ["release", "view"]:
            return subprocess.CompletedProcess(args, 1, "", "release not found")
        assert args[:3] == ["release", "create", "v1.2.3"]
        assert remote_tags() == "v1.2.3\n"
        events.append("release")
        return subprocess.CompletedProcess(args, 1 if failure == "release" else 0, "", "release failed")

    def done(*args):
        events.append("done")

    monkeypatch.setattr(release_approval_github, "verify_release_approval", verify)
    monkeypatch.setattr(release_approval_github, "create_claim", claim)
    monkeypatch.setattr(release_approval_github, "create_done", done)
    monkeypatch.setattr(release_approval_github, "_run_api", gh_release)
    monkeypatch.setattr(release_sop, "reconcile_latest_release", lambda **kwargs: (True, "ok"))
    pending = root / ".git" / "synlynk-release-pending"
    if failure:
        reason = {"release": "creation failed", "collision": "created concurrently"}.get(
            failure, f"{failure} failed",
        )
        with pytest.raises(RuntimeError, match=reason):
            release_publish.cmd_release(auto_publish=True)
        assert pending.exists()
    else:
        release_publish.cmd_release(auto_publish=True)
        assert not pending.exists()
    expected = {"claim": ["claim"], "collision": ["claim"], "release": ["claim", "release"]}
    assert events == expected.get(failure, ["claim", "release"])


@pytest.mark.parametrize("existing_release", [False, True])
def test_publish_github_release_leaves_completion_to_ci(release_repo, monkeypatch, existing_release):
    root, remote = release_repo
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=root, check=True, capture_output=True)
    candidate = build_candidate(str(root))
    subprocess.run(["git", "tag", "-am", "release", "v1.2.3"], cwd=root, check=True)
    subprocess.run(["git", "push", "origin", "v1.2.3"], cwd=root, check=True, capture_output=True)
    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda *a, **k: ApprovalResult(True, "approved", 23, "resume"))
    monkeypatch.setattr(release_sop, "reconcile_latest_release", lambda **kwargs: (True, "ok"))
    done_refs = []
    monkeypatch.setattr(release_approval_github, "create_done", lambda *args: done_refs.append(args))

    def api(args):
        if args[:2] == ["release", "create"]:
            return subprocess.CompletedProcess(args, 1 if existing_release else 0, "https://example.test/release", "")
        assert args[:2] == ["release", "view"]
        return subprocess.CompletedProcess(args, 0, json.dumps({
            "tagName": "v1.2.3", "isDraft": False, "url": "https://example.test/release",
        }), "")

    monkeypatch.setattr(release_approval_github, "_run_api", api)
    assert release_sop.publish_github_release("1.2.3", "notes", str(root), candidate=candidate) == (
        True, "https://example.test/release",
    )
    assert done_refs == []
