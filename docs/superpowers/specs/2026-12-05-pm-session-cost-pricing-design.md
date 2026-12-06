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

Goals: every captured row is priced, or loudly flagged; rates are versioned and CWD-independent; existing rows are repriced; PM session spend is attributed to work where a link exists; the running session cost is available to task-boundary surfaces.

Non-goals: computing `actual_usd` for subscription accounts and the daily/weekly/monthly reports (gh:#5738); changing dispatched-job capture; any network rate fetch.

## 3. Design

### 3.1 Rate table (versioned, per-MTok)

New tracked file `synlynk/model_rates.json (added to package-data)`:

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

`synlynk cost reprice [--dry-run]` (always scoped to `cost_source='transcript_derived'`; no `--source` flag):

- Selects rows with `estimate_basis LIKE 'unpriced%'` and a now-known model.
- Recomputes from stored `input_tokens`, `output_tokens`, `cache_read_tokens` and `turn_usage_json.cache_creation_total`.
- Sets `total_cost_usd`, `api_equivalent_usd` and `estimate_basis='transcript_priced'`. Touches no other column. `actual_usd` stays NULL for subscription rows until gh:#5738 defines it.
- Idempotent: a second run selects zero rows. `--dry-run` prints the row count and total, writes nothing.
- Follows the same plan/apply split as the existing backfill code in `native_backfill.py`, as `plan_reprice` and `apply_reprice`, so the change set is reviewable.
- Must not call `cost log` rewrite paths. Per the known hazard (cost log regenerates `costs.md` from local state), reprice writes only to `state.db`.

### 3.4 Attribution of PM sessions to work

`capture` already records session-to-PR links in `session_pr_links` (measured 2026-12-05: 755 rows; sources `pr-link` 111, `tool-use` 644, `manual` 1). None of it reaches `cost_entries`: 0 of 502 `transcript_derived` rows have `pr_number`. This design propagates the link. It does not add a new extractor.

`native_capture.attribute_session(conn, session_id)` runs at the end of a complete `capture` and from `sweep`:

1. Choose one PR for the session: highest-priority source wins (`manual`, then `pr-link`, then `tool-use`); ties go to the PR with the most `session_pr_links` rows (one per PR and role, since the key is `(session_id, pr_number, role)`), then the lowest PR number. Record `link_confidence` in each row's `turn_usage_json`: `explicit` for `manual`/`pr-link`, `heuristic` for `tool-use`.
2. Set `cost_entries.pr_number` on the session's rows. Never overwrite a non-NULL `pr_number`.
3. Inherit `story_id` from any `cost_entries` row for the same `pr_number` that has one (dispatched work on that PR). If none exists, leave it NULL. Stories carry no PR column, so branch-name derivation is not attempted.

A session with no link stays unattributed and is counted as such. Nothing is guessed.

Two existing behaviours must change for the priority rule to hold:

- **Source upgrade.** Every `session_pr_links` writer currently uses `INSERT OR IGNORE`, and `source` is not in the key, so whichever source wrote a (session, PR, role) row first keeps it and a later `manual` link is silently discarded. All writers go through one helper that upserts and replaces `source` only when the new source ranks higher (`manual` > `pr-link` > `tool-use`).
- **Historical backfill.** `sweep` skips sessions whose cursor is final and unchanged, so already-finalised sessions would never be attributed. `attribute_pending` runs over every distinct `session_id` that has unattributed `transcript_derived` rows and is called from `sweep` independently of the capture skip. It is idempotent because `attribute_session` only fills NULL `pr_number`.

### 3.5 Session cost visibility

The task-boundary context injection (gh:#2603) is still OPEN and has no implementation, so there is no existing seam to extend. This design ships the data side only: `native_capture.session_cost_line(conn, session_id)` returns `session cost so far: $X API-equivalent (N tokens)`, or `unpriced: <model>` when any row is unpriced, and `synlynk cost session [--session ID]` prints it. #2603 consumes `session_cost_line` when it lands. Actual vs API-equivalent display is gh:#5738.

## 4. Phasing

1. Rate table, unit conversion, `price_usd` cache_write, tests, `doctor` check. Merged first; stops new unpriced rows.
2. `cost reprice` plus running it against the 502 rows (dry run first, reviewed).
3. Attribution at SessionEnd/sweep.
4. `session_cost_line` plus `synlynk cost session`.

Each phase is its own PR with one dispatched implementer and a cross-harness `qa` review.

## 5. Testing

- Price a fixture transcript per model against hand-computed values.
- Unit pin: `price_usd(opus, 1_000_000, 0, 0, 0)` equals the published input rate per MTok. One pin per token class (input, output, cache_read, cache_write) so a unit error in any class fails.
- Table rejects a file whose `unit` is not `usd_per_mtok`.
- Override merge: local file overrides one model without dropping the tracked others.
- Unknown model yields `unpriced:<model>` and `doctor` fails on it; adding the model clears it.
- Reprice: dry run writes nothing; real run prices all selected rows; second run is a no-op; a row with an unknown model is skipped and reported.
- Attribution: explicit link beats heuristic; no link leaves PR NULL; an existing `pr_number` is never overwritten; `story_id` is inherited from a dispatched row on the same PR.
- `session_cost_line`: priced, unpriced, and no-session cases.
- A mutant check per phase: reverting the core change must fail at least one new test.

## 6. Risks

- Published rates change or differ by plan tier. Mitigated by per-entry `source` and `effective_date`, plus the override file.
- Repricing changes historical totals. Mitigated by `--dry-run`, the idempotent single-column-set update, and recording the before/after total in the PR.
- Heuristic attribution mislabels a session. Mitigated by `link_confidence` and by never overwriting an explicit link.
- Session cost on a subscription is not what was paid. This spec reports API-equivalent only and says so; actual spend is #5738.

## 7. Open items for implementation

- Exact published rates and effective dates for the four unpriced models (source at implementation time).
- Verified 2026-12-05: `cost_entries` already has `story_id` and `pr_number`, so attribution needs no schema migration. `session_pr_links` already stores explicit session-to-PR links.
