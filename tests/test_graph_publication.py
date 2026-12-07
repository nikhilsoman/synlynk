# tests/test_graph_publication.py
import hashlib
import json
import multiprocessing
import os
import shutil
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from synlynk import graph_generation, scan
from synlynk.graph_generation import current_generation, graph_provenance, publish_generation, writer_lock
from synlynk.graph_schema import GraphSchemaError, load_repo_graph, resolve_graph_path
from synlynk.graph_status import GraphStatus, evaluate_graph
from tests.graphify_fixture import GOOD_GRAPH, git, make_fixture_repo, stage_generation

pytestmark = pytest.mark.usefixtures("no_stub_graphify_extract")


def _publish(root, name, **kw):
    with writer_lock(str(root)):
        return publish_generation(str(root), stage_generation(root, name, **kw), name)


def _publish_generation_with_docgraph(root, name="g1"):
    repo = make_fixture_repo(root, files={"a.py": "def f():\n    return 1\n"})
    head = git(repo, "rev-parse", "HEAD")
    staging = stage_generation(repo, name, manifest={"commit": head})
    docgraph = staging / "docgraph.json"
    docgraph.write_text(json.dumps({"documents": []}))
    manifest_path = staging / "generation.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["artifacts"]["docgraph.json"] = hashlib.sha256(docgraph.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with writer_lock(str(repo)):
        publish_generation(str(repo), staging, name)
    return repo, head


def test_publish_switches_pointer_and_consumers_follow(tmp_path):
    _publish(tmp_path, "g1")
    assert current_generation(str(tmp_path)) == "g1"
    assert json.loads(open(resolve_graph_path(str(tmp_path))).read()) == GOOD_GRAPH
    assert (tmp_path / ".synlynk/graphify-out/graph.json").is_file()       # legacy mirror
    assert (tmp_path / ".synlynk/graphify-out/GENERATION").read_text().strip() == "g1"


def test_publish_requires_the_writer_lock(tmp_path):
    with pytest.raises(RuntimeError, match="lock"):
        publish_generation(str(tmp_path), stage_generation(tmp_path, "g1"), "g1")


def test_republishing_same_id_never_deletes_the_published_generation(tmp_path):
    _publish(tmp_path, "g1")
    final = tmp_path / ".synlynk/graph/generations/g1"
    marker = final / "keep.txt"
    marker.write_text("x")
    _publish(tmp_path, "g1")                      # identical content-addressed id: staging discarded
    assert marker.exists() and current_generation(str(tmp_path)) == "g1"


def test_failed_validation_keeps_prior_generation(tmp_path):
    _publish(tmp_path, "g1")
    with pytest.raises(ValueError):
        _publish(tmp_path, "g2", graph={"nodes": "x", "links": []})
    assert current_generation(str(tmp_path)) == "g1"
    assert not (tmp_path / ".synlynk/graph/generations/g2").exists()


def test_pointer_replace_atomicity_preserves_prior_on_failure(tmp_path, monkeypatch):
    _publish(tmp_path, "g1")
    assert not list((tmp_path / ".synlynk/graph").glob("*.tmp*"))
    assert not list((tmp_path / ".synlynk/graphify-out").glob("*.tmp*"))

    real_replace = os.replace

    def fail_on_pointer_replace(src, dst):
        if str(dst).endswith("current.json"):
            raise OSError("simulated crash during pointer replace")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_on_pointer_replace)
    with pytest.raises(OSError, match="simulated crash"):
        _publish(tmp_path, "g2")

    assert current_generation(str(tmp_path)) == "g1"
    assert load_repo_graph(str(tmp_path)) is not None
    assert not list((tmp_path / ".synlynk/graph").glob("*.tmp*"))


def test_dirty_fingerprint_marker_write_is_atomic(tmp_path, monkeypatch):
    scan._DIRTY_EXTRACT_FINGERPRINTS.clear()
    scan._write_dirty_fingerprint_marker(str(tmp_path), "fp1")
    assert scan._read_dirty_fingerprint_marker(str(tmp_path)) == "fp1"
    assert not list((tmp_path / ".synlynk/graph").glob("*.tmp*"))

    real_replace = os.replace

    def fail_marker_replace(src, dst):
        if str(dst).endswith("dirty-fingerprint.json"):
            raise OSError("simulated disk full")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_marker_replace)
    scan._write_dirty_fingerprint_marker(str(tmp_path), "fp2")
    marker_text = (tmp_path / ".synlynk/graph/dirty-fingerprint.json").read_text()
    assert json.loads(marker_text) == {"fingerprint": "fp1"}
    assert not list((tmp_path / ".synlynk/graph").glob("*.tmp*"))


def test_tampered_graph_fails_closed(tmp_path):
    _publish(tmp_path, "g1")
    (tmp_path / ".synlynk/graph/generations/g1/graph.json").write_text(json.dumps({"nodes": [], "links": []}))
    with pytest.raises(GraphSchemaError, match="hash"):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None


def test_tampered_listed_docgraph_makes_generation_unavailable(tmp_path):
    repo, head = _publish_generation_with_docgraph(tmp_path)
    (repo / ".synlynk/graph/generations/g1/docgraph.json").write_text("{}")

    result = evaluate_graph(str(repo), head)

    assert result.status is GraphStatus.UNAVAILABLE
    assert result.reasons == ["published docgraph.json hash does not match its manifest"]
    assert graph_provenance(str(repo))["status"] == "unavailable"


