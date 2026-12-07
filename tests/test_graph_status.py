# tests/test_graph_status.py
import json
import subprocess

from synlynk.graph_status import GraphStatus, evaluate_graph


def _repo(tmp_path, files=("a.py", "b.py")):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for f in files:
        (tmp_path / f).write_text("def f():\n    return 1\n")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                   cwd=tmp_path, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path,
                          capture_output=True, text=True, check=True).stdout.strip()


def _graph(tmp_path, stamp, covered=("a.py", "b.py"), raw=None):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True, exist_ok=True)
    doc = raw if raw is not None else {
        "nodes": [{"id": f"n{i}", "source_file": f} for i, f in enumerate(covered)],
        "links": [], "built_at_commit": stamp,
    }
    (out / "graph.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))


def test_current_when_valid_matching_and_fully_covered(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head)
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.CURRENT and not r.stale and not r.partial


def test_stale_when_stamp_differs(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, "old")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE and r.stale and not r.partial


def test_stale_and_partial_are_both_reported(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, "old", covered=["a.py"])
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE and r.stale and r.partial
    assert any("missing from graph" in x for x in r.reasons) and any("built at" in x for x in r.reasons)


def test_matching_stamp_is_not_enough_if_files_are_missing(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head, covered=["a.py"])
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.PARTIAL and r.coverage.missing == ["b.py"]


def test_one_missing_file_in_ten_is_partial_not_current(tmp_path):
    names = [f"m{i}.py" for i in range(10)]
    head = _repo(tmp_path, files=names); _graph(tmp_path, head, covered=names[:9])
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.PARTIAL   # 90% is not current


def test_empty_source_file_is_accounted_for(tmp_path):
    head = _repo(tmp_path)
    (tmp_path / "pkg").mkdir(); (tmp_path / "pkg" / "__init__.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "e"], cwd=tmp_path, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()
    _graph(tmp_path, head)                                   # no node for the empty __init__.py
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.CURRENT


def test_unavailable_when_graph_missing(tmp_path):
    head = _repo(tmp_path)
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.UNAVAILABLE


def test_corrupt_graph_is_unavailable_even_with_matching_stamp(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head, raw="{corrupt")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.UNAVAILABLE and "cannot read graph" in r.reasons[0]


def test_inventory_failure_is_unavailable_not_current(tmp_path):
    # not a git repo -> git ls-files fails; must never read as "0 files, 100% covered"
    _graph(tmp_path, "x", raw={"nodes": [], "links": [], "built_at_commit": "x"})
    r = evaluate_graph(str(tmp_path), "x")
    assert r.status is GraphStatus.UNAVAILABLE and "inventory" in r.reasons[0]


def test_zero_in_scope_files_is_unavailable(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"], cwd=tmp_path, check=True)
    _graph(tmp_path, "x", raw={"nodes": [], "links": [], "built_at_commit": "x"})
    assert evaluate_graph(str(tmp_path), "x").status is GraphStatus.UNAVAILABLE


def test_dangling_edges_make_graph_partial(tmp_path):
    head = _repo(tmp_path)
    _graph(tmp_path, head, raw={"nodes": [{"id": "n", "source_file": "a.py"}, {"id": "m", "source_file": "b.py"}],
                                "links": [{"source": "n", "target": "ghost", "relation": "calls"}],
                                "built_at_commit": head})
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.PARTIAL


def test_skip_env_never_asserts_current_and_reports_truth(tmp_path, monkeypatch):
    head = _repo(tmp_path)
    monkeypatch.setenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", "1")
    from synlynk.scan import ensure_graph_for_head, ensure_graph_status_for_head
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.UNAVAILABLE   # no graph: truth
    assert ensure_graph_for_head(str(tmp_path)) is True                                    # legacy opt-out bool only
    _graph(tmp_path, head)
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.CURRENT       # skip only suppresses rebuild


def test_missing_extractor_leaves_status_truthful(tmp_path, monkeypatch, no_stub_graphify_extract):
    head = _repo(tmp_path); _graph(tmp_path, "old")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head
    with patch("synlynk.scan.is_tool_available", return_value=False), \
         patch("synlynk.scan.install_tool", return_value=False):
        assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.STALE


def test_greenfield_repo_is_unavailable(tmp_path):
    from synlynk.scan import classify_workspace, ensure_graph_status_for_head

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("# demo\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    assert classify_workspace(str(tmp_path)) == "greenfield"
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.UNAVAILABLE


def test_greenfield_legacy_bool_true_while_status_unavailable(tmp_path, monkeypatch):
    from synlynk.scan import classify_workspace, ensure_graph_for_head, ensure_graph_status_for_head

    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("# demo\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    assert classify_workspace(str(tmp_path)) == "greenfield"
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.UNAVAILABLE
    assert ensure_graph_for_head(str(tmp_path)) is True


def test_partial_graph_does_not_reextract_across_consecutive_calls(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head

    head = _repo(tmp_path)
    _graph(tmp_path, head, covered=["a.py"])
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    with patch("synlynk.scan._run_graphify_extract", return_value=True) as mock_extract:
        first = ensure_graph_status_for_head(str(tmp_path))
        second = ensure_graph_status_for_head(str(tmp_path))
    assert first.status is GraphStatus.PARTIAL
    assert second.status is GraphStatus.PARTIAL
    mock_extract.assert_not_called()


def test_stale_graph_triggers_one_extract_call(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head

    _repo(tmp_path)
    _graph(tmp_path, "old")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    with patch("synlynk.scan._run_graphify_extract", return_value=True) as mock_extract:
        result = ensure_graph_status_for_head(str(tmp_path))
    assert result.status is GraphStatus.STALE
    mock_extract.assert_called_once_with(str(tmp_path))


def test_unavailable_graph_triggers_one_extract_call(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head

    _repo(tmp_path)
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    with patch("synlynk.scan._run_graphify_extract", return_value=True) as mock_extract:
        result = ensure_graph_status_for_head(str(tmp_path))
    assert result.status is GraphStatus.UNAVAILABLE
    mock_extract.assert_called_once_with(str(tmp_path))


def test_dirty_modified_and_untracked_in_scope_files_never_yield_current(tmp_path):
    """Regression probe for gh:#5648."""
    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    (tmp_path / "brand_new.py").write_text("def brand_new():\n    return 3\n")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE
    assert r.stale is True
    assert r.reasons and any("dirty" in reason for reason in r.reasons)


def test_untracked_non_empty_in_scope_file_alone_never_yields_current(tmp_path):
    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "brand_new.py").write_text("def brand_new():\n    return 3\n")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE
    assert r.stale is True
    assert any("dirty" in reason for reason in r.reasons)


def test_modified_tracked_in_scope_file_alone_never_yields_current(tmp_path):
    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE
    assert r.stale is True
    assert any("dirty" in reason for reason in r.reasons)


def test_dirty_out_of_scope_file_remains_current(tmp_path):
    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "README.md").write_text("# notes\n")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.CURRENT
    assert r.stale is False
    assert r.reasons == []
    assert r.dirty_paths == []


def test_evaluate_graph_populates_dirty_paths(tmp_path):
    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    (tmp_path / "extra.py").write_text("x = 1\n")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE
    assert r.dirty_paths == ["a.py", "extra.py"]


def test_dirty_only_stale_extracts_once_and_reextracts_on_edit(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk import scan
    from synlynk.scan import ensure_graph_status_for_head

    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    with patch("synlynk.scan._run_graphify_extract", return_value=True) as mock_extract:
        first = ensure_graph_status_for_head(str(tmp_path))
        # Simulate a fresh process: clear in-memory cache so the persisted marker must be used.
        scan._DIRTY_EXTRACT_FINGERPRINTS.clear()
        second = ensure_graph_status_for_head(str(tmp_path))
        assert first.status is GraphStatus.STALE
        assert second.status is GraphStatus.STALE
        assert mock_extract.call_count == 1

        # Editing the dirty file changes the fingerprint and triggers a re-extract.
        (tmp_path / "a.py").write_text("def f():\n    return 3\n")
        third = ensure_graph_status_for_head(str(tmp_path))
        assert third.status is GraphStatus.STALE
        assert mock_extract.call_count == 2


def test_dirty_only_stale_reextracts_when_marker_unreadable(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head

    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    with patch("synlynk.scan._run_graphify_extract", return_value=True) as mock_extract:
        ensure_graph_status_for_head(str(tmp_path))
        assert mock_extract.call_count == 1
        ensure_graph_status_for_head(str(tmp_path))
        assert mock_extract.call_count == 1
        for marker in (tmp_path / ".synlynk" / "graph").glob("*"):
            marker.write_text("{corrupt")
        ensure_graph_status_for_head(str(tmp_path))
        assert mock_extract.call_count == 2


def test_ensure_graph_for_head_dirty_tree_true_on_success_false_on_failure(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_for_head

    head = _repo(tmp_path, files=("a.py",))
    _graph(tmp_path, head, covered=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    with patch("synlynk.scan._run_graphify_extract", return_value=False):
        assert ensure_graph_for_head(str(tmp_path)) is False

    with patch("synlynk.scan._run_graphify_extract", return_value=True):
        assert ensure_graph_for_head(str(tmp_path)) is True
        # Subsequent unchanged call continues to return True without failing.
        assert ensure_graph_for_head(str(tmp_path)) is True

    # Editing again and failing extraction must return False despite prior marker.
    (tmp_path / "a.py").write_text("def f():\n    return 3\n")
    with patch("synlynk.scan._run_graphify_extract", return_value=False):
        assert ensure_graph_for_head(str(tmp_path)) is False


def test_ensure_graph_for_head_dirty_with_commit_mismatch_or_uncovered_remains_false(tmp_path, monkeypatch):
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_for_head

    head = _repo(tmp_path, files=("a.py", "b.py"))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    # Commit mismatch even after extract returns True
    _graph(tmp_path, "old", covered=("a.py", "b.py"))
    with patch("synlynk.scan._run_graphify_extract", return_value=True):
        assert ensure_graph_for_head(str(tmp_path)) is False

    # Uncovered tracked file (partial + dirty stale) even after extract returns True
    _graph(tmp_path, head, covered=("a.py",))
    with patch("synlynk.scan._run_graphify_extract", return_value=True):
        assert ensure_graph_for_head(str(tmp_path)) is False


def test_ensure_graph_for_head_real_extractor_on_dirty_tree(tmp_path, monkeypatch, no_stub_graphify_extract):
    from tests.graphify_fixture import _VERSION
    from synlynk._constants import SUPPORTED_GRAPHIFY_VERSIONS
    import pytest
    if _VERSION not in SUPPORTED_GRAPHIFY_VERSIONS:
        pytest.skip(f"real graphify {SUPPORTED_GRAPHIFY_VERSIONS} required")

    from synlynk.scan import ensure_graph_for_head, ensure_graph_status_for_head

    _repo(tmp_path, files=("a.py",))
    (tmp_path / "a.py").write_text("def f():\n    return 2\n")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)

    assert ensure_graph_for_head(str(tmp_path)) is True
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.STALE
