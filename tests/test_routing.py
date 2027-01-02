import sqlite3

import pytest

from synlynk.routing import (
    SAMPLE_SIZE_FLOOR,
    LiveQueryRouter,
    is_calibrated,
    sub_floor_exploration_mode,
)


def _make_db(db_path: str = ":memory:"):
    conn = sqlite3.connect(db_path)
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


def test_composite_score_uses_normalized_components_and_neutral_imputation():
    conn = _make_db()
    for harness, correct_values, cycles, rework, duration, cost in (
        ("codex", [1, 1, 1, 0, 0], 1.0, (0, 0), 1.0, 10.0),
        ("grok", [1, 1, 1, 1, 1], 3.0, (1, 0), 3.0, 30.0),
        ("agy", [None] * 5, None, (0, 0), 1.0, 20.0),
    ):
        for i, correct in enumerate(correct_values):
            conn.execute(
                "INSERT INTO capability_ratings "
                "(story_id, agent, task_type, pr_review_cycles, dispatch_rework, "
                "micro_rework, duration_vs_estimate, correct) VALUES (?, ?, 'implement', ?, ?, ?, ?, ?)",
                (f"{harness}-{i}", harness, cycles, rework[0], rework[1], duration, correct),
            )
        conn.execute(
            "INSERT INTO cost_entries (agent, type_id, total_cost_usd) VALUES (?, 'implement', ?)",
            (harness, cost),
        )
    conn.commit()

    score = LiveQueryRouter()._score(
        conn, "agy", "implement", ["codex", "grok", "agy"]
    )

    # agy receives the median success ratio (.8) and median review cycles (2.0),
    # rather than a rewarding zero for either missing signal.
    assert score == pytest.approx(17 / 12)


def test_composite_score_drops_degenerate_success_term():
    conn = _make_db()
    for harness in ("codex", "grok"):
        for i in range(SAMPLE_SIZE_FLOOR):
            conn.execute(
                "INSERT INTO capability_ratings "
                "(story_id, agent, task_type, correct) VALUES (?, ?, 'implement', NULL)",
                (f"{harness}-{i}", harness),
            )
    conn.commit()

    components = LiveQueryRouter()._score_components(
        conn, "implement", ["codex", "grok"]
    )

    assert components["success_ratio"] == {"codex": 1.0, "grok": 1.0}
    assert components["normalized"]["success_deficit"] == {"codex": 0.0, "grok": 0.0}


def test_composite_score_is_scale_invariant_for_cost_and_duration():
    def seeded(scale):
        conn = _make_db()
        for harness, cost, duration in (("codex", 10.0, 1.0), ("grok", 30.0, 3.0)):
            for i in range(SAMPLE_SIZE_FLOOR):
                conn.execute(
                    "INSERT INTO capability_ratings "
                    "(story_id, agent, task_type, correct, duration_vs_estimate) "
                    "VALUES (?, ?, 'implement', 1, ?)",
                    (f"{harness}-{i}", harness, duration * scale),
                )
            conn.execute(
                "INSERT INTO cost_entries (agent, type_id, total_cost_usd) VALUES (?, 'implement', ?)",
                (harness, cost * scale),
            )
        conn.commit()
        return conn

    router = LiveQueryRouter()
    base = [router._score(seeded(1), h, "implement", ["codex", "grok"]) for h in ("codex", "grok")]
    scaled = [router._score(seeded(1000), h, "implement", ["codex", "grok"]) for h in ("codex", "grok")]
    assert base[0] < base[1]
    assert scaled[0] < scaled[1]


def test_round_robins_below_sample_floor():
    conn = _make_db()
    router = LiveQueryRouter()
    picks = [router.select(["codex", "grok", "agy"], "implement", conn) for _ in range(6)]
    assert picks == ["codex", "grok", "agy", "codex", "grok", "agy"]


def test_ranks_by_score_at_or_above_floor():
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', ?)", (f"s{i}", 1.0)
        )
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, 'grok', 'implement', ?)", (f"g{i}", 3.0)
        )
    conn.commit()
    router = LiveQueryRouter()
    # codex has the lower (better) median pr_review_cycles, should win.
    assert router.select(["codex", "grok"], "implement", conn) == "codex"


def test_deterministic_tie_break_prefers_higher_sample_count_then_alphabetical():
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, 'agy', 'implement', ?)", (f"a{i}", 2.0)
        )
    for i in range(SAMPLE_SIZE_FLOOR + 2):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', ?)", (f"c{i}", 2.0)
        )
    conn.commit()
    router = LiveQueryRouter()
    # Tied score (2.0 both); codex has more samples (7 vs 5) so it wins the tie.
    assert router.select(["agy", "codex"], "implement", conn) == "codex"


