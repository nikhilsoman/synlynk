"""Static guard against tests accidentally opening the shared state database."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest


class _SourceSegments:
    """Cache parser-compatible UTF-8 lines for AST byte offsets."""

    def __init__(self, source: str):
        self._lines = re.findall(rb"[^\r\n]*(?:\r\n|\r|\n|$)", source.encode("utf-8"))

    def get(self, node: ast.AST):
        try:
            if node.end_lineno is None or node.end_col_offset is None:
                return None
            start, end = node.lineno - 1, node.end_lineno - 1
            col, end_col = node.col_offset, node.end_col_offset
        except AttributeError:
            return None
        if start == end:
            return self._lines[start][col:end_col].decode("utf-8")
        parts = [self._lines[start][col:], *self._lines[start + 1:end], self._lines[end][:end_col]]
        return b"".join(parts).decode("utf-8")


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_cached_source_segments_match_ast_for_unicode_and_multiline(newline):
    source = newline.join(["def test_é():", "    value = (", "        '☃'", "    )", "    return value", ""])
    tree = ast.parse(source)
    segments = _SourceSegments(source)
    for node in ast.walk(tree):
        assert segments.get(node) == ast.get_source_segment(source, node)


def test_cached_source_segments_preserve_form_feed_and_missing_positions():
    source = "def test_x():\n\f    value = '✓'\n\f    return value\n"
    tree = ast.parse(source)
    segments = _SourceSegments(source)
    for node in ast.walk(tree):
        assert segments.get(node) == ast.get_source_segment(source, node)
    assert segments.get(ast.Name(id="x")) is None


def test_cached_segments_do_not_resplit_on_each_extraction(monkeypatch):
    source = "def test_x():\n    return 1\n"
    tree = ast.parse(source)
    segments = _SourceSegments(source)
    monkeypatch.setattr(ast, "get_source_segment", lambda *args: pytest.fail("uncached extraction"))
    assert segments.get(tree.body[0]).startswith("def test_x")
    assert segments.get(tree.body[0].body[0]) == "return 1"


def test_cached_segments_match_partial_position_behavior():
    source = "x = 1\n"
    node = ast.parse(source).body[0]
    node.col_offset = None
    assert _SourceSegments(source).get(node) == ast.get_source_segment(source, node)
    node.lineno = None
    with pytest.raises(TypeError):
        _SourceSegments(source).get(node)


def _function_nodes(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            yield node


def _source_has_isolation(
    node: ast.AST,
    segments: _SourceSegments,
    fixture_names: set[str],
    has_global_fixture: bool = False,
) -> bool:
    """Recognize the supported per-test DB isolation idioms."""
    text = segments.get(node) or ""
    return has_global_fixture or any(
        marker in text
        for marker in (
            "SYNLYNK_STATE_DB_PATH",
            "SYNLYNK_DB_PATH",
            "tmp_path",
            "project_dir",
            "monkeypatch.setattr(\"synlynk",
            "monkeypatch.setattr(synlynk",
            "patch(\"synlynk",
            "SYNLYNK_ALLOW_SHARED_STATE_DB",
        )
    ) or bool(fixture_names.intersection(_function_arguments(node)))


def _function_arguments(node: ast.AST) -> set[str]:
    arguments = getattr(node, "args", None)
    if arguments is None:
        return set()
    return {arg.arg for arg in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)}


def find_unisolated_db_tests(test_root: Path) -> list[str]:
    """Return test functions that can reach a non-isolated on-disk DB."""
    offenders: list[str] = []
    for path in sorted(test_root.glob("test_*.py")):
        source = path.read_text()
        tree = ast.parse(source, filename=str(path))
        segments = _SourceSegments(source)
        fixture_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(
                (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Name)
                    and dec.func.id == "fixture"
                )
                or (
                    isinstance(dec, ast.Attribute)
                    and isinstance(dec.value, ast.Name)
                    and dec.value.id == "pytest"
                    and dec.attr == "fixture"
                )
                for dec in node.decorator_list
            )
            and _source_has_isolation(node, segments, set())
        }
        # tests/conftest.py applies this fixture to every test in the suite.
        has_global_fixture = path.parent.joinpath("conftest.py").exists()
        for node in _function_nodes(tree):
            calls_db = False
            for child in ast.walk(node):
                if not isinstance(child, ast.Call):
                    continue
                if isinstance(child.func, ast.Name) and child.func.id == "_get_db":
                    calls_db = True
                elif isinstance(child.func, ast.Attribute) and child.func.attr == "_get_db":
                    calls_db = True
                elif (
                    isinstance(child.func, ast.Attribute)
                    and child.func.attr == "connect"
                    and isinstance(child.func.value, ast.Name)
                    and child.func.value.id == "sqlite3"
                ):
                    argument = segments.get(child.args[0]) if child.args else ""
                    if argument and ":memory:" not in argument and "tmp_path" not in argument:
                        calls_db = True
            if calls_db and not _source_has_isolation(
                node, segments, fixture_names, has_global_fixture
            ):
                offenders.append(f"{path.relative_to(test_root)}::{node.name}")
    return offenders


def test_all_db_tests_are_isolated():
    offenders = find_unisolated_db_tests(Path(__file__).parent)
    assert not offenders, (
        "Tests opening a resolved state DB must use SYNLYNK_STATE_DB_PATH, "
        "a tmp_path DB, or an explicit DB mock; offending functions:\n- "
        + "\n- ".join(offenders)
    )


def test_meta_test_catches_synthetic_unisolated_test(tmp_path):
    synthetic = tmp_path / "test_synthetic_bad.py"
    synthetic.write_text(
        "import sqlite3\n"
        "from synlynk import _get_db\n\n"
        "def test_bad():\n"
        "    _get_db()\n"
        "    sqlite3.connect('state.db')\n"
    )
    assert find_unisolated_db_tests(tmp_path) == ["test_synthetic_bad.py::test_bad"]


def test_guard_preserves_fixture_and_global_isolation_rules(tmp_path):
    test_file = tmp_path / "test_rules.py"
    test_file.write_text(
        "import sqlite3\nimport pytest\n"
        "@pytest.fixture\ndef isolated(tmp_path):\n    return tmp_path\n"
        "def test_bad():\n    sqlite3.connect('shared.db')\n"
        "def test_good(isolated):\n    sqlite3.connect('shared.db')\n"
        "def test_memory():\n    sqlite3.connect(':memory:')\n"
    )
    assert find_unisolated_db_tests(tmp_path) == ["test_rules.py::test_bad"]
    (tmp_path / "conftest.py").write_text("# existing global-fixture assumption\n")
    assert find_unisolated_db_tests(tmp_path) == []
