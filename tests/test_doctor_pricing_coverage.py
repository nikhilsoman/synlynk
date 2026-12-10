import sqlite3
from synlynk import doctor


def _conn(models):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE cost_entries (model TEXT, estimate_basis TEXT)")
    conn.execute("CREATE VIEW cost_entries_effective AS SELECT * FROM cost_entries")
    conn.executemany("INSERT INTO cost_entries VALUES (?, ?)", [(m, "unpriced") for m in models])
    return conn


def test_fails_and_names_the_unpriced_model():
    check = doctor._hc_pricing_coverage(_conn(["claude-future-9"]))
    assert check.status == "fail" and "claude-future-9" in check.message


def test_ok_when_all_models_priced():
    assert doctor._hc_pricing_coverage(_conn([])).status == "ok"
