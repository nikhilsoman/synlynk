# Interactive PM Session Cost: Pricing, Attribution, Surfacing Design (gh:#5737)

Status: draft for review. Companion: gh:#5738 (spend reports, actual vs API-equivalent).

## 1. Problem

Interactive (home/PM) Claude sessions are already captured automatically. `synlynk hook claude Stop` and `SessionEnd` call `native_capture.capture`, which writes `cost_entries` rows with `cost_source='transcript_derived'` (LIVE-35, PR #5528). The capture works. The pricing does not.

Measured 2026-12-05 on `~/.synlynk/workspaces/synlynk/state.db`: 502 of 502 `transcript_derived` rows have `total_cost_usd` NULL and `estimate_basis='unpriced'`. By model: haiku-4-5 (208 rows), sonnet-5 (160), opus-5 (71), sonnet-5-5 (63).

Root causes:

1. `pricing.price_usd` reads `.synlynk/model_rates.json`, which has no entry for any of those four models (only `claude-opus-4-8`, `claude-sonnet-4-6` and non-Anthropic models). Unknown models correctly return None, so every row stays unpriced.
2. That file is gitignored (`.synlynk/*`) and read by a CWD-relative path (`costs._RATES_PATH`). Another checkout or worktree sees different rates or none, and it goes stale at each model release.
3. Existing `cache_read` rates are about 1000x too low. Opus is `1.5e-06` per 1K tokens ($0.0015/MTok) against a published $1.50/MTok. Interactive sessions are roughly 95% cache reads, so this dominates any total.
4. Nothing flags an unpriced row. It looks identical to "no cost yet".
5. Captured rows carry no link to the work they paid for (no `pr_number`, `story_id`), so PM spend cannot roll up per goal.

## 2. Goals and non-goals

Goals: every captured row is priced, or loudly flagged; rates are versioned and CWD-independent; existing rows are repriced; PM session spend is attributed to work where a signal exists; the running session cost is visible at task boundaries.

Non-goals: computing `actual_usd` for subscription accounts and the daily/weekly/monthly reports (gh:#5738); changing dispatched-job capture; any network rate fetch.

## 3. Design

### 3.1 Rate table (versioned, per-MTok)

New tracked file `synlynk/data/model_rates.json`:

```json
{
  "schema": 1,
  "unit": "usd_per_mtok",
  "models": {
    "<model-id>": {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0,
                    "source": "<url or doc>", "effective_date": "YYYY-MM-DD"}
  }
}
```

- Unit is USD per million tokens, matching vendor price pages, so values can be checked by eye. The stored `unit` must equal `usd_per_mtok` or the file is rejected (same fail-closed rule `_load_model_rates` already applies to the old unit).
- Covers every model present in `cost_entries`: the four above, existing 4.x models, and the GPT, Gemini and Grok entries already in use.
- The implementer sources each rate from the vendor's published pricing and records `source` and `effective_date`. Rates are not typed from memory.
- `.synlynk/model_rates.json` remains an optional per-checkout override, merged over the tracked table by model id. It is read from the repo root via the existing root-resolution helper, not the CWD.
- `pricing.price_usd` gains `cache_write` handling from the table. The `1.25x input` fallback in `CACHE_WRITE_INPUT_MULTIPLIER` stays only for entries that omit `cache_write`.
- Legacy callers (`costs._model_rate_for_version`, which uses per-1K) are migrated to the same table through a single conversion helper. No second copy of rates remains.

### 3.2 Unknown models are loud

`price_usd` still returns None for an unknown model (no cross-model fallback; unchanged invariant). The row is written with `estimate_basis='unpriced:<model>'`. `synlynk doctor` gains a check that lists distinct unpriced models in `cost_entries` and fails (not warns) when any exist, naming the model and the file to add it to.

### 3.3 Reprice backfill

`synlynk cost reprice [--source transcript_derived] [--dry-run]`:

- Selects rows with `estimate_basis LIKE 'unpriced%'` and a now-known model.
- Recomputes from stored `input_tokens`, `output_tokens`, `cache_read_tokens` and `turn_usage_json.cache_creation_total`.
- Sets `total_cost_usd`, `api_equivalent_usd` and `estimate_basis='transcript_priced'`. Touches no other column. `actual_usd` stays NULL for subscription rows until gh:#5738 defines it.
- Idempotent: a second run selects zero rows. `--dry-run` prints the row count and total, writes nothing.
- Uses `native_backfill.py`'s plan/apply split (`plan_backfill` then `apply_backfill`) so the change set is reviewable.
- Must not call `cost log` rewrite paths. Per the known hazard (cost log regenerates `costs.md` from local state), reprice writes only to `state.db`.

### 3.4 Attribution of PM sessions to work

At `SessionEnd` (budget 5 s) and during `sweep`, derive a link for the session, first match wins:

1. An explicit link already in `session_pr_links` (written by `native_capture.link_session`, e.g. from `cost log --pr`).
2. PR numbers from `gh` tool calls in the transcript, using the existing `_GH_PR_RE` extractor (`tool_pr_links`). When more than one PR appears, the session is split by day-bucket only if the data supports it; otherwise it links to the PR with the most calls and records `link_confidence='heuristic'`.
3. The session's branch name resolved to a story, if the transcript's cwd branch matches `feat|fix|chore/...` and a story references it.

Writes `pr_number` and `story_id` on the session's rows, plus `link_confidence` in `turn_usage_json` (`explicit`, `heuristic`). A session with no signal stays unattributed and is counted as such in reports. Nothing is guessed.

### 3.5 Task-boundary surfacing

The task-boundary context injection (gh:#2603) gains one line: `session cost so far: $X API-equivalent (N tokens)`. It reads the current session's rows (single indexed query on `session_id`), adds no new hook, and must stay inside the existing hook time budgets. If the session has unpriced rows it shows `unpriced: <model>` instead of a figure. Actual vs API-equivalent display is gh:#5738.

## 4. Phasing

1. Rate table, unit conversion, `price_usd` cache_write, tests, `doctor` check. Merged first; stops new unpriced rows.
2. `cost reprice` plus running it against the 502 rows (dry run first, reviewed).
3. Attribution at SessionEnd/sweep.
4. Boundary surfacing line.

Each phase is its own PR with one dispatched implementer and a cross-harness `qa` review.

## 5. Testing

- Price a fixture transcript per model against hand-computed values.
- Unit pin: `price_usd(opus, 1_000_000, 0, 0, 0)` equals the published input rate per MTok. One pin per token class (input, output, cache_read, cache_write) so a unit error in any class fails.
- Table rejects a file whose `unit` is not `usd_per_mtok`.
- Override merge: local file overrides one model without dropping the tracked others.
- Unknown model yields `unpriced:<model>` and `doctor` fails on it; adding the model clears it.
- Reprice: dry run writes nothing; real run prices all selected rows; second run is a no-op; a row with an unknown model is skipped and reported.
- Attribution: explicit link beats heuristic; no signal leaves PR NULL; multi-PR session records `heuristic`.
- Boundary line: priced, unpriced, and no-session cases.
- A mutant check per phase: reverting the core change must fail at least one new test.

## 6. Risks

- Published rates change or differ by plan tier. Mitigated by per-entry `source` and `effective_date`, plus the override file.
- Repricing changes historical totals. Mitigated by `--dry-run`, the idempotent single-column-set update, and recording the before/after total in the PR.
- Heuristic attribution mislabels a session. Mitigated by `link_confidence` and by never overwriting an explicit link.
- Session cost on a subscription is not what was paid. This spec reports API-equivalent only and says so; actual spend is #5738.

## 7. Open items for implementation

- Exact published rates and effective dates for the four unpriced models (source at implementation time).
- Verified 2026-12-05: `cost_entries` already has `story_id` and `pr_number`, so attribution needs no schema migration. `session_pr_links` already stores explicit session-to-PR links.
