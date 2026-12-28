---
status: implemented
---

# PM Session Cost Pricing, Attribution and Visibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. In this repo, implementation tasks are dispatched with `synlynk dispatch` (see CLAUDE.md). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Price all interactive-session cost rows, attribute them to PRs and stories, and expose the running session cost.

**Architecture:** A tracked per-MTok rate table (`synlynk/model_rates.json`) becomes the single source of rates. `pricing.price_usd` reads it directly; the legacy per-1K loader `costs._load_model_rates()` is derived from it so all existing consumers keep working and inherit the corrected `cache_read` rates. A `cost reprice` command fixes historical rows. Attribution copies existing `session_pr_links` onto `cost_entries`.

**Tech Stack:** Python 3 stdlib, sqlite3, pytest (`pytest -q`, never `-v`).

**Spec:** `docs/superpowers/specs/2026-12-05-pm-session-cost-pricing-design.md` (gh:#5737).

## Dependency table

| Task | Phase | Needs | Files touched |
|---|---|---|---|
| T1 rate table + `price_usd` | 1 | none | `synlynk/model_rates.json` (new), `synlynk/pricing.py`, `pyproject.toml`, `tests/test_pricing.py` |
| T2 legacy bridge + doctor check | 1 | T1 | `synlynk/costs.py`, `synlynk/doctor.py`, `tests/test_costs_rate_bridge.py` (new), `tests/test_doctor_pricing_coverage.py` (new) |
| T3 `cost reprice` | 2 | T1 | `synlynk/native_backfill.py`, `synlynk/cli.py`, `tests/test_native_reprice.py` (new) |
| T4 attribution | 3 | none (T3 not required) | `synlynk/native_capture.py`, `tests/test_native_attribution.py` (new) |
| T5 session cost line | 4 | T1 | `synlynk/native_capture.py`, `synlynk/cli.py`, `tests/test_native_session_cost.py` (new) |

T1 then T2 are sequential (same release gate: phase 1 PR). T3, T4, T5 are independent of each other once T1 merges, but T4 and T5 both touch `native_capture.py` and `cli.py`, so they must not run in the same rank. Critical path: T1 → T2 → T3 (run against real DB) → T4 → T5.

## File structure

- `synlynk/model_rates.json` — tracked rate table, unit `usd_per_mtok`.
- `synlynk/pricing.py` — loads the table and the optional override; prices a row.
- `synlynk/costs.py` — keeps the legacy per-1K shape, now derived from the table.
- `synlynk/native_backfill.py` — gains `plan_reprice` / `apply_reprice`.
- `synlynk/native_capture.py` — gains `attribute_session`, `session_cost_line`.

---

### Task 1: Tracked per-MTok rate table and `price_usd`

**Files:**
- Create: `synlynk/model_rates.json`
- Modify: `synlynk/pricing.py`, `pyproject.toml` (package-data list, add `"model_rates.json"`)
- Test: `tests/test_pricing.py`

- [ ] **Step 1: Source the rates.** From Anthropic's published pricing page, and the OpenAI, Google and xAI pages for the non-Anthropic models already in `costs._HARDCODED_FALLBACK_RATES`, collect USD per million tokens for `input`, `output`, `cache_read`, `cache_write` for every model present in `cost_entries`. Get the list with:

```bash
sqlite3 -readonly ~/.synlynk/workspaces/synlynk/state.db "select model, count(*) from cost_entries where model is not null group by 1 order by 2 desc;"
```

Do not type rates from memory. Record `source` (URL) and `effective_date` for each. If a model has no published rate (e.g. an internal alias), leave it out; it will surface through the doctor check in T2.

- [ ] **Step 2: Create `synlynk/model_rates.json`** with this exact shape (one entry shown; add every model from step 1):

```json
{
  "schema": 1,
  "unit": "usd_per_mtok",
  "models": {
    "claude-haiku-4-5-20251001": {
      "input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write": 1.25,
      "source": "https://www.anthropic.com/pricing", "effective_date": "2026-12-05"
    }
  }
}
```

- [ ] **Step 3: Write failing tests** (append to `tests/test_pricing.py`):

```python
import json
from pathlib import Path

from synlynk import pricing

ANTHROPIC_FOUR = ["claude-haiku-4-5-20251001", "claude-sonnet-5", "claude-sonnet-5-5", "claude-opus-5"]


def _table():
    return json.loads((Path(pricing.__file__).parent / "model_rates.json").read_text())


def test_table_unit_is_per_mtok():
    assert _table()["unit"] == "usd_per_mtok"


def test_every_unpriced_model_from_cost_entries_is_in_the_table():
    models = _table()["models"]
    for m in ANTHROPIC_FOUR:
        assert m in models, m


def test_rate_ordering_is_sane_for_every_model():
    for name, r in _table()["models"].items():
        assert 0 < r["cache_read"] < r["input"] < r["output"], name
        assert r["cache_write"] >= r["input"], name
        assert r["source"] and r["effective_date"], name


def test_price_pins_one_per_token_class():
    # a unit error (per-1K vs per-MTok) in any class fails exactly one of these
    r = _table()["models"]["claude-haiku-4-5-20251001"]
    assert abs(pricing.price_usd("claude-haiku-4-5-20251001", 1_000_000, 0, 0, 0) - r["input"]) < 1e-9
    assert abs(pricing.price_usd("claude-haiku-4-5-20251001", 0, 1_000_000, 0, 0) - r["output"]) < 1e-9
    assert abs(pricing.price_usd("claude-haiku-4-5-20251001", 0, 0, 1_000_000, 0) - r["cache_read"]) < 1e-9
    assert abs(pricing.price_usd("claude-haiku-4-5-20251001", 0, 0, 0, 1_000_000) - r["cache_write"]) < 1e-9


def test_override_merges_over_tracked_without_dropping_others(tmp_path, monkeypatch):
    ov = tmp_path / "ov.json"
    ov.write_text(json.dumps({"unit": "usd_per_mtok", "models": {"claude-opus-5": {"input": 1.0, "output": 2.0, "cache_read": 0.1, "cache_write": 1.0}}}))
    monkeypatch.setattr(pricing, "_override_path", lambda: ov)
    table = pricing.load_rate_table()
    assert table["models"]["claude-opus-5"]["output"] == 2.0
    assert "claude-sonnet-5" in table["models"]


def test_legacy_per_1k_override_is_ignored(tmp_path, monkeypatch, capsys):
    ov = tmp_path / "ov.json"
    ov.write_text(json.dumps({"unit": "usd_per_1k_tokens", "models": {"claude-opus-5": {"input": 9, "output": 9, "cache_read": 9}}}))
    monkeypatch.setattr(pricing, "_override_path", lambda: ov)
    table = pricing.load_rate_table()
    assert table["models"]["claude-opus-5"]["input"] != 9
    assert "usd_per_mtok" in capsys.readouterr().err
```

Also rewrite the three existing tests in this file to patch `pricing.load_rate_table` (returning `{"models": {...}}` in per-MTok units, e.g. `input 3.0, output 15.0, cache_read 0.3`) and update their expected values to per-MTok math: `tokens * rate / 1_000_000`.

- [ ] **Step 4: Run to verify failure**

Run: `pytest -q tests/test_pricing.py`
Expected: FAIL (`load_rate_table` / `_override_path` missing).

- [ ] **Step 5: Implement `synlynk/pricing.py`:**

```python
"""Per-model pricing. Rates are USD per million tokens. Unknown models are never priced at another model's rate."""
import json
import sys
from pathlib import Path
from typing import Optional

CACHE_WRITE_INPUT_MULTIPLIER = 1.25  # only for entries that omit cache_write
EXPECTED_UNIT = "usd_per_mtok"
_TRACKED = Path(__file__).with_name("model_rates.json")


def _override_path() -> Path:
    from synlynk.costs import _repo_root_path  # added in T2; resolves the repo root, not the CWD

    return _repo_root_path() / ".synlynk" / "model_rates.json"


def _read(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def load_rate_table() -> dict:
    table = _read(_TRACKED)
    if not table or table.get("unit") != EXPECTED_UNIT:
        raise RuntimeError(f"tracked rate table {_TRACKED} missing or not {EXPECTED_UNIT}")
    models = dict(table["models"])
    ov_path = _override_path()
    if ov_path.exists():
        ov = _read(ov_path)
        if ov and ov.get("unit") == EXPECTED_UNIT:
            models.update(ov.get("models", {}))
        else:
            print(f"WARNING: {ov_path} ignored: unit must be {EXPECTED_UNIT}", file=sys.stderr)
    return {**table, "models": models}


def price_usd(model, input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens) -> Optional[float]:
    rate = load_rate_table()["models"].get(model)
    if not rate:
        return None
    cache_write = rate.get("cache_write", rate["input"] * CACHE_WRITE_INPUT_MULTIPLIER)
    return (
        input_tokens * rate["input"]
        + output_tokens * rate["output"]
        + cache_read_tokens * rate.get("cache_read", 0.0)
        + cache_creation_tokens * cache_write
    ) / 1_000_000
```

`_repo_root_path` does not exist yet; define it in `synlynk/costs.py` now as the minimal piece T2 needs:

```python
def _repo_root_path():
    from pathlib import Path
    import subprocess
    try:
        out = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=5, check=True).stdout.strip()
        return Path(out).resolve().parent
    except (OSError, subprocess.SubprocessError):
        return Path.cwd()
```

(`--git-common-dir` returns the main checkout's `.git` from any worktree, so the override resolves to the same file everywhere.)

- [ ] **Step 6: Package the table.** Add `"model_rates.json",` to the `[tool.setuptools.package-data]` `synlynk = [...]` list in `pyproject.toml`.

- [ ] **Step 7: Run tests**

Run: `pytest -q tests/test_pricing.py tests/test_native_capture_ledger.py`
Expected: PASS. (`test_native_capture_ledger.py` exercises `_row_cost`; fix any expectation that encoded the old per-1K math.)

- [ ] **Step 8: Mutant check.** Temporarily change `/ 1_000_000` to `/ 1000` in `price_usd`; confirm `test_price_pins_one_per_token_class` fails; revert.

- [ ] **Step 9: Commit**

```bash
git add synlynk/model_rates.json synlynk/pricing.py synlynk/costs.py pyproject.toml tests/test_pricing.py
git commit -m "feat(pricing): tracked per-MTok rate table and corrected price_usd (gh:#5737)"
```

---

### Task 2: Legacy bridge, unit-corrected consumers, and doctor coverage check

**Files:**
- Modify: `synlynk/costs.py` (`_load_model_rates`, `_HARDCODED_FALLBACK_RATES`), `synlynk/doctor.py`
- Test: `tests/test_costs_rate_bridge.py` (new), `tests/test_doctor_pricing_coverage.py` (new)

- [ ] **Step 1: Write failing bridge tests** (`tests/test_costs_rate_bridge.py`):

```python
from synlynk import costs, pricing


def test_legacy_loader_is_derived_from_tracked_table_per_1k():
    legacy = costs._load_model_rates()
    table = pricing.load_rate_table()
    assert legacy["unit"] == "usd_per_1k_tokens"
    for model, r in table["models"].items():
        assert abs(legacy["models"][model]["input"] - r["input"] / 1000) < 1e-12
        assert abs(legacy["models"][model]["cache_read"] - r["cache_read"] / 1000) < 1e-12


def test_cache_read_is_no_longer_1000x_low():
    # claude-sonnet-4-6 cache_read was 3e-07 per 1K ($0.0003/MTok); real is $0.30/MTok = 3e-04 per 1K
    assert costs._load_model_rates()["models"]["claude-sonnet-4-6"]["cache_read"] > 1e-4


def test_legacy_keys_preserved():
    legacy = costs._load_model_rates()
    for key in ("default", "billing_mode", "rates_updated_at", "models", "unit"):
        assert key in legacy
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_costs_rate_bridge.py`
Expected: FAIL (legacy loader still reads the old file).

- [ ] **Step 3: Implement.** Replace the body of `costs._load_model_rates()` with a derivation, and delete the hardcoded per-model dict (keep `_DEFAULT_MODEL_RATE` and `billing_mode`):

```python
def _load_model_rates() -> dict:
    """Legacy per-1K view of the tracked per-MTok table (single source of rates)."""
    from synlynk import pricing

    table = pricing.load_rate_table()
    models = {}
    for name, r in table["models"].items():
        models[name] = {
            "input": r["input"] / 1000.0,
            "output": r["output"] / 1000.0,
            "cache_read": r.get("cache_read", 0.0) / 1000.0,
        }
        if "cache_write" in r:
            models[name]["cache_write"] = r["cache_write"] / 1000.0
    dates = [r["effective_date"] for r in table["models"].values() if r.get("effective_date")]
    return {
        "rates_updated_at": max(dates) if dates else None,
        "unit": _EXPECTED_RATE_UNIT,
        "models": models,
        "default": _DEFAULT_MODEL_RATE,
        "billing_mode": {"default": "subscription", "local": "actual"},
    }
```

Keep `_HARDCODED_FALLBACK_RATES` as an alias to a minimal dict `{"rates_updated_at": None, "unit": _EXPECTED_RATE_UNIT, "models": {}, "default": _DEFAULT_MODEL_RATE, "billing_mode": {...}}` because `capability_sweep.py` imports the name. Fix `_DEFAULT_MODEL_RATE["cache_read"]` from `0.0000003` to `0.0003` (per 1K).

- [ ] **Step 4: Run the full rate-consuming suites**

Run: `pytest -q tests/test_costs_muse_rate.py tests/test_cost_ledger.py tests/test_cost_audit*.py tests/test_ecosystem_status.py tests/test_synlynk.py -x`
Expected: PASS after updating any assertion that encoded the old (wrong) `cache_read`. Each changed expectation must be justified in the commit message as "unit correction".

- [ ] **Step 5: Write failing doctor test** (`tests/test_doctor_pricing_coverage.py`):

```python
import sqlite3

from synlynk import doctor


def _conn(models):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE cost_entries (model TEXT, estimate_basis TEXT)")
    c.executemany("INSERT INTO cost_entries VALUES (?, ?)", [(m, "unpriced") for m in models])
    return c


def test_fails_and_names_the_unpriced_model():
    hc = doctor._hc_pricing_coverage(_conn(["claude-future-9"]))
    assert hc.status == "fail" and "claude-future-9" in hc.message


def test_ok_when_all_models_priced():
    c = _conn([])
    assert doctor._hc_pricing_coverage(c).status == "ok"
```

- [ ] **Step 6: Implement `_hc_pricing_coverage(conn=None)` in `synlynk/doctor.py`:**

```python
def _hc_pricing_coverage(conn=None) -> HealthCheck:
    """Fail when any cost row's model has no rate: unpriced rows must never be silent."""
    from synlynk import pricing

    if conn is None:
        from synlynk import _get_db
        conn = _get_db()
    rows = conn.execute(
        "SELECT model, COUNT(*) FROM cost_entries WHERE estimate_basis LIKE 'unpriced%' AND model IS NOT NULL GROUP BY model"
    ).fetchall()
    known = pricing.load_rate_table()["models"]
    missing = [(m, n) for m, n in rows if m not in known]
    if missing:
        names = ", ".join(f"{m} ({n} rows)" for m, n in missing)
        return HealthCheck("pricing_coverage", "fail", f"No rate for: {names}",
                           fix="Add the model to synlynk/model_rates.json, then run: synlynk cost reprice")
    return HealthCheck("pricing_coverage", "ok", "all cost rows have a known model rate")
```

Register it in the check list next to `_hc_native_capture` (around `synlynk/doctor.py:1820`).

- [ ] **Step 7: Run tests**

Run: `pytest -q tests/test_doctor_pricing_coverage.py tests/test_doctor_native_capture.py tests/test_costs_rate_bridge.py`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add synlynk/costs.py synlynk/doctor.py tests
git commit -m "fix(costs): derive legacy rates from tracked table; correct cache_read unit; doctor pricing_coverage (gh:#5737)"
```

---

### Task 3: `synlynk cost reprice`

**Files:**
- Modify: `synlynk/native_backfill.py`, `synlynk/cli.py` (new `cost reprice` subparser near `cost_sub.add_parser("capture-session", ...)` at `synlynk/cli.py:1889`, handler beside the `capture-session` branch at `synlynk/cli.py:3643`)
- Test: `tests/test_native_reprice.py` (new)

- [ ] **Step 1: Write failing tests:**

```python
import json
import sqlite3

from synlynk import native_backfill as nb


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute(
        "CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, model TEXT, input_tokens INT, output_tokens INT, "
        "cache_read_tokens INT, total_cost_usd REAL, api_equivalent_usd REAL, estimate_basis TEXT, turn_usage_json TEXT)"
    )
    return c


def _row(c, model, basis="unpriced", cc=0):
    c.execute(
        "INSERT INTO cost_entries (cost_source, model, input_tokens, output_tokens, cache_read_tokens, estimate_basis, turn_usage_json) "
        "VALUES ('transcript_derived', ?, 1000000, 1000000, 1000000, ?, ?)", (model, basis, json.dumps({"cache_creation_total": cc})))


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
    second = nb.apply_reprice(c)
    assert second.changes == []


def test_dry_run_writes_nothing():
    c = _conn()
    _row(c, "claude-haiku-4-5-20251001")
    nb.plan_reprice(c)
    assert c.execute("SELECT total_cost_usd FROM cost_entries").fetchone()[0] is None
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_native_reprice.py`
Expected: FAIL (`plan_reprice` missing).

- [ ] **Step 3: Implement in `synlynk/native_backfill.py`:**

```python
import json
from dataclasses import dataclass, field

from synlynk import pricing


@dataclass
class RepriceChange:
    row_id: int
    model: str
    new_cost: float


@dataclass
class RepricePlan:
    changes: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # rows whose model still has no rate


@dataclass
class Skipped:
    row_id: int
    model: str


def plan_reprice(conn) -> RepricePlan:
    plan = RepricePlan()
    rows = conn.execute(
        "SELECT id, model, COALESCE(input_tokens,0), COALESCE(output_tokens,0), COALESCE(cache_read_tokens,0), turn_usage_json "
        "FROM cost_entries WHERE cost_source='transcript_derived' AND estimate_basis LIKE 'unpriced%' ORDER BY id").fetchall()
    for rid, model, inp, out, cr, blob in rows:
        cc = json.loads(blob or "{}").get("cache_creation_total", 0)
        cost = pricing.price_usd(model, inp, out, cr, cc)
        if cost is None:
            plan.skipped.append(Skipped(rid, model))
        else:
            plan.changes.append(RepriceChange(rid, model, cost))
    return plan


def apply_reprice(conn) -> RepricePlan:
    plan = plan_reprice(conn)
    with conn:
        for c in plan.changes:
            conn.execute(
                "UPDATE cost_entries SET total_cost_usd=?, api_equivalent_usd=?, estimate_basis='transcript_priced' WHERE id=?",
                (c.new_cost, c.new_cost, c.row_id))
    return plan
```

- [ ] **Step 4: Wire the CLI.** Subparser `reprice` with `--dry-run`; handler:

```python
elif args.cost_action == "reprice":
    from synlynk import _get_db
    import synlynk.native_backfill as nb
    conn = _get_db()
    plan = nb.plan_reprice(conn) if args.dry_run else nb.apply_reprice(conn)
    total = sum(c.new_cost for c in plan.changes)
    verb = "Would reprice" if args.dry_run else "Repriced"
    print(f"{verb} {len(plan.changes)} rows (${total:,.2f} API-equivalent); {len(plan.skipped)} skipped (no rate)")
    for s in plan.skipped[:10]:
        print(f"  skipped row {s.row_id}: {s.model}")
    return 0
```

It writes `state.db` only. It must not call any `cost log` path (those regenerate `costs.md`).

- [ ] **Step 5: Run tests, then a mutant check** (drop the `estimate_basis` update; `test_apply_prices_and_is_idempotent` must fail).

Run: `pytest -q tests/test_native_reprice.py tests/test_native_backfill.py tests/test_native_capture_cli.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add synlynk/native_backfill.py synlynk/cli.py tests/test_native_reprice.py
git commit -m "feat(cost): synlynk cost reprice backfill for unpriced transcript rows (gh:#5737)"
```

- [ ] **Step 7 (PM, not the implementer): after T1, T2 and T3 merge, run `synlynk cost reprice --dry-run`, review the count and total, then run it for real against `~/.synlynk/workspaces/synlynk/state.db` and record before/after in the PR.**

---

### Task 4: Attribute sessions to PRs and stories

**Files:**
- Modify: `synlynk/native_capture.py` (new `_upsert_link`, `attribute_session`, `attribute_pending`; replace the three `INSERT OR IGNORE INTO session_pr_links` writers (two in `capture`, one in `link_session`) with `_upsert_link`; call `attribute_session` at the end of `capture` when `complete`; call `attribute_pending` from `sweep`, outside the finalised-session skip)
- Test: `tests/test_native_attribution.py` (new)

- [ ] **Step 1: Write failing tests:**

```python
import json
import sqlite3

from synlynk import native_capture as nc


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, session_id TEXT, pr_number INT, story_id TEXT, "
              "job_id TEXT, turn_usage_json TEXT)")
    c.execute("CREATE TABLE session_pr_links (session_id TEXT, pr_number INT, role TEXT, first_seen_ts TEXT, source TEXT, "
              "UNIQUE(session_id, pr_number, role))")
    return c


def _derived(c, sid="s1"):
    c.execute("INSERT INTO cost_entries (cost_source, session_id, turn_usage_json) VALUES ('transcript_derived', ?, '{}')", (sid,))


def _link(c, pr, source, sid="s1", role="implementer"):
    c.execute("INSERT INTO session_pr_links VALUES (?, ?, ?, 't', ?)", (sid, pr, role, source))


def test_manual_beats_pr_link_beats_tool_use():
    c = _conn(); _derived(c)
    _link(c, 10, "tool-use"); _link(c, 11, "pr-link"); _link(c, 12, "manual")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 12


def test_tool_use_only_is_heuristic():
    c = _conn(); _derived(c); _link(c, 10, "tool-use")
    nc.attribute_session(c, "s1")
    blob = json.loads(c.execute("SELECT turn_usage_json FROM cost_entries").fetchone()[0])
    assert blob["link_confidence"] == "heuristic"


def test_no_links_leaves_row_unattributed():
    c = _conn(); _derived(c)
    assert nc.attribute_session(c, "s1") is None
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] is None


