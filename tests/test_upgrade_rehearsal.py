"""Disposable-copy upgrade rehearsal harness (story-8443dcf2, plan #6470).

Offline only: copies a legacy workspace into a scratch directory, runs the
upgrade there, reports differences, and discards the copy. Never mutates
the original.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _make_legacy_workspace(path, text="human prose\n"):
    path.mkdir(parents=True, exist_ok=True)
    (path / "CLAUDE.md").write_text(text, encoding="utf-8")
    (path / "other.txt").write_text("untouched\n", encoding="utf-8")
    return path


def test_rehearsal_upgrades_scratch_copy_not_original(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")

    def fake_upgrade(scratch):
        (scratch / "CLAUDE.md").write_text("human prose\nupgraded\n", encoding="utf-8")
        return {"applied": True}

    report = rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    # Original is never mutated.
    assert (src / "CLAUDE.md").read_text(encoding="utf-8") == "human prose\n"
    assert report["source"] == str(src)
    assert report["applied"] is True
    paths = [c["path"] for c in report["changes"]]
    assert "CLAUDE.md" in paths
    # Scratch copy is discarded by default.
    assert not os.path.exists(report["scratch"])


def test_rehearsal_reports_added_modified_deleted(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")

    def fake_upgrade(scratch):
        (scratch / "CLAUDE.md").write_text("changed\n", encoding="utf-8")
        (scratch / "new.txt").write_text("new\n", encoding="utf-8")
        (scratch / "other.txt").unlink()
        return {"applied": True}

    report = rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    by_path = {c["path"]: c["kind"] for c in report["changes"]}
    assert by_path["CLAUDE.md"] == "modified"
    assert by_path["new.txt"] == "added"
    assert by_path["other.txt"] == "deleted"
    assert (src / "other.txt").read_text(encoding="utf-8") == "untouched\n"


def test_rehearsal_disables_sparse_checkout_in_scratch(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = tmp_path / "legacy"
    src.mkdir()
    (src / "file.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(src)], check=True)
    subprocess.run(
        ["git", "-C", str(src), "config", "user.email", "t@example.com"], check=True
    )
    subprocess.run(
        ["git", "-C", str(src), "config", "user.name", "t"], check=True
    )
    subprocess.run(
        ["git", "-C", str(src), "sparse-checkout", "init", "--cone"], check=True
    )

    seen = {}

    def fake_upgrade(scratch):
        r = subprocess.run(
            ["git", "-C", str(scratch), "config", "--get", "core.sparseCheckout"],
            capture_output=True,
            text=True,
            check=False,
        )
        seen["rc"] = r.returncode
        seen["out"] = r.stdout.strip()
        return {"applied": True}

    rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    # First run disables sparse checkout inside the scratch copy.
    assert seen.get("rc") != 0 or seen.get("out", "").lower() not in ("true", "1")
    # Original repo still has sparse checkout enabled.
    r = subprocess.run(
        ["git", "-C", str(src), "config", "--get", "core.sparseCheckout"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.stdout.strip().lower() in ("true", "1")


def test_rehearsal_default_upgrade_fn_is_offline_and_nondestructive(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")
    report = rehearse_upgrade(src)
    assert (src / "CLAUDE.md").read_text(encoding="utf-8") == "human prose\n"
    assert "changes" in report and isinstance(report["changes"], list)


def test_rehearsal_preserves_linked_worktree_metadata(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    repo = tmp_path / "repo"
    src = tmp_path / "linked"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git = ["git", "-C", str(repo)]
    subprocess.run(
        git + ["-c", "user.name=Test", "-c", "user.email=test@example.com",
               "commit", "-qm", "Initial", "--allow-empty"], check=True
    )
    subprocess.run(git + ["worktree", "add", "-q", "--detach", str(src)], check=True)
    subprocess.run(
        ["git", "-C", str(src), "sparse-checkout", "init", "--cone"], check=True
    )
    metadata = Path(subprocess.check_output(
        ["git", "-C", str(src), "rev-parse", "--absolute-git-dir"], text=True
    ).strip())

    def snapshot():
        return {p.relative_to(metadata): p.read_bytes()
                for p in metadata.rglob("*") if p.is_file()}

    before = snapshot()
    try:
        with pytest.raises(ValueError, match="linked worktree"):
            rehearse_upgrade(src, upgrade_fn=lambda _: {})
    finally:
        assert snapshot() == before


def _make_sparse_repo(repo: Path) -> Path:
    """Create a committed repository with a cone sparse checkout excluding ``excluded/``."""
    repo.mkdir()
    (repo / "included").mkdir()
    (repo / "excluded").mkdir()
    (repo / "included" / "file.txt").write_text("original\n", encoding="utf-8")
    (repo / "excluded" / "extra.txt").write_text("excluded\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "t"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "add", "included/file.txt", "excluded/extra.txt"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-qm", "Initial commit"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "sparse-checkout", "init", "--cone"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "sparse-checkout", "set", "included"], check=True
    )
    assert (repo / "included" / "file.txt").exists()
    assert not (repo / "excluded").exists()
    return repo


def _sparse_repo_state(repo: Path) -> dict:
    """Capture source index and sparse configuration using a clean Git env."""
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    git = ["git", "--git-dir", str(repo / ".git"), "--work-tree", str(repo)]
    return {
        "index": (repo / ".git" / "index").read_bytes(),
        "sparse_file": (repo / ".git" / "info" / "sparse-checkout").read_bytes(),
        "sparse_checkout": subprocess.check_output(
            git + ["config", "--get", "core.sparseCheckout"],
            text=True,
            env=clean_env,
        ).strip(),
        "sparse_cone": subprocess.check_output(
            git + ["config", "--get", "core.sparseCheckoutCone"],
            text=True,
            env=clean_env,
        ).strip(),
        "sparse_list": subprocess.check_output(
            git + ["sparse-checkout", "list"],
            text=True,
            env=clean_env,
        ).strip(),
    }


def _clear_git_env(monkeypatch):
    """Unset any inherited ``GIT_*`` environment overrides."""
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key, raising=False)


def test_rehearsal_confines_git_to_scratch_despite_external_core_worktree(tmp_path, monkeypatch):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    _clear_git_env(monkeypatch)
    src = _make_sparse_repo(tmp_path / "legacy")
    external = tmp_path / "external-wt"
    external.mkdir()
    (external / "sentinel.txt").write_text("sentinel\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(src), "config", "core.worktree", str(external)], check=True
    )
    state_before = _sparse_repo_state(src)
    seen = {}

    def fake_upgrade(scratch):
        # Excluded file must materialize in scratch before the upgrader runs.
        seen["excluded"] = (scratch / "excluded" / "extra.txt").read_text(encoding="utf-8")
        assert not (src / "excluded").exists()
        assert not (external / "excluded").exists()
        assert sorted(p.name for p in external.iterdir()) == ["sentinel.txt"]
        # Copied core.worktree must be neutralized inside scratch.
        wt_cfg = subprocess.run(
            ["git", "-C", str(scratch), "config", "--get", "core.worktree"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert wt_cfg.returncode != 0
        (scratch / "included" / "file.txt").write_text("upgraded\n", encoding="utf-8")
        seen["ran"] = True
        return {"applied": True}

    report = rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    assert seen.get("ran") is True
    assert seen.get("excluded") == "excluded\n"
    assert report["original_untouched"] is True
    assert (src / "included" / "file.txt").read_text(encoding="utf-8") == "original\n"
    assert not (src / "excluded").exists()
    assert (external / "sentinel.txt").read_text(encoding="utf-8") == "sentinel\n"
    assert sorted(p.name for p in external.iterdir()) == ["sentinel.txt"]
    state_after = _sparse_repo_state(src)
    assert state_after == state_before
    assert state_after["sparse_checkout"].lower() in ("true", "1")
    src_wt = subprocess.check_output(
        ["git", "-C", str(src), "config", "--get", "core.worktree"],
        text=True,
    ).strip()
    assert src_wt == str(external)


def test_rehearsal_confines_git_to_scratch_despite_inherited_git_env_overrides(tmp_path, monkeypatch):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    _clear_git_env(monkeypatch)
    src = _make_sparse_repo(tmp_path / "legacy")
    state_before = _sparse_repo_state(src)

    # Inherited Git path overrides must not redirect scratch Git work.
    monkeypatch.setenv("GIT_DIR", str(src / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(src))
    monkeypatch.setenv("GIT_INDEX_FILE", str(src / ".git" / "index"))
    seen = {}

    def fake_upgrade(scratch):
        # Excluded file must materialize in scratch before the upgrader runs.
        seen["excluded"] = (scratch / "excluded" / "extra.txt").read_text(encoding="utf-8")
        assert not (src / "excluded").exists()
        (scratch / "included" / "file.txt").write_text("upgraded\n", encoding="utf-8")
        seen["ran"] = True
        return {"applied": True}

    report = rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    assert seen.get("ran") is True
    assert seen.get("excluded") == "excluded\n"
    assert report["original_untouched"] is True
    assert (src / "included" / "file.txt").read_text(encoding="utf-8") == "original\n"
    assert not (src / "excluded").exists()
    state_after = _sparse_repo_state(src)
    assert state_after == state_before
    assert state_after["sparse_checkout"].lower() in ("true", "1")


def test_rehearsal_surfaces_sparse_checkout_failure(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = tmp_path / "legacy"
    src.mkdir()
    (src / "file.txt").write_text("x\n", encoding="utf-8")
    # Present but invalid Git metadata: `sparse-checkout disable` cannot succeed.
    (src / ".git").mkdir()

    called = []

    def fake_upgrade(scratch):
        called.append(True)
        return {"applied": True}

    with pytest.raises(RuntimeError, match="sparse"):
        rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    assert called == []
    assert (src / "file.txt").read_text(encoding="utf-8") == "x\n"


def test_rehearsal_preserves_external_instruction_file(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = tmp_path / "legacy"
    src.mkdir()
    external = tmp_path / "external.md"
    original = b"External instructions\n"
    external.write_bytes(original)
    (src / "CLAUDE.md").symlink_to(external)

    try:
        with pytest.raises(ValueError, match="symlink escapes"):
            rehearse_upgrade(src)
    finally:
        assert external.read_bytes() == original


def test_rehearsal_cleans_up_partial_scratch_when_copytree_fails(tmp_path, monkeypatch):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")
    scratch_parent = tmp_path / "scratch-parent"
    scratch_parent.mkdir()

    def failing_copytree(source, dst, *args, **kwargs):
        dst_path = Path(dst)
        dst_path.mkdir(parents=True, exist_ok=True)
        (dst_path / "partial.txt").write_text("copied before failure\n", encoding="utf-8")
        raise OSError("simulated copy failure")

    monkeypatch.setattr(shutil, "copytree", failing_copytree)

    with pytest.raises(OSError, match="simulated copy failure"):
        rehearse_upgrade(src, scratch_parent=str(scratch_parent))

    assert list(scratch_parent.iterdir()) == []
    assert (src / "CLAUDE.md").read_text(encoding="utf-8") == "human prose\n"


def test_rehearsal_cleans_up_scratch_container_on_success(tmp_path):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")
    scratch_parent = tmp_path / "scratch-parent"
    scratch_parent.mkdir()

    report = rehearse_upgrade(
        src,
        upgrade_fn=lambda _: {"applied": True},
        scratch_parent=str(scratch_parent),
    )

    assert report["discarded"] is True
    assert not Path(report["scratch"]).exists()
    assert list(scratch_parent.iterdir()) == []


def test_rehearsal_surfaces_scratch_cleanup_failure(tmp_path, monkeypatch):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = _make_legacy_workspace(tmp_path / "legacy")
    scratch_parent = tmp_path / "scratch-parent"
    scratch_parent.mkdir()

    def failing_rmtree(path, ignore_errors=False, *args, **kwargs):
        if ignore_errors:
            return
        raise PermissionError("simulated cleanup failure")

    monkeypatch.setattr(shutil, "rmtree", failing_rmtree)

    with pytest.raises(PermissionError, match="simulated cleanup failure"):
        rehearse_upgrade(
            src,
            upgrade_fn=lambda _: {"applied": True},
            scratch_parent=str(scratch_parent),
        )
