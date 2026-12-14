# tests/test_graph_consumer_contract.py
import pytest

from synlynk.domain_pack_schema import (
    DomainPackV2,
    FunctionDefinition,
    StackDefinition,
    TaskDefinition,
    WorkflowDefinition,
)
from synlynk.domaingraph import compile_domain_graph
from synlynk.graph_cache import write_traversal_cache
from synlynk.graph_status import GraphStatus, evaluate_graph
from synlynk.impact import calculate_impact
from synlynk.pack import synthesize_context_pack
from synlynk.scan import ensure_graph_for_head, ensure_graph_status_for_head
from tests.graphify_fixture import (
    git,
    make_fixture_repo,
    requires_real_graphify,
    run_real_extract,
)

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]


def _built(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    return repo


def _make_pack_for(globs: list[str]) -> DomainPackV2:
    return DomainPackV2(
        schema_version="2.0",
        industry="software_technology",
        domain="software_generic",
        version="1.0.0",
        stacks={
            "python_runtime": StackDefinition(
                name="Python Runtime",
                ecosystem="python",
                manifest_patterns=list(globs),
                tools=["python-runtime"],
            )
        },
        functions={
            "software_engineering": FunctionDefinition(
                name="Software Engineering",
                workflows={
                    "repository_change": WorkflowDefinition(
                        name="Repository Change",
                        tasks={
                            "implement": TaskDefinition(
                                name="Implement",
                                required_stacks=["python_runtime"],
                            )
                        },
                    )
                },
            )
        },
    )


def test_status_is_current_after_real_extract(tmp_path):
    repo = _built(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    assert evaluate_graph(str(repo), head).status is GraphStatus.CURRENT
    assert ensure_graph_status_for_head(str(repo)).status is GraphStatus.CURRENT
    assert ensure_graph_for_head(str(repo)) is True


def test_impact_finds_file_query_and_only_calls_produce_callers(tmp_path):
    repo = _built(tmp_path)
    report = calculate_impact(str(repo), "pkg/m.py")
    labels = {n["label"] for n in report["upstream_callers"]} | {
        n["label"] for n in report["associated_tests"]
    }
    assert "c()" in labels                      # n.py::c calls a()
    assert "test_a()" in labels                 # test nodes classified as tests
    assert "m.py" not in labels                 # the module node is a `contains` parent, not a caller


def test_pack_references_real_files(tmp_path):
    repo = _built(tmp_path)
    # _extract_keywords drops tokens under 3 chars, so the fixture's one-letter symbols (a/b/c) cannot
    # be searched by name alone; "pkg" is a >=3-char token that matches the real node ids.
    pack = synthesize_context_pack(str(repo), "change function a in pkg/m.py")
    assert "pkg/m.py" in pack
    import re

    paths = set(re.findall(r"\[([^\]:]+\.py):L\d+\]", pack))
    assert paths, "pack named no source locations"
    assert all((repo / p).is_file() for p in paths), paths   # every referenced path is a real file


def test_traversal_cache_builds_and_is_stamped_with_a_real_commit(tmp_path):
    repo = _built(tmp_path)
    cache = write_traversal_cache(str(repo))
    head = git(repo, "rev-parse", "HEAD")
    assert cache["built_at_commit"] and cache["built_at_commit"] == head   # empty stamp must fail


def test_domaingraph_consumer_resolves_real_graph_nodes(tmp_path):
    repo = _built(tmp_path)
    graph = compile_domain_graph(str(repo), _make_pack_for(["pkg/*.py"]))
    code_index = graph["code_to_domain_index"]
    assert "pkg_m_a" in code_index
    assert code_index["pkg_m_a"]["file"] == "pkg/m.py"


def test_corrupt_graph_makes_consumers_degrade_and_status_unavailable(tmp_path):
    repo = _built(tmp_path)
    for graph in (repo / ".synlynk").rglob("graph.json"):
        graph.write_text("{corrupt")
    head = git(repo, "rev-parse", "HEAD")
    assert evaluate_graph(str(repo), head).status is GraphStatus.UNAVAILABLE
    pack = synthesize_context_pack(str(repo), "x")
    assert pack == "" or "unavailable" in pack     # "" before T10; the explicit unavailable header after T10
    assert calculate_impact(str(repo), "pkg/m.py")["upstream_callers"] == []
