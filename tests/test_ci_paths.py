"""Tests for synlynk.ci_paths public functions."""

import json
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest

from synlynk.ci_paths import (
    is_bookkeeping_only,
    is_bookkeeping_path,
    select_test_paths,
    spec_plan_test_paths,
)


@pytest.mark.parametrize("test_paths", [["tests/"], ["tests/test_selftest.py", "tests/test_ci_paths.py"]])
def test_ci_schedules_state_sensitive_files_together(monkeypatch, test_paths):
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/test.yml"
    run_tests = workflow.read_text().split("- &run-tests", 1)[1]
    script = dedent(run_tests.split("python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0])
    calls = []
    monkeypatch.setenv("TEST_PATHS", json.dumps(test_paths))
    monkeypatch.delenv("CI_TEST_SUITE", raising=False)
    monkeypatch.setattr(subprocess, "run", lambda args, *, check: calls.append(args))

    exec(compile(script, str(workflow), "exec"), {})

    by_distribution = {args[args.index("--dist") + 1]: args for args in calls}
    sensitive = "tests/test_selftest.py"
    assert sensitive in by_distribution["loadfile"]
    if test_paths == ["tests/"]:
        assert f"--ignore={sensitive}" in by_distribution["load"]
    else:
        assert "tests/test_ci_paths.py" in by_distribution["load"]
        assert sensitive not in by_distribution["load"]


# --- is_bookkeeping_path: exact exempt set ---


def test_exact_exempt_files_are_bookkeeping():
    for path in (
        "CHANGELOG.md",
        ".gitattributes",
        ".gitignore",
        "roadmap.md",
        "todo.md",
        ".synlynk/config.json",
    ):
        assert is_bookkeeping_path(path) is True


def test_exact_exempt_with_surrounding_whitespace():
    assert is_bookkeeping_path("  CHANGELOG.md\n") is True


def test_exact_exempt_with_backslash_separator():
    assert is_bookkeeping_path(".synlynk\\config.json") is True


def test_exact_exempt_is_case_sensitive():
    assert is_bookkeeping_path("changelog.md") is False
    assert is_bookkeeping_path("Roadmap.md") is False


def test_exact_exempt_with_trailing_slash_is_not_bookkeeping():
    assert is_bookkeeping_path("CHANGELOG.md/") is False


# --- is_bookkeeping_path: prefixes ---


def test_prefix_exempt_dirs_are_bookkeeping():
    assert is_bookkeeping_path("project-docs/costs.md") is True
    assert is_bookkeeping_path("project-docs/nested/dir/note.md") is True
    assert is_bookkeeping_path("docs/blog/post.md") is True
    assert is_bookkeeping_path("docs/brainstorm/idea.md") is True


def test_prefix_without_trailing_slash_is_not_bookkeeping():
    assert is_bookkeeping_path("project-docs") is False
    assert is_bookkeeping_path("docs/blog") is False


def test_prefix_match_is_case_sensitive():
    assert is_bookkeeping_path("PROJECT-DOCS/note.md") is False


def test_backslash_normalizes_to_prefix_match():
    assert is_bookkeeping_path("project-docs\\note.md") is True


# --- is_bookkeeping_path: non-exempt ---


def test_specs_plans_readme_and_other_markdown_are_not_bookkeeping():
    assert is_bookkeeping_path("docs/superpowers/specs/foo.md") is False
    assert is_bookkeeping_path("docs/superpowers/plans/foo.md") is False
    assert is_bookkeeping_path("README.md") is False
    assert is_bookkeeping_path("docs/other.md") is False


def test_source_files_are_not_bookkeeping():
    assert is_bookkeeping_path("synlynk/ci_paths.py") is False
    assert is_bookkeeping_path("tests/test_ci_paths.py") is False


def test_empty_dot_and_slash_are_not_bookkeeping():
    assert is_bookkeeping_path("") is False
    assert is_bookkeeping_path("   ") is False
    assert is_bookkeeping_path(".") is False
    assert is_bookkeeping_path("/") is False


# --- is_bookkeeping_only ---


def test_empty_list_is_not_bookkeeping_only():
    assert is_bookkeeping_only([]) is False


def test_all_blank_entries_is_not_bookkeeping_only():
    assert is_bookkeeping_only(["", "   ", "\n"]) is False


def test_all_exempt_is_bookkeeping_only():
    assert (
        is_bookkeeping_only(["project-docs/a.md", "CHANGELOG.md", "docs/blog/p.md"])
        is True
    )


def test_single_exempt_is_bookkeeping_only():
    assert is_bookkeeping_only(["todo.md"]) is True


def test_single_non_exempt_is_not_bookkeeping_only():
    assert is_bookkeeping_only(["synlynk/ci_paths.py"]) is False


def test_mixed_exempt_and_source_is_not_bookkeeping_only():
    assert is_bookkeeping_only(["project-docs/a.md", "synlynk/x.py"]) is False


def test_blank_entries_are_ignored():
    assert is_bookkeeping_only(["project-docs/a.md", "  "]) is True


def test_accepts_path_objects_and_generators():
    assert is_bookkeeping_only([Path("todo.md"), Path("project-docs/a.md")]) is True
    assert is_bookkeeping_only(p for p in ["todo.md", "roadmap.md"]) is True
    assert is_bookkeeping_only(p for p in []) is False


def test_spec_plan_files_are_not_bookkeeping_only():
    assert is_bookkeeping_only(["docs/superpowers/specs/foo.md"]) is False


# --- spec_plan_test_paths ---


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_spec_plan_test_paths_finds_direct_reference(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "x = 'docs/superpowers/specs/foo'\n")
    _write(tmp_path / "tests" / "test_b.py", "print('hello')\n")
    assert spec_plan_test_paths(tmp_path) == ["tests/test_a.py"]


def test_spec_plan_test_paths_finds_plans_reference(tmp_path):
    _write(tmp_path / "tests" / "test_p.py", "# docs/superpowers/plans/bar\n")
    assert spec_plan_test_paths(tmp_path) == ["tests/test_p.py"]


def test_spec_plan_test_paths_finds_quoted_tuple_reference(tmp_path):
    _write(
        tmp_path / "tests" / "test_q.py",
        "'docs', 'superpowers', 'specs'\n",
    )
    assert spec_plan_test_paths(tmp_path) == ["tests/test_q.py"]


def test_spec_plan_test_paths_ignores_non_test_files(tmp_path):
    _write(tmp_path / "tests" / "helpers.py", "docs/superpowers/specs/foo\n")
    _write(tmp_path / "tests" / "test_ok.py", "docs/superpowers/specs/foo\n")
    assert spec_plan_test_paths(tmp_path) == ["tests/test_ok.py"]


def test_spec_plan_test_paths_includes_nested_and_sorts(tmp_path):
    _write(tmp_path / "tests" / "sub" / "test_z.py", "docs/superpowers/plans/x\n")
    _write(tmp_path / "tests" / "test_a.py", "docs/superpowers/specs/y\n")
    assert spec_plan_test_paths(tmp_path) == [
        "tests/sub/test_z.py",
        "tests/test_a.py",
    ]


def test_spec_plan_test_paths_no_match_returns_empty(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "print('nothing')\n")
    assert spec_plan_test_paths(tmp_path) == []


def test_spec_plan_test_paths_missing_tests_dir_returns_empty(tmp_path):
    assert spec_plan_test_paths(tmp_path) == []


def test_spec_plan_test_paths_does_not_match_specs_prefix_word(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "docs/superpowers/specsfoo\n")
    assert spec_plan_test_paths(tmp_path) == []


def test_spec_plan_test_paths_invalid_utf8_raises(tmp_path):
    target = tmp_path / "tests" / "test_bad.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"\xff\xfe invalid \x00 docs/superpowers/specs/x")
    with pytest.raises(UnicodeDecodeError):
        spec_plan_test_paths(tmp_path)


# --- select_test_paths ---


def test_select_empty_diff_runs_full_suite(tmp_path):
    assert select_test_paths([], tmp_path) == ["tests/"]


def test_select_non_spec_diff_runs_full_suite(tmp_path):
    assert select_test_paths(["synlynk/x.py"], tmp_path) == ["tests/"]


def test_select_mixed_spec_and_source_runs_full_suite(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "docs/superpowers/specs/x\n")
    changed = ["docs/superpowers/specs/foo.md", "synlynk/x.py"]
    assert select_test_paths(changed, tmp_path) == ["tests/"]


def test_select_spec_only_returns_matching_tests(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "docs/superpowers/specs/x\n")
    _write(tmp_path / "tests" / "test_b.py", "print(1)\n")
    changed = ["docs/superpowers/specs/foo.md", "docs/superpowers/plans/bar.md"]
    assert select_test_paths(changed, tmp_path) == ["tests/test_a.py"]


def test_select_spec_only_without_matches_runs_full_suite(tmp_path):
    _write(tmp_path / "tests" / "test_b.py", "print(1)\n")
    assert select_test_paths(["docs/superpowers/specs/foo.md"], tmp_path) == ["tests/"]


def test_select_spec_prefix_without_slash_runs_full_suite(tmp_path):
    _write(tmp_path / "tests" / "test_a.py", "docs/superpowers/specs/x\n")
    assert select_test_paths(["docs/superpowers/specs"], tmp_path) == ["tests/"]


def test_select_bookkeeping_only_diff_runs_full_suite(tmp_path):
    assert select_test_paths(["project-docs/a.md"], tmp_path) == ["tests/"]


def test_select_non_string_entries_raise_attribute_error(tmp_path):
    with pytest.raises(AttributeError):
        select_test_paths([Path("docs/superpowers/specs/foo.md")], tmp_path)