def test_existing_pr_number_is_never_overwritten():
    c = _conn(); _derived(c)
    c.execute("UPDATE cost_entries SET pr_number=99")
    _link(c, 10, "manual")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 99


def test_story_inherited_from_dispatched_row_on_same_pr():
    c = _conn(); _derived(c); _link(c, 10, "manual")
    c.execute("INSERT INTO cost_entries (cost_source, session_id, pr_number, story_id, job_id) VALUES ('dispatch', 'x', 10, 'story-abc', 'job-1')")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT story_id FROM cost_entries WHERE cost_source='transcript_derived'").fetchone()[0] == "story-abc"


def test_manual_link_upgrades_existing_tool_use_link_for_same_pr_and_role():
    c = _conn(); _derived(c)
    nc._upsert_link(c, "s1", 10, "implementer", "t", "tool-use")
    nc._upsert_link(c, "s1", 10, "implementer", "t", "manual")
    assert c.execute("SELECT source FROM session_pr_links").fetchone()[0] == "manual"
    nc._upsert_link(c, "s1", 10, "implementer", "t", "tool-use")  # never downgrades
    assert c.execute("SELECT source FROM session_pr_links").fetchone()[0] == "manual"


def test_attribute_pending_covers_already_final_sessions():
    c = _conn(); _derived(c, "s1"); _derived(c, "s2")
    _link(c, 10, "manual", sid="s1")           # s2 has no link
    assert nc.attribute_pending(c) == 1
    prs = dict(c.execute("SELECT session_id, pr_number FROM cost_entries").fetchall())
    assert prs == {"s1": 10, "s2": None}
    assert nc.attribute_pending(c) == 0         # idempotent


