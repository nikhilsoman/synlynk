"""Pure target-selector value layer (quota-aware scheduler T3, gh:#6184).

T3 extracts eligibility + value scoring from ``LiveQueryRouter`` into pure
functions over a connection (reads only, never a commit or cursor write) so
observe mode (T6) can measure the selector and T5 can swap call sites without
a flag day. The confidence discount blends below-floor estimates toward the
pooled fleet median instead of trusting a lucky thin sample at face value.
"""
import sqlite3

import pytest

from synlynk import target_selector
from synlynk.routing import LiveQueryRouter


def _make_db():
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE capability_ratings (
            story_id TEXT, agent TEXT, discipline TEXT, task_type TEXT, signal_source TEXT,
            pr_review_cycles REAL, dispatch_rework INTEGER, micro_rework INTEGER,
            duration_vs_estimate REAL, correct INTEGER
        )
    """)
    conn.execute("""
        CREATE TABLE cost_entries (
            agent TEXT, type_id TEXT, total_cost_usd REAL, estimate_basis TEXT
        )
    """)
    conn.execute("""
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS
        SELECT * FROM cost_entries
        WHERE COALESCE(estimate_basis, '') != 'superseded_by_transcript'
    """)
    conn.execute("""
        CREATE TABLE routing_rotation_state (
            task_type TEXT PRIMARY KEY, cursor INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT, exploration_spend_usd REAL NOT NULL DEFAULT 0
        )
    """)
    return conn


def _seed_cycles(conn, harness, task_type, values):
    for i, value in enumerate(values):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, ?, ?, ?)",
            (f"{harness}-{i}", harness, task_type, value),
        )
    conn.commit()


def test_sample_count_uses_task_type_axis():
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "codex", "backend", [1.0] * 5)

    assert target_selector.sample_count(conn, "codex", "implement") == 5
    assert target_selector.sample_count(conn, "codex", "review") == 0


def test_is_calibrated_needs_floor_samples_for_task_type():
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 4)

    assert target_selector.is_calibrated(conn, "codex", "implement") is False

    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
        "VALUES ('codex-4', 'codex', 'implement', 1.0)"
    )
    conn.commit()

    assert target_selector.is_calibrated(conn, "codex", "implement") is True
    assert target_selector.is_calibrated(conn, "grok", "implement") is False


def test_value_score_matches_router_score_on_calibrated_cell():
    """Delegation parity: the pure value function agrees with the router it
    was extracted from on a fully calibrated cell."""
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    for harness in ("codex", "grok"):
        assert target_selector.value_score(
            conn, harness, "implement", ["codex", "grok"]
        ) == pytest.approx(
            LiveQueryRouter()._score(conn, harness, "implement", ["codex", "grok"])
        )
    assert target_selector.value_score(
        conn, "codex", "implement", ["codex", "grok"]
    ) < target_selector.value_score(conn, "grok", "implement", ["codex", "grok"])


def test_below_floor_estimate_discounts_toward_fleet_median():
    """A single lucky sample must not outrank a solid record at face value:
    with 1 observation against a floor of 5, the estimate keeps only a 1/5
    weight and the pooled fleet median carries the rest. Undiscounted, grok's
    raw 1.0 would beat codex's solid 2.0; discounted toward the fleet median
    of 3.0 it scores 2.6 and loses."""
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [2.0] * 5)
    _seed_cycles(conn, "agy", "implement", [4.0] * 6)
    _seed_cycles(conn, "grok", "implement", [1.0])

    components = target_selector.score_components(
        conn, "implement", ["codex", "agy", "grok"]
    )
    fleet_median = 3.0
    assert components["raw"]["rework"]["grok"] == pytest.approx(
        (1 * 1.0 + (target_selector.SAMPLE_SIZE_FLOOR - 1) * fleet_median)
        / target_selector.SAMPLE_SIZE_FLOOR
    )
    assert components["raw"]["rework"]["codex"] == pytest.approx(2.0)
    assert target_selector.value_score(
        conn, "grok", "implement", ["codex", "agy", "grok"]
    ) > target_selector.value_score(
        conn, "codex", "implement", ["codex", "agy", "grok"]
    )


def test_missing_harness_imputes_pooled_fleet_median():
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    components = target_selector.score_components(
        conn, "implement", ["codex", "grok", "agy"]
    )
    assert components["raw"]["rework"]["agy"] == pytest.approx(2.0)


def test_degenerate_cell_scores_neutral_for_every_target():
    """No observations anywhere: every target scores the same neutral value
    instead of one of them winning on an imputed zero."""
    conn = _make_db()

    components = target_selector.score_components(conn, "implement", ["codex", "grok"])
    assert components["raw"]["rework"] == {"codex": 0.0, "grok": 0.0}
    assert components["normalized"]["rework"] == {"codex": 0.0, "grok": 0.0}
    assert target_selector.value_score(
        conn, "codex", "implement", ["codex", "grok"]
    ) == target_selector.value_score(conn, "grok", "implement", ["codex", "grok"])


def test_score_functions_perform_no_writes():
    """Pure functions: no commit, no cursor advance, no transaction left open."""
    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)
    conn.execute(
        "INSERT INTO routing_rotation_state (task_type, cursor) VALUES ('implement', 7)"
    )
    conn.commit()

    target_selector.score_components(conn, "implement", ["codex", "grok"])
    target_selector.value_score(conn, "codex", "implement", ["codex", "grok"])
    target_selector.sample_count(conn, "codex", "implement")
    target_selector.is_calibrated(conn, "codex", "implement")

    assert conn.in_transaction is False
    cursor = conn.execute(
        "SELECT cursor FROM routing_rotation_state WHERE task_type='implement'"
    ).fetchone()[0]
    assert cursor == 7


def test_success_ratio_blends_thin_verdicts_toward_fleet():
    """2 verdicts against a 3-verdict minimum keep a 2/3 weight; the fleet
    median carries the rest."""
    conn = _make_db()
    for i in range(5):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, correct) "
            "VALUES (?, 'codex', 'implement', 1)",
            (f"c-{i}",),
        )
    for i, correct in enumerate((1, 0)):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, correct) "
            "VALUES (?, 'grok', 'implement', ?)",
            (f"g-{i}", correct),
        )
    conn.commit()

    components = target_selector.score_components(conn, "implement", ["codex", "grok"])
    fleet = 1.0
    assert components["success_ratio"]["grok"] == pytest.approx(
        (2 * 0.5 + (target_selector.MIN_VERDICTS_FOR_SUCCESS_RATIO - 2) * fleet)
        / target_selector.MIN_VERDICTS_FOR_SUCCESS_RATIO
    )
    assert components["success_ratio"]["codex"] == pytest.approx(1.0)
