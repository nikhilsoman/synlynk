import os
import subprocess
from pathlib import Path

import pytest

from synlynk.dispatch_circuit_breaker import check_dispatch_worktree_circuit_breaker
from synlynk.worktree_sparse import (
    MANDATORY_SPARSE_CONE_DIRS,
    create_sparse_cone_worktree,
    link_shared_graph_caches,
)


def _init_repo_with_docs_and_caches(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)

    (repo / "README.md").write_text("# Repo\n")
    (repo / ".synlynk").mkdir()
    (repo / ".synlynk" / "config.json").write_text('{"worktree": {"mode": "sparse"}}')
    (repo / "synlynk").mkdir()
    (repo / "synlynk" / "app.py").write_text("print('ok')\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text("def test_ok(): pass\n")
    (repo / "docs" / "plans").mkdir(parents=True)
    (repo / "docs" / "plans" / "target.md").write_text("# Target plan\n")
    (repo / "docs" / "plans" / "other.md").write_text("# Other plan\n")
    (repo / "docs" / "blog").mkdir(parents=True)
    (repo / "docs" / "blog" / "post.md").write_text("# Huge blog\n")

    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # Heavy untracked graph caches in main repo .synlynk/
    (repo / ".synlynk" / "graphify-out").mkdir()
    (repo / ".synlynk" / "graphify-out" / "graph.json").write_text("{}")
    (repo / ".synlynk" / "graph").mkdir()
    (repo / ".synlynk" / "graph" / "index.bin").write_bytes(b"1234")
    (repo / ".synlynk" / "docgraph.json").write_text("{}")
    return repo


def test_docs_not_in_default_mandatory_sparse_cones():
    assert "docs" not in MANDATORY_SPARSE_CONE_DIRS


def test_link_shared_graph_caches_symlinks_heavy_artifacts(tmp_path):
    repo = tmp_path / "repo"
    wt = tmp_path / "wt"
    (repo / ".synlynk" / "graphify-out").mkdir(parents=True)
    (repo / ".synlynk" / "graph").mkdir(parents=True)
    (repo / ".synlynk" / "docgraph.json").write_text("{}")
    (wt / ".synlynk").mkdir(parents=True)

    linked = link_shared_graph_caches(str(repo), str(wt))
    assert "graphify-out" in linked
    assert "graph" in linked
    assert "docgraph.json" in linked
    assert (wt / ".synlynk" / "graphify-out").is_symlink()
    assert (wt / ".synlynk" / "graph").is_symlink()
    assert (wt / ".synlynk" / "docgraph.json").is_symlink()


def test_link_shared_graph_caches_skips_missing_or_existing(tmp_path):
    repo = tmp_path / "repo"
    wt = tmp_path / "wt"
    (repo / ".synlynk" / "graphify-out").mkdir(parents=True)
    (wt / ".synlynk" / "graphify-out").mkdir(parents=True)

    # Existing real dir is not overwritten; missing graph/docgraph.json are skipped
    linked = link_shared_graph_caches(str(repo), str(wt))
    assert linked == []
    assert not (wt / ".synlynk" / "graphify-out").is_symlink()


def test_create_sparse_cone_worktree_no_cone_targets_specific_doc_file(tmp_path):
    repo = _init_repo_with_docs_and_caches(tmp_path)
    wt = tmp_path / "wt-nocone"

    ok = create_sparse_cone_worktree(
        repo_root=str(repo),
        worktree_path=str(wt),
        branch="dispatch/agy/nocone-test",
        base_ref="HEAD",
        scoped_paths=["docs/plans/target.md"],
        no_cone=True,
    )
    assert ok is True
    assert (wt / "README.md").is_file()
    assert (wt / "docs" / "plans" / "target.md").is_file()
    assert not (wt / "docs" / "plans" / "other.md").exists()
    assert not (wt / "docs" / "blog" / "post.md").exists()


def test_dispatch_circuit_breaker_trips_on_low_disk(tmp_path):
    res = check_dispatch_worktree_circuit_breaker(
        str(tmp_path),
        min_free_gb=20.0,
        max_worktrees=150,
        free_gb_override=12.5,
        worktree_count_override=40,
    )
    assert res["allowed"] is False
    assert "disk" in res["reason"].lower()
    assert res["free_gb"] == 12.5
    assert res["worktree_count"] == 40


def test_dispatch_circuit_breaker_trips_on_excessive_worktrees(tmp_path):
    res = check_dispatch_worktree_circuit_breaker(
        str(tmp_path),
        min_free_gb=20.0,
        max_worktrees=150,
        free_gb_override=80.0,
        worktree_count_override=155,
    )
    assert res["allowed"] is False
    assert "worktree" in res["reason"].lower()
    assert res["worktree_count"] == 155


def test_dispatch_circuit_breaker_allows_healthy_node(tmp_path):
    res = check_dispatch_worktree_circuit_breaker(
        str(tmp_path),
        min_free_gb=20.0,
        max_worktrees=150,
        free_gb_override=50.0,
        worktree_count_override=10,
    )
    assert res["allowed"] is True
    assert res["free_gb"] == 50.0
    assert res["worktree_count"] == 10


def test_dispatch_create_job_worktree_links_shared_caches_in_sparse_and_full(tmp_path, monkeypatch, git_worktree_repo):
    from synlynk.dispatch import _create_job_worktree

    repo = _init_repo_with_docs_and_caches(tmp_path)
    monkeypatch.chdir(repo)

    # Sparse mode
    monkeypatch.setattr(
        "synlynk.dispatch._pkg",
        lambda name, default=None: (lambda: {"worktree": {"mode": "sparse"}}) if name == "load_config" else default,
    )
    sparse_info = _create_job_worktree("job-sparse-cache", "agy", base="HEAD")
    sparse_wt = Path(sparse_info["path"])
    assert (sparse_wt / ".synlynk" / "graphify-out").is_symlink()
    assert (sparse_wt / ".synlynk" / "graph").is_symlink()
    assert (sparse_wt / ".synlynk" / "docgraph.json").is_symlink()

    # Fallback / full mode
    monkeypatch.setattr(
        "synlynk.dispatch._pkg",
        lambda name, default=None: (lambda: {"worktree": {"mode": "full"}}) if name == "load_config" else default,
    )
    full_info = _create_job_worktree("job-full-cache", "agy", base="HEAD")
    full_wt = Path(full_info["path"])
    assert (full_wt / ".synlynk" / "graphify-out").is_symlink()
    assert (full_wt / ".synlynk" / "graph").is_symlink()
    assert (full_wt / ".synlynk" / "docgraph.json").is_symlink()


def test_dispatch_preflight_and_worktree_creation_respect_circuit_breaker(tmp_path, monkeypatch, git_worktree_repo):
    import sqlite3
    from synlynk.dispatch import _create_job_worktree, _preflight_dispatch

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE goals (goal_id TEXT, phase_id INTEGER, placement_status TEXT)")
    db.execute("CREATE TABLE roadmap_phases (phase_id INTEGER)")
    db.execute("CREATE TABLE stories (story_id TEXT, goal_id TEXT)")
    db.execute("INSERT INTO roadmap_phases VALUES (1)")
    db.execute("INSERT INTO goals VALUES ('goal-1', 1, 'placed')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()

    monkeypatch.setattr(
        "synlynk.dispatch_circuit_breaker.check_dispatch_worktree_circuit_breaker",
        lambda *a, **kw: {
            "allowed": False,
            "reason": "low disk space: 5.00 GB free (< 20.0 GB minimum)",
            "free_gb": 5.0,
            "worktree_count": 10,
        },
    )

    preflight_res = _preflight_dispatch(
        "unknown", [], db_conn=db, story_id="story-1", root=str(git_worktree_repo)
    )
    assert preflight_res["passed"] is False
    assert preflight_res["sentinel"] == "DISPATCH_WORKTREE_CIRCUIT_BREAKER"
    assert "disk" in preflight_res["reason"].lower()

    monkeypatch.chdir(git_worktree_repo)
    with pytest.raises(RuntimeError, match="disk"):
        _create_job_worktree("job-blocked", "agy", base="HEAD")


def test_create_sparse_cone_worktree_preserves_legacy_cone_mode(tmp_path):
    repo = _init_repo_with_docs_and_caches(tmp_path)
    wt = tmp_path / "wt-cone"

    ok = create_sparse_cone_worktree(
        repo_root=str(repo),
        worktree_path=str(wt),
        branch="dispatch/agy/cone-legacy",
        base_ref="HEAD",
        scoped_paths=["docs/plans/target.md"],
        no_cone=False,
    )
    assert ok is True
    assert (wt / "docs" / "plans" / "target.md").is_file()
    assert (wt / "docs" / "blog" / "post.md").is_file()


def test_circuit_breaker_reads_real_disk_and_git_worktree_count(git_worktree_repo, monkeypatch):
    monkeypatch.setattr(
        "synlynk.dispatch_circuit_breaker.shutil.disk_usage",
        lambda path: type("Usage", (), {"total": 100 * 1024**3, "used": 50 * 1024**3, "free": 50 * 1024**3})(),
    )
    res = check_dispatch_worktree_circuit_breaker(str(git_worktree_repo), min_free_gb=20.0, max_worktrees=150)
    assert res["allowed"] is True
    assert res["free_gb"] == 50.0
    assert res["worktree_count"] == 1

