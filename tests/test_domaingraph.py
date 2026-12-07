import json
import os
import time

from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domaingraph import (
    compile_domain_graph,
    query_code_domain,
    query_domain_tools,
)


def _workspace_with_pack(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'demo'\n", encoding="utf-8")
    (tmp_path / "synlynk").mkdir()
    (tmp_path / "synlynk" / "worker.py").write_text("def run(): pass\n", encoding="utf-8")
    (tmp_path / "docs" / "superpowers" / "plans").mkdir(parents=True)
    (tmp_path / "docs" / "superpowers" / "plans" / "worker.md").write_text(
        "# Worker Plan\nUpdates `synlynk/worker.py`.\n", encoding="utf-8"
    )
    return tmp_path


def test_compile_domain_graph_builds_bidirectional_cross_indexes(tmp_path):
    root = _workspace_with_pack(tmp_path)
    pack = load_builtin_pack("software_generic")

    graph = compile_domain_graph(str(root), pack)

    assert (root / ".synlynk" / "domaingraph.json").exists()
    assert graph["code_to_domain_index"]["synlynk/worker.py"]["domain"] == "software_generic"
    assert "synlynk/worker.py" in graph["domain_to_code_index"]["python_runtime"]
    assert "docs/superpowers/plans/worker.md" in graph["doc_to_domain_index"]
    assert "docs/superpowers/plans/worker.md" in graph["domain_to_doc_index"]["software_generic"]
    assert query_code_domain(graph, str(root / "synlynk" / "worker.py"))["stack"] == "python_runtime"
    assert "python-runtime" in query_domain_tools(graph, "implement")


def test_compile_domain_graph_reuses_graph_until_manifest_changes(tmp_path):
    root = _workspace_with_pack(tmp_path)
    pack = load_builtin_pack("software_generic")

    compile_domain_graph(str(root), pack)
    graph_path = root / ".synlynk" / "domaingraph.json"
    first_payload = json.loads(graph_path.read_text(encoding="utf-8"))
    first_mtime = graph_path.stat().st_mtime_ns

    time.sleep(0.01)
    reused = compile_domain_graph(str(root), pack)
    assert {k: v for k, v in reused.items() if k != "graph"} == first_payload
    assert reused["graph"]["status"]
    assert graph_path.stat().st_mtime_ns == first_mtime

    os.utime(root / "pyproject.toml", None)
    time.sleep(0.01)
    rebuilt = compile_domain_graph(str(root), pack)
    assert rebuilt["built_at"] != first_payload["built_at"]
    assert graph_path.stat().st_mtime_ns > first_mtime
