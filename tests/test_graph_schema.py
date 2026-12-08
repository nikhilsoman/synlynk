# tests/test_graph_schema.py
import json

import pytest

from synlynk.graph_schema import (
    CALL_RELATIONS, GraphSchemaError, edges_with_relation, load_graph,
    load_repo_graph, normalize_graph,
)

REAL = {
    "nodes": [
        {"id": "pkg_m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
        {"id": "pkg_m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
    ],
    "links": [
        {"source": "pkg_m_a", "target": "pkg_m_b", "relation": "calls"},
        {"source": "pkg_m_a", "target": "pkg_m_b", "relation": "contains"},
    ],
    "built_at_commit": "abc",
}


def test_normalizes_source_file_and_location():
    g = normalize_graph(REAL)
    assert g.nodes[0]["file"] == "pkg/m.py"
    assert g.nodes[0]["line"] == 4
    assert g.built_at_commit == "abc"


def test_legacy_file_line_nodes_pass_through():
    g = normalize_graph({"nodes": [{"id": "x", "file": "a.py", "line": 7}], "edges": []})
    assert g.nodes[0]["file"] == "a.py" and g.nodes[0]["line"] == 7


def test_legacy_kind_becomes_relation():
    g = normalize_graph({"nodes": [{"id": "x"}, {"id": "y"}],
                         "edges": [{"source": "x", "target": "y", "kind": "calls"}]})
    assert g.edges[0]["relation"] == "calls"


def test_calls_filter_excludes_structural_edges():
    g = normalize_graph(REAL)
    assert [e["relation"] for e in edges_with_relation(g, CALL_RELATIONS)] == ["calls"]


def test_dangling_edge_is_reported_not_raised():
    g = normalize_graph({"nodes": [{"id": "a"}], "links": [{"source": "a", "target": "zz", "relation": "calls"}]})
    assert any("missing nodes" in p for p in g.problems)


@pytest.mark.parametrize("bad", [[], {}, {"nodes": 1, "links": []}, {"nodes": [], "links": "x"}])
def test_bad_shapes_raise(bad):
    with pytest.raises(GraphSchemaError):
        normalize_graph(bad)


def test_load_graph_rejects_corrupt_and_missing(tmp_path):
    p = tmp_path / "graph.json"
    p.write_text("{not json")
    with pytest.raises(GraphSchemaError):
        load_graph(p)
    with pytest.raises(GraphSchemaError):
        load_graph(tmp_path / "absent.json")


def test_load_repo_graph_returns_none_when_unusable(tmp_path):
    assert load_repo_graph(str(tmp_path)) is None
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(REAL))
    assert load_repo_graph(str(tmp_path)).nodes[0]["file"] == "pkg/m.py"
    (out / "graph.json").write_text("{corrupt")
    assert load_repo_graph(str(tmp_path)) is None


def test_strict_normalize_graph_rejects_node_missing_id():
    payload = {"nodes": [{"source_file": "a.py"}], "links": []}
    assert normalize_graph(payload).nodes == []
    with pytest.raises(GraphSchemaError, match="id"):
        normalize_graph(payload, strict=True)
