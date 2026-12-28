from pathlib import Path

import pytest

from synlynk.decision_paths import normalize_decision_text, rewrite_decision_paths


def test_rewrite_decision_paths_updates_only_leaky_records(tmp_path: Path):
    decisions = tmp_path / "project-docs" / "decisions"
    decisions.mkdir(parents=True)
    clean = decisions / "clean.md"
    leaky = decisions / "leaky.json"
    clean.write_text("docs/design.md\n", encoding="utf-8")
    leaky.write_text(
        '{"link": "file:///Users/example/dev/synlynk/docs/design.md"}\n',
        encoding="utf-8",
    )

    assert rewrite_decision_paths(decisions) == 1
    assert clean.read_text(encoding="utf-8") == "docs/design.md\n"
    assert leaky.read_text(encoding="utf-8") == '{"link": "docs/design.md"}\n'


def _decisions(tmp_path: Path) -> Path:
    decisions = tmp_path / "project-docs" / "decisions"
    decisions.mkdir(parents=True, exist_ok=True)
    return decisions


def test_normalize_rewrites_explicit_repo_root_prefix(tmp_path: Path):
    root = tmp_path.resolve()
    assert normalize_decision_text(f"{root}/docs/a.md", repo_root=root) == "docs/a.md"
    assert (
        normalize_decision_text(f"file://{root}/docs/a.md", repo_root=root)
        == "docs/a.md"
    )


def test_normalize_leaves_non_home_absolute_paths_untouched(tmp_path: Path):
    root = tmp_path.resolve()
    for value in ("/tmp/outside/repo/file.md", "/etc/hosts", "/var/tmp/notes.md"):
        assert normalize_decision_text(value, repo_root=root) == value


def test_normalize_collapses_home_path_outside_any_checkout(tmp_path: Path):
    root = tmp_path.resolve()
    assert (
        normalize_decision_text("/Users/example/other/file.txt", repo_root=root)
        == "relative-path"
    )
    assert (
        normalize_decision_text("/home/alice/other/file.txt", repo_root=root)
        == "relative-path"
    )


def test_normalize_strips_linux_home_checkout_prefix(tmp_path: Path):
    root = tmp_path.resolve()
    assert (
        normalize_decision_text(
            "/home/alice/dev/synlynk/docs/design.md", repo_root=root
        )
        == "docs/design.md"
    )


def test_normalize_keeps_trailing_slash_after_strip(tmp_path: Path):
    root = tmp_path.resolve()
    assert (
        normalize_decision_text(
            "file:///Users/example/dev/synlynk/docs/", repo_root=root
        )
        == "docs/"
    )


def test_normalize_preserves_dotdot_segments_verbatim(tmp_path: Path):
    # The checkout prefix is stripped but ".." segments are not resolved.
    root = tmp_path.resolve()
    assert (
        normalize_decision_text(
            "/Users/example/dev/synlynk/docs/../docs/design.md", repo_root=root
        )
        == "docs/../docs/design.md"
    )


def test_normalize_rewrites_home_synlynk_dir(tmp_path: Path):
    root = tmp_path.resolve()
    assert (
        normalize_decision_text(
            "/Users/example/work/.synlynk/logs/x.log", repo_root=root
        )
        == ".synlynk/logs/x.log"
    )


def test_normalize_empty_string_is_noop(tmp_path: Path):
    assert normalize_decision_text("", repo_root=tmp_path.resolve()) == ""


def test_normalize_is_idempotent(tmp_path: Path):
    root = tmp_path.resolve()
    samples = [
        "file:///Users/example/dev/synlynk/docs/design.md",
        f"file://{root}/docs/a.md",
        "/Users/example/other/file.txt",
        "docs/design.md",
        "",
    ]
    for sample in samples:
        once = normalize_decision_text(sample, repo_root=root)
        assert normalize_decision_text(once, repo_root=root) == once


def test_rewrite_ignores_unsupported_suffixes(tmp_path: Path):
    decisions = _decisions(tmp_path)
    note = decisions / "note.txt"
    note.write_text("file:///Users/example/dev/synlynk/docs/a.md\n", encoding="utf-8")

    assert rewrite_decision_paths(decisions, repo_root=tmp_path.resolve()) == 0
    assert note.read_text(encoding="utf-8") == (
        "file:///Users/example/dev/synlynk/docs/a.md\n"
    )


def test_rewrite_empty_file_and_missing_fields_are_noops(tmp_path: Path):
    decisions = _decisions(tmp_path)
    empty = decisions / "empty.md"
    bare = decisions / "bare.json"
    empty.write_text("", encoding="utf-8")
    bare.write_text("{}\n", encoding="utf-8")

    assert rewrite_decision_paths(decisions, repo_root=tmp_path.resolve()) == 0
    assert empty.read_text(encoding="utf-8") == ""
    assert bare.read_text(encoding="utf-8") == "{}\n"


def test_rewrite_missing_directory_returns_zero(tmp_path: Path):
    assert (
        rewrite_decision_paths(
            tmp_path / "does-not-exist", repo_root=tmp_path.resolve()
        )
        == 0
    )


def test_rewrite_reaches_nested_records(tmp_path: Path):
    decisions = _decisions(tmp_path)
    nested = decisions / "arc" / "sub"
    nested.mkdir(parents=True)
    leaky = nested / "leaky.md"
    leaky.write_text("see file:///Users/example/dev/synlynk/docs/a.md\n", encoding="utf-8")

    assert rewrite_decision_paths(decisions, repo_root=tmp_path.resolve()) == 1
    assert leaky.read_text(encoding="utf-8") == "see docs/a.md\n"


def test_rewrite_is_idempotent(tmp_path: Path):
    decisions = _decisions(tmp_path)
    leaky = decisions / "leaky.md"
    leaky.write_text("file:///Users/example/dev/synlynk/docs/a.md\n", encoding="utf-8")
    root = tmp_path.resolve()

    assert rewrite_decision_paths(decisions, repo_root=root) == 1
    rewritten = leaky.read_text(encoding="utf-8")
    assert rewritten == "docs/a.md\n"
    assert rewrite_decision_paths(decisions, repo_root=root) == 0
    assert leaky.read_text(encoding="utf-8") == rewritten


@pytest.mark.xfail(
    reason="decision_paths only handles POSIX separators: backslash "
    "checkout paths pass through unchanged instead of becoming repo-relative"
)
def test_normalize_windows_backslash_checkout(tmp_path: Path):
    assert (
        normalize_decision_text(
            "C:\\Users\\example\\synlynk\\docs\\design.md",
            repo_root=tmp_path.resolve(),
        )
        == "docs/design.md"
    )


@pytest.mark.xfail(
    reason="drive-letter prefix survives checkout stripping, mangling "
    "'C:/Users/.../synlynk/docs/a.md' into 'C:docs/a.md' instead of 'docs/a.md'"
)
def test_normalize_windows_drive_forward_slash_checkout(tmp_path: Path):
    assert (
        normalize_decision_text(
            "C:/Users/example/synlynk/docs/design.md",
            repo_root=tmp_path.resolve(),
        )
        == "docs/design.md"
    )
