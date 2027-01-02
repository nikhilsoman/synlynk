"""Rung 1: observe-only workspace upgrade path (story-815028ca).

Offline-only: no network, no writes to the workspace, no commits.
"""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _make_repo(tmp_path, autonomy_mode="manual", branch_files=True):
    repo = tmp_path / "ws"
    repo.mkdir()
    syn = repo / ".synlynk"
    syn.mkdir()
    (syn / "workspace.json").write_text(json.dumps({"autonomy_mode": autonomy_mode}))
    if branch_files:
        (repo / "CLAUDE.md").write_text("hello\n")
    return repo


def test_observe_module_exists_and_reports_do_no_harm():
    from synlynk import upgrade_observe

    assert isinstance(upgrade_observe.DO_NO_HARM_RULES, list)
    assert len(upgrade_observe.DO_NO_HARM_RULES) >= 5
    blob = "\n".join(upgrade_observe.DO_NO_HARM_RULES).lower()
    assert "no writes" in blob or "no filesystem writes" in blob
    assert "no network" in blob
    assert "no commit" in blob


def test_observe_upgrade_is_read_only_and_autonomy_disabled(tmp_path, monkeypatch):
    from synlynk import upgrade_observe

    repo = _make_repo(tmp_path, autonomy_mode="manual")
    before = sorted(p.name for p in repo.iterdir())

    # Offline guard: any subprocess/network use fails the test.
    def _no_run(*a, **kw):
        raise AssertionError("observe path must not shell out to network/mutating cmds")

    monkeypatch.setattr(upgrade_observe.subprocess, "run", _no_run)

    report = upgrade_observe.observe_workspace_upgrade(str(repo))
    assert report["dry_run"] is True
    assert report["applied"] is False
    assert report["would_commit"] is False
    assert report["create_ledger"] is False
    assert report["autonomy_mode"] == "manual"
    assert report["autonomy_disabled"] is True
    assert "changes" in report
    # No writes: same top-level entries, no state.db created.
    after = sorted(p.name for p in repo.iterdir())
    assert before == after
    assert not (repo / ".synlynk" / "state.db").exists()


def test_observe_upgrade_flags_enabled_autonomy_without_changing_it(tmp_path):
    from synlynk import upgrade_observe

    repo = _make_repo(tmp_path, autonomy_mode="autonomous")
    report = upgrade_observe.observe_workspace_upgrade(str(repo))
    assert report["autonomy_mode"] == "autonomous"
    assert report["autonomy_disabled"] is False
    assert "autonomy" in report["report_text"].lower()
    # Must not have disabled autonomy as a side effect.
    data = json.loads((repo / ".synlynk" / "workspace.json").read_text())
    assert data["autonomy_mode"] == "autonomous"


def test_observe_upgrade_never_touches_protected_branch(tmp_path, monkeypatch):
    from synlynk import upgrade_observe

    repo = _make_repo(tmp_path)
    monkeypatch.setattr(upgrade_observe, "_git_branch", lambda _r: "main")
    report = upgrade_observe.observe_workspace_upgrade(str(repo))
    assert report["refused"] == "main"
    assert report["applied"] is False


def test_observe_report_mentions_sparse_checkout_disable_first(tmp_path):
    from synlynk import upgrade_observe

    repo = _make_repo(tmp_path)
    report = upgrade_observe.observe_workspace_upgrade(str(repo))
    assert "git sparse-checkout disable" in report["report_text"]


def test_observe_invalid_workspace_mode_uses_runtime_precedence(tmp_path):
    """Regression: invalid workspace.json must not fall through to config.json.

    Runtime (synlynk.autonomy.get_autonomy_mode) selects workspace.json
    whenever it exists and defaults to supervised for an invalid value.
    """
    from synlynk import upgrade_observe

    repo = tmp_path / "ws"
    repo.mkdir()
    syn = repo / ".synlynk"
    syn.mkdir()
    (syn / "workspace.json").write_text(json.dumps({"autonomy_mode": "bogus-invalid"}))
    (syn / "config.json").write_text(json.dumps({"autonomy_mode": "manual"}))

    report = upgrade_observe.observe_workspace_upgrade(str(repo))
    assert report["autonomy_mode"] == "supervised"
    assert report["autonomy_disabled"] is False


def _snapshot_tree(root):
    snap = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file():
            snap[str(path.relative_to(root))] = path.read_bytes()
    return snap


@pytest.mark.parametrize(
    ("flag", "skip_reconcile"),
    [
        ("--observe", None),
        ("--obs", None),
        ("--obs", "1"),
    ],
)
def test_cli_observe_leaves_initialized_target_unchanged(
    tmp_path, monkeypatch, capsys, flag, skip_reconcile
):
    """Real CLI entry point: observe spellings must not touch an initialized target.

    Regression: observe mode used to run after job reconciliation and the
    flight recorder, creating `.synlynk/flight.jsonl` (even with
    SYNLYNK_SKIP_RECONCILE=1) and reaching the database-backed staleness
    check before the observe handler. Guarding only `--observe` by string
    also missed argparse abbreviations like `--obs`.
    """
    from synlynk.cli import main

    repo = _make_repo(tmp_path, autonomy_mode="manual")
    before = _snapshot_tree(repo)
    monkeypatch.chdir(repo)
    if skip_reconcile is None:
        monkeypatch.delenv("SYNLYNK_SKIP_RECONCILE", raising=False)
    else:
        monkeypatch.setenv("SYNLYNK_SKIP_RECONCILE", skip_reconcile)
    with pytest.raises(SystemExit) as exc_info:
        main(["upgrade", flag, "--repo", "."])
    assert exc_info.value.code == 0
    assert "observe-only" in capsys.readouterr().out
    assert _snapshot_tree(repo) == before


@pytest.mark.parametrize("flag", ["--observe", "--obs"])
def test_cli_observe_missing_repo_value_leaves_workspace_unchanged(
    tmp_path, monkeypatch, capsys, flag
):
    from synlynk.cli import main

    repo = _make_repo(tmp_path)
    before = _snapshot_tree(repo)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("SYNLYNK_SKIP_RECONCILE", "1")

    with pytest.raises(SystemExit) as exc_info:
        main(["upgrade", flag, "--repo"])

    assert exc_info.value.code == 2
    assert "argument --repo: expected one argument" in capsys.readouterr().err
    assert _snapshot_tree(repo) == before
