import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

import synlynk.state_registry as state_registry
from synlynk.state_registry import (
    StateRegistryError,
    canonical_path,
    ensure_registered_product,
    identity_metadata,
    cmd_registry_prune,
    prune_dead_products,
    product_identity,
)


@pytest.fixture(autouse=True)
def _reset_skipped_workspace_notices(monkeypatch):
    if hasattr(state_registry, "_SKIPPED_WORKSPACE_NOTICES"):
        monkeypatch.setattr(state_registry, "_SKIPPED_WORKSPACE_NOTICES", set())


def test_registry_registration_is_idempotent_and_path_bound(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    canonical = tmp_path / "workspace" / "state.db"

    first = ensure_registered_product("demo", canonical, "product-demo")
    second = ensure_registered_product("demo", canonical, "different-id")

    assert first == second
    assert second["product_id"] == "product-demo"
    assert canonical_path("demo", tmp_path / "wrong.db") == canonical.resolve()

    with pytest.raises(StateRegistryError, match="canonical path mismatch"):
        ensure_registered_product("demo", tmp_path / "other" / "state.db")


def test_existing_corrupt_registry_fails_closed(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    registry.write_text("not json", encoding="utf-8")
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))

    with pytest.raises(StateRegistryError, match="unreadable"):
        canonical_path("demo", tmp_path / "state.db")


def test_missing_registry_entry_can_be_explicitly_recovered(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    existing = tmp_path / "state.db"
    existing.write_text("state")
    registry.write_text(json.dumps({"version": 1, "products": {}}))
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))

    assert canonical_path("demo", existing, allow_unregistered_existing=True) == existing.resolve()


def test_identity_metadata_rejects_copied_or_relocated_canonical(tmp_path):
    first = tmp_path / "first.db"
    second = tmp_path / "second.db"
    conn = sqlite3.connect(first)
    try:
        identity_metadata(conn, product_id="product-demo", mode="canonical", path=first)
        conn.commit()
        with pytest.raises(StateRegistryError, match="identity mismatch"):
            identity_metadata(conn, product_id="product-demo", mode="canonical", path=second)
    finally:
        conn.close()


