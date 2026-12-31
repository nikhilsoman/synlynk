import pytest
from synlynk.capability_probe import IncompatibleHarnessCapabilityError, NoCapableHarnessError
from synlynk.dispatch import resolve_dispatch_harness, dispatch_agent


def test_dev_implement_reroutes_grok_when_runtime_probe_fails(monkeypatch):
    from synlynk.capability_probe import resolve_capable_dispatch_harness

    def probe(harness, capability, ttl_seconds=300.0, **kwargs):
        return harness != "grok"

    monkeypatch.setattr(
        "synlynk.capability_probe.probe_harness_runtime_capability", probe
    )

    resolved = resolve_capable_dispatch_harness(
        "grok",
        "implement the change",
        task_type="implement",
        fallback_chain=["grok", "codex"],
    )

    assert resolved == "codex"


def test_dev_implement_reroutes_grok_when_kill_switch_is_set(monkeypatch):
    from synlynk.capability_probe import resolve_capable_dispatch_harness

    monkeypatch.setenv("SYNLYNK_GROK_SHELL_DISABLED", "1")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(
        "synlynk.capability_probe.shutil.which",
        lambda name: "/usr/bin/codex" if name == "codex" else None,
    )

    resolved = resolve_capable_dispatch_harness(
        "grok",
        "implement the change",
        required_capabilities={"run:shell"},
        fallback_chain=["grok", "codex"],
    )

    assert resolved == "codex"


def test_force_agent_reports_runtime_probe_failure(monkeypatch):
    from synlynk.capability_probe import resolve_capable_dispatch_harness

    monkeypatch.setattr(
        "synlynk.capability_probe.probe_harness_runtime_capability",
        lambda harness, capability, **kwargs: False,
    )

    with pytest.raises(IncompatibleHarnessCapabilityError, match="failed runtime capability probe"):
        resolve_capable_dispatch_harness(
            "codex",
            "implement the change",
            required_capabilities={"write:workspace"},
            force_agent=True,
        )


def test_resolve_dispatch_harness_with_task_capability_reroute():
    # Grok is now capable of shell dispatch after the #1277 permission fix.
    resolved = resolve_dispatch_harness(
        agent="grok",
        task="pytest tests/test_jobs.py",
        force_agent=False,
    )
    assert resolved == "grok"


def test_resolve_dispatch_harness_with_task_force_agent_capable():
    resolved = resolve_dispatch_harness(
        agent="grok",
        task="pytest tests/test_jobs.py",
        force_agent=True,
    )
    assert resolved == "grok"


def test_resolve_dispatch_harness_with_explicit_requires():
    # Explicit requires=["run:shell"] is satisfied by Grok without a grant.
    resolved = resolve_dispatch_harness(
        agent="grok",
        task="inspect something",
        requires=["run:shell"],
        force_agent=False,
    )
    assert resolved == "grok"


def test_resolve_dispatch_harness_with_grants_still_allows_forced_harness():
    # An explicit shell grant remains compatible with the now-capable profile.
    resolved = resolve_dispatch_harness(
        agent="grok",
        task="pytest tests/test_jobs.py",
        grants=["run:shell"],
        force_agent=True,
    )
    assert resolved == "grok"


def test_forced_harness_ignores_story_auto_routing(monkeypatch):
    import synlynk as sl

    monkeypatch.setattr(sl, "_best_agent_for_story", lambda _story_id: "agy")

    resolved = resolve_dispatch_harness(
        agent="codex",
        story_id="story-routed-to-agy",
        task="implement the requested fix",
        force_agent=True,
    )

    assert resolved == "codex"


