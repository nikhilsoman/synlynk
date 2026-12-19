import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release_guard.py"


@pytest.mark.parametrize("tag", ["v1.2.3-rc.1", "v1.2.3junk", "vv1.2.3", "v01.2.3"])
def test_release_guard_rejects_nonstable_tags(tmp_path, tag):
    result = subprocess.run([sys.executable, str(SCRIPT), tag], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1
    assert "semver tag" in result.stdout


def test_release_guard_ignores_prerelease_for_monotonicity(tmp_path):
    _init_repo(tmp_path)
    _commit_version_file(tmp_path, "1.2.3-rc.1")
    subprocess.run(["git", "tag", "v1.2.3-rc.1"], cwd=tmp_path, check=True)
    sha = _commit_version_file(tmp_path, "1.2.3")
    subprocess.run(["git", "tag", "-a", "v1.2.3", "-m", f"synlynk-release: {sha}"], cwd=tmp_path, check=True)
    result = subprocess.run([sys.executable, str(SCRIPT), "v1.2.3"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def _init_repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    return tmp_path


def _commit_version_file(tmp_path, version):
    (tmp_path / "VERSION").write_text(version + "\n")
    subprocess.run(["git", "add", "VERSION"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", f"bump to {version}"], cwd=tmp_path, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_release_guard_passes_for_well_formed_tag(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.0.0", "-m", f"Release v1.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_release_guard_refetches_annotated_tag(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    sha = _commit_version_file(repo, "1.0.0")
    subprocess.run(["git", "tag", "-a", "v1.0.0", "-m", f"synlynk-release: {sha}"], cwd=repo, check=True)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "--bare", str(repo), str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=repo, check=True)
    subprocess.run(["git", "tag", "-f", "v1.0.0", sha], cwd=repo, check=True, capture_output=True)
    result = subprocess.run([sys.executable, str(SCRIPT), "v1.0.0"], cwd=repo, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_release_guard_fails_without_provenance_marker(tmp_path):
    _init_repo(tmp_path)
    _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(["git", "tag", "-a", "v1.0.0", "-m", "Release v1.0.0"], cwd=tmp_path, check=True)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "provenance marker" in result.stdout + result.stderr


def test_release_guard_fails_when_commit_already_tagged(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.0.0", "-m", f"Release v1.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    subprocess.run(
        ["git", "tag", "-a", "v0.9.0", "-m", f"Release v0.9.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "same commit" in result.stdout + result.stderr


def test_release_guard_fails_when_not_greater_than_existing(tmp_path):
    _init_repo(tmp_path)
    sha1 = _commit_version_file(tmp_path, "2.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v2.0.0", "-m", f"Release v2.0.0\n\nsynlynk-release: {sha1}"],
        cwd=tmp_path, check=True,
    )
    sha2 = _commit_version_file(tmp_path, "1.5.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.5.0", "-m", f"Release v1.5.0\n\nsynlynk-release: {sha2}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.5.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "not greater than" in result.stdout + result.stderr


def test_release_guard_fails_when_version_file_mismatch(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v2.0.0", "-m", f"Release v2.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v2.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "VERSION file" in result.stdout + result.stderr