def test_most_links_wins_within_a_source_then_lowest_pr():
    c = _conn(); _derived(c)
    _link(c, 30, "tool-use", role="implementer"); _link(c, 30, "tool-use", role="reviewer"); _link(c, 20, "tool-use")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 30
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_native_attribution.py`
Expected: FAIL (`attribute_session` missing).

- [ ] **Step 3: Implement in `synlynk/native_capture.py`:**

```python
_SOURCE_RANK = {"manual": 0, "pr-link": 1, "tool-use": 2}


def _upsert_link(conn, session_id, pr_number, role, ts, source):
    """Insert a session->PR link; on conflict keep the higher-priority source. Never downgrades."""
    row = conn.execute("SELECT source FROM session_pr_links WHERE session_id=? AND pr_number=? AND role=?",
                       (session_id, pr_number, role)).fetchone()
    if row is None:
        conn.execute("INSERT INTO session_pr_links (session_id, pr_number, role, first_seen_ts, source) VALUES (?, ?, ?, ?, ?)",
                     (session_id, pr_number, role, ts, source))
    elif _SOURCE_RANK.get(source, 9) < _SOURCE_RANK.get(row[0], 9):
        conn.execute("UPDATE session_pr_links SET source=? WHERE session_id=? AND pr_number=? AND role=?",
                     (source, session_id, pr_number, role))


