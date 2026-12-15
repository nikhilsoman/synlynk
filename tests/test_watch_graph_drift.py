import json
import pytest
from pathlib import Path
from synlynk.watch import check_and_refresh_ast_on_drift, _get_head_commit

def test_watch_detects_head_drift_and_triggers_extract(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n")
    # The graph inventory comes from git, so this must be a real repo with a real HEAD.
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                   cwd=repo, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
                          text=True, check=True).stdout.strip()
    graph_out = repo / ".synlynk" / "graphify-out"
    graph_out.mkdir(parents=True)
    manifest = graph_out / "manifest.json"
    manifest.write_text(json.dumps({"built_at_commit": "old-sha-123", "lifecycle": "brownfield"}))

    extracted = []
    def fake_extract(r):
        extracted.append(r)
        manifest.write_text(json.dumps({"built_at_commit": head}))
        # A refresh only counts if it yields a current graph (T6): cover the in-scope file.
        (graph_out / "graph.json").write_text(json.dumps({
            "nodes": [{"id": "app", "source_file": "app.py"}],
            "links": [], "built_at_commit": head,
        }))
        return True
    monkeypatch.setattr("synlynk.scan._run_graphify_extract", fake_extract)

    refreshed = check_and_refresh_ast_on_drift(str(repo))
    assert refreshed is True
    assert len(extracted) == 1
    updated_manifest = json.loads(manifest.read_text())
    assert updated_manifest["built_at_commit"] == head

def test_watch_refresh_failure_records_context_sentinel(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / ".synlynk" / "graphify-out").mkdir(parents=True)
    (repo / "app.py").write_text("x = 1\n")
    monkeypatch.setattr("synlynk.watch._get_head_commit", lambda r: "new-sha")
    def boom(root):
        raise RuntimeError("extract down")
    monkeypatch.setattr("synlynk.scan._run_graphify_extract", boom)
    refreshed = check_and_refresh_ast_on_drift(str(repo))
    assert refreshed is False
    sentinel = (repo / ".synlynk" / "sentinel.md").read_text()
    assert "CONTEXT_BUILD_DEGRADED" in sentinel
    assert "extract down" in sentinel


def test_watch_no_drift_skips_extract(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    syn = repo / ".synlynk" / "graphify-out"
    syn.mkdir(parents=True)
    manifest = syn / "manifest.json"
    manifest.write_text(json.dumps({"built_at_commit": "same-sha-123"}))

    monkeypatch.setattr("synlynk.watch._get_head_commit", lambda r: "same-sha-123")
    extracted = []
    monkeypatch.setattr("synlynk.scan._run_graphify_extract", lambda r: extracted.append(r) or True)

    refreshed = check_and_refresh_ast_on_drift(str(repo))
    assert refreshed is False
    assert len(extracted) == 0


def test_watch_writes_viz_cache_for_dirty_tree(tmp_path, monkeypatch):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
        cwd=repo,
        check=True,
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    # Dirty in-scope edit
    (repo / "app.py").write_text("x = 2\n")

    graph_out = repo / ".synlynk" / "graphify-out"
    graph_out.mkdir(parents=True)
    (graph_out / "manifest.json").write_text(json.dumps({"built_at_commit": "old-sha"}))

    def fake_extract(r):
        (graph_out / "manifest.json").write_text(json.dumps({"built_at_commit": head}))
        (graph_out / "graph.json").write_text(json.dumps({
            "nodes": [{"id": "app", "source_file": "app.py"}],
            "links": [],
            "built_at_commit": head,
        }))
        return True

    cache_calls = []
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    monkeypatch.setattr("synlynk.scan._run_graphify_extract", fake_extract)
    monkeypatch.setattr("synlynk.viz._write_cache", lambda r: cache_calls.append(r))

    refreshed = check_and_refresh_ast_on_drift(str(repo))
    assert refreshed is True
    assert cache_calls == [str(repo)]
