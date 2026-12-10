import pytest


def test_grok_sandbox_profile_excludes_generated_file_in_external_repo(tmp_path):
    import subprocess
    from synlynk.dispatch import ensure_grok_dispatch_sandbox

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    ensure_grok_dispatch_sandbox(str(tmp_path))
    ensure_grok_dispatch_sandbox(str(tmp_path))
    status = subprocess.run(["git", "-C", str(tmp_path), "status", "--short", "--untracked-files=all"], capture_output=True, text=True, check=True)
    assert status.stdout == ""
    assert (tmp_path / ".git" / "info" / "exclude").read_text().splitlines().count("/.grok/sandbox.toml") == 1


def test_grok_sandbox_profile_tolerates_popen_context_manager_attribute_error(
    monkeypatch, tmp_path
):
    import synlynk.dispatch as dispatch_mod

    def raise_python_310_subprocess_error(*args, **kwargs):
        raise AttributeError("__enter__")

    monkeypatch.setattr(
        dispatch_mod.subprocess, "run", raise_python_310_subprocess_error
    )

    dispatch_mod.ensure_grok_dispatch_sandbox(str(tmp_path))

    assert (tmp_path / ".grok" / "sandbox.toml").is_file()


@pytest.mark.parametrize("grants,task_type,roots", [
    (["write:*"], None, True),
    (["write:*"], "review", False),
    (["read:*"], None, False),
    (["run:shell"], None, False),
    ([None], None, False),
])
def test_codex_dispatch_writable_roots_follow_sandbox(project_dir, monkeypatch, tmp_path, grants, task_type, roots):
    import synlynk.dispatch as dispatch_mod
    captured = {}
    monkeypatch.setenv("HOME", str(tmp_path))
    class FakeProc:
        pid = 12345
    def fake_popen(command, *args, **kwargs):
        captured["command"] = command
        return FakeProc()
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_permissions", lambda *a, **kw: grants)
    dispatch_mod.dispatch_agent(agent="codex", task="do work", grants=grants, task_type=task_type,
                                force_agent=True, skip_preflight=True, context_mode="none")
    assert ("sandbox_workspace_write.writable_roots=" in captured["command"][2]) is roots


def test_build_subprocess_env_tolerates_durable_shim_install_failure(monkeypatch, tmp_path):
    import synlynk.dispatch as dispatch_mod
    monkeypatch.setenv("HOME", str(tmp_path))
    def fail_install():
        raise OSError("read-only home")
    monkeypatch.setattr("synlynk.gh_shim.install_shim", fail_install)
    env, shim_dir = dispatch_mod._build_subprocess_env("codex", {}, requires_gh_write=False, story_id="story-1")
    assert env["SYNLYNK_SHIM_DIR"] == shim_dir.name
    shim_dir.cleanup()


def test_codex_dispatch_preserves_existing_writable_roots(project_dir, monkeypatch, tmp_path):
    import synlynk.dispatch as dispatch_mod
    captured = {}
    monkeypatch.setenv("HOME", str(tmp_path))
    class FakeProc:
        pid = 12345
    def fake_popen(command, *args, **kwargs):
        captured["command"] = command
        return FakeProc()
    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_preflight_dispatch", lambda *a, **kw: {"passed": True})
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_permissions", lambda *a, **kw: ["write:*"])
    monkeypatch.setattr(dispatch_mod, "_dispatch_flags_for_agent", lambda *a, **kw: ["-c", 'sandbox_workspace_write.writable_roots=["/custom"]'])
    dispatch_mod.dispatch_agent(agent="codex", task="do work", grants=["write:*"],
                                force_agent=True, skip_preflight=True, context_mode="none")
    assert captured["command"][2].count("sandbox_workspace_write.writable_roots=") == 1
    assert "/custom" in captured["command"][2]


