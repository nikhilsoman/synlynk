import json
import subprocess

import pytest

from synlynk import gh_role, release_publish, release_sop
from synlynk.release_approval import Candidate


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def mock_tag_api(monkeypatch, origin):
    calls = []

    def run(role, args, **kwargs):
        assert role == "pm"
        assert args[0] == "api"
        calls.append(args[1])
        fields = dict(field.split("=", 1) for field in args[3::2])
        if args[1] == "repos/example/project/git/tags":
            sha = fields["object"]
            tag = fields["tag"]
            assert fields["type"] == "commit"
            assert fields["message"] == f"Release {tag}\n\nsynlynk-release: {sha}"
            obj = subprocess.check_output(
                ["git", "-C", str(origin), "mktag"],
                input=f"object {sha}\ntype commit\ntag {tag}\n"
                      f"tagger App <app@example.invalid> 1234567890 +0000\n\n{fields['message']}\n",
                text=True,
            ).strip()
            return subprocess.CompletedProcess(args, 0, json.dumps({"sha": obj}), "")
        assert args[1] == "repos/example/project/git/refs"
        git(origin, "update-ref", fields["ref"], fields["sha"])
        return subprocess.CompletedProcess(args, 0, "{}", "")

    monkeypatch.setattr(release_sop, "_approval_repo", lambda root: "example/project")
    monkeypatch.setattr(gh_role, "run_gh_as_role", run)
    return calls


@pytest.fixture
def release_repo(tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    repo = tmp_path / "repo"
    worktree = tmp_path / "publish"
    git(tmp_path, "init", "--bare", str(origin))
    git(tmp_path, "init", "-b", "main", str(repo))
    git(repo, "config", "user.name", "Release Test")
    git(repo, "config", "user.email", "release@example.invalid")
    git(repo, "commit", "--allow-empty", "-m", "base")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-u", "origin", "main")
    git(repo, "commit", "--allow-empty", "-m", "candidate")
    git(repo, "push", "origin", "main")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "worktree", "add", "--detach", str(worktree), sha)
    monkeypatch.setattr(release_publish, "_validate_release_closeout", lambda version: None)
    monkeypatch.setattr(release_publish, "_mark_roadmap_arc_shipped", lambda version: True)
    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda *a, **kw: None)
    monkeypatch.setattr(release_sop, "_claim_release", lambda *a: None)
    monkeypatch.setattr(release_sop, "extract_release_notes", lambda *a, **kw: "")
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **kw: (True, "published"))
    return origin, repo, worktree, Candidate("1.2.3", sha, "")


def publish(worktree, candidate):
    release_publish._run_auto_publish(str(worktree), "1.2.3", False, {}, False, candidate)


def test_detached_candidate_publishes_and_aligns_tag(release_repo, tmp_path, monkeypatch):
    origin, repo, worktree, candidate = release_repo
    calls = mock_tag_api(monkeypatch, origin)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    git(worktree, "tag", "-m", f"Release v1.2.3\n\nsynlynk-release: {candidate.commit_sha}", "v1.2.3")
    original = git(worktree, "rev-parse", "v1.2.3")
    pushes = tmp_path / "pushes"
    hook = repo / ".git/hooks/pre-push"
    hook.write_text(f'#!/bin/sh\necho push >> "{pushes}"\n')
    hook.chmod(0o755)
    publish(worktree, candidate)
    assert git(origin, "rev-parse", "v1.2.3^{}") == candidate.commit_sha
    assert not pushes.exists()
    assert calls == ["repos/example/project/git/tags", "repos/example/project/git/refs"]
    assert git(worktree, "rev-parse", "v1.2.3") == git(origin, "rev-parse", "v1.2.3") != original
    assert (repo / ".git/synlynk-release.lock").exists()


@pytest.mark.parametrize("remote_state", ["ancestor", "divergent", "missing", "unreachable"])
def test_candidate_refuses_unverified_origin(release_repo, remote_state):
    origin, repo, worktree, candidate = release_repo
    if remote_state == "ancestor":
        git(origin, "update-ref", "refs/heads/main", candidate.commit_sha + "^")
    elif remote_state == "divergent":
        git(repo, "reset", "--hard", "HEAD^")
        git(repo, "commit", "--allow-empty", "-m", "divergent")
        git(repo, "push", "--force", "origin", "main")
    elif remote_state == "missing":
        git(origin, "update-ref", "-d", "refs/heads/main")
    else:
        git(repo, "remote", "set-url", "origin", str(origin / "missing"))
    before = git(origin, "show-ref") if remote_state != "missing" else ""
    with pytest.raises(RuntimeError, match="origin|ls-remote"):
        publish(worktree, candidate)
    assert git(origin, "for-each-ref", "--format=%(objectname) %(refname)") == before


@pytest.mark.parametrize("annotation", [[], ["-m", "other release"]])
def test_candidate_refuses_remote_only_release_tag(release_repo, annotation):
    origin, repo, worktree, candidate = release_repo
    git(repo, "tag", *annotation, "v1.2.2")
    git(repo, "push", "origin", "refs/tags/v1.2.2")
    git(repo, "tag", "-d", "v1.2.2")
    with pytest.raises(RuntimeError, match="v1.2.2"):
        publish(worktree, candidate)
    assert git(origin, "tag") == "v1.2.2"


def test_candidate_can_retry_from_another_worktree(release_repo, monkeypatch):
    origin, repo, worktree, candidate = release_repo
    calls = mock_tag_api(monkeypatch, origin)
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **kw: (False, "retry"))
    with pytest.raises(RuntimeError, match="retry"):
        publish(worktree, candidate)
    pending = repo / ".git/synlynk-release-pending"
    assert pending.read_text().split() == [candidate.commit_sha, candidate.version]
    tag = git(origin, "rev-parse", "v1.2.3")
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **kw: (True, "published"))
    publish(repo, candidate)
    assert git(origin, "rev-parse", "v1.2.3") == tag
    assert len(calls) == 2
    assert not pending.exists()


def test_legacy_publish_still_requires_main(release_repo):
    _, _, worktree, _ = release_repo
    with pytest.raises(RuntimeError, match="requires the main release branch"):
        publish(worktree, None)


def test_candidate_refuses_same_remote_tag_at_different_commit(release_repo, monkeypatch):
    origin, _, worktree, candidate = release_repo
    git(origin, "update-ref", "refs/tags/v1.2.3", candidate.commit_sha + "^")
    calls = mock_tag_api(monkeypatch, origin)
    with pytest.raises(RuntimeError, match="origin refs/tags/v1.2.3 points to a different commit"):
        publish(worktree, candidate)
    assert calls == []
