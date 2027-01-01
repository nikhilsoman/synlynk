"""Init language and stack detection from small fixture trees."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import synlynk


def _tree(root, files):
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)


def test_static_scan_python_manifest_without_toplevel_sources(tmp_path):
    _tree(tmp_path, {
        "pyproject.toml": "[project]\nname = 'demo'\n",
        "src/demo/app.py": "def main():\n    return 1\n",
    })
    scan = synlynk._static_scan(str(tmp_path))
    assert "Python" in scan["languages"]
    assert scan["languages"] != ["unknown"]


def test_static_scan_node_go_and_rust_manifests(tmp_path):
    cases = [
        ({"package.json": '{"name":"demo"}', "src/index.js": "export {}"}, "JavaScript"),
        ({"package.json": '{"name":"demo"}', "tsconfig.json": "{}", "src/index.ts": "export {}"}, "TypeScript"),
        ({"go.mod": "module example.com/demo\n\ngo 1.22\n", "cmd/main.go": "package main\n"}, "Go"),
        ({"Cargo.toml": "[package]\nname = 'demo'\nversion = '0.1.0'\n", "src/lib.rs": "pub fn x() {}"}, "Rust"),
    ]
    for files, language in cases:
        repo = tmp_path / language
        repo.mkdir()
        _tree(repo, files)
        scan = synlynk._static_scan(str(repo))
        assert language in scan["languages"], language


def test_static_scan_records_stack_separate_from_languages(tmp_path):
    _tree(tmp_path, {
        "pyproject.toml": "[project]\nname = 'demo'\n",
        "Dockerfile": "FROM python:3.12\n",
        "src/app.py": "x = 1\n",
    })
    scan = synlynk._static_scan(str(tmp_path))
    assert "Python" in scan["languages"]
    assert "Docker" in scan["stack"]
    assert "Docker" not in scan["languages"]


def test_init_prints_detected_language(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr(synlynk, "discover_agents", lambda **kw: [])
    monkeypatch.setattr(synlynk, "_llm_enrich", lambda *a, **kw: False)
    _tree(tmp_path, {
        "pyproject.toml": "[project]\nname = 'demo'\n",
        "src/app.py": "def main():\n    pass\n",
    })
    synlynk.init(force=False, non_interactive=True)
    out = capsys.readouterr().out
    assert "Languages: Python" in out
    assert "Languages: unknown" not in out


def test_init_reports_python_and_javascript_from_mixed_manifests(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr(synlynk, "discover_agents", lambda **kw: [])
    monkeypatch.setattr(synlynk, "_llm_enrich", lambda *a, **kw: False)
    _tree(tmp_path, {
        "pyproject.toml": "[project]\nname = 'demo'\n",
        "package.json": '{"name":"demo"}',
    })
    synlynk.init(force=False, non_interactive=True)
    out = capsys.readouterr().out
    lang_line = next(line for line in out.splitlines() if "Languages:" in line)
    assert "Python" in lang_line
    assert "JavaScript" in lang_line
    assert "Languages: unknown" not in out