def attribute_pending(conn):
    """Attribute every session that still has unattributed transcript_derived rows. Returns sessions attributed."""
    sids = [r[0] for r in conn.execute(
        "SELECT DISTINCT session_id FROM cost_entries WHERE cost_source='transcript_derived' AND pr_number IS NULL AND session_id IS NOT NULL")]
    return sum(1 for sid in sids if attribute_session(conn, sid) is not None)


def attribute_session(conn, session_id):
    """Copy the session's best PR link onto its transcript_derived rows. Returns the PR number or None."""
    links = conn.execute(
        "SELECT pr_number, source, COUNT(*) FROM session_pr_links WHERE session_id=? GROUP BY pr_number, source",
        (session_id,)).fetchall()
    if not links:
        return None
    best_rank = min(_SOURCE_RANK.get(src, 9) for _, src, _ in links)
    cands = {}
    for pr, src, n in links:
        if _SOURCE_RANK.get(src, 9) == best_rank:
            cands[pr] = cands.get(pr, 0) + n
    pr = sorted(cands.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    confidence = "explicit" if best_rank < _SOURCE_RANK["tool-use"] else "heuristic"
    story = conn.execute(
        "SELECT story_id FROM cost_entries WHERE pr_number=? AND story_id IS NOT NULL AND cost_source!='transcript_derived' LIMIT 1",
        (pr,)).fetchone()
    with conn:
        rows = conn.execute(
            "SELECT id, turn_usage_json FROM cost_entries WHERE cost_source='transcript_derived' AND session_id=? AND pr_number IS NULL",
            (session_id,)).fetchall()
        for rid, blob in rows:
            data = json.loads(blob or "{}")
            data["link_confidence"] = confidence
            conn.execute("UPDATE cost_entries SET pr_number=?, story_id=COALESCE(story_id, ?), turn_usage_json=? WHERE id=?",
                         (pr, story[0] if story else None, json.dumps(data), rid))
    return pr
```

Replace the three `INSERT OR IGNORE INTO session_pr_links` statements (`capture` pr-link and tool-use loops, and `link_session`) with `_upsert_link(conn, session_id, pr, role, ts, source)` (role `'implementer'` for pr-link). Call `attribute_session(conn, session_id)` in `capture` right after `if complete and final:` block's commit (inside `if complete:`). Call `attribute_pending(conn)` once at the end of `sweep`, after the per-transcript loop and outside the finalised-and-unchanged `continue`, so already-final sessions are attributed. Wrap the call so an attribution failure is logged with `_log_error` and never fails capture.

- [ ] **Step 4: Run tests, then a mutant check** (remove the `pr_number IS NULL` guard; `test_existing_pr_number_is_never_overwritten` must fail).

Run: `pytest -q tests/test_native_attribution.py tests/test_native_capture_links.py tests/test_native_capture_sweep.py tests/test_native_capture_ledger.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/native_capture.py tests/test_native_attribution.py
git commit -m "feat(native-capture): attribute PM sessions to PRs and stories (gh:#5737)"
```

- [ ] **Step 6 (PM): run `synlynk cost capture-session --pending` once and check that `select count(*) from cost_entries where cost_source='transcript_derived' and pr_number is not null` is no longer 0.** `sweep` now calls `attribute_pending`, which covers already-final sessions; a count that stays 0 means no session has any link and is reported, not patched.

---

### Task 5: Session cost line and `synlynk cost session`

**Files:**
- Modify: `synlynk/native_capture.py` (new `session_cost_line`), `synlynk/cli.py`
- Test: `tests/test_native_session_cost.py` (new)

- [ ] **Step 1: Write failing tests:**

```python
import sqlite3

from synlynk import native_capture as nc


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, session_id TEXT, model TEXT, "
              "input_tokens INT, output_tokens INT, cache_read_tokens INT, total_cost_usd REAL, estimate_basis TEXT)")
    return c


