"""Observe-only routing telemetry (quota-aware scheduler, gh:#6184).

Next slice after T3 (#6446): record what the pure value selector would
choose beside what dispatch actually chose. No blocking, no routing change.
"""
import sqlite3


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


def test_predict_best_picks_lowest_value_score():
    from synlynk.target_selector import predict_best

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    assert predict_best(conn, "implement", ["codex", "grok"]) == "codex"


def test_record_observe_decision_logs_would_beside_actual():
    from synlynk.target_selector import record_observe_decision

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    # Actual dispatch below the floor round-robins to grok while the
    # value selector prefers codex: both must be recorded, unchanged.
    record = record_observe_decision(
        conn, "implement", ["codex", "grok"], actual_pick="grok",
    )
    assert record["would_route_to"] == "codex"
    assert record["actual_pick"] == "grok"
    assert record["match"] is False

    row = conn.execute(
        "SELECT task_type, would_route_to, actual_pick, match "
        "FROM routing_observe_log"
    ).fetchone()
    assert row == ("implement", "codex", "grok", 0)


def test_record_observe_decision_marks_agreement():
    from synlynk.target_selector import record_observe_decision

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    record = record_observe_decision(
        conn, "implement", ["codex", "grok"], actual_pick="codex",
    )
    assert record["match"] is True


def test_observe_summary_reports_mismatch_rate():
    from synlynk.target_selector import observe_summary, record_observe_decision

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0] * 5)
    _seed_cycles(conn, "grok", "implement", [3.0] * 5)

    record_observe_decision(conn, "implement", ["codex", "grok"], actual_pick="codex")
    record_observe_decision(conn, "implement", ["codex", "grok"], actual_pick="grok")

    summary = observe_summary(conn, "implement")
    assert summary["total"] == 2
    assert summary["mismatches"] == 1
    assert summary["mismatch_rate"] == 0.5


def test_observe_logging_never_changes_routing_result():
    """Dispatch hook is observe-only: a logging failure still returns fallback."""
    import synlynk.dispatch as dispatch_mod
    from unittest.mock import MagicMock, patch

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0])
    _seed_cycles(conn, "grok", "implement", [3.0])

    with patch.object(
        dispatch_mod, "_eligible_harnesses_for_task_type", return_value=["codex", "grok"]
    ), patch.object(dispatch_mod, "_preflight_local_silent", return_value=False):
        with patch(
            "synlynk.target_selector.record_observe_decision",
            side_effect=RuntimeError("log unavailable"),
        ):
            result = dispatch_mod._resolve_dispatch_agent(
                "auto", "implement", conn, task="build x",
            )
    # Round-robin from cursor 0 picks codex; the logging error must not escape.
    assert result == "codex"
    # And a closed-over cursor advance from routing still happened.
    assert conn.execute(
        "SELECT cursor FROM routing_rotation_state WHERE task_type='implement'"
    ).fetchone()[0] == 1


def test_observe_records_reachable_local_not_cloud_fallback():
    """A reachable local backend with score 1.0 is the actual pick, not the cloud fallback."""
    import synlynk.dispatch as dispatch_mod
    from unittest.mock import patch

    conn = _make_db()
    _seed_cycles(conn, "codex", "implement", [1.0])
    _seed_cycles(conn, "grok", "implement", [3.0])
    conn.execute(
        "CREATE TABLE capability_scores ("
        "agent TEXT, task_type TEXT, score REAL, recorded_at TEXT)"
    )
    conn.execute(
        "INSERT INTO capability_scores (agent, task_type, score, recorded_at) "
        "VALUES ('local', 'implement', 1.0, '2026-01-01')"
    )

    with patch.object(
        dispatch_mod, "_eligible_harnesses_for_task_type", return_value=["codex", "grok"]
    ), patch.object(dispatch_mod, "_preflight_local_silent", return_value=True):
        result = dispatch_mod._resolve_dispatch_agent(
            "auto", "implement", conn, task="build x",
        )

    assert result == "local"
    row = conn.execute(
        "SELECT actual_pick FROM routing_observe_log"
    ).fetchone()
    assert row == ("local",)


def test_observe_does_not_record_a_rejected_dispatch():
    """Sub-floor enforcement rejects the dispatch before any actual_pick is logged."""
    import pytest
    import synlynk.dispatch as dispatch_mod
    from unittest.mock import patch

    conn = _make_db()
    _seed_cycles(conn, "codex", "deploy", [1.0])
    _seed_cycles(conn, "grok", "deploy", [3.0])

    with patch.object(
        dispatch_mod, "_eligible_harnesses_for_task_type", return_value=["codex", "grok"]
    ), patch(
        "synlynk.routing.sub_floor_exploration_mode", return_value="enforce"
    ):
        with pytest.raises(RuntimeError, match="sub-floor exploration"):
            dispatch_mod._resolve_dispatch_agent(
                "auto", "deploy", conn, task="ship it",
            )

    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE name = 'routing_observe_log'"
    ).fetchone() is None
