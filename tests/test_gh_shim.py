import os
import stat
import subprocess
import sys
import pytest


def _fake_gh(tmp_path):
    path = tmp_path / "gh"
    path.write_text("#!/bin/sh\nprintf 'gh-ran:%s' \"$GH_TOKEN\"\n")
    path.chmod(stat.S_IRWXU)
    return path


def _run_shim(tmp_path, env, cwd=None):
    # gh_shim runs as a real subprocess with an explicit, non-inheriting env
    # dict; the conftest autouse fixture only sets this in the pytest
    # process's own os.environ, so it must be threaded through here too
    # (gh:#1831 hardening: _project_root() raises in a non-git tmp_path cwd
    # without it).
    env = {**env, "SYNLYNK_ALLOW_CWD_FALLBACK": "1"}
    shim = tmp_path / "shim"
    shim.mkdir(exist_ok=True)
    shim_path = shim / "gh"
    shim_path.write_text(
        f"#!{sys.executable}\n"
        "from synlynk.gh_shim import main\n"
        "raise SystemExit(main(shim_dir=__import__('os').path.dirname(__file__)))\n"
    )
    shim_path.chmod(stat.S_IRWXU)
    return subprocess.run([str(shim_path), "--version"], env=env, cwd=cwd or tmp_path, text=True, capture_output=True)


def test_shim_non_harness_execs_real_gh(tmp_path):
    _fake_gh(tmp_path)
    env = {"PATH": str(tmp_path), "PYTHONPATH": os.getcwd()}
    result = _run_shim(tmp_path, env)
    assert result.returncode == 0
    assert result.stdout == "gh-ran:"


def test_shim_harness_without_token_refuses_real_gh(tmp_path):
    _fake_gh(tmp_path)
    env = {"PATH": str(tmp_path), "PYTHONPATH": os.getcwd(), "SYNLYNK_HARNESS": "1"}
    result = _run_shim(tmp_path, env)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "synlynk gh --role <role> --" in result.stderr


def test_shim_harness_with_allow_host_execs_real_gh(tmp_path):
    _fake_gh(tmp_path)
    env = {
        "PATH": str(tmp_path),
        "PYTHONPATH": os.getcwd(),
        "SYNLYNK_HARNESS": "1",
        "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH": "1",
    }
    result = _run_shim(tmp_path, env)
    assert result.returncode == 0
    assert result.stdout == "gh-ran:"


