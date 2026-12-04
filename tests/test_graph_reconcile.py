# tests/test_graph_reconcile.py
import pytest

from synlynk.graph_reconcile import diff_graphs, reconcile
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
