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

        with pytest.raises(RuntimeError, match=r"(?i)agy.*claude"):
            dispatch_mod.dispatch_agent(
                "agy",
                task="implement the requested fix",
                force_agent=True,
                skip_preflight=True,
            )
