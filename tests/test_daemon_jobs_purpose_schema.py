import sqlite3

import pytest

import synlynk
from synlynk.migrations.runner import run_pending_migrations


@pytest.fixture
def conn(project_dir, monkeypatch):
    monkeypatch.chdir(project_dir)
    connection = synlynk._get_db()
    yield connection
    connection.close()


def insert_job(conn, purpose):
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at, purpose) "
        "VALUES (?, 'codex', 'test', 'done', '2026-01-01', ?)",
        (str(purpose), purpose),
    )


def test_fresh_db_accepts_shadow_review(conn):
    insert_job(conn, "shadow_review")
    assert conn.execute("SELECT purpose FROM daemon_jobs").fetchone()[0] == "shadow_review"


def test_fresh_db_rejects_unknown_purpose(conn):
    with pytest.raises(sqlite3.IntegrityError):
        insert_job(conn, "bogus")


@pytest.mark.parametrize("purpose", [None, "implementation", "review", "other"])
def test_fresh_db_accepts_existing_purposes(conn, purpose):
    insert_job(conn, purpose)
    assert conn.execute("SELECT purpose FROM daemon_jobs").fetchone()[0] == purpose


def test_legacy_plain_text_purpose_accepts_shadow_review_and_migrates(conn):
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='daemon_jobs'"
    ).fetchone()[0]
    start = sql.index("purpose TEXT CHECK")
    end = sql.index(",\n", start)
    sql = sql[:start] + "purpose TEXT" + sql[end:]
    conn.execute("DROP TABLE daemon_jobs")
    conn.execute(sql)
    insert_job(conn, "shadow_review")
    conn.commit()
    conn.execute("PRAGMA user_version = 43")
    run_pending_migrations(conn)
    assert conn.execute("SELECT purpose FROM daemon_jobs").fetchone()[0] == "shadow_review"
