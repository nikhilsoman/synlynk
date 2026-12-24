import sqlite3
from contextlib import closing

import pytest

from synlynk import flow_control


def test_record_event_in_leaves_event_in_callers_transaction():
    with closing(sqlite3.connect(":memory:")) as conn:
        flow_control.record_event_in(conn, "roadmap", "drop", {"z": 2, "a": 1})

        query = "SELECT item, kind, detail FROM flow_control_events"
        assert conn.execute(query).fetchall() == [
            ("roadmap", "drop", '{"a": 1, "z": 2}'),
        ]
        conn.rollback()
        assert conn.execute(query).fetchall() == []


def test_record_event_in_raises_on_closed_connection():
    conn = sqlite3.connect(":memory:")
    conn.close()

    with pytest.raises(sqlite3.ProgrammingError):
        flow_control.record_event_in(conn, "roadmap", "drop", {"a": 1})
