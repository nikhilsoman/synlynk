import pytest


def test_pinned_dispatch_ignores_story_routing_without_forcing_preflight(monkeypatch):
    import synlynk
    from synlynk import dispatch_pipeline
    from synlynk.harness_adapters.request import DispatchRequest

    monkeypatch.setattr(synlynk, "_best_agent_for_story", lambda *a, **kw: "muse")
    monkeypatch.setattr("synlynk.capability_probe.resolve_capable_dispatch_harness", lambda candidate_harness, **kw: candidate_harness)
    request = DispatchRequest(agent="codex", task="calibrate", story_id="story-1", task_type="calibration", pin_harness=True)
    resolved = dispatch_pipeline.resolve(request)
    assert resolved.agent == "codex"
    assert resolved.force_agent is False
    assert resolved.skip_preflight is False


def test_pinned_dispatch_rejects_incapable_harness_without_fallback(monkeypatch):
    from synlynk import dispatch_pipeline
    from synlynk.capability_probe import IncompatibleHarnessCapabilityError
    from synlynk.harness_adapters.request import DispatchRequest

    monkeypatch.setattr("synlynk.capability_probe.probe_harness_runtime_capability", lambda *args, **kwargs: False)
    request = DispatchRequest(agent="codex", task="write a file", task_type="calibration", pin_harness=True)
    with pytest.raises(IncompatibleHarnessCapabilityError):
        dispatch_pipeline.resolve(request)


def test_calibration_executor_and_verifier_pin_harness_without_bypass(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())
    calls = []
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda agent, task, **kw: calls.append((agent, kw)) or {"agent": agent, "output": "ok"})
    capability_sweep._dispatch_calibration_task("codex", "calibrate", story_id="story-1", task_type="calibration")
    capability_sweep._verify_calibration_result("claude", "codex", "model", "PROG", {"output": "ok"}, story_id="story-1")
    assert [agent for agent, _ in calls] == ["codex", "claude"]
    for _, kwargs in calls:
        assert kwargs["pin_harness"] is True
        assert kwargs["_startup_failover"] is False
        assert not kwargs.get("force_agent", False)
        assert not kwargs.get("skip_preflight", False)
        assert not kwargs.get("skip_permissions", False)
