import sqlite3

from synlynk.migrations.m0043_terminal_outbox import MIGRATION


def test_terminal_outbox_migration_replays_existing_merged_pr_decision():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY,
            harness TEXT,
            role TEXT,
            process_state TEXT
        );
        CREATE TABLE job_effect_contract (
            contract_id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL,
            kind TEXT NOT NULL, target TEXT, expect TEXT NOT NULL,
            local_change_policy TEXT NOT NULL, receipt_policy TEXT NOT NULL,
            verification_deadline_at TEXT, contract_version INTEGER NOT NULL,
            started_at TEXT, expected_actor TEXT,
            required_predicates_json TEXT NOT NULL
        );
        CREATE TABLE job_terminal_decision (
            job_id TEXT NOT NULL, status TEXT NOT NULL, exit_code INTEGER,
            verification_state TEXT NOT NULL, effect_state TEXT NOT NULL,
            primary_evidence_id TEXT, evidence_snapshot_json TEXT NOT NULL,
            decision_reason TEXT NOT NULL, decided_at TEXT NOT NULL,
            decided_by TEXT NOT NULL, revision INTEGER NOT NULL,
            contract_version INTEGER NOT NULL, follow_up TEXT NOT NULL,
            PRIMARY KEY (job_id, revision)
        );
        INSERT INTO daemon_jobs VALUES ('job-merged-pr', 'codex', 'qa', 'stopped_verified');
        INSERT INTO job_terminal_decision VALUES
            ('job-merged-pr', 'completed', 0, 'verified', 'verified',
             'e-merge', '["e-merge"]', 'contract_effect_verified',
             '2026-11-30T10:00:00+00:00', 'job_truth.v1', 1, 1, 'none');
        """
    )

    MIGRATION.up(conn)

    outbox = conn.execute(
        "SELECT job_id, decision_revision, schema_version, payload_json "
        "FROM job_terminal_outbox"
    ).fetchone()
    assert outbox[:3] == ("job-merged-pr", 1, "job-terminal-decision.v1")
    assert '"harness":"codex"' in outbox[3]

    MIGRATION.up(conn)
    assert conn.execute("SELECT COUNT(*) FROM job_terminal_outbox").fetchone()[0] == 1
