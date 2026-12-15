from synlynk import routing
from tests.test_routing import _make_db


def test_muse_is_routable_for_implement_test_gh_write_only():
    for task in ("implement", "test", "gh_write"):
        assert routing.muse_eligible(task) is True
    for task in ("pm", "architecture-review", "brainstorm", "deploy", "review"):
        assert routing.muse_eligible(task) is False


def test_muse_round_robins_below_sample_floor_and_is_never_primary_by_decree():
    conn = _make_db()
    router = routing.LiveQueryRouter()
    picks = [router.select(["codex", "muse"], "implement", conn) for _ in range(6)]
    assert set(picks) == {"codex", "muse"}
    assert picks.count("muse") == picks.count("codex")
