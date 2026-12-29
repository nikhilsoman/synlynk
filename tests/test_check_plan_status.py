"""Tests for scripts/check_plan_status.py using tmp_path fixtures."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_plan_status.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_plan_status", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_plan_status"] = module
    spec.loader.exec_module(module)
    return module


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def test_valid_status_passes(tmp_path):
    mod = _load()
    _write(tmp_path / "plan-a.md", "---\nstatus: approved\n---\n# Body\n")
    assert mod.find_violations(tmp_path) == []


def test_missing_status_reported(tmp_path):
    mod = _load()
    _write(tmp_path / "plan-a.md", "---\ngoal: goal-12345678\n---\n# Body\n")
    violations = mod.find_violations(tmp_path)
    assert [p.name for p in violations] == ["plan-a.md"]


def test_invalid_status_reported(tmp_path):
    mod = _load()
    _write(tmp_path / "plan-a.md", "---\nstatus: draft\n---\n# Body\n")
    assert [p.name for p in mod.find_violations(tmp_path)] == ["plan-a.md"]


def test_no_frontmatter_reported(tmp_path):
    mod = _load()
    _write(tmp_path / "plan-a.md", "# No header\n")
    assert [p.name for p in mod.find_violations(tmp_path)] == ["plan-a.md"]


def test_main_exit_codes(tmp_path, capsys):
    mod = _load()
    good = tmp_path / "good"
    bad = tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    _write(good / "plan-a.md", "---\nstatus: implemented\n---\n# Body\n")
    _write(bad / "plan-a.md", "---\nstatus: nope\n---\n# Body\n")
    _write(bad / "plan-b.md", "---\nstatus: approved\n---\n# Body\n")
    assert mod.main([str(good)]) == 0
    assert mod.main([str(bad)]) != 0
    out = capsys.readouterr().out
    assert "plan-a.md" in out
    assert "plan-b.md" not in out


def test_main_non_directory_returns_zero_with_stderr(tmp_path, capsys):
    mod = _load()
    missing = tmp_path / "missing"
    assert mod.main([str(missing)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip() == f"plans dir not found: {missing}"
