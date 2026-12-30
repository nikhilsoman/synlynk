"""Migration 63: add gateway TEXT column to cost_entries, capability_ratings, harness_quotas."""

import sqlite3

from synlynk import db
from synlynk.migrations.m0063_gateway_dimension import MIGRATION
from synlynk.migrations.runner import run_pending_migrations


def _create_pre_m0063_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE cost_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_date TEXT NOT NULL,
            agent TEXT,
            harness TEXT,
            model TEXT,
            input_tokens INTEGER,
            output_tokens INTEGER,
            total_cost_usd REAL,
            story_id TEXT,
            type_id TEXT,
            cost_source TEXT NOT NULL DEFAULT 'actual',
            estimate_basis TEXT
        );
        CREATE VIEW cost_entries_effective AS
        SELECT * FROM cost_entries
        WHERE COALESCE(estimate_basis, '') != 'superseded_by_transcript';

        CREATE TABLE capability_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            model_version TEXT NOT NULL DEFAULT 'unknown',
            discipline TEXT NOT NULL DEFAULT 'backend',
            task_type TEXT,
            signal_source TEXT NOT NULL DEFAULT 'auto',
            quality REAL NOT NULL DEFAULT 0.0
        );

        CREATE TABLE harness_quotas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            harness TEXT NOT NULL,
            track TEXT NOT NULL DEFAULT 'default',
            model TEXT NOT NULL DEFAULT 'unknown',
            quota_type TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'tokens',
            limit_tokens INTEGER NOT NULL,
            used_tokens INTEGER NOT NULL DEFAULT 0,
            UNIQUE(harness, track, model, quota_type, unit)
        );
        """
    )


def test_m0063_adds_gateway_and_backfills_native_preserving_existing_rows(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    _create_pre_m0063_db(conn)

    conn.execute(
        "INSERT INTO cost_entries "
        "(session_date, agent, harness, model, input_tokens, output_tokens, total_cost_usd, story_id, type_id, cost_source) "
        "VALUES ('2026-12-20', 'codex', 'codex', 'gpt-6.2-sol', 1000, 500, 0.25, 'story-1', 'implement', 'actual')"
    )
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, discipline, task_type, signal_source, quality) "
        "VALUES ('story-1', 'codex', 'gpt-6.2-sol', 'backend', 'implement', 'auto', 9.2)"
    )
    conn.execute(
        "INSERT INTO harness_quotas "
        "(harness, track, model, quota_type, unit, limit_tokens, used_tokens) "
        "VALUES ('codex', 'default', 'gpt-6.2-sol', '5h', 'tokens', 500000, 12000)"
    )
    conn.execute("PRAGMA user_version = 61")
    conn.commit()

    before_cost = conn.execute(
        "SELECT id, session_date, agent, harness, model, input_tokens, output_tokens, "
        "total_cost_usd, story_id, type_id, cost_source FROM cost_entries"
    ).fetchall()
    before_rating = conn.execute(
        "SELECT id, story_id, agent, model_version, discipline, task_type, signal_source, quality "
        "FROM capability_ratings"
    ).fetchall()
    before_quota = conn.execute(
        "SELECT id, harness, track, model, quota_type, unit, limit_tokens, used_tokens "
        "FROM harness_quotas"
    ).fetchall()

    run_pending_migrations(conn)

    assert conn.execute(
        "SELECT name FROM migration_history WHERE version = ?", (MIGRATION.version,)
    ).fetchone() == (MIGRATION.name,)

    for table in ("cost_entries", "capability_ratings", "harness_quotas"):
        cols = {row[1]: row for row in conn.execute(f"PRAGMA table_info({table})")}
        assert "gateway" in cols
        assert cols["gateway"][2] == "TEXT"

    after_cost = conn.execute(
        "SELECT id, session_date, agent, harness, model, input_tokens, output_tokens, "
        "total_cost_usd, story_id, type_id, cost_source, gateway FROM cost_entries"
    ).fetchall()
    assert after_cost == [(*before_cost[0], "native")]

    effective_cost = conn.execute(
        "SELECT id, gateway FROM cost_entries_effective"
    ).fetchall()
    assert effective_cost == [(1, "native")]

    after_rating = conn.execute(
        "SELECT id, story_id, agent, model_version, discipline, task_type, signal_source, quality, gateway "
        "FROM capability_ratings"
    ).fetchall()
    assert after_rating == [(*before_rating[0], "native")]

    after_quota = conn.execute(
        "SELECT id, harness, track, model, quota_type, unit, limit_tokens, used_tokens, gateway "
        "FROM harness_quotas"
    ).fetchall()
    assert after_quota == [(*before_quota[0], "native")]
    conn.close()


def test_m0063_backfills_null_or_blank_gateway_and_is_idempotent(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "partial.db"))
    conn.executescript(
        """
        CREATE TABLE cost_entries (
            id INTEGER PRIMARY KEY, session_date TEXT NOT NULL,
            agent TEXT, model TEXT, gateway TEXT
        );
        CREATE TABLE capability_ratings (
            id INTEGER PRIMARY KEY, story_id TEXT NOT NULL,
            agent TEXT NOT NULL, gateway TEXT
        );
        CREATE TABLE harness_quotas (
            id INTEGER PRIMARY KEY, harness TEXT NOT NULL,
            quota_type TEXT NOT NULL, limit_tokens INTEGER NOT NULL,
            gateway TEXT
        );
        """
    )
    conn.execute("INSERT INTO cost_entries (session_date, agent, model, gateway) VALUES ('2026-12-20', 'codex', 'gpt-6.2-sol', NULL)")
    conn.execute("INSERT INTO cost_entries (session_date, agent, model, gateway) VALUES ('2026-12-20', 'local', 'qwen2.5', '  ')")
    conn.execute("INSERT INTO cost_entries (session_date, agent, model, gateway) VALUES ('2026-12-20', 'local', 'qwen2.5', 'ollama')")
    conn.execute("INSERT INTO capability_ratings (story_id, agent, gateway) VALUES ('s-1', 'codex', NULL)")
    conn.execute("INSERT INTO capability_ratings (story_id, agent, gateway) VALUES ('s-2', 'local', 'omlx')")
    conn.execute("INSERT INTO harness_quotas (harness, quota_type, limit_tokens, gateway) VALUES ('claude', '5h', 1000, NULL)")
    conn.execute("INSERT INTO harness_quotas (harness, quota_type, limit_tokens, gateway) VALUES ('openrouter', 'daily', 500, 'openrouter')")
    conn.commit()

    MIGRATION.up(conn)
    MIGRATION.up(conn)

    assert conn.execute("SELECT gateway FROM cost_entries ORDER BY id").fetchall() == [
        ("native",), ("native",), ("ollama",)
    ]
    assert conn.execute("SELECT gateway FROM capability_ratings ORDER BY id").fetchall() == [
        ("native",), ("omlx",)
    ]
    assert conn.execute("SELECT gateway FROM harness_quotas ORDER BY id").fetchall() == [
        ("native",), ("openrouter",)
    ]
    conn.close()


def test_m0063_safe_when_tables_absent(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "empty.db"))
    MIGRATION.up(conn)
    MIGRATION.up(conn)
    conn.close()


def test_fresh_database_has_gateway_column_defaulting_to_native(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "fresh.db"))
    conn = db._get_db()
    try:
        for table in ("cost_entries", "capability_ratings", "harness_quotas"):
            cols = {row[1]: row for row in conn.execute(f"PRAGMA table_info({table})")}
            assert "gateway" in cols
            assert cols["gateway"][2] == "TEXT"

        conn.execute("INSERT INTO stories (story_id, title) VALUES ('s-fresh', 'Fresh')")
        conn.execute(
            "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source) "
            "VALUES ('2026-12-29', 'claude', 'claude', 'claude-sonnet-5', 'actual')"
        )
        conn.execute(
            "INSERT INTO capability_ratings (story_id, agent, model_version) "
            "VALUES ('s-fresh', 'claude', 'claude-sonnet-5')"
        )
        conn.execute(
            "INSERT INTO harness_quotas (harness, quota_type, limit_tokens) "
            "VALUES ('claude', '5h', 100000)"
        )
        conn.commit()

        assert conn.execute("SELECT gateway FROM cost_entries").fetchone() == ("native",)
        assert conn.execute("SELECT gateway FROM capability_ratings").fetchone() == ("native",)
        assert conn.execute("SELECT gateway FROM harness_quotas").fetchone() == ("native",)
    finally:
        conn.close()
