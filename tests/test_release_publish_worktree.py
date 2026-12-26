import subprocess

import pytest

from synlynk import release_publish, release_sop
from synlynk.release_approval import Candidate


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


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


def test_detached_candidate_pushes_only_tag(release_repo, tmp_path):
    origin, repo, worktree, candidate = release_repo
    pushes = tmp_path / "pushes"
    hook = repo / ".git/hooks/pre-push"
    hook.write_text(f'#!/bin/sh\necho push >> "{pushes}"\n')
    hook.chmod(0o755)
    publish(worktree, candidate)
    assert git(origin, "rev-parse", "v1.2.3^{}") == candidate.commit_sha
    assert pushes.read_text().splitlines() == ["push"]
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
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **kw: (False, "retry"))
    with pytest.raises(RuntimeError, match="retry"):
        publish(worktree, candidate)
    pending = repo / ".git/synlynk-release-pending"
    assert pending.read_text().split() == [candidate.commit_sha, candidate.version]
    tag = git(origin, "rev-parse", "v1.2.3")
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **kw: (True, "published"))
    publish(repo, candidate)
    assert git(origin, "rev-parse", "v1.2.3") == tag
    assert not pending.exists()


def test_legacy_publish_still_requires_main(release_repo):
    _, _, worktree, _ = release_repo
    with pytest.raises(RuntimeError, match="requires the main release branch"):
        publish(worktree, None)
