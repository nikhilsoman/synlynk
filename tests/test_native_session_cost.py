import sqlite3

from synlynk import native_capture as nc


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute(
        "CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, session_id TEXT, model TEXT, "
        "input_tokens INT, output_tokens INT, cache_read_tokens INT, total_cost_usd REAL, estimate_basis TEXT)"
    )
    return c


def _row(c, cost, basis, model="m1"):
    c.execute(
        "INSERT INTO cost_entries (cost_source, session_id, model, input_tokens, output_tokens, "
        "cache_read_tokens, total_cost_usd, estimate_basis) "
        "VALUES ('transcript_derived', 's1', ?, 10, 20, 70, ?, ?)",
        (model, cost, basis),
    )


def test_priced_line():
    c = _conn()
    _row(c, 1.5, "transcript_priced")
    _row(c, 0.25, "transcript_priced")
    assert nc.session_cost_line(c, "s1") == "session cost so far: $1.75 API-equivalent (200 tokens)"


def test_unpriced_names_the_model():
    c = _conn()
    _row(c, 1.0, "transcript_priced")
    _row(c, None, "unpriced", model="claude-future-9")
    assert nc.session_cost_line(c, "s1") == "session cost so far: unpriced: claude-future-9"


def test_unknown_session_returns_none():
    assert nc.session_cost_line(_conn(), "nope") is None
