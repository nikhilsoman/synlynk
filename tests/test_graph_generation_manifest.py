# tests/test_graph_generation_manifest.py
import json
import subprocess

from synlynk.graph_generation import build_manifest, fingerprint, generation_id


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("def a():\n    return 1\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "x.md").write_text("# x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"], cwd=tmp_path, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()


def _graph(tmp_path, files, name="graph.json"):
    p = tmp_path / name
    p.write_text(json.dumps({"nodes": [{"id": f"n{i}", "source_file": f} for i, f in enumerate(files)], "links": []}))
    return p


def test_manifest_binds_snapshot_coverage_and_hashes(tmp_path):
    head = _repo(tmp_path)
    m = build_manifest(str(tmp_path), _graph(tmp_path, ["a.py"]), extractor="graphify 0.9.67", release_id="v0.0.1")
    assert m["commit"] == head and m["release_id"] == "v0.0.1" and m["worktree_clean"] is True
    assert m["fingerprint"] == fingerprint(str(tmp_path)) and len(m["fingerprint"]) == 64
    assert m["extractor"] == "graphify 0.9.67" and m["adapter_version"] == 1
    assert m["coverage"] == {"total": 1, "covered": 1, "missing": [], "empty_accounted": []}
    assert len(m["artifacts"]["graph.json"]) == 64
    assert m["files"]["a.py"] and "docs/x.md" not in m["files"]
    assert m["exclude_rules"]["path_prefixes"]


def test_missing_files_are_listed_not_dropped(tmp_path):
    _repo(tmp_path)
    m = build_manifest(str(tmp_path), _graph(tmp_path, []), extractor="g", release_id="x")
    assert m["coverage"]["missing"] == ["a.py"]


def test_in_scope_edit_or_untracked_file_marks_worktree_dirty(tmp_path):
    _repo(tmp_path)
    g = _graph(tmp_path, ["a.py"])
    (tmp_path / "docs" / "y.md").write_text("irrelevant")          # out of scope: still clean
    assert build_manifest(str(tmp_path), g, extractor="g", release_id="x")["worktree_clean"] is True
    (tmp_path / "new.py").write_text("x = 1\n")                     # untracked in-scope: Graphify would scan it
    assert build_manifest(str(tmp_path), g, extractor="g", release_id="x")["worktree_clean"] is False


def test_fingerprint_changes_when_an_untracked_in_scope_file_is_edited(tmp_path):
    _repo(tmp_path)
    (tmp_path / "new.py").write_text("x = 1\n")
    before = fingerprint(str(tmp_path))
    (tmp_path / "new.py").write_text("x = 2\n")        # same path list, different content
    assert fingerprint(str(tmp_path)) != before


def test_fingerprint_changes_when_an_in_scope_file_changes(tmp_path):
    _repo(tmp_path)
    before = fingerprint(str(tmp_path))
    assert fingerprint(str(tmp_path)) == before
    (tmp_path / "a.py").write_text("def a():\n    return 2\n")
    assert fingerprint(str(tmp_path)) != before


def test_generation_id_includes_graph_content_and_inputs(tmp_path):
    head = _repo(tmp_path)
    g1 = _graph(tmp_path, ["a.py"])
    m1 = build_manifest(str(tmp_path), g1, extractor="g", release_id="x")
    assert generation_id(m1) == generation_id(build_manifest(str(tmp_path), g1, extractor="g", release_id="x"))
    assert generation_id(m1).startswith(head[:12])
    g2 = _graph(tmp_path, [])                                        # same files/commit, different graph content
    assert generation_id(build_manifest(str(tmp_path), g2, extractor="g", release_id="x")) != generation_id(m1)


def test_generation_id_changes_when_untracked_in_scope_file_edited_with_same_graph(tmp_path):
    _repo(tmp_path)
    g = _graph(tmp_path, ["a.py"])
    (tmp_path / "new.py").write_text("x = 1\n")
    m1 = build_manifest(str(tmp_path), g, extractor="g", release_id="x")
    (tmp_path / "new.py").write_text("x = 2\n")
    m2 = build_manifest(str(tmp_path), g, extractor="g", release_id="x")
    assert m1["artifacts"] == m2["artifacts"]
    assert m1["fingerprint"] != m2["fingerprint"]
    assert generation_id(m1) != generation_id(m2)