def _row(c, cost, basis, model="m1"):
    c.execute("INSERT INTO cost_entries (cost_source, session_id, model, input_tokens, output_tokens, cache_read_tokens, total_cost_usd, estimate_basis) "
              "VALUES ('transcript_derived', 's1', ?, 10, 20, 70, ?, ?)", (model, cost, basis))


def test_priced_line():
    c = _conn(); _row(c, 1.5, "transcript_priced"); _row(c, 0.25, "transcript_priced")
    assert nc.session_cost_line(c, "s1") == "session cost so far: $1.75 API-equivalent (200 tokens)"


def test_unpriced_names_the_model():
    c = _conn(); _row(c, 1.0, "transcript_priced"); _row(c, None, "unpriced", model="claude-future-9")
    assert nc.session_cost_line(c, "s1") == "session cost so far: unpriced: claude-future-9"


def test_unknown_session_returns_none():
    assert nc.session_cost_line(_conn(), "nope") is None
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_native_session_cost.py`
Expected: FAIL.

- [ ] **Step 3: Implement in `synlynk/native_capture.py`:**

```python
def session_cost_line(conn, session_id):
    rows = conn.execute(
        "SELECT model, total_cost_usd, estimate_basis, COALESCE(input_tokens,0)+COALESCE(output_tokens,0)+COALESCE(cache_read_tokens,0) "
        "FROM cost_entries WHERE cost_source='transcript_derived' AND session_id=?", (session_id,)).fetchall()
    if not rows:
        return None
    unpriced = sorted({m for m, cost, basis, _ in rows if cost is None or str(basis or "").startswith("unpriced")})
    if unpriced:
        return f"session cost so far: unpriced: {', '.join(unpriced)}"
    total = sum(cost for _, cost, _, _ in rows)
    tokens = sum(t for *_, t in rows)
    return f"session cost so far: ${total:,.2f} API-equivalent ({tokens:,} tokens)"