def test_shim_host_auth_records_structured_audit_event(tmp_path):
    _fake_gh(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    env = {
        "PATH": str(tmp_path),
        "PYTHONPATH": os.getcwd(),
        "SYNLYNK_HARNESS": "1",
        "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH": "1",
        "USER": "operator",
    }
    result = _run_shim(tmp_path, env)
    assert result.returncode == 0
    events = __import__("json").loads((tmp_path / ".synlynk" / "telemetry.json").read_text())
    assert events[-1]["type"] == "gh_host_auth"
    assert events[-1]["actor"] == "operator"
    assert events[-1]["repo"] == "unknown"
    assert events[-1]["gh_call"] == "gh --version"


def test_shim_harness_with_token_execs_real_gh(tmp_path):
    _fake_gh(tmp_path)
    env = {
        "PATH": str(tmp_path),
        "PYTHONPATH": os.getcwd(),
        "CLAUDECODE": "1",
        "GH_TOKEN": "app-token",
    }
    result = _run_shim(tmp_path, env)
    assert result.returncode == 0
    assert result.stdout == "gh-ran:app-token"
    assert not (tmp_path / ".synlynk" / "telemetry.json").exists()


def test_shim_does_not_classify_ci_as_harness():
    from synlynk.gh_shim import _is_harness_session

    assert not _is_harness_session({"CI": "1", "GITHUB_ACTIONS": "true"})


def test_shim_routes_known_role_to_synlynk(monkeypatch):
    from synlynk import gh_shim

    calls = []

    def fake_exec(binary, args, env):
        calls.append((binary, args, env))
        raise RuntimeError("exec captured")

    monkeypatch.setattr(gh_shim.os, "execvpe", fake_exec)
    env = {"PATH": "/unused", "SYNLYNK_HARNESS": "1", "SYNLYNK_GH_ROLE": "qa"}
    try:
        gh_shim.run_shim(["pr", "view", "1"], env=env, shim_dir="/unused/shim")
    except RuntimeError as exc:
        assert str(exc) == "exec captured"
    assert calls[0][0] == sys.executable
    assert calls[0][1][-6:] == ["--role", "qa", "--", "pr", "view", "1"]


def test_internal_gh_runner_refuses_host_auth_in_harness(monkeypatch):
    from synlynk import gh_shim

    monkeypatch.setenv("SYNLYNK_HARNESS", "1")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    # A dispatched job exports SYNLYNK_GH_ROLE. This test asserts the
    # no-token, no-role refusal, so the parent role must not leak in.
    monkeypatch.delenv("SYNLYNK_GH_ROLE", raising=False)
    result = gh_shim.run_gh(["pr", "view", "1"], capture_output=True, text=True)
    assert result.returncode == 1
    assert gh_shim.REFUSAL in result.stderr


def test_gh_shim_cli_prints_installable_environment(tmp_path, monkeypatch, capsys):
    from synlynk import gh_shim

    monkeypatch.setenv("HOME", str(tmp_path))
    assert gh_shim.install_shim() == str(tmp_path / ".synlynk" / "gh-shim")
    assert (tmp_path / ".synlynk" / "gh-shim" / "gh").exists()
    assert gh_shim.shim_env() == f'export PATH="{tmp_path / ".synlynk" / "gh-shim"}:$PATH"'


def test_shim_env_without_role_omits_synlynk_gh_role(tmp_path, monkeypatch):
    from synlynk import gh_shim

    monkeypatch.setenv("HOME", str(tmp_path))
    text = gh_shim.shim_env()
    assert text == f'export PATH="{tmp_path / ".synlynk" / "gh-shim"}:$PATH"'
    assert "SYNLYNK_GH_ROLE" not in text


def test_shim_env_with_role_exports_synlynk_gh_role(tmp_path, monkeypatch):
    from synlynk import gh_shim

    monkeypatch.setenv("HOME", str(tmp_path))
    text = gh_shim.shim_env(role="dev")
    shim_dir = tmp_path / ".synlynk" / "gh-shim"
    assert f'export PATH="{shim_dir}:$PATH"' in text
    assert "export SYNLYNK_GH_ROLE=dev" in text
    assert "SYNLYNK_GH_ROLE=''" not in text


def test_shim_env_quotes_role_for_shell(tmp_path, monkeypatch):
    from synlynk import gh_shim

    monkeypatch.setenv("HOME", str(tmp_path))
    text = gh_shim.shim_env(role="dev;rm")
    assert "export SYNLYNK_GH_ROLE='dev;rm'" in text


def test_gh_cli_shim_env_prints_role_only_when_given(tmp_path, monkeypatch, capsys):
    import pytest
    from synlynk.cli import main

    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(SystemExit) as without_role:
        main(["gh", "--shim-env"])
    assert without_role.value.code == 0
    bare = capsys.readouterr().out
    assert "export PATH=" in bare
    assert "SYNLYNK_GH_ROLE" not in bare

    with pytest.raises(SystemExit) as with_role:
        main(["gh", "--role", "dev", "--shim-env"])
    assert with_role.value.code == 0
    exported = capsys.readouterr().out
    assert "export PATH=" in exported
    assert "export SYNLYNK_GH_ROLE=dev" in exported


def test_gh_shim_picks_up_refreshed_daemon_token(monkeypatch):
    calls = []

    def fake_exec(binary, args, env):
        calls.append((binary, args, env))
        raise RuntimeError("exec captured")

    from synlynk import gh_shim
    monkeypatch.setattr(gh_shim.os, "execvpe", fake_exec)
    monkeypatch.setattr(
        "synlynk.dispatch._resolve_dispatch_gh_token",
        lambda role: "refreshed-daemon-token" if role == "qa" else None,
    )
    monkeypatch.setattr(
        "synlynk.gh_shim._real_gh_path",
        lambda env, shim_dir: "/usr/bin/gh",
    )
    env = {
        "PATH": "/usr/bin",
        "SYNLYNK_HARNESS": "1",
        "SYNLYNK_GH_ROLE": "qa",
        "GH_TOKEN": "initial-stale-token",
    }
    try:
        gh_shim.run_shim(["pr", "merge", "123"], env=env, shim_dir="/tmp/shim")
    except RuntimeError as exc:
        assert str(exc) == "exec captured"
    assert len(calls) == 1
    assert calls[0][0] == "/usr/bin/gh"
    assert calls[0][2]["GH_TOKEN"] == "refreshed-daemon-token"


def _receipt_env(tmp_path, log_text, **extra):
    log = tmp_path / "job.log"
    log.write_text(log_text)
    env = {
        "PATH": "/usr/bin",
        "SYNLYNK_HARNESS": "1",
        "GH_TOKEN": "app-token",
        "SYNLYNK_EXPECTED_INSTRUCTION_VERSION": "0.23.0-dev",
        "SYNLYNK_JOB_LOG": str(log),
        "SYNLYNK_JOB_ID": "job-abc45907",
    }
    env.update(extra)
    return env


def _capture_exec(monkeypatch):
    from synlynk import gh_shim

    calls = []

    def fake_exec(binary, args, env):
        calls.append((binary, args, env))
        raise RuntimeError("exec captured")

    monkeypatch.setattr(gh_shim.os, "execvpe", fake_exec)
    monkeypatch.setattr(gh_shim, "_real_gh_path", lambda env, shim_dir: "/usr/bin/gh")
    return gh_shim, calls


def test_shim_blocks_pr_merge_when_instruction_receipt_is_none(tmp_path, monkeypatch, capsys):
    """gh:#5236: status=none must stop gh pr merge, not only warn after the job."""
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(
        tmp_path,
        "SYNLYNK_TASK_RECEIVED: abc\nSYNLYNK_INSTRUCTION_VERSION: none\n",
    )
    rc = gh_shim.run_shim(
        ["pr", "merge", "5232", "--squash"],
        env=env,
        shim_dir="/tmp/shim",
    )
    assert rc == 1
    assert calls == []
    err = capsys.readouterr().err
    assert "unattended completion/merge blocked" in err
    assert "status='none'" in err
    assert "0.23.0-dev" in err


def test_shim_blocks_pr_review_approve_when_instruction_receipt_is_none(tmp_path, monkeypatch, capsys):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(tmp_path, "SYNLYNK_INSTRUCTION_VERSION: none\n")
    rc = gh_shim.run_shim(
        ["pr", "review", "5232", "--approve"],
        env=env,
        shim_dir="/tmp/shim",
    )
    assert rc == 1
    assert calls == []
    assert "unattended completion/merge blocked" in capsys.readouterr().err


@pytest.mark.parametrize("approve_flag", ["-a", "-ab"])
def test_shim_blocks_short_pr_review_approve_flags_when_instruction_receipt_is_none(
    tmp_path, monkeypatch, capsys, approve_flag
):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(tmp_path, "SYNLYNK_INSTRUCTION_VERSION: none\n")
    rc = gh_shim.run_shim(
        ["pr", "review", "5232", approve_flag],
        env=env,
        shim_dir="/tmp/shim",
    )
    assert rc == 1
    assert calls == []
    assert "unattended completion/merge blocked" in capsys.readouterr().err


def test_shim_blocks_pr_merge_when_instruction_receipt_log_is_empty(tmp_path, monkeypatch, capsys):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(tmp_path, "")
    rc = gh_shim.run_shim(["pr", "merge", "5232"], env=env, shim_dir="/tmp/shim")
    assert rc == 1
    assert calls == []
    assert "unattended completion/merge blocked" in capsys.readouterr().err


def test_shim_allows_pr_merge_when_instruction_receipt_matches(tmp_path, monkeypatch):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(
        tmp_path,
        "SYNLYNK_TASK_RECEIVED: abc\nSYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\n",
    )
    try:
        gh_shim.run_shim(["pr", "merge", "5232", "--squash"], env=env, shim_dir="/tmp/shim")
    except RuntimeError as exc:
        assert str(exc) == "exec captured"
    assert len(calls) == 1
    assert calls[0][1][1:] == ["pr", "merge", "5232", "--squash"]


def test_shim_allows_non_merge_gh_when_instruction_receipt_is_none(tmp_path, monkeypatch):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(tmp_path, "SYNLYNK_INSTRUCTION_VERSION: none\n")
    try:
        gh_shim.run_shim(["pr", "comment", "5232", "--body", "note"], env=env, shim_dir="/tmp/shim")
    except RuntimeError as exc:
        assert str(exc) == "exec captured"
    assert len(calls) == 1


def test_shim_waiver_does_not_allow_status_none_merge(tmp_path, monkeypatch, capsys):
    gh_shim, calls = _capture_exec(monkeypatch)
    env = _receipt_env(
        tmp_path,
        "SYNLYNK_INSTRUCTION_VERSION: none\n",
        SYNLYNK_INSTRUCTION_RECEIPT_WAIVER="operator verified legacy harness",
    )
    rc = gh_shim.run_shim(["pr", "merge", "5232"], env=env, shim_dir="/tmp/shim")
    assert rc == 1
    assert calls == []
    assert "unattended completion/merge blocked" in capsys.readouterr().err


def test_shim_reads_receipt_file_ahead_of_buffered_log(tmp_path, monkeypatch):
    gh_shim, calls = _capture_exec(monkeypatch)
    receipt = tmp_path / "receipt.txt"
    receipt.write_text("SYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\n")
    env = _receipt_env(tmp_path, "", SYNLYNK_INSTRUCTION_RECEIPT_FILE=str(receipt))
    try:
        gh_shim.run_shim(["pr", "merge", "5232"], env=env, shim_dir="/tmp/shim")
    except RuntimeError as exc:
        assert str(exc) == "exec captured"
    assert len(calls) == 1


def test_internal_runner_blocks_pr_merge_when_instruction_receipt_is_none(tmp_path, monkeypatch, capsys):
    from synlynk import gh_shim

    def boom(*_args, **_kwargs):
        raise AssertionError("real gh must not run")

    monkeypatch.setattr(gh_shim.subprocess, "run", boom)
    log = tmp_path / "job.log"
    log.write_text("SYNLYNK_INSTRUCTION_VERSION: none\n")
    env = {
        "SYNLYNK_HARNESS": "1",
        "GH_TOKEN": "app-token",
        "SYNLYNK_EXPECTED_INSTRUCTION_VERSION": "0.23.0-dev",
        "SYNLYNK_JOB_LOG": str(log),
    }
    result = gh_shim.run_gh(["pr", "merge", "5232", "--squash"], env=env, capture_output=True, text=True)
    assert result.returncode == 1
    assert "unattended completion/merge blocked" in result.stderr


def test_gh_shim_engages_under_login_shell(tmp_path):
    import shutil
    import pytest

    zsh = shutil.which("zsh")
    if not zsh:
        pytest.skip("zsh not installed")
    _fake_gh(tmp_path)
    from synlynk.dispatch import _setup_shim_zdotdir
    from synlynk.gh_shim import write_shim

    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    shim_path = shim_dir / "gh"
    write_shim(str(shim_path))
    zdot_dir = _setup_shim_zdotdir(str(shim_dir))

    env = {
        "PATH": f"{tmp_path}{os.pathsep}/usr/bin:/bin",
        "PYTHONPATH": os.getcwd(),
        "SYNLYNK_ALLOW_CWD_FALLBACK": "1",
        "SYNLYNK_SHIM_DIR": str(shim_dir),
        "ZDOTDIR": zdot_dir,
        "SYNLYNK_HARNESS": "1",
        "GH_TOKEN": "my-login-token",
        "HOME": str(tmp_path / "home"),
    }
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / ".zprofile").write_text(f'export PATH="{tmp_path}:$PATH"\n')

    res = subprocess.run(
        [zsh, "-lc", "gh --version"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert res.stdout == "gh-ran:my-login-token"


@pytest.mark.parametrize("args", [
    ["pr", "merge", "12"],
    ["pr", "merge", "12", "--squash"],
    ["pr", "review", "12", "--approve"],
    ["pr", "review", "12", "-a"],
    ["pr", "review", "12", "--request-changes", "--body", "x"],
    ["pr", "review", "12", "-r", "--body", "x"],
    ["api", "-X", "POST", "repos/o/r/pulls/12/reviews", "-f", "event=APPROVE"],
    ["api", "repos/o/r/pulls/12/merge", "-X", "PUT"],
])
def test_muse_cannot_approve_request_changes_or_merge(args):
    from synlynk import gh_shim

    refusal = gh_shim.shadow_harness_refusal(args, env={"SYNLYNK_HARNESS_NAME": "muse"})
    assert refusal and "shadow" in refusal.lower()


def test_muse_may_post_comment_reviews():
    from synlynk import gh_shim

    assert gh_shim.shadow_harness_refusal(
        ["pr", "review", "12", "--comment", "--body", "SHADOW (muse): ..."],
        env={"SYNLYNK_HARNESS_NAME": "muse"}) is None


def test_other_harnesses_unaffected():
    from synlynk import gh_shim

    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env={"SYNLYNK_HARNESS_NAME": "codex"}) is None
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env={}) is None


