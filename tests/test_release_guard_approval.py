import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts import release_guard
from synlynk.release_approval import Candidate, changelog_digest, short_digest

TAG = "v0.41.0"
REPO = "owner/project"
CHANGELOG = "## [v0.41.0]\n\n- Release notes\n"


@pytest.fixture
def release(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def tag(mode):
        git("init", "-q")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.com")
        policy = tmp_path / ".synlynk" / "policy.json"
        policy.parent.mkdir()
        policy.write_text(json.dumps({"overrides": {"release_authority": {
            "approval_gate_mode": mode, "approvers": ["approver"],
        }}}))
        (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
        (tmp_path / "VERSION").write_text("0.41.0\n")
        manifest = tmp_path / "clients" / "vscode" / "package.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"version": "0.41.0"}))
        git("add", ".")
        git("commit", "-qm", "Release candidate")
        sha = git("rev-parse", "HEAD")
        git("update-ref", "refs/remotes/origin/main", sha)
        git("tag", "-am", f"synlynk-release: {sha}", TAG)
        remote = tmp_path / "remote.git"
        subprocess.run(["git", "clone", "--bare", str(tmp_path), str(remote)], check=True, capture_output=True)
        git("remote", "add", "origin", str(remote))
        monkeypatch.setenv("GITHUB_REF", f"refs/tags/{TAG}")
        monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
        monkeypatch.setenv("GITHUB_TOKEN", "fake-workflow-token")
        return Candidate("0.41.0", sha, changelog_digest(CHANGELOG, "0.41.0"))

    return tag


def test_require_approval_restores_annotation_after_checkout(release, monkeypatch):
    candidate = release("enforce")
    subprocess.run(["git", "update-ref", f"refs/tags/{TAG}", candidate.commit_sha], check=True)
    monkeypatch.setattr(release_guard, "_workflow_api", fake_api(candidate, "valid"))
    assert release_guard.main(["--require-approval", TAG]) == 0


def test_require_approval_rejects_remote_lightweight_tag(release, monkeypatch, capsys):
    candidate = release("enforce")
    subprocess.run(["git", "--git-dir", subprocess.check_output(
        ["git", "remote", "get-url", "origin"], text=True).strip(),
        "update-ref", f"refs/tags/{TAG}", candidate.commit_sha], check=True)
    monkeypatch.setattr(release_guard, "_workflow_api", fake_api(candidate, "valid"))
    assert release_guard.main(["--require-approval", TAG]) == 1
    assert "requires an annotated tag" in capsys.readouterr().out


def fake_api(candidate, scenario):
    digest = short_digest(candidate)
    stamp = datetime.now(timezone.utc).isoformat()
    ref = f"release-claims/{TAG}-{digest}"
    issue = {
        "title": f"[RELEASE-APPROVAL] {TAG}", "state": "open",
        "number": 42, "user": {"login": "requester"},
    }
    comment = {
        "id": 5, "body": f"approve {TAG} {digest}",
        "user": {"login": "approver", "type": "User"},
        "created_at": stamp, "updated_at": stamp,
    }
    if scenario == "edited":
        comment["created_at"] = "2026-01-01T00:00:00Z"
    if scenario == "sha-mismatch":
        other = Candidate(candidate.version, "a" * 40, candidate.changelog_digest)
        comment["body"] = f"approve {TAG} {short_digest(other)}"
    obj = {"object": {"sha": candidate.commit_sha}}
    responses = {
        f"repos/{REPO}/issues?state=all&labels=release-approval"
        f"&sort=created&direction=desc&per_page=100": [[issue]],
        f"repos/{REPO}/issues/42/comments?per_page=100": [[comment]],
        f"repos/{REPO}/git/ref/{ref}": 404 if scenario == "unclaimed" else obj,
        f"repos/{REPO}/git/ref/{ref}-done": obj if scenario == "done" else 404,
    }
    if scenario == "api-error":
        responses[f"repos/{REPO}/git/ref/{ref}-done"] = 500

    def run(args):
        response = responses[args[-1]]
        if isinstance(response, int):
            return subprocess.CompletedProcess(args, 1, "", f"gh: API error (HTTP {response})")
        return subprocess.CompletedProcess(args, 0, json.dumps(response), "")

    return run


@pytest.mark.parametrize(("mode", "scenario", "expected"), [
    ("off", "valid", 1),
    ("dry_run", "valid", 1),
    ("enforce", "valid", 0),
    ("enforce", "done", 1),
    ("enforce", "sha-mismatch", 1),
    ("enforce", "api-error", 1),
    ("enforce", "edited", 1),
    ("enforce", "unclaimed", 1),
])
def test_require_approval(release, monkeypatch, mode, scenario, expected):
    candidate = release(mode)
    monkeypatch.setattr(release_guard, "_workflow_api", fake_api(candidate, scenario), raising=False)
    assert release_guard.main(["--require-approval", TAG]) == expected


def test_mark_complete_creates_done_ref(release, monkeypatch):
    candidate = release("enforce")
    ref = f"refs/release-claims/{TAG}-{short_digest(candidate)}-done"
    read = fake_api(candidate, "valid")

    def run(args):
        if "--method" in args:
            assert args == [
                "api", "--method", "POST", f"repos/{REPO}/git/refs",
                "-f", f"ref={ref}", "-f", f"sha={candidate.commit_sha}",
            ]
            response = {"ref": ref, "object": {"sha": candidate.commit_sha}}
            return subprocess.CompletedProcess(args, 0, json.dumps(response), "")
        return read(args)

    monkeypatch.setattr(release_guard, "_workflow_api", run, raising=False)
    assert release_guard.main(["--mark-complete", TAG]) == 0


def test_policy_is_read_from_tagged_commit(release, monkeypatch):
    release("off")
    Path(".synlynk/policy.json").write_text(json.dumps({"overrides": {"release_authority": {
        "approval_gate_mode": "enforce", "approvers": ["approver"],
    }}}))

    def unexpected_api(args):
        pytest.fail(f"off mode called the API: {args}")

    monkeypatch.setattr(release_guard, "_workflow_api", unexpected_api)
    assert release_guard.main(["--require-approval", TAG]) == 1


def test_workflow_api_uses_only_workflow_token(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "ambient-token")
    monkeypatch.setenv("GITHUB_TOKEN", "workflow-token")

    def run(args, *, env, **kwargs):
        assert args == ["gh", "api", "example"]
        assert set(env) == {"PATH", "GH_HOST", "GH_TOKEN"}
        assert env["GH_TOKEN"] == "workflow-token"
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(release_guard.subprocess, "run", run)
    assert release_guard._workflow_api(["api", "example"]).returncode == 0
    monkeypatch.delenv("GITHUB_TOKEN")
    with pytest.raises(KeyError):
        release_guard._workflow_api(["api", "example"])