def test_registry_file_is_atomic_json(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    ensure_registered_product("demo", tmp_path / "state.db", "product-demo")
    payload = json.loads(registry.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["products"]["demo"]["mode"] == "canonical"


def test_ensure_registered_product_persists_repo_path(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    db_path = tmp_path / "workspaces" / "acme" / "state.db"
    repo_path = tmp_path / "repos" / "acme"
    repo_path.mkdir(parents=True)

    entry = ensure_registered_product(
        "acme", db_path, product_id="pid-1", repo_path=repo_path
    )

    assert entry["repo_path"] == str(repo_path.resolve())
    payload = json.loads(registry.read_text())
    assert payload["products"]["acme"]["repo_path"] == str(repo_path.resolve())


def test_ensure_registered_product_repo_path_optional(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    db_path = tmp_path / "workspaces" / "acme" / "state.db"

    entry = ensure_registered_product("acme", db_path, product_id="pid-1")

    assert "repo_path" not in entry


def test_ensure_registered_product_backfills_repo_path_on_existing_entry(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    db_path = tmp_path / "workspaces" / "acme" / "state.db"
    repo_path = tmp_path / "repos" / "acme"
    repo_path.mkdir(parents=True)

    # First register without repo_path
    initial = ensure_registered_product("acme", db_path, product_id="pid-1")
    assert "repo_path" not in initial

    # Re-registering with repo_path backfills and persists it
    updated = ensure_registered_product("acme", db_path, product_id="pid-1", repo_path=repo_path)
    assert updated["repo_path"] == str(repo_path.resolve())

    payload = json.loads(registry.read_text())
    assert payload["products"]["acme"]["repo_path"] == str(repo_path.resolve())


def test_prune_dead_products_reports_without_writing_then_removes(tmp_path, monkeypatch, capsys):
    registry = tmp_path / "registry.json"
    live_repo = tmp_path / "live"
    live_repo.mkdir()
    registry.write_text(json.dumps({
        "version": 1,
        "products": {
            "live": {"repo_path": str(live_repo)},
            "dead": {"repo_path": str(tmp_path / "missing")},
            "legacy": {"canonical_path": str(tmp_path / "legacy.db")},
        },
    }))
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))

    assert prune_dead_products(dry_run=True) == ["dead"]
    assert set(json.loads(registry.read_text())["products"]) == {"live", "dead", "legacy"}

    assert prune_dead_products() == ["dead"]
    assert set(json.loads(registry.read_text())["products"]) == {"live", "legacy"}

    assert cmd_registry_prune(dry_run=True) == 0
    assert capsys.readouterr().out == "Would prune 0 dead registry entries.\n"


def test_typed_open_requires_explicit_noncanonical_modes(tmp_path):
    from synlynk import open_state_db

    with pytest.raises(ValueError, match="requires explicit_path"):
        open_state_db(mode="backup")
    with pytest.raises(RuntimeError, match="read-only by default"):
        open_state_db(mode="degraded", explicit_path=str(tmp_path / "state.db"))

    conn = open_state_db(mode="test", explicit_path=str(tmp_path / "test.db"))
    try:
        assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_product_identity_reads_configured_id_from_workspace_json(tmp_path):
    os.makedirs(tmp_path / ".synlynk")
    with open(tmp_path / ".synlynk" / "workspace.json", "w", encoding="utf-8") as f:
        json.dump({"product_id": "configured-product-xyz"}, f)
    assert product_identity("some-slug", repo_path=str(tmp_path)) == "configured-product-xyz"


def test_product_identity_falls_back_to_legacy_config_json(tmp_path):
    os.makedirs(tmp_path / ".synlynk")
    with open(tmp_path / ".synlynk" / "config.json", "w", encoding="utf-8") as f:
        json.dump({"product_id": "legacy-product-abc"}, f)
    assert product_identity("some-slug", repo_path=str(tmp_path)) == "legacy-product-abc"


def test_unsafe_repo_registration_is_skipped(tmp_path, monkeypatch, capsys):
    from synlynk.state_registry import ensure_registered_product, registry_path
    monkeypatch.delenv('SYNLYNK_ALLOW_TEMP_WORKSPACE', raising=False)
    for repo in (tmp_path, Path('/'), Path('/Users/example/repo/.worktrees/job')):
        assert ensure_registered_product('unsafe', tmp_path / 'state.db', repo_path=repo) is None
    assert not registry_path().exists()
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert "temporary directory" in lines[0]
    assert "SYNLYNK_ALLOW_TEMP_WORKSPACE=1" in lines[0]


def test_distinct_excluded_paths_emit_one_diagnostic_per_run(tmp_path, monkeypatch, capsys):
    """Three different excluded workspaces in one run share a single diagnostic."""
    from synlynk.state_registry import ensure_registered_product, registry_path

    monkeypatch.delenv("SYNLYNK_ALLOW_TEMP_WORKSPACE", raising=False)
    excluded = (
        Path("/"),
        Path("/Users/example/repo/.worktrees/job-a"),
        Path("/Users/example/repo/.worktrees/job-b"),
        tmp_path,
    )
    for index, repo in enumerate(excluded):
        assert ensure_registered_product(f"unsafe-{index}", tmp_path / "state.db", repo_path=repo) is None
    assert not registry_path().exists()
    lines = [line for line in capsys.readouterr().err.splitlines() if line.strip()]
    assert len(lines) == 1
    assert "filesystem root" in lines[0]
    assert "cd into a project repository" in lines[0]


def test_unsafe_repo_registration_emits_one_actionable_line_for_repeated_calls(tmp_path, monkeypatch, capsys):
    from synlynk.state_registry import ensure_registered_product, registry_path

    monkeypatch.delenv("SYNLYNK_ALLOW_TEMP_WORKSPACE", raising=False)
    for _ in range(3):
        assert ensure_registered_product("unsafe", tmp_path / "state.db", repo_path=tmp_path) is None
    assert not registry_path().exists()
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert str(tmp_path.resolve()) in lines[0]
    assert "temporary directory" in lines[0]
    assert "SYNLYNK_ALLOW_TEMP_WORKSPACE=1" in lines[0]


def test_linked_worktree_with_git_file_is_excluded(tmp_path, monkeypatch, capsys):
    from synlynk.state_registry import ensure_registered_product, registry_path

    monkeypatch.delenv("SYNLYNK_ALLOW_TEMP_WORKSPACE", raising=False)
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(tmp_path / "registry.json"))
    monkeypatch.setattr(state_registry, "_temp_workspace_roots", list, raising=False)

    main_repo = tmp_path / "main-repo"
    main_repo.mkdir()
    subprocess.run(["git", "init"], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-m", "init"],
        cwd=main_repo,
        check=True,
        capture_output=True,
    )
    linked_wt = tmp_path / "linked-wt"
    subprocess.run(
        ["git", "worktree", "add", "-b", "wt-branch", str(linked_wt)],
        cwd=main_repo,
        check=True,
        capture_output=True,
    )

    assert (linked_wt / ".git").is_file()
    assert ".worktrees" not in linked_wt.parts

    # Linked worktrees (.git as a file) must be excluded even outside temp roots.
    assert ensure_registered_product("linked", tmp_path / "linked.db", repo_path=linked_wt) is None
    assert ensure_registered_product("linked", tmp_path / "linked.db", repo_path=linked_wt) is None
    assert not registry_path().exists()

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert "linked git worktree" in lines[0]
    assert "main repository" in lines[0]

    # Contrast with the main checkout (.git as a directory), which registers cleanly.
    entry = ensure_registered_product("main", tmp_path / "main.db", repo_path=main_repo)
    assert entry is not None
    assert entry["repo_path"] == str(main_repo.resolve())


def test_normal_repo_registers_and_override_allows_temp(tmp_path, monkeypatch):
    from pathlib import Path

    from synlynk.state_registry import ensure_registered_product
    monkeypatch.delenv('SYNLYNK_ALLOW_TEMP_WORKSPACE', raising=False)
    home_repo = Path("/Users/example/dev/parent-x/repo-x")
    assert ensure_registered_product('normal', tmp_path / 'state.db', repo_path=home_repo) is not None
    assert ensure_registered_product('worktrees-named', tmp_path / 'state.db', repo_path=Path("/Users/example/dev/worktrees/app")) is not None
    assert ensure_registered_product('tmp', tmp_path / 'state2.db', repo_path=tmp_path) is None
    monkeypatch.setenv('SYNLYNK_ALLOW_TEMP_WORKSPACE', '1')
    assert ensure_registered_product('tmp', tmp_path / 'state2.db', repo_path=tmp_path) is not None
