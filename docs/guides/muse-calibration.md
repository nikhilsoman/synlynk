# Muse Calibration in synlynk

Calibration is how a harness earns routing trust: measured
`capability_ratings` / `cost_entries` evidence, not vendor claims.
Muse is still calibrating, so it runs as a reviewed fallback until
it clears the same bar every other harness clears.

## 1. The 5-sample bar per task type

Routing relies on empirical measurement: median `pr_review_cycles` +
`total_cost_usd` per merged PR, min n≥5 samples
(`docs/harness-capability-baseline.md`).

- `LiveQueryRouter` ranks by live `capability_ratings` / `cost_entries`
  once a harness x task_type pair reaches 5 samples; below that floor
  it uses the static table (`capability_policy.min_sample_size`,
  `docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md` P4).
- The same bar appears as "≥5 merged-job samples per harness×task-type"
  with a calibration-anchor pre-screen: one non-merging shadow replay
  of an already-completed story. The anchor is a gate, explicitly not
  the first of the five samples
  (`docs/superpowers/specs/2026-10-18-governs-autonomy-control-plane-design.md`
  §5.10).
- Reassessment cadence: at least every ~25 dispatched jobs or monthly
  (`docs/harness-capability-baseline.md`).

## 2. Capability report

`synlynk capability report` reads `capability_ratings` / `cost_entries`,
applies the discipline→task_type crosswalk, and prints a proposed
`task_allocation` diff for human/PM review — never auto-writing
`.synlynk/policy.json`. It ships as a sibling to `capability sweep`
with `--out` / `--verbose`
(`docs/archive/worktree-hygiene-2026-10-15/docs/superpowers/plans/2026-10-10-capability-report.md`).

Reference point: the 2026-10-14 14-day `AVG(quality)` ranking
(n≥5) was codex 9.04 (n=410), grok 8.55 (n=176), claude 8.19 (n=170),
agy 7.58 (n=89); `local` (n=2) and `muse` (n=1) stayed out
(`docs/harness-capability-baseline.md`).

## 3. Muse roll-up: where Muse stands

- Pinned baseline is narrow: roles `builder` + `verifier` only,
  headless `exec --json --approval-mode`, GH-write enabled, no invented
  flags. Calibration uses small-to-medium implement / test / refactor /
  CLI-plumbing stories with committed tests; architect specs,
  interactive UX, and infra provisioning are out
  (scoping judgment from the calibration runs, gh:#5848; not a standalone doc).
- Review is excluded in `calibration_overrides` (shadow-review hold):
  Muse appears only as an implement/test fallback until its spec rolls
  out (`docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md` P4).
- The P4 hand-run ladder (gh:#5821, PR #5852: four models fixing
  gh:#5848, a passing test rung, a passing gh-write probe) totals seven
  jobs — below five merged jobs per task type — so it is a reviewed
  override, not a measured promotion; re-measure at five merged jobs
  per task type (`docs/harness-capability-baseline.md`).

## 4. Cost cap

- `capability sweep` accepts a per-run `--cost-cap` override in USD
  (`docs/archive/worktree-hygiene-2026-10-15/docs/superpowers/plans/2026-10-10-capability-report.md`).
- Known Muse gap: dispatch pre-flight estimates run ~60x too low because
  they price one prompt+completion pass instead of a 10–50-step tool
  loop, undercount output/reasoning tokens, and ignore cache pricing
  (observed in calibration rungs 1-4, gh:#5848; not a standalone doc).
- Recommended fix from that note: model-resolved bottom-up estimate
  (`estimate = (input_tokens * input_rate + output_tokens * output_rate)`
  x `expected_steps(task_type)`, with `pricing_basis` recorded), enforced
  hard via `--max-job-cost` in `_preflight_dispatch` (fail-closed on
  missing rate data), with the runtime accumulator as follow-up once the
  ledger proves the estimator within ~2x of billed; enforce on p50,
  alert on p95.

## Sources

Facts above come from these docs: `docs/harness-capability-baseline.md`,
`docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md`,
`docs/superpowers/specs/2026-10-18-governs-autonomy-control-plane-design.md`,
`docs/archive/worktree-hygiene-2026-10-15/docs/superpowers/plans/2026-10-10-capability-report.md`,
and the calibration runs tracked in gh:#5848.
