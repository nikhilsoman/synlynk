import json

from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domaingraph import compile_domain_graph
from synlynk.graph_cache import write_traversal_cache
from synlynk.pack import synthesize_context_pack, synthesize_sub3k_context_pack

REAL = {
    "nodes": [
        {"id": "m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
        {"id": "m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
    ],
    "links": [{"source": "m_a", "target": "m_b", "relation": "calls"}],
    "built_at_commit": "abc",
}


def _repo(tmp_path):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(REAL))
    (out / "manifest.json").write_text(json.dumps({"built_at_commit": "abc", "lifecycle": "brownfield"}))
    return str(tmp_path)


def test_pack_shows_file_for_real_schema_nodes(tmp_path):
    pack = synthesize_context_pack(_repo(tmp_path), "change m_a")
    assert "pkg/m.py" in pack


def test_sub3k_pack_shows_file_and_line_for_real_schema_nodes(tmp_path):
    pack = synthesize_sub3k_context_pack(_repo(tmp_path), "change m_a")
    assert "pkg/m.py:L4" in pack


def test_domaingraph_indexes_real_schema_nodes(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'demo'\n", encoding="utf-8")
    (tmp_path / "synlynk").mkdir()
    (tmp_path / "synlynk" / "worker.py").write_text("def run(): pass\n", encoding="utf-8")
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "id": "worker_run",
                        "label": "run()",
                        "source_file": "synlynk/worker.py",
                        "source_location": "L1",
                    }
                ],
                "links": [],
            }
        ),
        encoding="utf-8",
    )
    graph = compile_domain_graph(str(tmp_path), load_builtin_pack("software_generic"))
    assert "worker_run" in graph["code_to_domain_index"]
    assert graph["code_to_domain_index"]["worker_run"]["file"] == "synlynk/worker.py"


def test_cache_paths_are_adjacency_not_call_semantics():
    # Pack/cache deliberately rank by ANY structural relation (documented decision, not an
    # oversight): swapping the relation label must not change the paths.
    from synlynk.graph_cache import _build_paths
    nodes = [{"id": c, "label": c, "file": f"{c}.py"} for c in "abc"]
    contains = [{"source": "a", "target": "b", "relation": "contains"}, {"source": "b", "target": "c", "relation": "contains"}]
    calls = [dict(e, relation="calls") for e in contains]
    assert _build_paths(nodes, contains) == _build_paths(nodes, calls)


def test_traversal_cache_builds_from_real_schema(tmp_path):
    cache = write_traversal_cache(_repo(tmp_path))
    assert cache["built_at_commit"] == "abc"
    assert cache["lifecycle"] == "brownfield"


def test_pack_inbound_callers_exclude_imports_and_contains_on_real_schema(tmp_path):
    """gh:#5658: pack.py must filter Inbound Callers to CALL_RELATIONS, not imports/contains."""
    graph = {
        "nodes": [
            {"id": "mod_m", "label": "m.py", "source_file": "pkg/m.py", "source_location": "L1"},
            {"id": "mod_n", "label": "n.py", "source_file": "pkg/n.py", "source_location": "L1"},
            {"id": "target_fn", "label": "target_fn()", "source_file": "pkg/m.py", "source_location": "L4"},
            {"id": "caller_fn", "label": "caller_fn()", "source_file": "pkg/n.py", "source_location": "L5"},
        ],
        "links": [
            {"source": "mod_m", "target": "target_fn", "relation": "contains"},
            {"source": "mod_n", "target": "target_fn", "relation": "imports_from"},
            {"source": "mod_n", "target": "target_fn", "relation": "imports"},
            {"source": "caller_fn", "target": "target_fn", "relation": "calls"},
        ],
        "built_at_commit": "abc",
    }
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(graph))
    (out / "manifest.json").write_text(json.dumps({"built_at_commit": "abc", "lifecycle": "brownfield"}))

    pack = synthesize_context_pack(str(tmp_path), "update target_fn")
    assert "Inbound Callers:" in pack
    assert "caller_fn()" in pack
    inbound_section = pack.split("Inbound Callers:")[1].split("### ")[0]
    assert "`m.py`" not in inbound_section
    assert "`n.py`" not in inbound_section

    # Without any `calls` edge, Inbound Callers must not be rendered from contains/imports alone.
    graph_no_calls = dict(graph, links=[e for e in graph["links"] if e["relation"] != "calls"])
    (out / "graph.json").write_text(json.dumps(graph_no_calls))
    pack_no_calls = synthesize_context_pack(str(tmp_path), "update target_fn")
    assert "Inbound Callers:" not in pack_no_calls
