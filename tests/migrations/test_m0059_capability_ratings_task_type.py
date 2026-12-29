import json
import sqlite3
from pathlib import Path

from synlynk.migrations.runner import run_pending_migrations


def _create_legacy_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE capability_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            discipline TEXT NOT NULL DEFAULT 'backend',
            signal_source TEXT NOT NULL DEFAULT 'auto',
            pr_number INTEGER
        );
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY,
            agent TEXT NOT NULL,
            harness TEXT,
            actual_harness TEXT,
            story_id TEXT,
            type_id TEXT,
            task_type TEXT
        );
        CREATE TABLE cost_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_date TEXT NOT NULL,
            agent TEXT,
            harness TEXT,
            story_id TEXT,
            type_id TEXT,
            job_id TEXT,
            estimate_basis TEXT,
            cost_source TEXT NOT NULL DEFAULT 'actual'
        );
        """
    )
    return conn


def test_m0059_adds_task_type_and_backfills_via_job_linkage(tmp_path):
    from synlynk.migrations.m0059_capability_ratings_task_type import MIGRATION

    db_path = tmp_path / "state.db"
    conn = _create_legacy_db(db_path)

    # 1. Backfillable from daemon_jobs via cost_entries.job_id linkage.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-dj', 'codex', 'backend')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, story_id, task_type) "
        "VALUES ('job-1', 'codex', 'codex', 's-dj', 'implement')"
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, story_id, type_id, job_id) "
        "VALUES ('2026-12-01', 'codex', 'codex', 's-dj', NULL, 'job-1')"
    )

    # 2. Backfillable from cost_entries.type_id with job_id when daemon_jobs lacks task_type.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-ce', 'claude', 'architecture')"
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, story_id, type_id, job_id) "
        "VALUES ('2026-12-01', 'claude', 'claude', 's-ce', 'review', 'job-2')"
    )

    # 3. Backfillable directly from daemon_jobs when cost_entries has no row.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-dj-direct', 'grok', 'testing')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, actual_harness, story_id, task_type) "
        "VALUES ('job-3', 'grok', 'grok', 's-dj-direct', 'test')"
    )

    # 4. Unlinkable old row (no daemon_jobs / cost_entries) -> stays NULL.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-old', 'codex', 'backend')"
    )

    # 5. Pre-job-id cost_entries row (job_id IS NULL) -> stays NULL (never guess).
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-no-jobid', 'codex', 'backend')"
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, story_id, type_id, job_id) "
        "VALUES ('2026-09-01', 'codex', 'codex', 's-no-jobid', 'implement', NULL)"
    )

    # 6. Ambiguous story/agent with two different task types -> stays NULL.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-ambig', 'codex', 'backend')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, story_id, task_type) "
        "VALUES ('job-6a', 'codex', 'codex', 's-ambig', 'implement')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, story_id, task_type) "
        "VALUES ('job-6b', 'codex', 'codex', 's-ambig', 'test')"
    )

    # 7. Non-vocabulary type_id ('design' is not in task_allocation) -> stays NULL.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-nonvocab', 'codex', 'backend')"
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, story_id, type_id, job_id) "
        "VALUES ('2026-12-01', 'codex', 'codex', 's-nonvocab', 'design', 'job-7')"
    )

    # 8. Baseline seed rows stay NULL.
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline, signal_source) "
        "VALUES ('s-dj', 'codex', 'backend', 'baseline_seed')"
    )

    conn.commit()
    MIGRATION.up(conn)
    conn.commit()

    cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)").fetchall()}
    assert "task_type" in cols

    rows = dict(
        conn.execute(
            "SELECT story_id || ':' || signal_source, task_type FROM capability_ratings"
        ).fetchall()
    )
    assert rows["s-dj:auto"] == "implement"
    assert rows["s-ce:auto"] == "review"
    assert rows["s-dj-direct:auto"] == "test"
    assert rows["s-old:auto"] is None
    assert rows["s-no-jobid:auto"] is None
    assert rows["s-ambig:auto"] is None
    assert rows["s-nonvocab:auto"] is None
    assert rows["s-dj:baseline_seed"] is None
    conn.close()


def test_m0059_is_idempotent_via_runner(tmp_path):
    db_path = tmp_path / "state.db"
    conn = _create_legacy_db(db_path)
    conn.execute("PRAGMA user_version = 58")
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-1', 'codex', 'backend')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, story_id, task_type) "
        "VALUES ('job-1', 'codex', 'codex', 's-1', 'implement')"
    )
    conn.commit()

    run_pending_migrations(conn)
    run_pending_migrations(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 59
    row = conn.execute(
        "SELECT task_type FROM capability_ratings WHERE story_id='s-1'"
    ).fetchone()
    assert row == ("implement",)
    conn.close()


def test_m0059_backfills_via_cr_job_id_if_column_present(tmp_path):
    from synlynk.migrations.m0059_capability_ratings_task_type import MIGRATION

    conn = sqlite3.connect(str(tmp_path / "cr_job_id.db"))
    conn.execute(
        "CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, agent TEXT, job_id TEXT)"
    )
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, agent TEXT, story_id TEXT, task_type TEXT)"
    )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, job_id) VALUES ('s-1', 'codex', 'job-b')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task_type) VALUES ('job-a', 'codex', 's-1', 'implement')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task_type) VALUES ('job-b', 'codex', 's-1', 'review')"
    )
    conn.commit()

    MIGRATION.up(conn)
    assert conn.execute("SELECT task_type FROM capability_ratings").fetchone() == ("review",)
    conn.close()


def test_m0059_safe_when_optional_tables_absent(tmp_path):
    from synlynk.migrations.m0059_capability_ratings_task_type import MIGRATION

    conn = sqlite3.connect(str(tmp_path / "minimal.db"))
    conn.execute(
        "CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, agent TEXT, discipline TEXT)"
    )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, discipline) VALUES ('s-1', 'codex', 'backend')"
    )
    conn.commit()

    MIGRATION.up(conn)
    MIGRATION.up(conn)

    cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)").fetchall()}
    assert "task_type" in cols
    assert conn.execute("SELECT task_type FROM capability_ratings").fetchone() == (None,)
    conn.close()


def test_m0059_vocabulary_matches_policy_json_task_allocation():
    from synlynk.routing import valid_task_types

    policy_path = Path(__file__).resolve().parents[2] / ".synlynk" / "policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    expected = set(policy["overrides"]["dev_authority"]["task_allocation"].keys())
    assert set(valid_task_types()) == expected
