import sqlite3

import pytest

from synlynk import cost_audit
from synlynk.db_schema import _DB_SCHEMA


@pytest.fixture
def ledger(tmp_path):
    conn = sqlite3.connect(tmp_path / "ledger.db")
    conn.executescript(_DB_SCHEMA)
    conn.executescript("""
        CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, job_id TEXT, harness TEXT,
          model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER,
          total_cost_usd REAL, cost_source TEXT);
        CREATE VIEW cost_entries_effective AS SELECT * FROM cost_entries;
        INSERT INTO model_families (family_id, provider) VALUES ('muse-spark', 'meta');
    """)
    yield conn
    conn.close()


def test_family_repair_matches_harness_and_registered_family(ledger):
    rows = [(1, 'wonder', 'muse', 'muse-spark', 'muse-wonder-1.0'),
            (2, 'ember', 'muse', 'muse-spark', 'muse-ember-1.1'),
            (3, 'spark', 'muse', 'muse-spark', 'muse-spark-1.3'),
            (4, 'other', 'other', 'muse-spark', 'muse-wonder-1.0'),
            (5, 'unknown', 'muse', 'unregistered', 'muse-wonder-1.0'),
            (6, 'correct', 'muse', 'muse-wonder-1.0', 'muse-wonder-1.0')]
    for ident, job, harness, model, resolved in rows:
        ledger.execute("INSERT INTO daemon_jobs (job_id, agent, harness, task, enqueued_at, resolved_model) VALUES (?, 'muse', 'muse', 'test', 'now', ?)", (job, resolved))
        ledger.execute("INSERT INTO cost_entries (id, job_id, harness, model) VALUES (?, ?, ?, ?)", (ident, job, harness, model))
    assert cost_audit.repair_cost_entry_family_models(ledger)['matched'] == 3
    assert ledger.execute('SELECT model FROM cost_entries WHERE id=1').fetchone()[0] == 'muse-spark'
    assert cost_audit.repair_cost_entry_family_models(ledger, dry_run=False)['updated'] == 3
    assert [r[0] for r in ledger.execute('SELECT model FROM cost_entries ORDER BY id')] == [
        'muse-wonder-1.0', 'muse-ember-1.1', 'muse-spark-1.3',
        'muse-spark', 'unregistered', 'muse-wonder-1.0']
    assert cost_audit.repair_cost_entry_family_models(ledger, dry_run=False)['updated'] == 0


def test_recompute_uses_cached_tokens_and_is_dry_run_and_idempotent(ledger):
    ledger.executemany("INSERT INTO cost_entries VALUES (?, ?, 'muse', ?, 1000000, 1000000, 1000000, 1.0, ?)", [
        (1, 'wonder', 'muse-wonder-1.0', 'estimated_token_rate'),
        (2, 'ember', 'muse-ember-1.1', 'estimated_token_rate'),
        (3, 'actual', 'muse-wonder-1.0', 'actual')])
    result = cost_audit.recompute_estimated_cost_entries(ledger)
    assert result['matched'] == 2
    assert result['total_before'] == pytest.approx(2.0)
    assert result['total_after'] == pytest.approx(24.2 + 0.422)
    assert ledger.execute('SELECT total_cost_usd FROM cost_entries WHERE id=1').fetchone()[0] == 1.0
    assert cost_audit.recompute_estimated_cost_entries(ledger, dry_run=False)['updated'] == 2
    assert ledger.execute('SELECT total_cost_usd FROM cost_entries WHERE id=2').fetchone()[0] == pytest.approx(0.422)
    assert cost_audit.recompute_estimated_cost_entries(ledger, dry_run=False)['updated'] == 0


def test_combined_preview_prices_relabelled_model_without_writing(ledger, monkeypatch):
    import synlynk

    ledger.execute("INSERT INTO daemon_jobs (job_id, agent, harness, task, enqueued_at, resolved_model) VALUES ('job', 'muse', 'muse', 'test', 'now', 'muse-wonder-1.0')")
    ledger.execute("INSERT INTO cost_entries VALUES (1, 'job', 'muse', 'muse-spark', 1000000, 0, 0, 1.0, 'estimated_token_rate')")
    ledger.commit()
    path = ledger.execute('PRAGMA database_list').fetchone()[2]
    monkeypatch.setattr(synlynk, '_get_db', lambda: sqlite3.connect(path))
    result = cost_audit.cmd_cost_audit_repair_muse()
    assert result['models']['matched'] == 1
    assert result['costs']['total_after'] == pytest.approx(4.0)
    assert ledger.execute('SELECT model, total_cost_usd FROM cost_entries').fetchone() == ('muse-spark', 1.0)
    result = cost_audit.cmd_cost_audit_repair_muse(apply=True)
    assert result['costs']['updated'] == 1
    assert ledger.execute('SELECT model, total_cost_usd FROM cost_entries').fetchone() == ('muse-wonder-1.0', 4.0)
