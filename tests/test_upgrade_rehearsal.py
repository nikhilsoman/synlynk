"""Disposable-copy upgrade rehearsal harness (story-8443dcf2, plan #6470).

Offline only: copies a legacy workspace into a scratch directory, runs the
upgrade there, reports differences, and discards the copy. Never mutates
the original.
"""

import os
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


def test_rehearsal_confines_git_to_scratch_despite_external_worktree(tmp_path, monkeypatch):
    from synlynk.upgrade_rehearsal import rehearse_upgrade

    src = tmp_path / "legacy"
    src.mkdir()
    (src / "file.txt").write_text("original\n", encoding="utf-8")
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
    external = tmp_path / "external-wt"
    external.mkdir()
    (external / "sentinel.txt").write_text("sentinel\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(src), "config", "core.worktree", str(external)], check=True
    )
    # Inherited Git path overrides must not redirect scratch Git work.
    monkeypatch.setenv("GIT_DIR", str(src / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(src))
    monkeypatch.setenv("GIT_INDEX_FILE", str(src / ".git" / "index"))

    def fake_upgrade(scratch):
        (scratch / "file.txt").write_text("upgraded\n", encoding="utf-8")
        return {"applied": True}

    report = rehearse_upgrade(src, upgrade_fn=fake_upgrade)
    assert report["original_untouched"] is True
    assert (src / "file.txt").read_text(encoding="utf-8") == "original\n"
    # The disable ran in the scratch copy: scratch is expanded, source stays sparse.
    assert (external / "sentinel.txt").read_text(encoding="utf-8") == "sentinel\n"
    assert sorted(p.name for p in external.iterdir()) == ["sentinel.txt"]
    r = subprocess.run(
        ["git", "-C", str(src), "config", "--get", "core.sparseCheckout"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.stdout.strip().lower() in ("true", "1")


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