def test_explicit_harness_story_reroute_reports_reason_and_resolves_model(
    monkeypatch, capsys
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod

    class ModelResolutionReached(Exception):
        pass

    monkeypatch.setattr(sl, "_best_agent_for_story", lambda _story_id: "agy")
    monkeypatch.setattr(
        "synlynk.story_provisioning.validate_explicit_story_id", lambda *a, **kw: True
    )

    def resolve_model(harness, task, **kwargs):
        assert harness == "agy"
        assert kwargs["model"] is None
        assert kwargs["model_tier"] == "pro"
        raise ModelResolutionReached

    monkeypatch.setattr(dispatch_mod, "resolve_dispatch_model", resolve_model)
    with pytest.raises(ModelResolutionReached):
        dispatch_agent(
            "codex", "inspect the change", story_id="story-routed-to-agy",
            model="gpt-5.3-codex", model_tier="pro",
        )
    output = capsys.readouterr().out
    assert "rerouted 'codex' -> 'agy'" in output
    assert "routing selected 'agy'" in output


def test_forced_harness_ignores_role_auto_routing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from synlynk import agent_store

    monkeypatch.setattr(
        agent_store, "_workspace_root", lambda _workspace_id: str(tmp_path / "workspace")
    )
    agent_id = agent_store.register_agent(
        "forced-role-agent", aliases=[{"kind": "role_slug", "value": "architect"}]
    )
    import synlynk as sl

    monkeypatch.setattr(sl, "_best_agent_for_story", lambda _story_id: "agy")

    resolved = resolve_dispatch_harness(
        agent="codex",
        agent_id=agent_id,
        task="implement the requested fix",
        force_agent=True,
    )

    assert resolved == "codex"


def test_force_harness_startup_failure_does_not_silently_substitute(monkeypatch, tmp_path):
    """gh:#2541 -- a forced harness whose CLI fails to start must fail closed,
    not silently fail over to a different harness (the reported case: forced
    agy ran on Claude)."""
    from unittest.mock import MagicMock, patch

    import synlynk.dispatch as dispatch_mod

    with patch("synlynk.dispatch.subprocess.Popen") as mock_popen, \
         patch.object(dispatch_mod, "_create_job_worktree") as mock_wt, \
         patch.object(dispatch_mod, "_secondary_harness", return_value="claude"), \
         patch.object(dispatch_mod, "_worktree_files_touched", return_value=[]), \
         patch.object(dispatch_mod, "_preflight_dispatch",
                      return_value={"passed": True, "sentinel": None, "reason": None}):
        mock_proc = MagicMock()
        mock_proc.pid = 99999
        mock_proc.poll.return_value = 127  # startup failure: bad flag / missing binary
        mock_popen.return_value = mock_proc
        mock_wt.return_value = {
            "path": str(tmp_path),
            "base_branch": "main",
            "base_sha": "abcd123",
        }

        with pytest.raises(RuntimeError, match=r"(?i)forced harness 'agy'.*exit 127"):
            dispatch_mod.dispatch_agent(
                "agy",
                task="implement the requested fix",
                force_agent=True,
                skip_preflight=True,
            )


def _forced_startup_failure_patches(tmp_path, secondary, touched):
    """Shared patch set for the forced/non-forced startup-failure cases."""
    from unittest.mock import MagicMock, patch

    import synlynk.dispatch as dispatch_mod

    patches = [
        patch("synlynk.dispatch.subprocess.Popen"),
        patch.object(dispatch_mod, "_create_job_worktree"),
        patch.object(dispatch_mod, "_secondary_harness", return_value=secondary),
        patch.object(dispatch_mod, "_worktree_files_touched", return_value=touched),
        patch.object(
            dispatch_mod,
            "_preflight_dispatch",
            return_value={"passed": True, "sentinel": None, "reason": None},
        ),
    ]
    started = [p.start() for p in patches]
    mock_popen, mock_wt = started[0], started[1]
    mock_proc = MagicMock()
    mock_proc.pid = 99999
    mock_proc.poll.return_value = 127
    mock_popen.return_value = mock_proc
    mock_wt.return_value = {
        "path": str(tmp_path),
        "base_branch": "main",
        "base_sha": "abcd123",
    }
    return patches


def test_force_harness_startup_failure_fails_closed_without_secondary(tmp_path):
    """gh:#2541 -- with no eligible secondary harness, a forced startup failure
    must still fail closed rather than falling through to a 'running' job."""
    import synlynk.dispatch as dispatch_mod

    patches = _forced_startup_failure_patches(tmp_path, secondary=None, touched=[])
    try:
        with pytest.raises(RuntimeError, match=r"(?i)forced harness 'agy'.*exit 127"):
            dispatch_mod.dispatch_agent(
                "agy",
                task="implement the requested fix",
                force_agent=True,
                skip_preflight=True,
            )
    finally:
        for p in reversed(patches):
            p.stop()


def test_force_harness_startup_failure_fails_closed_with_worktree_changes(tmp_path):
    """A forced startup failure must fail closed even when the worktree already
    has changes -- worktree state governs failover eligibility, not the forced
    refusal."""
    import synlynk.dispatch as dispatch_mod

    patches = _forced_startup_failure_patches(
        tmp_path, secondary="claude", touched=["synlynk/dispatch.py"]
    )
    try:
        with pytest.raises(RuntimeError, match=r"(?i)forced harness 'agy'.*exit 127"):
            dispatch_mod.dispatch_agent(
                "agy",
                task="implement the requested fix",
                force_agent=True,
                skip_preflight=True,
            )
    finally:
        for p in reversed(patches):
            p.stop()


def test_non_forced_startup_failure_still_fails_over(monkeypatch, tmp_path):
    """The equivalent non-forced startup failure must still launch the fallback
    harness rather than raising."""
    import synlynk.dispatch as dispatch_mod

    patches = _forced_startup_failure_patches(tmp_path, secondary="claude", touched=[])
    monkeypatch.setattr(
        "synlynk.models.valid_harness_model_ids", lambda _agent, **kw: ["gemini-3-pro"]
    )
    calls = []
    real_dispatch = dispatch_mod.dispatch_agent

    def recording_dispatch(agent, *args, **kwargs):
        calls.append(agent)
        if len(calls) > 1:
            assert kwargs.get("model") is None
            assert kwargs["story_id"] is None
            assert kwargs["create_story"] is False
            return {"job_id": "job-failover", "agent": agent}
        return real_dispatch(agent, *args, **kwargs)

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", recording_dispatch)
    try:
        result = recording_dispatch(
            "agy",
            task="implement the requested fix",
            force_agent=False,
            model="gemini-3-pro",
            skip_preflight=True,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert calls == ["agy", "claude"]
    assert result["agent"] == "claude"
