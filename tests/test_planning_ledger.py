import sqlite3

import pytest

from synlynk.planning.ledger import append_entry, verify_chain
from tests.planning_helpers import make_db


def test_chain_links_each_entry_to_previous_hash():
    conn = make_db()
    first = append_entry(conn, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    second = append_entry(conn, plan_id="p1", event="approved", payload={"by": "o"}, actor="pm")
    assert second["prev_hash"] == first["entry_hash"]
    assert verify_chain(conn, "p1") is True


def test_update_and_delete_are_rejected_by_trigger():
    conn = make_db()
    append_entry(conn, plan_id="p1", event="sealed", payload={}, actor="pm")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE plan_ledger SET actor='x'")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM plan_ledger")


def test_tampering_by_a_writer_who_drops_the_trigger_is_detected():
    conn = make_db()
    append_entry(conn, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    conn.execute("DROP TRIGGER plan_ledger_no_update")
    conn.execute("DROP TRIGGER plan_ledger_no_delete")
    conn.execute("UPDATE plan_ledger SET payload_json='{\"rev\": 2}'")
    assert verify_chain(conn, "p1") is False


def test_migration_is_idempotent_and_registered():
    from synlynk.migrations.m0057_planning import MIGRATION
    from synlynk.migrations.runner import MIGRATIONS

    assert any(m.version == 57 for m in MIGRATIONS)
    MIGRATION.up(make_db())
