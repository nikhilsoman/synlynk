import json
import os
import subprocess
import sys
from pathlib import Path

from synlynk.taxonomy import get_entry


REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "bin" / "synlynk.py"


def _run_domain(tmp_path, *arguments):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, str(CLI), "domain", *arguments],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HOME": str(home)},
    )


def _write_graph(tmp_path):
    graph_path = tmp_path / ".synlynk" / "domaingraph.json"
    graph_path.parent.mkdir()
    graph_path.write_text(
        json.dumps(
            {
                "built_at": "2026-11-29T12:00:00+00:00",
                "pack": {
                    "industry": "software_technology",
                    "domain": "mobile_applications",
                    "version": "1.0.0",
                },
                "code_to_domain_index": {"app/Main.kt": {}},
                "doc_to_domain_index": {"docs/design.md": {}},
                "task_index": {"ui_layout_implementation": {}},
            }
        ),
        encoding="utf-8",
    )


def _write_workspace_pack(tmp_path, *, version):
    source = REPO_ROOT / "synlynk" / "packs" / "mobile_applications.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["version"] = version
    pack_path = tmp_path / ".synlynk" / "packs" / "mobile_applications.json"
    pack_path.parent.mkdir(parents=True, exist_ok=True)
    pack_path.write_text(json.dumps(payload), encoding="utf-8")


def test_domain_list_reports_active_and_available_packs(tmp_path):
    _write_graph(tmp_path)

    result = _run_domain(tmp_path, "list")

    assert result.returncode == 0, result.stderr
    assert "mobile_applications" in result.stdout
    assert "software_generic" in result.stdout
    assert "active" in result.stdout.lower()
    assert "built-in" in result.stdout.lower()


def test_domain_list_preserves_compiled_version_when_override_is_newer(tmp_path):
    _write_graph(tmp_path)
    _write_workspace_pack(tmp_path, version="2.0.0")

    result = _run_domain(tmp_path, "list")

    assert result.returncode == 0, result.stderr
    assert "mobile_applications      1.0.0" in result.stdout
    assert "mobile_applications      2.0.0" in result.stdout
    assert "compiled-graph" in result.stdout


def test_domain_list_keeps_active_pack_missing_from_available_sources(tmp_path):
    _write_graph(tmp_path)
    graph_path = tmp_path / ".synlynk" / "domaingraph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["pack"].update(domain="private_domain", version="7.1.0")
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    result = _run_domain(tmp_path, "list")

    assert result.returncode == 0, result.stderr
    assert "private_domain" in result.stdout
    assert "7.1.0" in result.stdout
    assert "active" in result.stdout.lower()


def test_domain_inspect_displays_pack_hierarchy(tmp_path):
    result = _run_domain(tmp_path, "inspect", "mobile_applications")

    assert result.returncode == 0, result.stderr
    assert "Mobile Applications" in result.stdout
    assert "android_kotlin" in result.stdout
    assert "client_engineering" in result.stdout
    assert "feature_screen_delivery" in result.stdout


def test_domain_status_reports_compiled_graph_summary(tmp_path):
    _write_graph(tmp_path)

    result = _run_domain(tmp_path, "status")

    assert result.returncode == 0, result.stderr
    assert "compiled" in result.stdout.lower()
    assert "mobile_applications@1.0.0" in result.stdout
    assert "Code mappings: 1" in result.stdout
    assert "Doc mappings: 1" in result.stdout
    assert "Tasks: 1" in result.stdout


def test_domain_status_handles_workspace_without_compiled_graph(tmp_path):
    result = _run_domain(tmp_path, "status")

    assert result.returncode == 0, result.stderr
    assert "not compiled" in result.stdout.lower()
    assert ".synlynk/domaingraph.json" in result.stdout


def test_domain_status_reports_invalid_graph_without_crashing(tmp_path):
    graph_path = tmp_path / ".synlynk" / "domaingraph.json"
    graph_path.parent.mkdir()
    graph_path.write_text('{"pack": []}', encoding="utf-8")

    result = _run_domain(tmp_path, "status")

    assert result.returncode == 0, result.stderr
    assert "invalid" in result.stdout.lower()


def test_domain_commands_are_registered_as_standard_taxonomy_entries():
    for command in ("domain list", "domain inspect", "domain status"):
        entry = get_entry(command)
        assert entry["maturity_tier"] == 1
        assert entry["governs_stage"] == "visualize"


def test_domain_enrollment_hides_legacy_sidecar(tmp_path, monkeypatch):
    monkeypatch.delenv("SYNLYNK_REGISTRY_PATH", raising=False)
    _write_graph(tmp_path)
    _write_workspace_pack(tmp_path, version="2.0.0")
    result = _run_domain(tmp_path, "enroll")
    assert result.returncode == 0, result.stderr + result.stdout
    assert "not compiled" in _run_domain(tmp_path, "status").stdout
    assert "Version: 1.1.0" in _run_domain(tmp_path, "inspect", "mobile_applications").stdout
