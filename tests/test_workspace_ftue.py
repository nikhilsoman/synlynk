import json
import pytest

import synlynk
from synlynk.workspace import cmd_workspace_add, workspace_add_ftue


def test_workspace_add_ftue_scans_and_registers_repo(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "payments"
    repo.mkdir()
    (repo / ".git").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("synlynk.workspace._read_key", lambda: "\n")

    result = workspace_add_ftue(str(repo), workspace_name="platform")

    assert result["status"] == "added"
    config = json.loads((tmp_path / ".synlynk" / "workspaces" / "platform" / "config.json").read_text())
    assert config["repos"][0]["name"] == "payments"
    assert "added" in capsys.readouterr().out.lower()


def test_multi_repo_launch_orders_by_gap_and_churn_urgency():
    scan = {
        "topology": "multi",
        "repos": [
            {"name": "first", "tests": {"gap_count": 1}, "git": {"churn": [{"commits": 2}]}},
            {"name": "urgent", "tests": {"gap_count": 8}, "git": {"churn": [{"commits": 20}, {"commits": 10}]}},
        ],
    }
    assert [repo["name"] for repo in synlynk._prioritize_launch_repos(scan)] == ["urgent", "first"]


def test_workspace_add_merges_existing_config(tmp_path, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for repo in (first, second):
        repo.mkdir()
        (repo / ".git").mkdir()
    config_dir = tmp_path / ".synlynk" / "workspaces" / "platform"
    config_dir.mkdir(parents=True)
    config_path = config_dir / "config.json"
    config_path.write_text(json.dumps({
        "workspace_name": "platform", "topology": "single",
        "repos": [{"path": str(first), "name": "first", "stack_labels": ["python"]}],
        "agent_roles": {"dev": "codex"}, "created_at": "original",
        "last_scanned_at": "old",
    }))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("synlynk.workspace._read_key", lambda: "\n")

    result = workspace_add_ftue(str(second), workspace_name="platform")

    assert result["status"] == "added"
    config = json.loads(config_path.read_text())
    assert [repo["name"] for repo in config["repos"]] == ["first", "second"]
    assert config["topology"] == "multi"
    assert config["agent_roles"] == {"dev": "codex"}
    assert config["created_at"] == "original"


def test_workspace_add_cancellation_and_non_git_error(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    monkeypatch.setattr("synlynk.workspace._read_key", lambda: "q")
    assert workspace_add_ftue(str(repo))["status"] == "cancelled"
    assert cmd_workspace_add(type("Args", (), {"path": str(tmp_path / "missing"), "workspace_name": None})()) == 1
    assert "not a git repository" in capsys.readouterr().out


def test_launch_screen_uses_prioritized_multi_repo_scan(monkeypatch, capsys):
    from synlynk import wizard
    scan = {"workspace_name": "platform", "topology": "multi", "repos": [
        {"name": "first", "stack_labels": [], "tests": {"gap_count": 1}},
        {"name": "urgent", "stack_labels": [], "tests": {"gap_count": 5}},
    ], "harnesses": []}
    monkeypatch.setattr(wizard, "_wiz_clear", lambda: None)
    monkeypatch.setattr(wizard, "_pkg", lambda name: (lambda: "s") if name == "_wiz_read_key" else getattr(wizard, name))
    wizard._launch_screen_tasks([{"id": "task", "title": "Task", "cycle": "build", "description": "x"}], scan)
    output = capsys.readouterr().out
    assert "urgent" in output and "first" in output


@pytest.mark.parametrize("value", [[], None])
def test_workspace_config_accepts_non_object_json(tmp_path, monkeypatch, value):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_dir = tmp_path / ".synlynk" / "workspaces" / "platform"
    config_dir.mkdir(parents=True)
    (config_dir / "config.json").write_text(json.dumps(value))
    path = synlynk.write_workspace_config({"repos": []}, "platform")
    assert json.loads(open(path).read())["repos"] == []


def test_workspace_add_cli_dispatch(tmp_path, monkeypatch):
    from synlynk import cli, workspace
    calls = []
    monkeypatch.setattr(workspace, "cmd_workspace_add", lambda args: calls.append((args.path, args.workspace_name)) or 0)
    args = cli.build_parser().parse_args(["workspace", "add", str(tmp_path), "--workspace", "platform"])
    assert args.workspace_name == "platform"
    with pytest.raises(SystemExit) as result:
        cli._dispatch_command(["workspace", "add", str(tmp_path), "--workspace", "platform"])
    assert result.value.code == 0
    assert calls == [(str(tmp_path), "platform")]


def test_multi_repo_scan_prioritizes_and_selects_repo_tasks(tmp_path, monkeypatch, capsys):
    from synlynk import wizard
    roots = [tmp_path / "first", tmp_path / "urgent"]
    for root in roots:
        root.mkdir()
    monkeypatch.setattr(synlynk, "_scan_stage_tests", lambda root, out: out.update(tests={"gap_count": 9 if root.endswith("urgent") else 1}))
    monkeypatch.setattr(synlynk, "_scan_stage_git", lambda root, out: out.update(git={"churn": []}))
    for name in ("_scan_stage_stack", "_scan_stage_source", "_scan_stage_complexity", "_scan_stage_arch"):
        monkeypatch.setattr(synlynk, name, lambda root, out: None)
    scan = synlynk.run_workspace_scan(roots=[str(root) for root in roots], deep=True)
    assert [r["name"] for r in synlynk._prioritize_launch_repos(scan)] == ["urgent", "first"]
    keys = iter(["2", "s"])
    monkeypatch.setattr(synlynk, "_wiz_read_key", lambda: next(keys))
    monkeypatch.setattr(wizard, "_wiz_clear", lambda: None)
    selected = []
    monkeypatch.setattr(synlynk, "_select_launch_tasks", lambda data: selected.append(data) or [])
    monkeypatch.setattr(synlynk, "_returning_launch_summary", lambda data: None)
    assert wizard.cmd_launch_ftue(workspace=scan)
    assert selected[0]["repos"][0]["name"] == "first"
    assert selected[0]["tests"]["gap_count"] == 1
    assert "urgent" in capsys.readouterr().out