def test_missing_listed_docgraph_makes_generation_unavailable(tmp_path):
    repo, head = _publish_generation_with_docgraph(tmp_path)
    (repo / ".synlynk/graph/generations/g1/docgraph.json").unlink()

    result = evaluate_graph(str(repo), head)

    assert result.status is GraphStatus.UNAVAILABLE
    assert "docgraph.json" in result.reasons[0]


def test_unlisted_extra_generation_file_is_ignored(tmp_path):
    repo, head = _publish_generation_with_docgraph(tmp_path)
    (repo / ".synlynk/graph/generations/g1/debug.log").write_text("not an artifact")

    assert evaluate_graph(str(repo), head).status is GraphStatus.CURRENT


def test_corrupt_pointer_or_manifest_fails_closed(tmp_path):
    _publish(tmp_path, "g1")
    pointer = tmp_path / ".synlynk/graph/current.json"
    pointer.write_text("{corrupt")
    with pytest.raises(GraphSchemaError):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None

    pointer.write_text(json.dumps({"generation": "g1"}))
    (tmp_path / ".synlynk/graph/generations/g1/generation.json").write_text("{corrupt")
    with pytest.raises(GraphSchemaError):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None


def test_pointer_to_missing_generation_does_not_fall_back_to_legacy(tmp_path):
    _publish(tmp_path, "g1")
    shutil.rmtree(tmp_path / ".synlynk/graph/generations/g1")
    with pytest.raises(GraphSchemaError):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None    # legacy mirror still exists, must NOT be used


def test_legacy_path_used_only_when_no_pointer_exists(tmp_path):
    out = tmp_path / ".synlynk/graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(GOOD_GRAPH))
    assert resolve_graph_path(str(tmp_path)).endswith("graphify-out/graph.json")
    assert load_repo_graph(str(tmp_path)) is not None


def test_unsupported_platform_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_generation, "fcntl", None)
    with pytest.raises(RuntimeError, match="POSIX"):
        with writer_lock(str(tmp_path)):
            pass


def _hold(path, q):
    with writer_lock(path, timeout=5):
        q.put("held")
        q.get()


def test_second_process_times_out_while_lock_held(tmp_path):
    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_hold, args=(str(tmp_path), q))
    p.start()
    try:
        assert q.get(timeout=5) == "held"
        with pytest.raises(TimeoutError):
            with writer_lock(str(tmp_path), timeout=0.3):
                pass
    finally:
        q.put("release")
        p.join(5)


def test_concurrent_extract_fails_closed_when_lock_held(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    orig_lock = graph_generation.writer_lock
    monkeypatch.setattr(graph_generation, "writer_lock", lambda r: orig_lock(r, timeout=0.2))

    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_hold, args=(str(repo), q))
    p.start()
    try:
        assert q.get(timeout=5) == "held"
        with patch("synlynk.scan.is_tool_available", return_value=True), \
             patch("synlynk.scan.graphify_version", return_value="0.9.67"):
            assert scan._run_graphify_extract(str(repo)) is False
    finally:
        q.put("release")
        p.join(5)

    assert current_generation(str(repo)) == ""
    sentinel = (repo / ".synlynk" / "sentinel.md").read_text()
    assert "holds the lock" in sentinel


def test_inputs_changed_during_extract_publishes_nothing(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    _publish(repo, "g1", manifest={"commit": head})

    real_run = subprocess.run

    def mutating_extract(cmd, **kwargs):
        if isinstance(cmd, list) and cmd[:2] == ["graphify", "extract"]:
            out = cmd[cmd.index("--out") + 1]
            gout = os.path.join(out, "graphify-out")
            os.makedirs(gout, exist_ok=True)
            with open(os.path.join(gout, "graph.json"), "w") as fh:
                json.dump(GOOD_GRAPH, fh)
            # Mutate an in-scope file mid-extraction
            (repo / "pkg" / "m.py").write_text("def mutated():\n    return 99\n")
            return MagicMock(returncode=0, stdout="", stderr="")
        return real_run(cmd, **kwargs)

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("synlynk.scan.graphify_version", return_value="0.9.67"), \
         patch("subprocess.run", side_effect=mutating_extract):
        assert scan._run_graphify_extract(str(repo)) is False

    assert current_generation(str(repo)) == "g1"
    assert evaluate_graph(str(repo), head).status is GraphStatus.STALE
    sentinel = (repo / ".synlynk" / "sentinel.md").read_text()
    assert "worktree changed during extraction" in sentinel


def test_unsupported_graphify_version_refuses(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("synlynk.scan.graphify_version", return_value="0.8.0"), \
         patch("subprocess.run") as mock_run:
        assert scan._run_graphify_extract(str(repo)) is False
        mock_run.assert_not_called()

    assert current_generation(str(repo)) == ""
    sentinel = (repo / ".synlynk" / "sentinel.md").read_text()
    assert "unsupported graphify version 0.8.0" in sentinel
    assert (repo / ".synlynk" / "docgraph.json").is_file()


def test_resolve_release_id_prefers_tag_then_commit(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")

    assert scan._resolve_release_id(str(repo)) == head[:12]

    real_run = subprocess.run

    def tagged_run(cmd, **kwargs):
        if isinstance(cmd, list) and cmd[:3] == ["git", "describe", "--tags"]:
            return MagicMock(returncode=0, stdout="v0.41.2\n", stderr="")
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", tagged_run)
    assert scan._resolve_release_id(str(repo)) == "v0.41.2"
