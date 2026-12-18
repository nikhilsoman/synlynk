from synlynk.autonomy import AutonomyLevel
from synlynk.cycle_sla import (
    compute_effective_elapsed_seconds,
    enforce_cycle_slas,
    evaluate_stage_sla,
)


def test_quota_pause_intervals_subtracted_from_sla_clock():
    elapsed = compute_effective_elapsed_seconds(
        started_at=0.0,
        now=30 * 3600.0,
        pause_intervals=[(5 * 3600.0, 15 * 3600.0)],
    )
    assert elapsed == 20 * 3600.0
    verdict = evaluate_stage_sla(
        stage="review",
        started_at=0.0,
        now=30 * 3600.0,
        pause_intervals=[(5 * 3600.0, 15 * 3600.0)],
        config={"per_stage_hours": {"review": 24}, "breach_action": "auto_nudge"},
        autonomy_level=AutonomyLevel.L2_GATED,
    )
    assert verdict["breached"] is False


def test_breach_action_respects_autonomy_level():
    verdict = evaluate_stage_sla(
        stage="implement",
        started_at=0.0,
        now=26 * 3600.0,
        pause_intervals=[],
        config={"per_stage_hours": {"implement": 24}, "breach_action": "auto_nudge"},
        autonomy_level=AutonomyLevel.L1_ADVISORY,
    )
    assert verdict["breached"] is True
    assert verdict["action"] == "alert_only"


def test_compute_effective_elapsed_merges_overlaps_and_clamps_bounds():
    elapsed = compute_effective_elapsed_seconds(
        started_at=100.0,
        now=500.0,
        pause_intervals=[
            (50.0, 200.0),   # clamps to [100, 200] -> 100s
            (150.0, 250.0),  # overlaps -> merged [100, 250] -> 150s
            (450.0, 600.0),  # clamps to [450, 500] -> 50s
            (700.0, 800.0),  # outside window -> 0s
            (350.0, 300.0),  # inverted -> 0s
        ],
    )
    # Total 400s - (150s + 50s) = 200s
    assert elapsed == 200.0
    assert compute_effective_elapsed_seconds(500.0, 400.0, []) == 0.0


def test_pause_on_quota_exhaustion_false_keeps_wall_clock():
    verdict = evaluate_stage_sla(
        stage="review",
        started_at=0.0,
        now=30 * 3600.0,
        pause_intervals=[(5 * 3600.0, 15 * 3600.0)],
        config={
            "pause_on_quota_exhaustion": False,
            "per_stage_hours": {"review": 24},
            "breach_action": "auto_nudge",
        },
        autonomy_level=AutonomyLevel.L2_GATED,
    )
    assert verdict["breached"] is True
    assert verdict["elapsed_seconds"] == 30 * 3600.0
    assert verdict["action"] == "auto_nudge"
    assert verdict["owner_role"] == "qa"


def test_autonomy_caps_reroute_for_l2_and_allows_for_l3():
    cfg = {"per_stage_hours": {"spec": 12}, "breach_action": "reroute_or_park"}

    l2 = evaluate_stage_sla("spec", 0.0, 15 * 3600.0, [], cfg, AutonomyLevel.L2_GATED)
    assert l2["breached"] is True
    assert l2["action"] == "auto_nudge"
    assert l2["owner_role"] == "architect"

    l3 = evaluate_stage_sla("spec", 0.0, 15 * 3600.0, [], cfg, AutonomyLevel.L3_AUTONOMOUS)
    assert l3["breached"] is True
    assert l3["action"] == "reroute_or_park"
    assert l3["owner_role"] == "architect"


def test_enforce_cycle_slas_emits_sentinel_and_returns_actions(tmp_path):
    sentinel_file = tmp_path / "sentinel.md"
    goals = [
        {
            "goal_id": "goal-ok",
            "stage": "plan",
            "started_at": 0.0,
            "pause_intervals": [(2 * 3600.0, 10 * 3600.0)],
        },
        {
            "goal_id": "goal-nudge",
            "title": "Implement feature X",
            "stage": "implement",
            "started_at": 0.0,
            "pause_intervals": [],
        },
        {
            "goal_id": "goal-missing-ts",
            "stage": "review",
        },
    ]
    cfg = {"per_stage_hours": {"plan": 24, "implement": 24}, "breach_action": "reroute_or_park"}

    actions = enforce_cycle_slas(
        goals=goals,
        now=26 * 3600.0,
        config=cfg,
        autonomy_level=AutonomyLevel.L2_GATED,
        sentinel_path=str(sentinel_file),
    )

    assert len(actions) == 1
    assert actions[0]["goal_id"] == "goal-nudge"
    assert actions[0]["action"] == "auto_nudge"
    assert actions[0]["owner_role"] == "dev"
    assert actions[0]["sentinel_code"] == "CYCLE_SLA_BREACHED"
    sentinel_text = sentinel_file.read_text()
    assert "CYCLE_SLA_BREACHED" in sentinel_text
    assert "goal-nudge" in sentinel_text


def test_enforce_cycle_slas_l3_reroute_and_park(tmp_path):
    sentinel_file = tmp_path / "sentinel.md"
    goals = [
        {
            "goal_id": "goal-reroute",
            "stage": "review",
            "started_at": 0.0,
            "fallback_harness": "codex",
        },
        {
            "goal_id": "goal-park",
            "stage": "merge",
            "started_at": 0.0,
        },
    ]
    cfg = {"per_stage_hours": {"review": 10, "merge": 10}, "breach_action": "reroute_or_park"}

    actions = enforce_cycle_slas(
        goals=goals,
        now=12 * 3600.0,
        config=cfg,
        autonomy_level=AutonomyLevel.L3_AUTONOMOUS,
        sentinel_path=str(sentinel_file),
    )

    assert len(actions) == 2
    by_id = {a["goal_id"]: a for a in actions}
    assert by_id["goal-reroute"]["action"] == "reroute_or_park"
    assert by_id["goal-reroute"]["escalation_mode"] == "reroute"
    assert by_id["goal-reroute"]["reroute_harness"] == "codex"
    assert by_id["goal-park"]["action"] == "reroute_or_park"
    assert by_id["goal-park"]["escalation_mode"] == "park"
    assert by_id["goal-park"]["escalate_to"] == "pm"