def _publish_policy_to_origin_main(directory):
    """Commit the directory's policy.json and point refs/remotes/origin/main at it.

    The shadow-review upgrade is only honoured when it is on the trusted ref, so
    tests that expect an upgrade must put the policy there, not just on disk.
    """
    import subprocess

    def git(*args):
        subprocess.run(["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, capture_output=True)

    git("init", "-q")
    git("add", "-f", ".synlynk/policy.json")
    git("commit", "-q", "-m", "policy")
    git("update-ref", "refs/remotes/origin/main", "HEAD")


def _write_shadow_policy_file(tmp_path, upgraded):
    import json

    (tmp_path / ".synlynk" / "policy.json").write_text(json.dumps(
        {"overrides": {"merge_authority": {"shadow_review": {"upgraded": upgraded}}}}))


def _write_shadow_policy(tmp_path, upgraded):
    (tmp_path / ".synlynk").mkdir(exist_ok=True)
    _write_shadow_policy_file(tmp_path, upgraded)


def test_policy_upgrade_lifts_the_refusal_for_review_only(tmp_path, monkeypatch):
    from synlynk import gh_shim

    _write_shadow_policy(tmp_path, True)
    _publish_policy_to_origin_main(tmp_path)
    monkeypatch.chdir(tmp_path)
    env = {"SYNLYNK_HARNESS_NAME": "muse"}
    assert gh_shim.shadow_harness_refusal(["pr", "review", "12", "--approve"], env=env) is None
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env=env)


def test_worktree_policy_edit_cannot_lift_the_shim_refusal(tmp_path, monkeypatch):
    from synlynk import gh_shim

    _write_shadow_policy(tmp_path, False)
    _publish_policy_to_origin_main(tmp_path)
    _write_shadow_policy_file(tmp_path, True)  # the harness edits its own checkout
    monkeypatch.chdir(tmp_path)
    assert gh_shim.shadow_harness_refusal(["pr", "review", "12", "--approve"],
                                          env={"SYNLYNK_HARNESS_NAME": "muse"})


def test_env_var_cannot_self_upgrade_a_shadow_harness(tmp_path, monkeypatch):
    from synlynk import gh_shim

    _write_shadow_policy(tmp_path, False)
    monkeypatch.chdir(tmp_path)
    env = {"SYNLYNK_HARNESS_NAME": "muse", "SYNLYNK_SHADOW_REVIEW_UPGRADED": "1"}
    assert gh_shim.shadow_harness_refusal(["pr", "review", "12", "--approve"], env=env)


_MUSE = {"SYNLYNK_HARNESS_NAME": "muse"}


@pytest.mark.parametrize("args", [
    ["api", "graphql", "-f", "query=mutation { mergePullRequest(input:{pullRequestId:\"x\"}) { clientMutationId } }"],
    ["api", "graphql", "-f", "query=mutation { enablePullRequestAutoMerge(input:{pullRequestId:\"x\"}) { clientMutationId } }"],
    ["api", "graphql", "-f", "query=mutation { addPullRequestReview(input:{pullRequestId:\"x\", event: APPROVE}) { clientMutationId } }"],
    ["api", "graphql", "-f", "query=mutation { addPullRequestReview(input:{pullRequestId:\"x\", event: REQUEST_CHANGES}) { clientMutationId } }"],
    ["api", "graphql", "-f", "query=mutation { submitPullRequestReview(input:{event: APPROVE}) { clientMutationId } }"],
    ["api", "graphql", "-F", "query=@mutation.graphql"],
    ["api", "graphql", "--input", "-"],
    ["api", "repos/o/r/pulls/12/reviews", "--input", "review.json"],
    ["api", "graphql", "--input=-"],
    ["api", "repos/o/r/pulls/12/reviews", "--input=review.json"],
    ["api", "repos/o/r/pulls/12/reviews", "-F", "event=@payload"],
    ["api", "repos/o/r/pulls/12/reviews", "--field", "event=@-"],
    ["api", "repos/o/r/pulls/12/reviews", "--field=event=@payload"],
])
def test_muse_cannot_use_graphql_or_input_files_for_binding_actions(args):
    from synlynk import gh_shim

    assert gh_shim.shadow_harness_refusal(args, env=_MUSE)


def test_muse_graphql_reads_and_comment_reviews_are_allowed():
    from synlynk import gh_shim

    read = ["api", "graphql", "-f", "query=query { viewer { login } }"]
    comment = ["api", "graphql", "-f",
               "query=mutation { addPullRequestReview(input:{pullRequestId:\"x\", event: COMMENT}) { clientMutationId } }"]
    assert gh_shim.shadow_harness_refusal(read, env=_MUSE) is None
    assert gh_shim.shadow_harness_refusal(comment, env=_MUSE) is None


def test_shim_limits_are_documented_and_hold(tmp_path, monkeypatch):
    """The shim is a convention check: unset identity is allowed, and the docstring says so."""
    from synlynk import gh_shim

    monkeypatch.chdir(tmp_path)
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env={}) is None
    assert gh_shim.shadow_harness_refusal(
        ["pr", "merge", "12"], env={"SYNLYNK_HARNESS_NAME": "something-else"}) is None
    doc = gh_shim.shadow_harness_refusal.__doc__
    assert "absolute path" in doc and "unsets" in doc


