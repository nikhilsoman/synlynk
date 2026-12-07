# tests/test_impact_relations.py
import json

from synlynk.impact import calculate_impact


def _write(tmp_path, graph):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(graph))


def test_real_schema_file_query_finds_nodes(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
            {"id": "m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
            {"id": "n_c", "label": "c()", "source_file": "pkg/n.py", "source_location": "L4"},
        ],
        "links": [
            {"source": "m_a", "target": "m_b", "relation": "calls"},
            {"source": "n_c", "target": "m_a", "relation": "calls"},
        ],
    })
    report = calculate_impact(str(tmp_path), "pkg/m.py")
    assert {n["label"] for n in report["upstream_callers"]} == {"c()"}


def test_inferred_relations_are_reported_separately_and_labeled(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "t", "label": "target()", "source_file": "pkg/m.py"},
            {"id": "d", "label": "dyn()", "source_file": "pkg/n.py"},
        ],
        "links": [{"source": "d", "target": "t", "relation": "indirect_call"}],
    })
    report = calculate_impact(str(tmp_path), "target()")
    assert report["upstream_callers"] == []
    assert [(n["label"], n["relation"]) for n in report["inferred_callers"]] == [("dyn()", "indirect_call")]
    assert all(n["inferred"] is True for n in report["inferred_callers"])


def test_structural_edges_are_not_callers(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "mod", "label": "m.py", "source_file": "pkg/m.py"},
            {"id": "fn", "label": "fn()", "source_file": "pkg/m.py"},
        ],
        "links": [{"source": "mod", "target": "fn", "relation": "contains"}],
    })
    report = calculate_impact(str(tmp_path), "fn()")
    assert report["upstream_callers"] == []


def test_calculate_impact_keys_match_between_empty_and_matched(tmp_path):
    empty = calculate_impact(str(tmp_path), "missing()")
    _write(tmp_path, {
        "nodes": [
            {"id": "t", "label": "target()", "source_file": "pkg/m.py"},
        ],
        "links": [],
    })
    matched = calculate_impact(str(tmp_path), "target()")
    assert set(empty.keys()) == set(matched.keys())
    assert "inferred_callers" in empty
