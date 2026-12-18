# tests/test_graph_provenance.py
import argparse
import json
import subprocess
from unittest.mock import patch

from synlynk.domaingraph import compile_domain_graph
from synlynk.graph_cache import lookup_traversal, write_traversal_cache
from synlynk.graph_generation import graph_provenance, publish_generation, writer_lock
from synlynk.graph_status import GraphStatus
from synlynk.impact import calculate_impact, cmd_impact, slice_1hop_impact
from synlynk.pack import (
    cmd_pack,
    pack_body,
    synthesize_context_pack,
    synthesize_sub3k_context_pack,
)
from tests.graphify_fixture import stage_generation
from tests.test_graph_consumer_contract import _make_pack_for as make_pack_for

MANIFEST = {
    "commit": "abc123",
    "release_id": "v1",
    "worktree_clean": True,
    "coverage": {"total": 1, "covered": 1, "missing": [], "empty_accounted": []},
    "extractor": "graphify 0.9.67",
    "extraction_errors": [],
}
GRAPH = {"nodes": [{"id": "n", "label": "n()", "source_file": "a.py"}], "links": []}


def _published(tmp_path, name="g1", graph=None):
    """A real git repo (evaluate_graph needs a tracked inventory) plus a generation published at its HEAD.
    On a bare tmp_path `evaluate_graph` returns `unavailable` and provenance is empty."""
    if not (tmp_path / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        (tmp_path / "a.py").write_text("def n():\n    return 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.py"], cwd=tmp_path, check=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
            cwd=tmp_path,
            check=True,
        )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.strip()
    manifest = {**MANIFEST, "commit": head}
    with writer_lock(str(tmp_path)):
        publish_generation(
            str(tmp_path),
            stage_generation(tmp_path, name, graph=GRAPH if graph is None else graph, manifest=manifest),
            name,
        )
    return head


def _cache_path():
    return {
        "kind": "entrypoint",
        "keywords": ["n", "a"],
        "nodes": [{"id": "n", "label": "n()", "file": "a.py"}],
    }


def test_provenance_reports_generation_snapshot_coverage_status_flags(tmp_path):
    head = _published(tmp_path)
    prov = graph_provenance(str(tmp_path))
    assert prov["generation"] == "g1" and prov["commit"] == head and prov["release_id"] == "v1"
    assert prov["coverage"] == "1/1" and prov["extractor"] == "graphify 0.9.67"
    assert prov["status"] in {s.value for s in GraphStatus}
    assert set(prov) >= {"stale", "partial", "reasons"}


def test_provenance_unavailable_without_graph(tmp_path):
    assert graph_provenance(str(tmp_path))["status"] == "unavailable"


def test_provenance_unavailable_when_published_graph_is_tampered(tmp_path):
    _published(tmp_path)
    (tmp_path / ".synlynk/graph/generations/g1/graph.json").write_text("{}")
    assert graph_provenance(str(tmp_path))["status"] == "unavailable"


def test_impact_answers_carry_provenance(tmp_path):
    """calculate_impact and slice_1hop_impact carry provenance.

    Exempt, with reason: export_topological_features returns numeric features for a model,
    not an answer to a person; it still reads through load_repo_graph (T4) and is covered
    by the status API.
    """
    _published(tmp_path)
    assert calculate_impact(str(tmp_path), "n()")["graph"]["generation"] == "g1"
    assert slice_1hop_impact(str(tmp_path), "n()")["graph"]["generation"] == "g1"


def test_cmd_impact_prints_provenance_and_warns_when_not_current(tmp_path, capsys):
    _published(tmp_path)
    args = argparse.Namespace(target="n()", repo_root=str(tmp_path), depth=10, json=False)
    assert cmd_impact(args) == 0
    out = capsys.readouterr().out
    assert "graph: current generation=g1" in out
    assert "coverage=1/1" in out
    assert "⚠" not in out

    # Make it stale by writing an uncommitted in-scope edit
    (tmp_path / "a.py").write_text("def n():\n    return 2\n", encoding="utf-8")
    assert cmd_impact(args) == 0
    stale_out = capsys.readouterr().out
    assert "graph: stale generation=g1" in stale_out
    assert "⚠" in stale_out


def test_both_packs_carry_a_provenance_header(tmp_path):
    _published(tmp_path)
    for fn in (synthesize_context_pack, synthesize_sub3k_context_pack):
        text = fn(str(tmp_path), "change n()")
        assert "graph:" in text and "g1" in text, fn.__name__


