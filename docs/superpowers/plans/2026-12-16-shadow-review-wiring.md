---
status: in-progress
---

# Shadow Review Wiring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Dispatch implementation through `synlynk dispatch` to Codex or Grok; reviewers must differ from the implementer in harness and model and must not be Muse.

**Goal:** Make an operator-invoked Muse shadow review of one PR revision dispatch, tag, record, cap and resolve, while contributing zero evidence to any binding review, merge gate or routing count.

**Architecture:** A typed `shadow-review` task is pinned to Muse and never reaches the router or failover. A trusted coordinator fetches a pinned diff with a read-scoped App identity and runs Muse in a read-only, credential-free boundary. Budgets are reserved atomically in `shadow_reviews` before spawn. A resolver links a verified same-head binding review afterwards. Ratings are a projection of settled comparisons.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`, migration runner), pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md` (merged #5900). **Decision:** `project-docs/decisions/2026-12-16-approve-docs-superpowers-specs-2026-12-1.md` (DECIDE panel claude, codex, agy: approve).

**Panel conditions carried into this plan**
1. Ship modes `off`, `dry_run`, `observe` only. `enforce` is deferred; its semantics stay an open question.
2. Re-verify the spec's baseline (`8ca2f13b`) against current `origin/main` before PR 1; fix stale `file:line` references in the PR description, not by editing the merged spec.
3. Live Muse launches stay blocked until the owner decides the items under **Owner gates** and an independent $3 per-job execution bound is verified.
4. The first live run is one owner-approved smoke review, cost reconciled, binding gate results identical before and after.

**Owner gates (blocking live enablement, not blocking PRs 1 to 3, which default to `off`)**
- Approve the $6 UTC-day and $6 sweep limits, and name the role that files and clears a budget pause.
- Confirm the approved Muse model, its pricing source, and the execution boundary required before live runs.
- Confirm QA ownership of the task type. (`enforce` rules are deferred.)

**Standing constraints for every task:** default mode `off`; never use a personal GitHub token; no edits to `.synlynk/policy.json` merge authority or `assert_release_publication_enabled()`; do not commit generated files such as `GEMINI.md`; verify with `pytest -q` on touched test files only (never `-v`, no full suite); docs-only changes go in separate PRs; every PR body ends with `Part of gh:#5821`.

---

## File structure

- Modify `synlynk/shadow_review.py` (command lifecycle, reservation, resolution; currently `:181-321`).
- Modify `synlynk/cli.py` (`run` handler, currently `:1694-1716,3449-3464`).
- Modify `synlynk/dispatch.py` and `synlynk/dispatch_pipeline.py` (typed pinned `shadow-review` path).
- Modify `synlynk/db.py` (binding readers exclude shadow purpose), `synlynk/policy_cli.py`, `synlynk/gh_shim.py` (defence in depth).
- Create `synlynk/migrations/m0047_shadow_review_runs.py` and register it in `synlynk/migrations/runner.py` (verify the next free number first; `m0046_release_approvals.py` is the latest at time of writing).
- Create `synlynk/shadow_review_budget.py` (atomic reservation and windows).
- Create `synlynk/shadow_review_projection.py` (capability_ratings projection).
- Tests: `tests/test_shadow_review_dispatch.py`, `tests/test_shadow_review_isolation.py`, `tests/test_shadow_review_budget.py`, `tests/test_shadow_review_migration.py`, `tests/test_shadow_review_run.py`, `tests/test_shadow_review_projection.py`.

---

### Task 1 (PR 1): Typed pinned dispatch and isolation proof

**Files:** `synlynk/dispatch.py`, `synlynk/dispatch_pipeline.py`, `synlynk/db.py`, `synlynk/policy_cli.py`, `synlynk/gh_shim.py`; tests `tests/test_shadow_review_dispatch.py`, `tests/test_shadow_review_isolation.py`.

- [ ] **Step 1: Re-verify the baseline.** Diff `origin/main` against `8ca2f13b` for every `file:line` the spec cites. List any drift in the PR description. Stop and report if a cited behaviour changed materially.
- [ ] **Step 2: Spike the worker boundary.** Prove on macOS what can actually be enforced for Muse: read-only filesystem view, no GitHub credentials, no GitHub egress, no shell-tool grant, no write access to policy, state DB, worktree or refs. Record in the PR exactly what is enforceable and what is not. If the boundary cannot be established, the launch path must fail before spawn; do not weaken the requirement.
- [ ] **Step 3: Write failing tests** in `tests/test_shadow_review_dispatch.py`: `test_requires_force_harness_muse`, `test_rejects_auto_and_other_harnesses`, `test_rejects_write_permissions`, `test_persists_purpose_shadow_review_before_spawn`, `test_pinned_path_never_calls_router_or_failover`, `test_resolved_harness_mismatch_aborts_before_launch`.

  Defer `test_persists_purpose_shadow_review_before_spawn` until a supported worker boundary exists. Task 1 refuses launch before any job row is written.
- [ ] **Step 4: Write failing isolation tests** in `tests/test_shadow_review_isolation.py`: a shadow-only fixture with a forged review target, QA role, native reviewer metadata and a permissive upgrade policy supplies zero binding evidence; `pr check` and `policy check-merge` give it no authority; gate results are identical before and after adding shadow success, failure and stale rows; the docs-only merge branch of `pr check` is exercised; typed binding `review` still excludes shadow-only Muse (the gh:#5833 scenario).
- [ ] **Step 4b: Worker-boundary negative probes and gate matrix.** From the actual worker boundary, probe and assert denial of: GitHub writes, direct CLI invocation, environment tampering, and state modification, each also with the GitHub shim absent. Add a gate matrix: enforced cross-harness mode with no legitimate reviewer fails; `off` and `observe` modes pass only through existing policy, and the shadow record supplies zero provenance in every cell.
- [ ] **Step 5: Run to confirm failure.** `pytest -q tests/test_shadow_review_dispatch.py tests/test_shadow_review_isolation.py` fails for the missing type.
- [ ] **Step 6: Implement** the typed `shadow-review` request: forced path bypasses preference calculation, live routing, startup fallback and terminal failover; persists `task_type='shadow-review'` and immutable `purpose='shadow_review'`; checks actual job ID, harness and resolved model at collection; forbids PR-linked native reviewer cost/session records, review write targets and `review_posted`; binding readers exclude shadow purpose even with malformed metadata; shadow jobs get no merge authority from trusted job context, independent of role or harness-upgrade policy.
- [ ] **Step 7: Run tests until green**, then the existing review and policy suites that touch the same modules (`pytest -q` on those files only).
- [ ] **Step 8: Commit** `feat: typed pinned shadow-review dispatch with binding isolation (gh:#5821)`.

### Task 2 (PR 2): Schema, atomic budgets, recovery

**Files:** `synlynk/migrations/m0047_shadow_review_runs.py` (verify number), `synlynk/migrations/runner.py`, `synlynk/shadow_review_budget.py`, `synlynk/shadow_review.py`; tests `tests/test_shadow_review_migration.py`, `tests/test_shadow_review_budget.py`.

- [ ] **Step 1: Failing migration tests:** fresh DB and migrated-from-prior DB both end with the new columns (repository identity, binding review ID, sweep ID, run state, reservation and actual cost, lifecycle timestamps, candidate model) and the unique constraint "one active or successful sample per repository/PR/head/candidate model"; the existing PR/head/job index is preserved.
- [ ] **Step 2: Failing budget tests:** `test_reserves_full_3_dollars_independent_of_estimate`; `test_day_and_sweep_windows_charge_failed_and_stale_attempts`; `test_uncertain_settlement_charges_max_of_reservation_and_known_cost`; `test_concurrent_contenders_for_last_slot_only_one_wins` (real threads or processes against a temp DB); `test_release_only_on_verified_prespawn_failure_or_authoritative_settlement`; `test_unknown_process_state_keeps_reservation_and_pauses_admission`; `test_two_consecutive_muse_failures_pause_admission`; `test_retry_gets_fresh_id_and_reservation_and_keeps_charged_attempt`.
- [ ] **Step 2b: Sweep ID and window tests.** A standalone run is a one-PR sweep; an explicit batch of pinned PR revisions gets one immutable sweep ID retained across every retry. Test that a late settlement and retries across UTC-day and sweep window boundaries charge the originating windows. Admission tests carry the task registry's QA ownership and require explicit role authorization.
- [ ] **Step 3: Run to confirm failure.**
- [ ] **Step 4: Implement** the migration and `shadow_review_budget.py` (serialise reservation and budget checks in one transaction; limits come from settings with defaults `$3` per job, `$6` per UTC day, `$6` per sweep, inside the existing `$25` trailing seven days; keep the historical `$30` calibration budget separate). Status values: `reserved`, `running`, `verdict_recorded`, `resolved`, `stale`, plus classified failure states.
- [ ] **Step 5: Implement recovery** from reservation and job ID after crash or timeout; confirm worker termination before releasing capacity.
- [ ] **Step 6: Run tests until green;** also `pytest -q` on the migration runner tests.
- [ ] **Step 7: Commit** `feat: shadow review schema, atomic budgets and recovery (gh:#5821)`.

### Task 3 (PR 3): Command wiring, pinned diff, exact-head comparison

**Files:** `synlynk/cli.py`, `synlynk/shadow_review.py`; test `tests/test_shadow_review_run.py`.

- [ ] **Step 1: Failing tests:** mode `off` refuses launch (also for missing or invalid config); `dry_run` shows eligibility, candidate, revision, budget and proposed reservation with no launch, reservation or external write; `observe` launches a bounded job; refusal **before spawn** for each exhausted budget, stale or missing implementer provenance, closed PR, oversized diff, Muse-authored PR, and unavailable isolation; exactly one unambiguous verdict accepted, malformed or ambiguous output stays outside scored evidence; resolver links an eligible binding approval or request-for-changes only on the same repository, PR and full head SHA; head change marks the row `stale`; late cost reconciles by job and verified model rate; ticket write failure leaves a retryable outbox entry and keeps the pause; collection and resolution are idempotent.
- [ ] **Step 1b: Artifact, binding link and failure acceptance cases.** The row stores an internal verdict artifact reference and, on comparison, the immutable binding GitHub review ID/URL, reviewer identity, verdict and binding job ID when available. Add cases for ambiguous binding provenance, missing capture and missing ledger data (all outside scored evidence), and an injected budget breach that durably pauses admission and creates exactly one deduplicated ticket while the PR, its checks and binding review stay unaffected.
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement** `synlynk shadow-review run <PR> --force-harness muse` per the spec lifecycle: read-scoped App identity fetches repository, PR state, full head SHA and the pinned diff; only the bounded brief and diff go to Muse; Muse output stays private to the shadow record and the optional Muse review URL stays empty; a budget breach or two consecutive failures durably pauses admission and queues one deduplicated issue filed by the trusted coordinator under a separate role App identity; the PR, its checks and its binding review continue independently. Only `off`, `dry_run` and `observe` exist; `enforce` is rejected as unsupported.

  The trusted coordinator must perform the read-scoped diff fetch outside the shadow job's `SYNLYNK_JOB_ID` context.
- [ ] **Step 4: Run tests until green;** run `pytest -q` on the existing shadow review tests.
- [ ] **Step 5: Commit** `feat: wire shadow-review run with pinned diff and exact-head comparison (gh:#5821)`.

### Task 4 (PR 4): Ratings projection and owner-approved smoke review

**Files:** `synlynk/shadow_review_projection.py`; test `tests/test_shadow_review_projection.py`.

- [ ] **Step 1: Failing tests:** one idempotent `capability_ratings` projection per verified, settled comparison with discipline and signal source `shadow_review`, keyed by candidate harness and resolved model and retaining the shadow row ID; agreement, false approval and measured spend recorded as shadow metrics; shadow rows excluded from both sample counts and scores for every routing, quality and eligibility use (`routing.py` five-sample floor); re-running projection creates no duplicates.
- [ ] **Step 1b: Advisory floor and exclusion tests.** The candidate-specific advisory floor is five qualified samples: test four versus five, samples missing cost, and six shadow samples with zero binding samples (floor not met for binding use). Existing qualification report thresholds are unchanged. Explicitly test exclusion of shadow rows from binding cost joins and provenance lookups.
- [ ] **Step 2: Run to confirm failure, implement, run to green.**
- [ ] **Step 3: Dry run.** Run `synlynk shadow-review run <PR> --force-harness muse` in `dry_run` on an eligible OPEN PR with known implementer provenance and an eligible binding review on its pinned head (closed or merged PRs are rejected by the lifecycle, so they cannot produce the eligibility result); attach output to the PR. Carry that same open revision through the owner-approved smoke review and revalidate eligibility immediately before launch.
- [ ] **Step 4: OWNER GATE (human-only).** Verify the independent `$3` per-job execution bound for the chosen model, record the owner's answers to the Owner gates, then run one bounded smoke review in `observe`. Reconcile cost; show the tagged job, the reconciled shadow row, the verified same-head binding link, and identical GitHub review state and binding gate results before and after. Do not run this step without explicit owner approval.
- [ ] **Step 5: Commit** `feat: shadow review capability projection (gh:#5821)`.

---

## Self-review

- **Spec coverage:** entry point and lifecycle (T3), binding isolation and proof (T1), caps and modes (T2, T3), capability evidence (T4), rollout order and acceptance (T1 to T4), out-of-scope items untouched.
- **Panel conditions:** defer `enforce` (T3 rejects it); baseline re-verification (T1 step 1); owner gates and bound verification (T4 step 4); smoke review (T4).
- **Open risks:** the macOS worker boundary may not be fully enforceable (T1 step 2 decides); Muse cost estimates ran about 60x low, so only measured ledger cost counts; dispatch quality for Muse itself is unmeasured, so implementation goes to Codex or Grok.
