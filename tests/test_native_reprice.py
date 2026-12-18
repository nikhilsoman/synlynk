import json
import sqlite3

from synlynk import cli
from synlynk import native_backfill as nb


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute(
        "CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, model TEXT, input_tokens INT, output_tokens INT, "
        "cache_read_tokens INT, total_cost_usd REAL, api_equivalent_usd REAL, estimate_basis TEXT, turn_usage_json TEXT)"
    )
    return c


def _row(c, model, basis="unpriced", cc=0, cost_source="transcript_derived"):
    c.execute(
        "INSERT INTO cost_entries (cost_source, model, input_tokens, output_tokens, cache_read_tokens, estimate_basis, turn_usage_json) "
        "VALUES (?, ?, 1000000, 1000000, 1000000, ?, ?)",
        (cost_source, model, basis, json.dumps({"cache_creation_total": cc})),
    )


def test_plan_selects_only_unpriced_known_models():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001")
    _row(c, "claude-not-a-real-model")
    _row(c, "claude-haiku-4-5-20251001", basis="transcript_priced")
    plan = nb.plan_reprice(c)
    assert [p.model for p in plan.changes] == ["claude-haiku-4-5-20251001"]
    assert [p.model for p in plan.skipped] == ["claude-not-a-real-model"]


def test_apply_prices_and_is_idempotent():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001", cc=1_000_000)
    first = nb.apply_reprice(c)
    assert len(first.changes) == 1
    cost, api, basis = c.execute("SELECT total_cost_usd, api_equivalent_usd, estimate_basis FROM cost_entries").fetchone()
    assert cost > 0 and cost == api and basis == "transcript_priced"
    assert nb.apply_reprice(c).changes == []


def test_dispatched_rows_are_never_touched():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001", basis="unpriced_dispatch", cost_source="estimated_token_rate")
    plan = nb.apply_reprice(c)
    assert plan.changes == []
    assert plan.skipped == []
    assert c.execute("SELECT total_cost_usd, estimate_basis FROM cost_entries").fetchone() == (None, "unpriced_dispatch")


def test_reprice_treats_non_object_turn_usage_as_empty():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001")
    c.execute("UPDATE cost_entries SET turn_usage_json='null'")
    plan = nb.apply_reprice(c)
    assert len(plan.changes) == 1
    assert plan.skipped == []
    assert c.execute("SELECT total_cost_usd, estimate_basis FROM cost_entries").fetchone()[0] > 0


def test_dry_run_writes_nothing():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001")
    nb.plan_reprice(c)
    assert c.execute("SELECT total_cost_usd FROM cost_entries").fetchone()[0] is None


def test_cli_reprice_dry_run_and_apply(monkeypatch, capsys):
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001")
    _row(c, "claude-not-a-real-model")
    monkeypatch.setattr("synlynk._get_db", lambda: c)
    assert cli.main(["cost", "reprice", "--dry-run"]) == 0
    assert "Would reprice 1 rows" in capsys.readouterr().out
    assert c.execute("SELECT total_cost_usd FROM cost_entries WHERE id=1").fetchone()[0] is None
    assert cli.main(["cost", "reprice"]) == 0
    output = capsys.readouterr().out
    assert "Repriced 1 rows" in output and "skipped row 2: claude-not-a-real-model" in output
    assert c.execute("SELECT estimate_basis FROM cost_entries WHERE id=1").fetchone()[0] == "transcript_priced"
