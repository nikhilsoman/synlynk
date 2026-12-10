from synlynk import dispatch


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
