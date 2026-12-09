# tests/test_graph_reconcile.py
from pathlib import Path

import pytest

from synlynk.graph_reconcile import diff_graphs, reconcile
from synlynk.graph_schema import Graph, GraphSchemaError
from tests.graphify_fixture import git, make_fixture_repo, requires_real_graphify, run_real_extract


def _g(nodes, links=()):
    return {
        "nodes": [{"id": i, "source_file": f, "source_location": loc, "label": i} for i, f, loc in nodes],
        "links": [{"source": s, "target": t, "relation": "calls"} for s, t in links],
    }


def test_identical_graphs_have_no_diff():
    g = _g([("a", "a.py", "L1")])
    assert diff_graphs(g, g).clean


def test_reports_missing_extra_nodes_and_edges():
    inc = _g([("a", "a.py", "L1"), ("old", "gone.py", "L1")], [("a", "old")])
    full = _g([("a", "a.py", "L1"), ("new", "n.py", "L1")])
    d = diff_graphs(inc, full)
    assert d.extra_nodes == ["old"] and d.missing_nodes == ["new"] and not d.clean
    assert d.extra_edges == [("a", "old", "calls")]


def test_changed_location_is_drift_even_when_ids_match():
    d = diff_graphs(_g([("a", "a.py", "L1")]), _g([("a", "a.py", "L9")]))
    assert d.changed_nodes == ["a"] and not d.clean


def test_changed_source_file_or_label_is_drift_even_when_ids_match():
    inc = _g([("a", "a.py", "L1")])
    full_file = _g([("a", "b.py", "L1")])
    assert diff_graphs(inc, full_file).changed_nodes == ["a"]

    full_label = _g([("a", "a.py", "L1")])
    full_label["nodes"][0]["label"] = "renamed()"
    assert diff_graphs(inc, full_label).changed_nodes == ["a"]


def test_edge_source_location_drift_is_detected_when_present():
    inc = {
        "nodes": [{"id": "a", "source_file": "a.py", "source_location": "L1", "label": "a"}],
        "links": [{"source": "a", "target": "a", "relation": "calls", "source_location": "L2"}],
    }
    full = {
        "nodes": [{"id": "a", "source_file": "a.py", "source_location": "L1", "label": "a"}],
        "links": [{"source": "a", "target": "a", "relation": "calls", "source_location": "L8"}],
    }
    d = diff_graphs(inc, full)
    assert not d.clean
    assert d.extra_edges == [("a", "a", "calls", "L2")]
    assert d.missing_edges == [("a", "a", "calls", "L8")]


def test_absolute_root_prefix_is_normalized():
    inc = _g([("/tmp/x/a", "a.py", "L1")])
    full = _g([("/var/y/a", "a.py", "L1")])
    assert diff_graphs(inc, full, roots=("/tmp/x/", "/var/y/")).clean


def test_strip_is_prefix_anchored_and_does_not_mangle_mid_path():
    inc = _g([("/var/tmp/x/real/a.py", "/var/tmp/x/real/a.py", "L1")])
    full = _g([("/varreal/a.py", "/varreal/a.py", "L1")])
    d = diff_graphs(inc, full, roots=("/tmp/x/",))
    assert not d.clean
    assert d.extra_nodes == ["/var/tmp/x/real/a.py"]
    assert d.missing_nodes == ["/varreal/a.py"]


def test_diff_graphs_accepts_normalized_graph_and_legacy_edge_kind():
    inc = Graph(
        nodes=[{"id": "a", "file": "a.py", "line": 1, "source_file": "a.py", "source_location": "L1", "label": "a"}],
        edges=[{"source": "a", "target": "a", "relation": "calls"}],
    )
    full = {
        "nodes": [{"id": "a", "source_file": "a.py", "source_location": "L1", "label": "a"}],
        "edges": [{"source": "a", "target": "a", "kind": "calls"}],
    }
    assert diff_graphs(inc, full).clean


_VALID_GRAPH_JSON = (
    '{"nodes": [{"id": "a", "source_file": "pkg/m.py", "source_location": "L1", "label": "a"}], "links": []}'
)
_MISSING_ID_GRAPH_JSON = '{"nodes": [{"source_file": "pkg/m.py"}], "links": []}'


def _write_legacy_graph(root: Path, content: str) -> None:
    out = root / ".synlynk" / "graphify-out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "graph.json").write_text(content)


def _stub_clean_rebuild_graph(monkeypatch, repo: Path, clean_content: str) -> None:
    """Seed ``clean_content`` during clean-rebuild extraction while keeping incremental as-is."""
    def fake_extract(target_root: str) -> bool:
        target = Path(target_root)
        if target.resolve() != repo.resolve():
            _write_legacy_graph(target, clean_content)
        return True

    monkeypatch.setattr("synlynk.scan._run_graphify_extract", fake_extract)


def test_reconcile_fails_closed_on_node_missing_id(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _write_legacy_graph(repo, _MISSING_ID_GRAPH_JSON)
    _stub_clean_rebuild_graph(monkeypatch, repo, _VALID_GRAPH_JSON)
    with pytest.raises(GraphSchemaError, match=r"^incremental graph invalid: graph node missing required 'id'$"):
        reconcile(str(repo))


def test_reconcile_fails_closed_on_clean_rebuild_node_missing_id(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _write_legacy_graph(repo, _VALID_GRAPH_JSON)
    _stub_clean_rebuild_graph(monkeypatch, repo, _MISSING_ID_GRAPH_JSON)
    with pytest.raises(GraphSchemaError, match=r"^clean rebuild graph invalid: graph node missing required 'id'$"):
        reconcile(str(repo))


def test_reconcile_fails_closed_on_corrupt_legacy_graph(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _write_legacy_graph(repo, "{corrupt")
    _stub_clean_rebuild_graph(monkeypatch, repo, _VALID_GRAPH_JSON)
    with pytest.raises(GraphSchemaError, match=r"^incremental graph invalid: cannot read graph: Expecting"):
        reconcile(str(repo))


def test_reconcile_fails_closed_on_missing_graph(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _stub_clean_rebuild_graph(monkeypatch, repo, _VALID_GRAPH_JSON)
    with pytest.raises(
        GraphSchemaError,
        match=r"^incremental graph invalid: cannot read graph: .*(?:No such file or directory|cannot find).*graph\.json",
    ):
        reconcile(str(repo))


@requires_real_graphify
@pytest.mark.usefixtures("no_stub_graphify_extract")   # conftest autouse stub would otherwise replace run_real_extract
def test_incremental_refresh_matches_clean_rebuild_after_edit_delete_rename(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "m.py").write_text("def b():\n    return 2\n\n\ndef a():\n    return b() + 1\n")
    (repo / "pkg" / "n.py").rename(repo / "pkg" / "k.py")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "edit+rename")
    result = reconcile(str(repo))
    assert result.clean, result
