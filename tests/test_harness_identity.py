from synlynk import _constants, dispatch
from synlynk import doctor


def test_dispatch_env_sets_harness_name_for_muse():
    env, tmp = dispatch._build_subprocess_env("muse", {}, False, "story-x")
    try:
        assert env["SYNLYNK_HARNESS_NAME"] == "muse"
    finally:
        tmp.cleanup()


def test_exec_env_sets_harness_name():
    env, shim = dispatch._exec_child_env(harness="muse")
    try:
        assert env["SYNLYNK_HARNESS_NAME"] == "muse"
    finally:
        shim.cleanup()


def test_branch_validation_rejects_other_harness_prefix_for_muse(monkeypatch):
    from synlynk import attribution

    monkeypatch.setenv("SYNLYNK_HARNESS_NAME", "muse")
    assert attribution.validate_branch_for_harness("feat/codex/add-thing") is False
    assert attribution.validate_branch_for_harness("feat/muse/add-thing") is True


def test_branch_validation_accepts_muse_dispatch_branches():
    from synlynk import attribution

    assert attribution.validate_branch_for_harness("dispatch/muse/job-123", "muse") is True
    assert attribution.validate_branch_for_harness("dispatch/codex/job-123", "muse") is False


def test_muse_exec_argv_carries_no_foreign_personal_context():
    from synlynk import dispatch

    assert "--no-foreign-personal-context" in dispatch._muse_exec_argv(["muse", "exec", "do the thing"])


def test_muse_exec_argv_is_idempotent_and_muse_scoped():
    from synlynk import dispatch

    once = dispatch._muse_exec_argv(["muse", "exec", "do the thing"])
    assert dispatch._muse_exec_argv(once).count("--no-foreign-personal-context") == 1
    assert dispatch._muse_exec_argv(["codex", "exec", "do the thing"]) == ["codex", "exec", "do the thing"]


def test_exec_command_passes_no_foreign_personal_context_to_muse_exec(monkeypatch, tmp_path):
    import synlynk
    from synlynk import dispatch

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk, "generate_context", lambda: None)
    monkeypatch.setattr(synlynk, "check_budgets", lambda: None)
    monkeypatch.setattr(synlynk, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(synlynk, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(synlynk, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(synlynk, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(synlynk, "WatchDaemon", None)
    monkeypatch.setattr(synlynk, "update_costs", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "load_config", lambda: {"fenced_commands": []})

    captured = []

    class FakeProc:
        returncode = 0

        def wait(self):
            return 0

    def fake_popen(cmd, **kwargs):
        captured.append(cmd)
        return FakeProc()

    monkeypatch.setattr(dispatch.subprocess, "Popen", fake_popen)

    assert dispatch.exec_command(["muse", "exec", "hi"]) == 0
    assert "--no-foreign-personal-context" in captured[0]


def test_muse_job_header_states_identity_trailer_and_branch_prefix(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "_graph_needs_refresh", lambda *_: False)
    monkeypatch.setattr("synlynk.pack.synthesize_sub3k_context_pack", lambda *a, **k: "")
    monkeypatch.setattr("synlynk.pack.synthesize_context_pack", lambda *a, **k: "")
    text = dispatch._format_prompt_for_agent(
        "muse", "", "story-x", "do the thing", "", "", cwd_hint=str(tmp_path)
    )
    assert "Co-Authored-By: Muse Spark <noreply@meta.com>" in text
    assert "feat/muse/" in text
    assert "You are Muse" in text


def test_every_harness_declares_the_instruction_file_it_loads():
    for name, base in _constants.HARNESS_CAPABILITY_BASELINES.items():
        assert base.get("instruction_file"), name
    assert _constants.HARNESS_CAPABILITY_BASELINES["muse"]["instruction_file"] == "AGENTS.md"


def test_doctor_warns_when_two_harnesses_share_a_loaded_file_with_different_identities():
    result = doctor._check_instruction_file_sharing(
        {"codex": "AGENTS.md", "muse": "AGENTS.md"},
        identities={"AGENTS.md": {"codex"}})
    assert result["status"] == "warn"
    assert "muse" in result["detail"] and "AGENTS.md" in result["detail"]
