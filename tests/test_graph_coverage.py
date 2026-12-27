"""Tests for synlynk.graph_coverage against real git repos (no mocks)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from synlynk.graph_coverage import (
    EXCLUDE_PREFIXES,
    SOURCE_SUFFIXES,
    Coverage,
    InventoryError,
    compute_coverage,
    dirty_in_scope_paths,
    tracked_in_scope_files,
)


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=path,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo(path: Path) -> Path:
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    return path


def _write(path: Path, rel: str, content: str = "x = 1\n") -> Path:
    full = path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    return full


def _add(path: Path, *rels: str) -> None:
    _git(path, "add", *rels)


# --- module constants / error type ---


def test_inventory_error_is_runtime_error() -> None:
    assert issubclass(InventoryError, RuntimeError)


def test_exclude_rules_mirror_constants() -> None:
    from synlynk.graph_coverage import EXCLUDE_RULES

    assert EXCLUDE_RULES["suffix_allowlist"] == SOURCE_SUFFIXES
    assert EXCLUDE_RULES["path_prefixes"] == EXCLUDE_PREFIXES


def test_coverage_complete_true_when_no_missing() -> None:
    assert Coverage(total=2, covered=2, missing=[]).complete is True
    assert Coverage(total=0, covered=0).complete is True


def test_coverage_complete_false_when_missing() -> None:
    assert Coverage(total=2, covered=1, missing=["a.py"]).complete is False


# --- tracked_in_scope_files ---


def test_tracked_empty_repo_returns_empty(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    assert tracked_in_scope_files(str(tmp_path)) == []


def test_tracked_returns_sorted_in_scope_only(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "b.js")
    _write(tmp_path, "a.py")
    _write(tmp_path, "c.txt", "notes\n")
    _write(tmp_path, "node_modules/d.py")
    _write(tmp_path, ".synlynk/e.py")
    _write(tmp_path, "website/f.py")
    _add(tmp_path, "b.js", "a.py", "c.txt", "node_modules/d.py", ".synlynk/e.py", "website/f.py")
    assert tracked_in_scope_files(str(tmp_path)) == ["a.py", "b.js"]


def test_tracked_excludes_untracked_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "tracked.py")
    _add(tmp_path, "tracked.py")
    _write(tmp_path, "untracked.py")  # never added
    assert tracked_in_scope_files(str(tmp_path)) == ["tracked.py"]


def test_tracked_excludes_all_excluded_prefixes(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    rels = [
        "ok.py",
        ".synlynk/x.py",
        "node_modules/x.py",
        "vendor/x.py",
        "docs/archive/x.py",
        "website/x.py",
        "scratch/x.py",
    ]
    for rel in rels:
        _write(tmp_path, rel)
    _add(tmp_path, *rels)
    assert tracked_in_scope_files(str(tmp_path)) == ["ok.py"]


def test_tracked_invalid_repo_raises_inventory_error(tmp_path: Path) -> None:
    with pytest.raises(InventoryError):
        tracked_in_scope_files(str(tmp_path))


# --- dirty_in_scope_paths ---


def test_dirty_clean_repo_returns_empty(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py")
    _add(tmp_path, "a.py")
    _git(tmp_path, "commit", "-qm", "init")
    assert dirty_in_scope_paths(str(tmp_path)) == []


def test_dirty_modified_file_listed(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py", "v1\n")
    _add(tmp_path, "a.py")
    _git(tmp_path, "commit", "-qm", "init")
    _write(tmp_path, "a.py", "v2\n")
    assert dirty_in_scope_paths(str(tmp_path)) == ["a.py"]


def test_dirty_untracked_in_scope_listed_out_of_scope_ignored(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "new.py")
    _write(tmp_path, "notes.txt", "hi\n")
    _write(tmp_path, "node_modules/sneaky.py")
    got = dirty_in_scope_paths(str(tmp_path))
    assert got == ["new.py"]


def test_dirty_deleted_tracked_file_listed(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "gone.py")
    _add(tmp_path, "gone.py")
    _git(tmp_path, "commit", "-qm", "init")
    (tmp_path / "gone.py").unlink()
    assert dirty_in_scope_paths(str(tmp_path)) == ["gone.py"]


def test_dirty_staged_rename_reports_new_path(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "old.py")
    _add(tmp_path, "old.py")
    _git(tmp_path, "commit", "-qm", "init")
    _git(tmp_path, "mv", "old.py", "new.py")
    assert dirty_in_scope_paths(str(tmp_path)) == ["new.py"]


def test_dirty_results_sorted_and_deduped(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "b.py")
    _write(tmp_path, "a.py")
    got = dirty_in_scope_paths(str(tmp_path))
    assert got == sorted(got)
    assert len(got) == len(set(got)) == 2


def test_dirty_invalid_repo_raises_inventory_error(tmp_path: Path) -> None:
    with pytest.raises(InventoryError):
        dirty_in_scope_paths(str(tmp_path))


# --- compute_coverage ---


def test_compute_coverage_full(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py")
    _write(tmp_path, "b.py")
    _add(tmp_path, "a.py", "b.py")
    cov = compute_coverage(str(tmp_path), [{"file": "a.py"}, {"file": "b.py"}])
    assert cov == Coverage(total=2, covered=2, missing=[], empty_accounted=[])
    assert cov.complete is True


def test_compute_coverage_partial_missing(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py")
    _write(tmp_path, "b.py")
    _add(tmp_path, "a.py", "b.py")
    cov = compute_coverage(str(tmp_path), [{"file": "a.py"}])
    assert cov.total == 2
    assert cov.covered == 1
    assert cov.missing == ["b.py"]
    assert cov.empty_accounted == []
    assert cov.complete is False


def test_compute_coverage_blank_file_accounted_not_missing(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "full.py", "x = 1\n")
    _write(tmp_path, "empty.py", "")
    _add(tmp_path, "full.py", "empty.py")
    cov = compute_coverage(str(tmp_path), [{"file": "full.py"}])
    assert cov.missing == []
    assert cov.empty_accounted == ["empty.py"]
    assert cov.covered == 2
    assert cov.complete is True


def test_compute_coverage_whitespace_only_counts_blank(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "ws.py", "  \n\t\n")
    _add(tmp_path, "ws.py")
    cov = compute_coverage(str(tmp_path), [])
    assert cov.missing == []
    assert cov.empty_accounted == ["ws.py"]
    assert cov.complete is True


def test_compute_coverage_ignores_nodes_without_file(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py")
    _add(tmp_path, "a.py")
    cov = compute_coverage(
        str(tmp_path),
        [{}, {"file": None}, {"file": ""}, {"other": "a.py"}],
    )
    assert cov.missing == ["a.py"]
    assert cov.complete is False


def test_compute_coverage_extra_node_files_ignored(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "a.py")
    _add(tmp_path, "a.py")
    cov = compute_coverage(
        str(tmp_path), [{"file": "a.py"}, {"file": "not-tracked.py"}]
    )
    assert cov.total == 1
    assert cov.covered == 1
    assert cov.missing == []


def test_compute_coverage_empty_repo(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    cov = compute_coverage(str(tmp_path), [])
    assert cov.total == 0
    assert cov.covered == 0
    assert cov.missing == []
    assert cov.complete is True


def test_compute_coverage_invalid_repo_raises_inventory_error(tmp_path: Path) -> None:
    with pytest.raises(InventoryError):
        compute_coverage(str(tmp_path), [])
