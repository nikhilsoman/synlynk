# Implementation Plan (architect, 2026-12-26)

Status: Approved (owner, 2026-12-29)
Spec: [docs/superpowers/specs/2026-12-29-quota-aware-scheduler-design.md](../specs/2026-12-29-quota-aware-scheduler-design.md) ([gh:#6184](https://github.com/nikhilsoman/synlynk/issues/6184))

Ten tasks (T0-T9). **T1 before everything else** - without it the value layer measures nothing (see spec section 1.2).

**T0 - Quota coverage prerequisite (D5).** Fresh polling for every configured harness; an explicit staleness TTL; an `unknown` state distinct from `degraded`. Blocks the pressure term from being *trustworthy*, not from being written. *Verify:* every fleet harness has a snapshot newer than the TTL, or reports `unknown` explicitly.

**T1 - Fix the task-type axis in `capability_ratings`.** Add a `task_type` column whose vocabulary is exactly the `task_allocation` keys; backfill from `daemon_jobs` / `cost_entries.type_id` where derivable; repoint `routing._sample_count()` and `_score_components()` at it. *Verify:* a rating written by a dispatch of `task_type=implement` is counted by `is_calibrated('codex', 'implement', conn)` - a test that fails on `main` today. Rows older than job-id linkage may not be backfillable; treat those as unmeasured rather than guessing.

**T2 - Gateway dimension (D4).** Migration adding `gateway TEXT` to `cost_entries`, `capability_ratings`, `harness_quotas`; backfill `native`; a `resolve_gateway(harness, model, env)` helper deriving local gateways from `discovery_source`. *Verify:* existing rows read back identically with `gateway='native'`; two gateways serving one model yield two distinct target keys.

**T3 - `synlynk/target_selector.py`.** Eligibility + value as pure functions over a connection, no I/O of their own. Replaces `LiveQueryRouter`'s internals while keeping its call signature, so T5 can swap call sites without a flag day. Confidence discount toward the fleet median replaces the degenerate zero imputation.

**T4 - Utilization pressure + share cap.** The pressure formula, a `routing_share_state` rolling-window counter, and the auto-relax rule. *Verify:* a target at 98% headroom with 2 days to reset outranks an equal-quality target at 10% headroom; a target already at 35% of the 7-day window is excluded unless it is the sole survivor; a 2-target fleet never deadlocks.

**T5 - Wire all three selection paths through the one selector** (`_resolve_auto_harness`, the `dispatch.py` story-linked path, `scheduler._compute_schedule_plan`). **This is the task that produces the actual spread** - T3/T4 alone change nothing observable, because two of the three paths never reach the router.

**T6 - Observe-mode telemetry + `synlynk routing report`.** Per-target share, pressure, and `would_route_to` mismatch against both the real pick and outcome quality. Gates the `observe -> enforce` promotion after 5 cycles (D3).

**T7 - Fix the muse API-equivalent price table.** D6 ranks on API-equivalent cost; muse's recorded actual ($356.76) exceeds its API-equivalent ($86.08) over 14 days, so muse is systematically mis-ranked until the rates are corrected. Small, but a hard prerequisite for trusting D6's ordering.

**T8 - Local/sovereign gateway support.** *Gated on D7.* Persist `probe_local_runtimes()` output into the `models` table on a refresh cadence; capacity-bounded pseudo-quota (concurrency limit, neutral pressure); zero-cost tier in the value term.

**T9 - Loop dimension (D8):** add `loop` to the target key (loop, gateway, model) and the schema, as a follow-up after T2.

## Risks
- **T1 backfill is partial by construction.** Accept partial coverage; unbackfillable rows stay unmeasured rather than being assigned a guessed task type, which would poison the very signal being repaired.
- **Spread before quality protection.** If T4/T5 landed before T1, the selector would spread work using a quality score built from an empty join. T1 is sequenced first for that reason and should not be reordered for convenience.
- **Observe mode measures the selector, not the outcome.** A low mismatch rate in T6 means the selector agrees with today's behaviour - the behaviour being replaced. The promotion criterion must be outcome quality per target, not agreement.

## Verification note
The dispatch brief for this story named `tests/test_release_6f12fc26.py` as its verification command. **That file does not exist** in the tree at `864d4dd7`, and this story's deliverable is a spec and plan, not code - so no test run applies. Each task above carries its own verification criterion instead.
