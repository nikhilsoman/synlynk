import pytest
from synlynk.planning.publish import publish
from tests.planning_helpers import make_db

def test_publish_checks_capability_and_calls_writer_once():
    calls=[]; plan={'plan_id':'p1'}
    with pytest.raises(PermissionError): publish(make_db(), plan, role='dev', writers={'docs_pr': lambda p,r: calls.append((p,r))})
    publish(make_db(), plan, role='pm', writers={'docs_pr': lambda p,r: calls.append((p,r))})
    assert calls == [(plan, 'pm')]

def test_direct_observe_records_would_have_run():
    c=make_db(); publish(c, {'plan_id':'p1'}, role='pm', path='direct', policy={'planning': {'publish_direct_mode':'observe'}}, writers={'docs_pr': lambda p,r: None})
    assert c.execute("select event from plan_ledger").fetchone()[0] == 'direct_would_have_run'


@pytest.mark.parametrize("mode,branch", [("ledger_branch", "planning-ledger"), ("direct", "main")])
def test_production_writer_commits_to_target_branch(tmp_path, monkeypatch, mode, branch):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-b", "main")
    git("config", "user.name", "Planning Test")
    git("config", "user.email", "test@example.com")
    git("commit", "--allow-empty", "-m", "seed")
    git("checkout", "-b", "feature")
    monkeypatch.chdir(tmp_path)
    result = publish(
        make_db(), {"plan_id": "p1", "body": "# Approved", "sealed_at": "2026-12-21"},
        role="pm", path=mode, policy={"planning": {"publish_direct_mode": "enforce"}},
    )
    assert git("show", f"{branch}:{result['path']}") == "# Approved"
    assert git("branch", "--show-current") == "feature"
    assert git("status", "--porcelain") == ""


def test_direct_rejects_unknown_policy_mode():
    with pytest.raises(PermissionError):
        publish(make_db(), {"plan_id": "p1"}, role="pm", path="direct",
                policy={"planning": {"publish_direct_mode": "typo"}},
                writers={"direct": lambda p, r: pytest.fail("direct must fail closed")})


def test_docs_pr_publishes_branch_and_opens_pr_as_role(tmp_path, monkeypatch):
    import subprocess

    real_run = subprocess.run

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-b", "main")
    git("config", "user.name", "Planning Test")
    git("config", "user.email", "test@example.com")
    git("remote", "add", "origin", "git@github.com:owner/repo.git")
    git("commit", "--allow-empty", "-m", "seed")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.gh_role.get_role_gh_env", lambda role: {
        "GH_TOKEN": "test-fixture", "GH_CONFIG_DIR": str(tmp_path),
    })
    calls = []

    def run(command, **kwargs):
        if command[0] == "synlynk" or "push" in command:
            calls.append(command)
            return subprocess.CompletedProcess(command, 0)
        return real_run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    result = publish(make_db(), {"plan_id": "p1", "body": "# Approved", "sealed_at": "2026-12-21"},
                     role="pm")
    branch = "docs/pm/plan-p1"
    assert result["path"] == "docs/superpowers/plans/2026-12-21-p1.md"
    assert git("show", f"{branch}:{result['path']}") == "# Approved"
    assert calls[0][-3:] == ["push", "https://github.com/owner/repo.git", f"HEAD:refs/heads/{branch}"]
    assert calls[1][:7] == ["synlynk", "gh", "--role", "pm", "--", "pr", "create"]
