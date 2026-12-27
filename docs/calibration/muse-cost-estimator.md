# Muse Cost Estimator Fix + Per-Job Budget Guard

**Problem:** dispatch pre-flight cost estimate is ~60x too low for Muse jobs, and there is no hard per-job budget flag to stop an expensive job before (or during) execution.

**Likely root causes:** pre-flight uses a generic/default model rate instead of the resolved `muse-*` rate from the pricing catalog (`synlynk/pricing.py`, `cost_audit._estimate_from_catalog`); it estimates one prompt+completion pass while Muse jobs are multi-turn tool loops (10-50 steps); input/output token split is wrong (output + reasoning tokens undercounted, cache-write/read pricing ignored).

## Options

### Estimator fix
- **A. Transcript-calibrated multiplier:** derive per-harness correction factor from billed vs. estimated history (`cost_audit` ledger, `provider_billed` vs `estimated` measures). Cheap, self-correcting; lags pricing changes, hides model-mix shifts.
- **B. Model-resolved bottom-up estimate:** resolve the actual `muse-*` model rate at pre-flight time, estimate input + reasoning/output tokens separately, multiply by expected tool steps from task type. Accurate and explainable; needs maintained rate table + step priors.
- **C. Empirical p95 estimator:** estimate = p95 historical cost for (harness=muse, task_type). Robust to long-tail loops; overestimates cheap jobs, needs enough samples per task type.

### Budget guard
- **1. Soft warn only:** pre-flight prints estimated cost vs. budget, never blocks. Zero breakage risk; also zero protection.
- **2. Hard pre-flight flag (`--max-job-cost USD`):** `_preflight_dispatch` blocks when estimate > cap. Simple, visible, auditable; estimate error (the 60x) makes the threshold meaningless until the estimator is fixed.
- **3. Pre-flight + runtime kill-switch:** pre-flight block plus periodic ledger check that aborts the job when accrued cost crosses the cap. Real protection against runaway tool loops; needs idempotent abort + partial-work accounting.

## Recommendation
Fix estimator with **B now, A as a safety band**: resolve the real Muse model rate and token split at pre-flight, apply a task-type step multiplier, then clamp the result to a transcript-derived floor/ceiling so a stale rate table cannot silently return to 60x-low. Ship guard as **2 now, 3 next**: add `--max-job-cost` enforced hard in `_preflight_dispatch` (fail-closed on missing rate data), and add the runtime accumulator as a follow-up once the ledger proves the new estimator within ~2x of billed.

Concretely: pre-flight computes `estimate = (input_tokens * input_rate + output_tokens * output_rate) * expected_steps(task_type)`, records `pricing_basis` (model, catalog version, step prior) in the job row, blocks when `estimate > --max-job-cost`, and logs the estimate-vs-cap decision so `cost_audit repair-muse` can reconcile later.

## Risks
- **Recalibration overshoot:** a flat 60x multiplier applied to all harnesses overcharges non-Muse jobs; scope the fix to `model_prefix="muse-"` and keep other harnesses on their current path.
- **Stale rate table:** hardcoded Muse rates drift; mitigate with catalog `rates_updated_at` freshness check + fail-closed pre-flight when rates are missing.
- **Cap misuse:** a global default cap blocks legitimate large jobs; default to warn-only, require explicit `--max-job-cost` to enforce, and exempt retries/rehearsals explicitly.
- **False precision:** point estimates hide variance; always report estimate as range (p50/p95) and enforce the cap against p50, alert on p95.