def test_shadow_set_follows_policy_key(tmp_path, monkeypatch):
    import json

    from synlynk import gh_shim

    (tmp_path / ".synlynk").mkdir()
    policy = tmp_path / ".synlynk" / "policy.json"
    monkeypatch.chdir(tmp_path)
    policy.write_text(json.dumps({"capability_policy": {"shadow_only_harnesses": ["muse", "newcomer"]}}))
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "1"], env={"SYNLYNK_HARNESS_NAME": "newcomer"})
    policy.write_text(json.dumps({"capability_policy": {"shadow_only_harnesses": []}}))
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "1"], env=_MUSE) is None
    policy.write_text("not json")
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "1"], env=_MUSE)   # malformed policy fails closed



def test_gh_shim_harness_name_extraction():
    """Test that harness name is correctly extracted from environment."""
    from synlynk.gh_shim import _get_harness_name
    
    assert _get_harness_name({"CLAUDECODE": "1"}) == "claude"
    assert _get_harness_name({"GEMINI_CLI": "1"}) == "gemini"
    assert _get_harness_name({"GROK_BUILD": "1"}) == "grok"
    assert _get_harness_name({"CODEX_SANDBOX": "1"}) == "codex"
    assert _get_harness_name({"ANTIGRAVITY": "1"}) == "agy"
    assert _get_harness_name({}) is None
    assert _get_harness_name({"CLAUDECODE": "", "GEMINI_CLI": "1"}) == "gemini"


