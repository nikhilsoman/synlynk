import subprocess

import pytest

from synlynk.release_candidate import CandidateError, snapshot_candidate


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "file.txt").write_text("first\n")
    git(tmp_path, "add", "file.txt")
    git(tmp_path, "commit", "-qm", "initial")
    return tmp_path


def test_snapshot_is_content_bound_and_stays_fixed_as_work_continues(repo):
    before = git(repo, "status", "--porcelain")
    first = snapshot_candidate(str(repo), "HEAD", "1.0.0")
    assert first == snapshot_candidate(str(repo), "HEAD", "1.0.0")
    assert first["verification"] == first["human_approval"] == first["publication"] == "not_available"
    assert first["track"] == "stable"
    assert first["working_tree"] == "clean"
    assert len(first["candidate_id"]) == 64
    assert git(repo, "status", "--porcelain") == before
    assert first["candidate_id"] != snapshot_candidate(str(repo), "HEAD", "1.0.1")["candidate_id"]
    (repo / "file.txt").write_text("uncommitted\n")
    (repo / "untracked.txt").write_text("untracked\n")
    dirty = snapshot_candidate(str(repo), "HEAD", "1.0.0")
    assert dirty["working_tree"] == "dirty"
    assert dirty["candidate_id"] == first["candidate_id"]
    git(repo, "add", "file.txt")
    git(repo, "commit", "-qm", "next")
    after = snapshot_candidate(str(repo), "HEAD", "1.0.0")
    assert after["candidate_id"] != first["candidate_id"]
    assert after["tree"] != first["tree"]
    assert first["commit"] != after["commit"]


def test_unavailable_worktree_status_is_unknown_and_not_identity(repo, monkeypatch):
    original = subprocess.run
    expected = snapshot_candidate(str(repo), "HEAD", "1.0.0")

    def fail_status(args, **kwargs):
        if "status" in args:
            raise subprocess.TimeoutExpired(args, 15)
        return original(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fail_status)
    draft = snapshot_candidate(str(repo), "HEAD", "1.0.0")
    assert draft["working_tree"] == "unknown"
    assert draft["candidate_id"] == expected["candidate_id"]


@pytest.mark.parametrize("ref,version", [("", "1.0"), ("HEAD", ""), ("   ", "1"), ("HEAD", "  "), (None, "1")])
def test_invalid_input_is_rejected(repo, ref, version):
    with pytest.raises(ValueError):
        snapshot_candidate(str(repo), ref, version)


def test_invalid_refs_and_non_commits_fail_without_fallback(repo, tmp_path):
    blob = git(repo, "rev-parse", "HEAD:file.txt")
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    for ref in ("missing-ref", "--help", blob, tree):
        with pytest.raises(CandidateError):
            snapshot_candidate(str(repo), ref, "1.0")
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    git(unborn, "init", "-q")
    with pytest.raises(CandidateError):
        snapshot_candidate(str(unborn), "HEAD", "1.0")
    with pytest.raises(CandidateError):
        snapshot_candidate(str(tmp_path / "missing"), "HEAD", "1.0")


def test_git_environment_cannot_redirect_candidate(repo, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    git(other, "config", "user.name", "Test")
    git(other, "config", "user.email", "test@example.com")
    (other / "other.txt").write_text("different\n")
    git(other, "add", "other.txt")
    git(other, "commit", "-qm", "other")
    expected = git(repo, "rev-parse", "HEAD")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    assert snapshot_candidate(str(repo), "HEAD", "1.0")["commit"] == expected


@pytest.mark.parametrize("root", [None, "", "   "])
def test_missing_repo_root_never_falls_back_to_cwd(root):
    with pytest.raises(ValueError):
        snapshot_candidate(root, "HEAD", "1.0")