def test_round_robin_rotates_only_sub_floor_harnesses_in_a_mixed_set():
    """A harness that has already cleared SAMPLE_SIZE_FLOOR must not be
    rotated into by round-robin just because another harness in the same
    eligible set is still below the floor — round-robin is scoped to
    below_floor, not the full eligible_harnesses list (dec-8ed62afa)."""
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, task_type, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', ?)", (f"s{i}", 1.0)
        )
    conn.commit()
    router = LiveQueryRouter()
    # codex is at the floor already; grok and agy are below it. Only grok/agy
    # should ever be picked here — codex must never appear in these picks.
    picks = [router.select(["codex", "grok", "agy"], "implement", conn) for _ in range(4)]
    assert "codex" not in picks
    assert picks == ["grok", "agy", "grok", "agy"]


def test_single_eligible_harness_short_circuits():
    conn = _make_db()
    router = LiveQueryRouter()
    assert router.select(["codex"], "implement", conn) == "codex"


def test_empty_eligible_list_raises():
    conn = _make_db()
    router = LiveQueryRouter()
    with pytest.raises(ValueError):
        router.select([], "implement", conn)


def test_sub_floor_exploration_mode_defaults_to_observe_and_reads_policy_override(tmp_path):
    policy_path = tmp_path / "policy.json"
    assert sub_floor_exploration_mode(str(policy_path)) == "observe"

    policy_path.write_text('{"overrides": {"sub_floor_exploration_mode": "enforce"}}')
    assert sub_floor_exploration_mode(str(policy_path)) == "enforce"


def test_sub_floor_exploration_mode_rejects_invalid_policy_values(tmp_path):
    policy_path = tmp_path / "policy.json"
    policy_path.write_text('{"overrides": {"sub_floor_exploration_mode": "invalid"}}')
    assert sub_floor_exploration_mode(str(policy_path)) == "observe"


def test_round_robin_skips_a_sub_floor_harness_at_the_exploration_spend_cap():
    conn = _make_db()
    conn.execute(
        "INSERT INTO cost_entries (agent, type_id, total_cost_usd) VALUES (?, ?, ?)",
        ("codex", "implement", 10.0),
    )
    conn.commit()

    router = LiveQueryRouter()

    assert router.select(["codex", "grok"], "implement", conn) == "grok"


def test_round_robin_updates_cached_exploration_spend_from_cost_ledger():
    conn = _make_db()
    conn.execute(
        "INSERT INTO cost_entries (agent, type_id, total_cost_usd) VALUES (?, ?, ?)",
        ("codex", "implement", 1.25),
    )
    conn.commit()

    router = LiveQueryRouter()
    assert router.select(["codex", "grok"], "implement", conn) == "codex"

    row = conn.execute(
        "SELECT exploration_spend_usd FROM routing_rotation_state WHERE task_type=?",
        ("implement",),
    ).fetchone()
    assert row[0] == 1.25


def test_calibration_ignores_baseline_seed_rows_per_harness_and_task_type():
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings "
            "(story_id, agent, task_type, signal_source, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', 'baseline_seed', ?)",
            (f"seed-{i}", 1.0),
        )
    for i in range(SAMPLE_SIZE_FLOOR - 1):
        conn.execute(
            "INSERT INTO capability_ratings "
            "(story_id, agent, task_type, signal_source, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', 'auto', ?)",
            (f"real-{i}", 1.0),
        )
    conn.commit()

    assert is_calibrated("codex", "implement", conn) is False
    assert LiveQueryRouter().select(["codex", "grok"], "implement", conn) == "codex"

    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, task_type, signal_source, pr_review_cycles) "
        "VALUES ('real-5', 'codex', 'implement', 'verifier', 1.0)"
    )
    conn.commit()

    assert is_calibrated("codex", "implement", conn) is True


def test_is_calibrated_ignores_discipline_when_task_type_is_null():
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings "
            "(story_id, agent, discipline, signal_source, pr_review_cycles) "
            "VALUES (?, 'codex', 'implement', 'auto', 1.0)",
            (f"disc-{i}",),
        )
    conn.commit()

    assert is_calibrated("codex", "implement", conn) is False


def test_is_calibrated_returns_false_when_task_type_column_missing():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE capability_ratings (story_id TEXT, agent TEXT, discipline TEXT)"
    )
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES (?, 'codex', 'implement')",
            (f"s-{i}",),
        )
    conn.commit()

    assert is_calibrated("codex", "implement", conn) is False


