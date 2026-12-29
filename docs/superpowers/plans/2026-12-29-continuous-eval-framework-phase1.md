# Continuous Eval Framework Phase 1: Implementation Plan

Status: Approved (decision dec-e55e8857, panel codex + claude 2026-12-16; owner approved plan 2026-12-29)
Spec: `docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md`
Tracking: gh:#5928, story-2a519564, goal-6357ad8f. Plan authored by job-ab105d22 on 2026-12-18 (never committed: worktree write-blocked), reconciled with merged work on 2026-12-29.
Phase 1 writes only to `eval_stage_event`, `eval_change_event`, `eval_finding` and `rsi_evaluations`; everything else is read-only and that boundary is a test.

**Goal:** Ship Phase 1 — a read-only story trace, deterministic graders, window
monitors, an advisory promotion report and a metric-health check.

**Architecture:** Three layers over the existing `state.db`. A *collector*
materializes operational rows into `eval_stage_event` / `eval_change_event`
idempotently. *Graders* are pure functions over that trace; they return results
and write nothing. A *monitor/decision* layer compares rolling windows, writes
`eval_finding`, persists derived per-role cycle results into the existing
`rsi_evaluations` ledger, and prints an advisory recommendation. No eval path
flips a mode, edits policy, or calls `promote_agent_autonomy`.

### File structure

- `synlynk/migrations/m0049_eval_framework.py`, registered in
  `synlynk/migrations/runner.py` (latest is `m0048_terminal_outbox.py`; the
  `MIGRATIONS` list is statically imported, no directory scan).
- New package `synlynk/evals/`: `schema.py` (DDL, `ensure_eval_schema()`,
  `EVAL_WRITE_ALLOWLIST`, authorizer-based `write_guard()`), `thresholds.py`
  (spec section 5 defaults, grader floors, the `calculated_score` constant),
  `collect.py`, `graders.py`, `monitor.py`, `cli.py`.
- `synlynk/cli.py`: add `"eval"` to `_TOP_LEVEL_COMMANDS` (`cli.py:333`),
  register the subparser near the `capability` block (`cli.py:2201`), dispatch
  the four actions near `cli.py:4071`.
- `synlynk/taxonomy.py`: add the `eval` commands so the README `--check-docs`
  command check stays green.
- Tests: `tests/test_eval_collect.py`, `tests/test_eval_graders.py`,
  `tests/test_eval_promotion.py`, `tests/test_eval_write_boundary.py`. Repo
  convention is a minimal SQLite schema in `tmp_path` plus
  `monkeypatch.setattr(synlynk, "_get_db", ...)`, as `tests/test_cost_entries.py`
  does — never the real `state.db`.

### Task 1 (PR 1): Schema and write boundary

> **Reconciliation (2026-12-29):** `eval_stage_event` and `eval_finding` already exist (migration `m0054_eval_trace_tables.py`, `synlynk/eval_trace.py`, label-eval P1-1). Task 1 is therefore reduced to: add `eval_change_event` if still absent, add the `dedupe_key` uniqueness only if the existing `UNIQUE (story_id, stage, ts, source)` proves insufficient for job-only or PR-only rows, and add the `write_guard()` allowlist. Do not recreate tables. Migration numbers below are stale: use the next free number (latest is m0061).


`eval_stage_event(id, story_id, pr_number, job_id, stage, ts, source,
initiator DEFAULT 'unknown', attrs_json DEFAULT '{}', dedupe_key TEXT NOT NULL
UNIQUE)`. Use a single `dedupe_key` rather than a composite UNIQUE: SQLite
treats each NULL as distinct, which would break idempotence for job-only or
PR-only rows. `eval_change_event(id, ts, kind, ref, attrs_json, dedupe_key
UNIQUE)` with `kind` in `pr_merged`, `policy_changed`, `mode_flipped`,
`model_changed`, `daemon_restarted`, `version_bumped`. `eval_finding(id TEXT PK,
kind, subject, window, evidence_json, status DEFAULT 'open', created_at)` —
`window` was verified usable as a SQLite column name (3.53.3), so keep the
spec's name. Index `(story_id, ts)`, `(stage, ts)`, `eval_change_event(ts)`.
`write_guard()` is a context manager installing a SQLite authorizer that denies
INSERT/UPDATE/DELETE outside `EVAL_WRITE_ALLOWLIST = {eval_stage_event,
eval_change_event, eval_finding, rsi_evaluations}`. Tests: fresh and migrated DB
both end with the tables; dedupe key unique; re-running the migration is a no-op.

### Task 2 (PR 2): Collector

`collect_trace(conn, *, github_reader=None, git_log_reader=None, now=None) -> dict`
returning per-source insert counts. Both readers are injectable; the defaults do
no network and no subprocess, so tests are deterministic and the command is safe
offline. Mapping: `stories.created_at` → `story_created`; `daemon_jobs` →
`dispatched` (`enqueued_at`), `job_started` (`started_at`), `job_terminal`
(`completed_at`), with `initiator` derived from `dispatch_context`;
`job_terminal_decision` (latest revision) enriches `job_terminal` attrs with
`status`, `verification_state`, `effect_state`; `review_attempts` →
`review_requested` / `review_posted` carrying `pr_number` and `harness`;
`flow_control_events` → `update_branch`; optional `github_reader` → `pr_opened`,
`changes_requested`, `ci_green`, `merged` (bounded, cached, per merged PR);
optional `git_log_reader` → `eval_change_event`, parsing `Reverts #N` into
`reverts_pr` and `Fixes #N` into `fixes_pr`. All inserts are `INSERT OR IGNORE`
on `dedupe_key`. Tests: idempotence, incremental equals full rebuild, initiator
derivation (`daemon`, `sweep:<role>`, `interactive:<harness>`, `human`,
`unknown`), change-annotation parsing.