```

- [ ] **Step 4: CLI.** Add `cost session [--session ID]` (default: the newest `session_id` in `native_capture_cursor` by `updated_at`); print the line, or `no captured session` and exit 1 when `session_cost_line` returns None.

- [ ] **Step 5: Run tests and a mutant check** (always return the priced branch; `test_unpriced_names_the_model` must fail).

Run: `pytest -q tests/test_native_session_cost.py tests/test_native_capture_cli.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add synlynk/native_capture.py synlynk/cli.py tests/test_native_session_cost.py
git commit -m "feat(cost): session_cost_line and synlynk cost session (gh:#5737)"
```

---

## Self-review

- **Spec coverage:** rate table, units, cache_write, override, unknown-model flag (T1, T2); doctor check (T2); reprice (T3); attribution (T4); session visibility (T5); cache_read unit fix (T1 pins, T2 bridge test). The one-time run against the 502 rows is a PM step in T3.
- **Placeholders:** the only deliberately open item is the rate values themselves (T1 step 1), which must come from published pricing, not memory.
- **Type consistency:** `load_rate_table()` (T1) is used by `costs._load_model_rates` and `_hc_pricing_coverage` (T2); `RepricePlan.changes/skipped` (T3) match the test and CLI; `attribute_session` returns the PR or None (T4); `session_cost_line` returns str or None (T5).
- **Same-file conflicts:** T4 and T5 both touch `native_capture.py` and `cli.py`; they run in separate ranks.
