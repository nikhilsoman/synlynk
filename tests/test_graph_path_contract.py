# tests/test_graph_path_contract.py
import os
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from synlynk import scan

pytestmark = pytest.mark.usefixtures("no_stub_graphify_extract")


def _git_repo(path):
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    (path / "a.py").write_text("def a():\n    return 1\n")
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
        cwd=path, check=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_read_git_head_commit_direct_returns_real_sha(tmp_path):
    expected = _git_repo(tmp_path)
    assert scan._read_git_head_commit_direct(str(tmp_path)) == expected


def test_extract_passes_store_dir_not_graphify_out_as_out(tmp_path):
    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    (out_dir / "graph.json").write_text('{"nodes": [], "links": []}')
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return MagicMock(returncode=0, stdout="", stderr="")

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", side_effect=fake_run), \
         patch("synlynk.graph_cache.write_traversal_cache"):
        assert scan._run_graphify_extract(str(tmp_path)) is True

    cmd = captured["cmd"]
    assert cmd[cmd.index("--out") + 1] == str(tmp_path / ".synlynk")


def test_extract_removes_nested_graphify_out_from_old_layout(tmp_path):
    nested = tmp_path / ".synlynk" / "graphify-out" / "graphify-out"
    nested.mkdir(parents=True)
    (nested / "graph.json").write_text("{}")
    outer = tmp_path / ".synlynk" / "graphify-out"
    (outer / "graph.json").write_text('{"nodes": [], "links": []}')

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")), \
         patch("synlynk.graph_cache.write_traversal_cache"):
        scan._run_graphify_extract(str(tmp_path))

    assert not nested.exists()


def test_extract_fails_loudly_when_artifact_missing(tmp_path):
    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")), \
         patch("synlynk.scan._emit_graphify_extract_failed") as emitted:
        assert scan._run_graphify_extract(str(tmp_path)) is False
    assert "no graph" in emitted.call_args.args[1]


def test_locate_graph_artifact_requires_file(tmp_path):
    store = tmp_path / ".synlynk"
    (store / "graphify-out").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        scan.locate_graph_artifact(str(store))
    (store / "graphify-out" / "graph.json").write_text("{}")
    assert scan.locate_graph_artifact(str(store)).endswith("graphify-out/graph.json")