def test_write_capability_rating_with_task_type_counts_toward_is_calibrated(tmp_path, monkeypatch):
    import os
    import synlynk as sl

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda _d: "")

    story_id = sl.cmd_story_create("Implement scheduler T1", engg_domain="backend", org_domain="platform")
    for i in range(SAMPLE_SIZE_FLOOR):
        job = {
            "id": f"job-impl-{i}",
            "story_id": story_id,
            "agent": "codex",
            "model_at_dispatch": "gpt-5.3-codex",
            "task_type": "implement",
            "started_at": "2026-12-29T10:00:00",
            "ended_at": "2026-12-29T10:05:00",
            "exit_code": 0,
            "dispatch_rework": 0,
            "micro_rework": 0,
        }
        sl._write_capability_rating(job, "10 passed in 1.2s")

    conn = sl._get_db()
    try:
        assert is_calibrated("codex", "implement", conn) is True
        assert is_calibrated("codex", "backend", conn) is False
        assert is_calibrated("codex", "review", conn) is False
    finally:
        conn.close()


def test_write_capability_rating_falls_back_to_daemon_jobs_and_rejects_non_vocab(tmp_path, monkeypatch):
    import os
    import synlynk as sl

    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk/state", exist_ok=True)
    monkeypatch.setattr(sl, "_sign_capability_rating", lambda _d: "")

    story_id = sl.cmd_story_create("Fallback task_type story", engg_domain="backend", org_domain="platform")
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, task_type, enqueued_at) "
        "VALUES ('job-dj-1', 'codex', 't', ?, 'test', '2026-12-29T10:00:00')",
        (story_id,),
    )
    conn.commit()
    conn.close()

    # Empty task_type on job dict pulls from daemon_jobs via job id.
    sl._write_capability_rating(
        {
            "id": "job-dj-1",
            "story_id": story_id,
            "agent": "codex",
            "model_at_dispatch": "gpt-5.3-codex",
            "task_type": "",
            "started_at": "2026-12-29T10:00:00",
            "ended_at": "2026-12-29T10:05:00",
            "exit_code": 0,
            "dispatch_rework": 0,
            "micro_rework": 0,
        },
        "10 passed in 1.2s",
    )
    # Non-vocabulary task_type ('design') is stored as NULL rather than guessed.
    sl._write_capability_rating(
        {
            "id": "job-nonvocab",
            "story_id": story_id,
            "agent": "codex",
            "model_at_dispatch": "gpt-5.3-codex",
            "task_type": "design",
            "started_at": "2026-12-29T10:06:00",
            "ended_at": "2026-12-29T10:07:00",
            "exit_code": 0,
            "dispatch_rework": 0,
            "micro_rework": 0,
        },
        "10 passed in 1.2s",
    )

    conn = sl._get_db()
    try:
        rows = conn.execute(
            "SELECT task_type FROM capability_ratings WHERE story_id=? ORDER BY id ASC",
            (story_id,),
        ).fetchall()
        assert rows == [("test",), (None,)]
    finally:
        conn.close()


def test_score_components_filters_by_task_type_not_discipline():
    conn = _make_db()
    for i in range(SAMPLE_SIZE_FLOOR):
        conn.execute(
            "INSERT INTO capability_ratings "
            "(story_id, agent, discipline, task_type, pr_review_cycles, correct) "
            "VALUES (?, 'codex', 'backend', 'implement', 1.0, 1)",
            (f"c-{i}",),
        )
        conn.execute(
            "INSERT INTO capability_ratings "
            "(story_id, agent, discipline, task_type, pr_review_cycles, correct) "
            "VALUES (?, 'grok', 'implement', NULL, 9.0, 0)",
            (f"g-{i}",),
        )
    conn.commit()

    components = LiveQueryRouter()._score_components(conn, "implement", ["codex", "grok"])
    # grok had only discipline='implement' (task_type=NULL), so its missing stats impute to codex's median.
    assert components["raw"]["rework"] == {"codex": 1.0, "grok": 1.0}
    assert components["success_ratio"] == {"codex": 1.0, "grok": 1.0}


def test_round_robin_persists_cursor_raises_on_readonly_db_in_live_mode(tmp_path):
    db_file = tmp_path / "routing.db"
    rw_conn = _make_db(str(db_file))
    rw_conn.commit()
    rw_conn.close()

    ro_conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            LiveQueryRouter().select(["codex", "grok"], "implement", ro_conn)
    finally:
        ro_conn.close()


def test_round_robin_skips_write_on_readonly_db_when_persist_rotation_disabled(tmp_path):
    db_file = tmp_path / "routing.db"
    rw_conn = _make_db(str(db_file))
    rw_conn.commit()
    rw_conn.close()

    ro_conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        router = LiveQueryRouter()
        router._persist_rotation = False
        assert router.select(["codex", "grok"], "implement", ro_conn) == "codex"
        assert ro_conn.execute("SELECT COUNT(*) FROM routing_rotation_state").fetchone()[0] == 0
    finally:
        ro_conn.close()
