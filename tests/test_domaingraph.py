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


def test_compile_domain_graph_indexes_kotlin_and_swift_sources(tmp_path):
    (tmp_path / "build.gradle.kts").write_text("plugins {}\n", encoding="utf-8")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "MainActivity.kt").write_text("class MainActivity\n", encoding="utf-8")
    (tmp_path / "app" / "build.gradle.kts").write_text("android {}\n", encoding="utf-8")
    (tmp_path / "Package.swift").write_text("// swift-tools-version:5.9\n", encoding="utf-8")
    (tmp_path / "Sources").mkdir()
    (tmp_path / "Sources" / "App.swift").write_text("struct App {}\n", encoding="utf-8")

    pack = load_builtin_pack("mobile_applications")
    graph = compile_domain_graph(str(tmp_path), pack)

    assert graph["code_to_domain_index"]["app/MainActivity.kt"]["stack"] == "android_kotlin"
    assert graph["code_to_domain_index"]["Sources/App.swift"]["stack"] == "ios_swift"
    assert "app/MainActivity.kt" in graph["domain_to_code_index"]["android_kotlin"]
    assert "Sources/App.swift" in graph["domain_to_code_index"]["ios_swift"]


def test_compile_domain_graph_activates_ios_from_xcodeproj_bundle(tmp_path):
    xcodeproj = tmp_path / "MyApp.xcodeproj"
    xcodeproj.mkdir()
    (xcodeproj / "project.pbxproj").write_text("// !$*UTF8*$!\n", encoding="utf-8")
    (tmp_path / "Sources").mkdir()
    (tmp_path / "Sources" / "ContentView.swift").write_text("struct ContentView {}\n", encoding="utf-8")

    pack = load_builtin_pack("mobile_applications")
    graph = compile_domain_graph(str(tmp_path), pack)

    assert "MyApp.xcodeproj" in graph["code_to_domain_index"]
    assert graph["code_to_domain_index"]["MyApp.xcodeproj"]["stack"] == "ios_swift"
    assert graph["code_to_domain_index"]["Sources/ContentView.swift"]["stack"] == "ios_swift"
    assert "Sources/ContentView.swift" in graph["domain_to_code_index"]["ios_swift"]