def test_gh_shim_session_registration_non_harness():
    """Test that non-harness sessions are not registered."""
    from synlynk.gh_shim import register_or_heartbeat_session
    
    result = register_or_heartbeat_session({})
    assert result is None


def test_gh_shim_session_registration_harness():
    """Test that harness sessions are registered."""
    from synlynk.gh_shim import register_or_heartbeat_session
    
    env = {
        "CLAUDECODE": "1",
        "SYNLYNK_GH_ROLE": "dev",
    }
    result = register_or_heartbeat_session(env)
    assert result is not None
    assert result.startswith("sess-")


def test_gh_shim_session_registration_with_existing_session_id():
    """Test that existing session_id is re-registered/heartbeated."""
    from synlynk.gh_shim import register_or_heartbeat_session
    from synlynk.session import register_session, get_active_sessions
    
    # Register initial session
    reg = register_session("claude", session_id="existing-sess")
    
    env = {
        "CLAUDECODE": "1",
        "SYNLYNK_GH_ROLE": "dev",
        "SYNLYNK_SESSION_ID": "existing-sess",
    }
    
    result = register_or_heartbeat_session(env)
    assert result == "existing-sess"
    
    # Verify session is still active
    active = get_active_sessions()
    ids = [s["session_id"] for s in active if s["session_id"] == "existing-sess"]
    assert len(ids) > 0


