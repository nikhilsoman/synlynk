import json
import pytest
from pathlib import Path
from synlynk.pack import pack_body, synthesize_context_pack, synthesize_sub3k_context_pack, _cut_to_token_budget

from test_domain_pack_activation import prepare, workspace


def test_dispatch_uses_reviewed_generation_through_rollback(workspace):
    from synlynk.domain_pack_activation import activate, approve, rollback
    from synlynk.domain_pack_loader import load_builtin_pack
    from synlynk.domaingraph import compile_domain_graph

    (workspace / "build.gradle.kts").touch()
    (workspace / "Main.kt").touch()
    synlynk = workspace / ".synlynk"
    graphify = synlynk / "graphify-out"
    graphify.mkdir(parents=True)
    (graphify / "graph.json").write_text(json.dumps({
        "nodes": [{"id": "Main", "label": "Main", "file": "Main.kt"}], "edges": [],
    }))
    legacy = synlynk / "domaingraph.json"
    legacy.write_text(json.dumps({
        "composition_sha256": "stale",
        "pack": {"domain": "mobile_applications", "version": "99.0.0"},
        "task_index": {"ui_layout_implementation": {"tools": ["stale-legacy-tool"]}},
    }))

    def dispatch():
        return synthesize_sub3k_context_pack(str(workspace), task_text="Main ui layout implementation")

    _, draft, reviewer = prepare(workspace)
    assert "### Domain Grounding: `mobile_applications`" not in dispatch()
    approve(workspace, draft, reviewer, accept_breaking=True)
    first = activate(workspace, draft)
    assert "stale-legacy-tool" not in dispatch()
    assert "### Domain Grounding: `mobile_applications`" in dispatch()

    _, draft, reviewer = prepare(workspace, "3.0.0")
    approve(workspace, draft, reviewer, accept_breaking=True)
    activate(workspace, draft)
    rollback(workspace, first, "restore reviewed baseline")
    assert "stale-legacy-tool" not in dispatch()
    assert "### Domain Grounding: `mobile_applications`" in dispatch()
    graph = compile_domain_graph(str(workspace), load_builtin_pack("mobile_applications"))
    assert graph["pack"]["version"] == "2.0.0"
    assert json.loads(legacy.read_text())["pack"]["version"] == "99.0.0"


def test_cut_to_token_budget():
    text = "word " * 3000
    cut = _cut_to_token_budget(text, token_budget=1500)
    # 1 token ~= 4 chars, 1500 tokens ~= 6000 chars
    assert len(cut) <= 6100
    assert "[Context truncated to 1500 token budget]" in cut


def test_synthesize_context_pack_extracts_target_symbols(tmp_path):
    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    graph = {
        "nodes": [
            {"id": "synlynk.daemon:run_loop", "label": "run_loop", "file": "synlynk/daemon.py", "line": 145},
            {"id": "synlynk.db:init_db", "label": "init_db", "file": "synlynk/db.py", "line": 20},
        ],
        "edges": [
            {"source": "synlynk.daemon:run_loop", "target": "synlynk.db:init_db", "kind": "calls"}
        ]
    }
    (out_dir / "graph.json").write_text(json.dumps(graph))

    pack = synthesize_context_pack(str(tmp_path), task_text="Fix error in run_loop during startup")
    assert "## Task Context Pack" in pack
    assert "run_loop" in pack
    assert "synlynk/daemon.py" in pack


def test_synthesize_context_pack_returns_empty_when_no_graph(tmp_path):
    pack = synthesize_context_pack(str(tmp_path), task_text="Some random task")
    assert pack_body(pack) == "" and "unavailable" in pack


def test_format_prompt_for_agent_injects_pack_on_turn_1(tmp_path):
    from synlynk.dispatch import _format_prompt_for_agent

    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    graph = {
        "nodes": [
            {"id": "synlynk.auth:verify_jwt", "label": "verify_jwt", "file": "synlynk/auth.py", "line": 42},
        ],
        "edges": []
    }
    (out_dir / "graph.json").write_text(json.dumps(graph))

    prompt = _format_prompt_for_agent(
        agent="codex",
        context_text="Base project context",
        story_id="story-100",
        task="Refactor verify_jwt in auth module",
        file_section="",
        verify_section="",
        cwd_hint=str(tmp_path),
    )
    assert "## Task Context Pack" in prompt
    assert "verify_jwt" in prompt
    assert "synlynk/auth.py:L42" in prompt


def test_cmd_pack_cli(tmp_path, capsys):
    import argparse
    from synlynk.pack import cmd_pack

    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    graph = {
        "nodes": [
            {"id": "synlynk.auth:verify_jwt", "label": "verify_jwt", "file": "synlynk/auth.py", "line": 42},
        ],
        "edges": []
    }
    (out_dir / "graph.json").write_text(json.dumps(graph))

    args = argparse.Namespace(target="verify_jwt", budget=1500, repo_root=str(tmp_path))
    ret = cmd_pack(args)
    assert ret == 0
    captured = capsys.readouterr()
    assert "## Task Context Pack" in captured.out
    assert "verify_jwt" in captured.out

def test_synthesize_context_pack_with_story_lookup(tmp_path, monkeypatch):
    """Verify story pack assembly does not raise SQLite OperationalError (gh:#5169)."""
    import sqlite3
    import synlynk
    from synlynk.db import _migrate_db
    from synlynk.worktree_sparse import derive_sparse_cone_paths_from_graph

    db_path = tmp_path / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))

    conn = sqlite3.connect(str(db_path))
    _migrate_db(conn)
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?, ?)", ("story-42", "Fix auth token expiration"))
    conn.commit()
    conn.close()

    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    graph = {
        "nodes": [
            {"id": "synlynk.auth:verify_jwt", "label": "verify_jwt", "file": "synlynk/auth.py", "line": 42},
        ],
        "edges": []
    }
    (out_dir / "graph.json").write_text(json.dumps(graph))

    pack = synthesize_context_pack(str(tmp_path), story_id="story-42")
    assert "## Task Context Pack" in pack
    assert "verify_jwt" in pack

    # Also verify worktree_sparse story query
    cone_paths = derive_sparse_cone_paths_from_graph(str(tmp_path), story_id="story-42")
    assert isinstance(cone_paths, list)
