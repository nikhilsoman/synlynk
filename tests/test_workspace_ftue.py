import json

import synlynk
from synlynk.workspace import workspace_add_ftue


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