def test_pack_all_exits_carry_provenance_header(tmp_path):
    searchable_graph = {
        "nodes": [{"id": "alpha_func", "label": "alpha_func()", "source_file": "a.py"}],
        "links": [],
    }
    _published(tmp_path, graph=searchable_graph)

    # 1. Empty query exit
    for fn in (synthesize_context_pack, synthesize_sub3k_context_pack):
        empty_q = fn(str(tmp_path), "")
        assert "graph:" in empty_q and "g1" in empty_q, f"{fn.__name__} empty query"

    # 2. Query matching no node exit
    for fn in (synthesize_context_pack, synthesize_sub3k_context_pack):
        no_match = fn(str(tmp_path), "unrelated_nonexistent_symbol")
        assert "graph:" in no_match and "g1" in no_match, f"{fn.__name__} no match"

    # 3. Normal matched query exit
    for fn in (synthesize_context_pack, synthesize_sub3k_context_pack):
        matched = fn(str(tmp_path), "refactor alpha_func")
        assert "graph:" in matched and "g1" in matched, f"{fn.__name__} normal match"
        assert "## Task Context Pack" in matched

    # 4. Served cache hit exit in synthesize_context_pack
    cache = write_traversal_cache(str(tmp_path))
    cache["paths"] = [
        {
            "id": "entrypoint:alpha",
            "kind": "entrypoint",
            "keywords": ["alpha", "beta"],
            "nodes": [{"id": "alpha_func", "label": "alpha_func()", "file": "a.py"}],
        }
    ]
    (tmp_path / ".synlynk/graph-cache/traversals.json").write_text(json.dumps(cache))
    cached_pack = synthesize_context_pack(str(tmp_path), "alpha beta")
    assert cached_pack.startswith("> graph:")
    assert "g1" in cached_pack and "alpha_func()" in cached_pack


def test_sub3k_pack_budget_includes_compact_provenance_header(tmp_path):
    big_graph = {
        "nodes": [
            {
                "id": f"alpha_fn_{i}",
                "label": f"alpha_fn_{i}",
                "source_file": "a.py",
                "docstring": "detailed description " * 20,
            }
            for i in range(6)
        ],
        "links": [],
    }
    _published(tmp_path, graph=big_graph)
    pack = synthesize_sub3k_context_pack(str(tmp_path), "refactor alpha_fn", max_tokens=60)
    assert pack.startswith("> graph:current@g1 1/1")
    assert len(pack) <= 60 * 4
    assert len(pack) // 4 <= 60


def test_unavailable_graph_is_stated_in_packs_not_hidden(tmp_path):
    text = synthesize_context_pack(str(tmp_path), "x")
    assert "unavailable" in text


def test_header_only_pack_has_an_empty_body(tmp_path):
    text = synthesize_context_pack(str(tmp_path), "x")
    assert text and pack_body(text) == ""        # truthy pack, no symbols
    assert pack_body("> graph: current · generation g1 · coverage 3/3\n## Task Context Pack\nrun_loop").startswith("## Task Context Pack")


def test_cmd_pack_prints_provenance_even_when_body_empty(tmp_path, capsys):
    args = argparse.Namespace(target="missing_symbol", repo_root=str(tmp_path), budget=3000, inspect=False)
    assert cmd_pack(args) == 0
    out = capsys.readouterr().out
    assert "No matching knowledge graph symbols found" in out
    assert "graph: unavailable" in out


def test_dispatch_still_falls_back_to_full_pack_when_sub3k_is_header_only(tmp_path):
    import synlynk.dispatch as dispatch_mod

    with patch("synlynk.pack.synthesize_sub3k_context_pack", return_value="> graph:unavailable@- -"), \
         patch("synlynk.pack.synthesize_context_pack", return_value="## Task Context Pack\nrun_loop") as full:
        prompt = dispatch_mod._format_prompt_for_agent(
            "codex", "", "story-1", "do the thing", "", "", cwd_hint=str(tmp_path), full_context=False
        )
    assert full.called and "run_loop" in prompt


def test_traversal_cache_is_stamped_and_bound_to_the_generation(tmp_path):
    _published(tmp_path)
    cache = write_traversal_cache(str(tmp_path))
    assert cache["generation"] == "g1" and cache["built_at_commit"]
    cache["paths"] = [_cache_path()]                # a real, servable path: an empty cache would pass trivially
    (tmp_path / ".synlynk/graph-cache/traversals.json").write_text(json.dumps(cache))
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is not None     # served while g1 is current
    _published(tmp_path, "g2")                      # new generation published -> old cache must not be served
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is None


def test_cache_with_empty_stamps_is_never_served(tmp_path):
    _published(tmp_path)
    path = tmp_path / ".synlynk/graph-cache"
    path.mkdir(parents=True)
    (path / "traversals.json").write_text(
        json.dumps({"schema": 1, "built_at_commit": "", "generation": "", "paths": [_cache_path()]})
    )
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is None         # would be served today: ""=="" on both stamps


def test_domain_graph_carries_provenance(tmp_path):
    _published(tmp_path)
    graph = compile_domain_graph(str(tmp_path), make_pack_for(["*.py"]))
    assert graph["graph"]["generation"] == "g1" and graph["graph"]["status"] in {s.value for s in GraphStatus}
    persisted = json.loads((tmp_path / ".synlynk" / "domaingraph.json").read_text(encoding="utf-8"))
    assert "graph" not in persisted


def test_domain_graph_states_unavailable_when_no_graph(tmp_path):
    assert compile_domain_graph(str(tmp_path), make_pack_for(["*.py"]))["graph"]["status"] == "unavailable"