### Task 3 (PR 3): Graders

Each returns `GraderResult(grader, n, confidence, ineligible, shortfall, data)`
with `confidence` in `measured` / `partial` / `estimated`.

- `dwell` — per story, walk recorded stages in `STAGE_ORDER`; the gap to the next
  recorded stage is attributed to the earlier stage. Median and p90 per stage,
  plus the queue (`dispatched`→`job_started`) versus active
  (`job_started`→`job_terminal`) split.
- `loops` — per story: `changes_requested` count, `update_branch` count,
  `max(0, dispatched_count - 1)` retries; happy-path share is stories with zero
  of all three.
- `autonomy` — over stories merged in the window, the fraction of transitions
  initiated by `daemon` or `sweep:*`; "unattended" is zero `human`/`interactive:*`
  transitions; always report the `unknown` share.
- `gate_quality` — over `policy_gate_events` for one gate. A verdict is mature
  only when `recorded_at + 14d <= now`; immature verdicts are reported separately
  and never count toward a floor or as clean. False-block rate = eligible
  blocked/would-have-blocked verdicts overridden or merged defect-free, over all
  eligible blocked/would-have-blocked. Escape rate = eligible
  passed/would-have-passed verdicts reverted or fixed within 14 days, over all
  eligible passed/would-have-passed; a verdict with both outcomes counts once.
  Always report numerator, eligible denominator, mature/immature counts and
  follow-up coverage; a zero denominator leaves the rate unavailable.
- `role_yield` — cycle granularity is a UTC day per role
  (`ROLE_CYCLE_GRANULARITY = "utc_day"`, an audited constant). Surfaced = jobs
  dispatched by that role/sweep; accepted = those whose PR merged; reverted =
  merged then reverted inside the window; ignored = neither. Precision =
  accepted / surfaced; rework from `loops`; cost from
  `cost_entries.total_cost_usd`. Returns results, writes nothing.
- `status_fidelity` — claimed `job_terminal_decision.status` against the verified
  effect (`effect_state`, `job_effect_contract`); catches
  `succeeded_gh_write_failed`, silent exits, false completions.
- `metric_health` — per metric: row count, non-null rate, non-zero rate,
  staleness; below its floor the metric is marked ineligible. Registry covers
  `capability_ratings.pr_review_cycles`, `capability_ratings.quality`,
  `cost_entries.total_cost_usd`, and row counts for `job_lifecycle_event`,
  `rsi_evaluations`, `flow_control_events`.

Paired metrics are returned together and never alone: speed with escape rate,
cost with rework. Tests use synthetic traces with known values, including empty
and single-sample inputs, and assert `pr_review_cycles` (2 non-zero of 5,604) is
ineligible.

### Task 4 (PR 4): Monitor, promotion report, CLI

Rolling 7- and 28-day windows (median and p90); a shift is flagged when the
recent window differs from the prior beyond a configured band with both
`n >= 5`, and the flag lists the nearest `eval_change_event` rows.
`promotion_report(conn, gate=None, role=None, now=None)` returns `promote` /
`hold` / `demote` with the thresholds used and every shortfall named, and
changes nothing. `persist_cycle_ledger()` writes derived `role_yield` cycle
results into `rsi_evaluations`; `calculated_score` = accepted proposals minus
rework, per dollar, clamped to [0, 1], fixed in an audited module constant.
CLI: `synlynk eval collect | report [--story ID | --window 7d|28d] | promotion
--gate NAME | --role NAME | health`, plus an `eval` block in
`synlynk status --json`. No new daemon; collection runs from the existing daemon
tick and on demand.

Tests: evidence floors at 4 vs 5 merged samples, 19 vs 20 mature verdicts,
verdict spans just below vs exactly 14 days, 9 vs 10 role cycles; a verdict one
hour short of its follow-up returns `hold`, names the mature-verdict shortfall
and shows that verdict immature; demotion boundaries exactly at 4% escapes and
10% reverts do **not** demote while anything above does; a zero denominator
yields `hold`; the report never calls `promote_agent_autonomy`; a synthetic
policy change shortly before a dwell step appears in the finding's change list.

### Acceptance (spec section 9)

`eval report --window 28d` prints dwell, loops and autonomy with confidence
labels; the first run reproduces the Codex retrospective's merges/week and
open-to-merge latency within a stated tolerance; `eval promotion` gives an
evidence-backed verdict for the Muse shadow review and each `observe` sweep;
`eval health` flags `pr_review_cycles` ineligible; the Harness-squared mapping
doc and epic #2547 point at the spec (closing #4670 is an owner action). Items
2, 3 and 5 are verified by running the shipped commands against the canonical
`state.db`, not by unit tests.
