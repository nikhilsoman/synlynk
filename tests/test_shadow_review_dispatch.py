import pytest

from synlynk import dispatch, dispatch_pipeline
from synlynk.harness_adapters.request import DispatchRequest


def test_requires_force_harness_muse():
    with pytest.raises(ValueError, match="forced Muse"):
        dispatch.resolve_dispatch_harness("muse", task_type="shadow-review")


@pytest.mark.parametrize("agent", ["auto", "codex", "grok"])
def test_rejects_auto_and_other_harnesses(agent):
    with pytest.raises(ValueError, match="forced Muse"):
        dispatch.resolve_dispatch_harness(agent, force_agent=True, task_type="shadow-review")


@pytest.mark.parametrize("options", [
    {"requires_gh_write": True}, {"grants": ["run:shell"]},
    {"requires": ["write:github"]}, {"gh_write_expect": "review_posted"},
    {"pr": 42}, {"skip_permissions": True},
])
def test_rejects_write_permissions(options):
    with pytest.raises(ValueError, match="permission overrides or effects"):
        dispatch.dispatch_agent("muse", "review brief", force_agent=True,
                                task_type="shadow-review", **options)


def test_shadow_purpose_is_independent_of_role():
    assert dispatch._job_purpose("qa", "shadow-review") == "shadow_review"


def test_pinned_path_never_calls_router_or_failover(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("ordinary dispatch path reached")

    monkeypatch.setattr(dispatch, "_resolve_dispatch_agent", unexpected)
    assert dispatch.resolve_dispatch_harness(
        "muse", force_agent=True, task_type="shadow-review",
    ) == "muse"
    monkeypatch.setattr(dispatch, "_pkg", unexpected)
    with pytest.raises(RuntimeError, match="worker isolation"):
        dispatch.dispatch_agent("muse", "review brief", force_agent=True,
                                task_type="shadow-review")


def test_resolved_harness_mismatch_aborts_before_launch():
    request = DispatchRequest(agent="grok", task="brief", force_agent=True,
                              task_type="shadow-review")
    with pytest.raises(ValueError, match="forced Muse"):
        dispatch_pipeline.spawn(request, None, {}, ".")


def test_pipeline_refuses_spawn_without_worker_isolation():
    request = DispatchRequest(agent="muse", task="brief", force_agent=True,
                              task_type="shadow-review")
    with pytest.raises(RuntimeError, match="worker isolation"):
        dispatch_pipeline.spawn(request, None, {}, ".")
