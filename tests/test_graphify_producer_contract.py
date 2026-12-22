# tests/test_graphify_producer_contract.py
import json

import pytest

from tests.graphify_fixture import (
    make_fixture_repo, requires_real_graphify, run_real_extract,
)

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]


def test_artifact_is_at_the_path_consumers_read(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    assert (repo / ".synlynk" / "graphify-out" / "graph.json").is_file()
    assert not (repo / ".synlynk" / "graphify-out" / "graphify-out").exists()


def test_node_and_edge_schema(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    assert isinstance(graph["nodes"], list) and isinstance(graph["links"], list)
    sample = next(n for n in graph["nodes"] if n.get("source_file") == "pkg/m.py")
    assert sample["source_location"].startswith("L")
    assert {e["relation"] for e in graph["links"]} >= {"calls", "contains", "imports_from"}


def test_calls_edges_run_caller_to_callee(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    ids = {n["id"]: n for n in graph["nodes"]}
    calls = [(ids[e["source"]]["label"], ids[e["target"]]["label"])
             for e in graph["links"] if e["relation"] == "calls"]
    assert ("a()", "b()") in calls
    assert ("b()", "a()") not in calls


def test_every_tracked_source_file_has_a_node(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    covered = {n.get("source_file") for n in graph["nodes"]}
    assert {"pkg/m.py", "pkg/n.py", "tests/test_m.py"} <= covered


def test_synlynk_store_is_not_scanned_into_the_graph(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    graph = run_real_extract(repo)  # second run: .synlynk now exists inside the repo
    assert not [n for n in graph["nodes"] if str(n.get("source_file", "")).startswith(".synlynk")]


def test_stale_outer_node_does_not_survive_reextract(tmp_path):
    repo = make_fixture_repo(tmp_path)
    out = repo / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps({
        "nodes": [{"id": "STALE", "label": "stale()", "source_file": "gone.py"}],
        "links": [],
    }))
    graph = run_real_extract(repo)
    assert "STALE" not in {n["id"] for n in graph["nodes"]}


def test_deleted_file_disappears_after_reextract(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "n.py").unlink()
    from tests.graphify_fixture import git
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "rm n")
    graph = run_real_extract(repo)
    assert "pkg/n.py" not in {n.get("source_file") for n in graph["nodes"]}


def test_real_extract_publishes_verified_current_generation(tmp_path):
    from synlynk.graph_generation import current_generation
    from synlynk.graph_schema import resolve_graph_path
    from synlynk.graph_status import GraphStatus, evaluate_graph
    from tests.graphify_fixture import git

    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    gen_id = current_generation(str(repo))
    assert gen_id
    resolved = resolve_graph_path(str(repo))
    assert f"generations/{gen_id}/graph.json" in resolved.replace("\\", "/")
    head = git(repo, "rev-parse", "HEAD")
    assert evaluate_graph(str(repo), head).status is GraphStatus.CURRENT