def test_fresh_ledger_supplied_session_and_repeated_calls(tmp_path, monkeypatch):
    import sqlite3
    import synlynk
    from synlynk.gh_shim import register_or_heartbeat_session

    path = tmp_path / "ledger.db"
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(path, isolation_level=None))
    env = {"CLAUDECODE": "1", "SYNLYNK_SESSION_ID": "owner-1"}
    assert register_or_heartbeat_session(env) == "owner-1"
    assert register_or_heartbeat_session(env) == "owner-1"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT session_id FROM session_registry").fetchall() == [("owner-1",)]


def test_dispatch_owner_identity_is_stable(tmp_path, monkeypatch):
    import sqlite3
    import synlynk
    from synlynk.gh_shim import register_or_heartbeat_session

    path = tmp_path / "ledger.db"
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(path, isolation_level=None))
    env = {"SYNLYNK_HARNESS": "1", "SYNLYNK_HARNESS_NAME": "claude", "SYNLYNK_JOB_ID": "job-123"}
    assert register_or_heartbeat_session(env) == "dispatch:claude:job-123"
    assert register_or_heartbeat_session(env) == "dispatch:claude:job-123"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT session_id FROM session_registry").fetchall() == [("dispatch:claude:job-123",)]


def test_unsupplied_identity_is_stable_for_process(tmp_path, monkeypatch):
    import sqlite3
    import synlynk
    from synlynk.gh_shim import register_or_heartbeat_session

    path = tmp_path / "ledger.db"
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(path, isolation_level=None))
    env = {"CLAUDECODE": "1"}
    first = register_or_heartbeat_session(env)
    assert first is not None
    assert register_or_heartbeat_session(env) == first
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT session_id FROM session_registry").fetchall() == [(first,)]
