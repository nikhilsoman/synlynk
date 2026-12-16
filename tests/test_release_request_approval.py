import json
import subprocess

import pytest

from synlynk.release_approval import Candidate, changelog_digest, short_digest


@pytest.fixture
def candidate_repo(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/example/synlynk.git")
    changelog = "## [v1.2.3]\n\n- Release notes\n"
    (tmp_path / "VERSION").write_text("1.2.3\n")
    (tmp_path / "CHANGELOG.md").write_text(changelog)
    git("add", ".")
    git("-c", "user.name=Tester", "-c", "user.email=test@example.com",
        "commit", "-qm", "Prepare release (#42)")
    sha = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", sha)
    return tmp_path, git, short_digest(Candidate("1.2.3", sha, changelog_digest(changelog, "1.2.3")))


@pytest.fixture
def github(monkeypatch):
    calls, issues = [], []
    comments = {}
    monkeypatch.setenv("GH_TOKEN", "host-auth")
    monkeypatch.setenv("GITHUB_TOKEN", "host-auth")
    monkeypatch.setenv("GH_ENTERPRISE_TOKEN", "host-auth")
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    run = subprocess.run

    def fake_run(args, **kwargs):
        if args[0] != "synlynk":
            return run(args, **kwargs)
        env = kwargs["env"]
        assert not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & env.keys()
        assert env["SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH"] == "0"
        assert args[:5] == ["synlynk", "gh", "--role", "tpm", "--"]
        command = args[5:]
        calls.append(command)
        if command[:2] == ["issue", "create"]:
            url = f"https://github.com/example/synlynk/issues/{len(issues) + 1}"
            issues.append({
                "title": command[command.index("--title") + 1],
                "body": command[command.index("--body") + 1],
                "number": len(issues) + 1,
                "html_url": url,
            })
            output = url
        elif command[:2] == ["issue", "comment"]:
            comments.setdefault(command[2], []).append({"body": command[-1]})
            output = "comment posted"
        elif "/comments?" in command[-1]:
            number = command[-1].split("/")[-2]
            output = json.dumps([comments.get(number, [])])
        elif "/status" in command[-1]:
            output = json.dumps({"state": "success"})
        elif "/check-runs" in command[-1]:
            output = json.dumps([{"check_runs": [{"status": "completed", "conclusion": "success"}]}])
        else:
            output = json.dumps([issues])
        return subprocess.CompletedProcess(args, 0, output, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls, issues


def request(root, role="tpm", version="1.2.3"):
    from synlynk.release_approval_request import request_release_approval

    return request_release_approval(root, version, role)


def test_request_creates_manifest_and_reuses_same_digest(candidate_repo, github):
    root, git, digest = candidate_repo
    calls, issues = github
    assert request(root) == request(root) == "https://github.com/example/synlynk/issues/1"
    assert sum(call[:2] == ["issue", "create"] for call in calls) == 1
    create = next(call for call in calls if call[:2] == ["issue", "create"])
    assert create[create.index("--label") + 1] == "release-approval"
    assert issues[0]["title"] == "[RELEASE-APPROVAL] v1.2.3"
    body = issues[0]["body"]
    assert f"approve v1.2.3 {digest}" in body.splitlines()
    assert f"revoke v1.2.3 {digest}" in body.splitlines()
    assert git("rev-parse", "HEAD") in body
    assert "README docs-check: failed" in body
    assert "CI status: success" in body
    assert "Constituent PR count: 1" in body


@pytest.mark.parametrize("role", ["qa", "dev"])
def test_request_refuses_unauthorized_roles(candidate_repo, github, role):
    with pytest.raises(RuntimeError, match="not authorized"):
        request(candidate_repo[0], role)
    assert github[0] == []


def test_request_refuses_commit_outside_main(candidate_repo, github):
    root, git, _ = candidate_repo
    git("-c", "user.name=Tester", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "Unmerged commit")
    with pytest.raises(RuntimeError, match="reachable from origin/main"):
        request(root)
    assert github[0] == []


def test_request_supersedes_previous_digest_without_closing(candidate_repo, github):
    root, git, _ = candidate_repo
    old_url = request(root)
    git("-c", "user.name=Tester", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "New candidate")
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
    new_url = request(root)
    assert new_url != old_url
    comments = [call for call in github[0] if call[:2] == ["issue", "comment"]]
    assert len(comments) == 1
    assert comments[0][2] == "1"
    assert new_url in comments[0][comments[0].index("--body") + 1]
    assert all(call[:2] != ["issue", "close"] for call in github[0])


def test_release_cli_routes_request(candidate_repo, github, monkeypatch, capsys):
    from synlynk.cli import main

    monkeypatch.chdir(candidate_repo[0])
    assert main(["release", "request-approval", "--version", "1.2.3", "--role", "tpm"]) in (0, None)
    assert "https://github.com/example/synlynk/issues/1" in capsys.readouterr().out


def test_release_cli_reports_refusal(candidate_repo, github, monkeypatch, capsys):
    from synlynk.cli import main

    monkeypatch.chdir(candidate_repo[0])
    with pytest.raises(SystemExit) as exc:
        main(["release", "request-approval", "--version", "9.9.9", "--role", "pm"])
    assert exc.value.code == 1
    assert "must match VERSION at HEAD" in capsys.readouterr().err
    assert github[0] == []


def test_retry_repairs_failed_supersession_comment(candidate_repo, github, monkeypatch):
    root, git, _ = candidate_repo
    request(root)
    git("-c", "user.name=Tester", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "New candidate")
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
    run = subprocess.run

    def fail_comment(args, **kwargs):
        if args[5:7] == ["issue", "comment"]:
            return subprocess.CompletedProcess(args, 1, "", "temporary failure")
        return run(args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", fail_comment)
        with pytest.raises(RuntimeError, match="exit 1"):
            request(root)
    assert request(root) == request(root) == "https://github.com/example/synlynk/issues/2"
    assert sum(call[:2] == ["issue", "comment"] for call in github[0]) == 1
    assert len(github[1]) == 2
