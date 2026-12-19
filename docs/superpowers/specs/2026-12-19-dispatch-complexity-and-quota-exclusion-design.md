# Dispatch complexity score (P3) and temporary quota exclusion (P8) — design

Status: **Proposal, pending owner review** (assigned to nikhilsoman). Docs only, no code in this PR.
Decision of record: `project-docs/decisions/2026-12-19-should-synlynk-adopt-the-dispatch-routin.md` (`dec-00dfc543`, panel claude/agy/grok, approved 2026-12-19).
Evidence: `docs/strategy/2026-12-18-dispatch-model-fit-audit.md` and `docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md` (branch `chore/dispatch-model-fit-audit`, PR #6018).
Code the implementation would touch: `synlynk/dispatch.py`, `synlynk/routing.py`, `synlynk/quota.py`, `synlynk/db.py`, `synlynk/jobs.py`.

## 1. Why

The 2026-12-18 audit of the last 100 dispatches found that the largest losses were defaults, not harness weakness: Haiku on 22 implement/test jobs with 0 reaching `done`, an invalid `claude-opus-4-6-thinking` default on Agy (4 of 4 failed), and a Codex reasoning tier identical to its fast tier. Those are fixed — P1 and P2 merged as #6021. Two gaps remain:

- **Complexity is invisible at dispatch.** Nothing records how hard a job was. The audit had to assign complexity by hand, which means no later audit can be a measurement rather than an opinion. This is P3.
- **Quota exhaustion is handled as a removal, not a state.** Codex was out until 2026-12-19 00:00 and Grok has shown 402/weekly-quota failures. The standing owner rule is that exhaustion is a *temporary* dispatch exclusion with automatic reinstatement — Grok and Muse stay in every routing table. There is today no `excluded_until` concept; `provider_pool_preflight` defers a job to `queued` with a `blocked_reason`, and a quota failure still lands in `capability_ratings` as if the harness had performed badly. This is P8.

The DECIDE panel approved P3, P4, P5 and P8 in staged order, and put P3 and P8 first because they are independent of each other, cheap, and make everything after them measurable. This spec covers only those two.

## 2. Scope

| In scope | Out of scope (later specs) |
| --- | --- |
| P3: a complexity score and its basis, computed and recorded at dispatch, with versioned weights | P4: routing by `(task type, complexity band)` — see §9 |
| P8: temporary quota exclusion with automatic reinstatement, and exclusion of quota failures from capability ratings | P5: one automatic escalation retry at the next tier on a different harness — see §9 |

P3 records a score. It does **not** change which harness or model a dispatch picks. Nothing in this spec alters `resolve_model_tier`'s tier decision, `LiveQueryRouter`'s ranking, or `.synlynk/policy.json`'s `task_allocation`. That is deliberate: the panel's gate for P4 is that P3 data must exist *before* it can influence routing, and that score-versus-`pr_review_cycles` correlation must be checked at 200 jobs.

---

## 3. P3 — complexity score recorded at dispatch

### 3.1 What is produced

Every dispatch produces three values:

| Field | Type | Meaning |
| --- | --- | --- |
| `complexity` | integer 1–10, nullable | the score |
| `complexity_basis` | JSON text, nullable | per-signal raw values, per-signal contribution, and the clamped total |
| `complexity_weights_version` | text, nullable | the weights identifier, e.g. `v1` |

Nullable is load-bearing. A dispatch whose scoring raises for any reason still runs, with all three columns `NULL`. Scoring is observability; it must never be able to block a job.

The weights version is what keeps scores comparable. A 6 computed under `v1` and a 6 computed under a later `v2` are not the same measurement, so every aggregate query (the §8 correlation check, a future `synlynk capability report`) must group by `complexity_weights_version` rather than pooling them.

### 3.2 Signals and v1 weights

Proposed `v1`, making the proposal doc's six signals concrete. Each signal yields points; the sum is clamped to 1–10.

| # | Signal | Source | Points |
| --- | --- | --- | --- |
| 1 | Blast radius | `calculate_dispatch_impact(...)["score"]`, already computed in `resolve_dispatch_model` | 0 if score 0; +1 if 1–6; +2 if 7–12; +3 if >12 |
| 2 | Story footprint | count of distinct files/targets on the linked story record (fall back to `_impact_targets(task)` when there is no story) | 0 for 0–1; +1 for 2–4; +2 for 5+ |
| 3 | Brief quality | `len(task)` plus whether the brief names a file path, a test, or acceptance criteria | +2 if under 300 chars **and** names none of the three; +1 if under 300 chars but names one; 0 otherwise |
| 4 | Task type | dispatch `task_type` | +2 for `implement`, `test`, `refactor`, `cli-plumbing`, `infra`, `js`, `canvas` (the existing `_CODE_WRITING_TASK_TYPES`); +1 for `review`, `spec`, `architecture`, `forensics`; 0 for `content`, `templates`, `css`, `subpages` |
| 5 | Risk words | case-insensitive match in the brief on concurrency, lock, race, transaction, schema, migration, state machine, idempoten, fencing, reservation | +2 if two or more distinct matches; +1 if one |
| 6 | Dependencies | count of linked stories not yet merged | +1 if any |

Baseline is 1, so the floor is 1 and the ceiling after clamping is 10. The bands a later P4 spec would use are 1–3, 4–6 and 7–10, but this spec records only the integer; it does not band it.

Signal 3 deliberately scores a *thin brief on hard work* upward rather than downward. The audit's worst cell was exactly that: 60–130 character ticket titles on complexity 5–8 work. This is also why signal 3 is not simply "longer brief = harder".

The weights above are the panel's proposal, not a measured fit. Owner decision 1 in §10 asks whether to ship them as-is or ship a deliberately simpler v1.

### 3.3 Where it is computed

In `synlynk/dispatch.py`, inside `resolve_dispatch_model`, immediately after the existing `impact = calculate_dispatch_impact(...)` call and before the deny-list and Haiku-brief guards. That location is chosen because:

- the blast-radius signal is already computed there and would otherwise be computed twice;
- it runs on *every* dispatch path, including `agent="auto"`, explicit `--model`, and `--model-tier` overrides, so coverage is not a function of which flags were passed;
- its return dict already carries `impact_score` and `model_tier` through to the caller, so adding `complexity`, `complexity_basis` and `complexity_weights_version` to that dict needs no new plumbing to reach the job row.

A new module-level helper, `compute_dispatch_complexity(task, impact_score, task_type, story=None, target_ids=None) -> dict`, holds the scoring so it is unit-testable without a dispatch. `resolve_dispatch_model` wraps the call in `try/except Exception` and falls back to the three `None`s.

### 3.4 Schema and migration

Three nullable columns on `daemon_jobs`, following the existing idiom in `synlynk/db.py` (the `daemon_job_cols` guard plus `ALTER TABLE daemon_jobs ADD COLUMN`, each in its own `try/except sqlite3.OperationalError`):

```sql
ALTER TABLE daemon_jobs ADD COLUMN complexity INTEGER;
ALTER TABLE daemon_jobs ADD COLUMN complexity_basis TEXT;
ALTER TABLE daemon_jobs ADD COLUMN complexity_weights_version TEXT;
```

No backfill. Historical rows stay `NULL` and are excluded from every aggregate by an `IS NOT NULL` filter, which is why coverage is reported as a percentage of jobs *since* the migration rather than of all rows.

Mirroring the score onto `cost_entries` is explicitly **not** part of this spec. That table is per harness/role/model/job and already joins to `daemon_jobs` on `job_id`; duplicating the score would create two values that can disagree.

### 3.5 Failure behaviour

| Condition | Behaviour |
| --- | --- |
| Scoring raises | Log at debug, record all three columns `NULL`, dispatch proceeds unchanged |
| Graphify/impact data missing | Signal 1 contributes 0 (`calculate_dispatch_impact` already returns a zero score in that case); the other five signals still score |
| No linked story | Signal 2 falls back to `_impact_targets(task)`; signal 6 contributes 0 |
| Migration has not run (older DB) | The insert catches `OperationalError: has no column named complexity`, applies the column, and retries once — the pattern `jobs.py` already uses for `capability_ratings.requested_harness` |

Scoring must add no network call and no subprocess. It is pure string and integer work over data already in hand, so its cost is effectively zero and it cannot stall a dispatch.

---

## 4. P8 — temporary quota exclusion with automatic reinstatement

### 4.1 The model

A harness is in exactly one of these states for dispatch purposes:

| State | Meaning | Dispatch behaviour |
| --- | --- | --- |
| `available` | quota known and under limit, **or unknown** | eligible |
| `excluded` | `excluded_until` is in the future | skipped for *new* dispatch; still in every routing table |
| reinstated | `excluded_until` has passed, or a probe succeeded | eligible again, no policy edit |

Four invariants, all from the decision record:

1. **Unknown quota is treated as available.** `codex` and `grok` currently report `unknown`. Treating unknown as excluded would silently remove two harnesses.
2. **A quota error flips the harness to excluded immediately** — fail fast on the first error rather than after a retry budget.
3. **A running job is never killed by an exclusion.** Exclusion gates admission only.
4. **Quota failures do not count in `capability_ratings`.** A harness that could not run is not a harness that ran badly.

Grok and Muse are never removed from `.synlynk/policy.json`'s `task_allocation`. Exclusion is a runtime state with a timestamp, never an edit to the eligibility table.

### 4.2 Schema and migration

`harness_quotas` already has `harness`, `track`, `model`, `quota_type`, `limit_tokens`, `used_tokens`, `reset_at`, `updated_at` with `UNIQUE(harness, track, model, quota_type, unit)`. P8 adds exclusion state to that table rather than creating a parallel one, so there is a single source of truth per harness/track:

```sql
ALTER TABLE harness_quotas ADD COLUMN excluded_until TIMESTAMP;
ALTER TABLE harness_quotas ADD COLUMN exclusion_reason TEXT;
ALTER TABLE harness_quotas ADD COLUMN excluded_at TIMESTAMP;
```

`exclusion_reason` is one of `quota_exhausted`, `credit_pool_exhausted`, `pace_block` — the same vocabulary `provider_pool_preflight` and the dispatch gate already use for `blocked_reason`.

`excluded_until` is set from `reset_at` when the provider reported a reset window. When it did not, it is set to `now + re_probe_interval`, a single configurable value under `capability_policy` in `.synlynk/policy.json`. Owner decision 2 in §10 picks that default.

### 4.3 Where it is enforced

Two seams, both already present:

**Admission — `synlynk/dispatch.py`, the `provider_pool_preflight` block (around line 5740).** Today this block runs `provider_pool_preflight`, and on `status == "exhausted"` it queues the job with a `blocked_reason` and returns `{"deferred": True, "retry_after": reset_at}`. P8 adds, inside the same `_begin_immediate(dconn)` transaction: write `excluded_until`, `excluded_at` and `exclusion_reason` onto that harness's `harness_quotas` rows. The deferral behaviour itself does not change — a quota-blocked job is still queued, not failed.

**Selection — `synlynk/routing.py`, `LiveQueryRouter.select`.** The eligible set is filtered by exclusion before ranking:

- Filter `eligible_harnesses` to those not currently excluded.
- If the filter empties the set, **fall back to the unfiltered set** and let the admission gate defer the job. A router that raised on an empty set would turn a recoverable wait into a hard dispatch error, and `select` already raises `ValueError` on empty input — callers do not expect to see that from a transient quota state.
- Record the filtered-out harnesses in `last_selection` under a new `excluded` key so the decision is inspectable.

Reinstatement needs no separate job. The exclusion predicate is `excluded_until IS NOT NULL AND excluded_until > now`, so the state lapses on its own the first time it is read after the timestamp passes. A successful dispatch on the harness additionally clears the three columns, which is the "or a probe succeeds" half of the rule.

### 4.4 Keeping quota failures out of capability ratings

`_write_capability_rating` in `synlynk/jobs.py` builds `quality` from test pass rate, build success, `pr_review_cycles` and rework, then inserts a row. A quota-killed job reaches it with no tests and no build, so it scores near the floor and permanently depresses that harness's rating for the task type — which then feeds `LiveQueryRouter._score`. That is the feedback loop the decision record calls out.

The fix is a single early return. `_write_capability_rating` returns without inserting when the job's terminal state is quota-attributable, determined by either:

- the job's `blocked_reason` or terminal status being `quota_exhausted` / `credit_pool_exhausted`, or
- `_log_is_provider_quota_exhausted(log_text)` returning true — the detector already exists in `dispatch.py` and already fires on `RESOURCE_EXHAUSTED` and the credit-balance sentences.

Skipping the row, rather than inserting a neutral 5.0, is the right call: a neutral row still consumes a sample against the 5-sample floor and makes a harness look calibrated on evidence that does not exist.

### 4.5 Failure behaviour

| Condition | Behaviour |
| --- | --- |
| Quota state unreadable (table missing, DB locked) | Treat as `available`; log at debug. Fail open — the admission gate is the real guard |
| Every eligible harness excluded | Router returns the unfiltered set; admission defers the job to `queued` with its `blocked_reason`, as it does today |
| `excluded_until` in the past | Predicate is false; harness is eligible; no cleanup needed |
| Provider reports a reset window far in the future (e.g. a weekly cap) | `excluded_until` honours it. No ceiling is applied — a harness that genuinely cannot run for three days should not be re-probed hourly |
| Job already running when its harness is excluded | Unaffected. Exclusion is checked at admission only |
| Clock skew / timezone | All timestamps written as naive UTC ISO-8601, matching the existing `time.strftime("%Y-%m-%dT%H:%M:%S")` convention in the dispatch quota block |

---

## 5. Tests outline

TDD per the dev charter: each test is written and seen to fail before the corresponding code exists.

**P3 — `tests/test_dispatch_complexity.py`**

1. `compute_dispatch_complexity` returns an integer in 1–10 for a representative brief, with `basis` naming every signal that contributed.
2. Clamping: a maximal input (high impact, large footprint, thin brief, implement, two risk words, unmerged deps) returns exactly 10, not 11+.
3. Floor: a minimal input (zero impact, no targets, long well-specified brief, `content` task type) returns 1, not 0.
4. Signal 3 asymmetry: an identical task with a 90-char brief scores strictly higher than with a 900-char brief naming a file and a test.
5. `resolve_dispatch_model` returns `complexity`, `complexity_basis` and `complexity_weights_version` in its dict, and `impact_score` is computed once, not twice (assert on a patched `calculate_dispatch_impact` call count).
6. Failure isolation: patch the scorer to raise; `resolve_dispatch_model` still returns a resolved model, with the three fields `None`.
7. Persistence: a dispatch writes the three columns onto its `daemon_jobs` row; against a DB missing the columns, the add-column-and-retry path fires.
8. Non-interference: for a fixed task, `resolve_model_tier`'s output is identical with and without scoring enabled.

**P8 — `tests/test_quota_exclusion.py`**

9. Unknown quota is eligible: a harness with no `harness_quotas` row is not filtered out of `LiveQueryRouter.select`.
10. First quota error excludes: `provider_pool_preflight` returning `exhausted` writes `excluded_until`, `excluded_at` and `exclusion_reason` in the same transaction as the job deferral.
11. `excluded_until` derives from `reset_at` when present, and from `now + interval` when not.
12. Router filters an excluded harness out of a multi-harness eligible set and records it in `last_selection["excluded"]`.
13. Router falls back to the unfiltered set — and does not raise — when every eligible harness is excluded.
14. Automatic reinstatement: with `excluded_until` in the past, the harness is eligible again with no write and no policy edit.
15. A successful dispatch clears the three exclusion columns.
16. A running job is not killed: no termination path is invoked when its harness is excluded mid-run.
17. `_write_capability_rating` inserts no row for a job whose `blocked_reason` is `quota_exhausted`, and none for a job whose log trips `_log_is_provider_quota_exhausted`.
18. Regression: `_write_capability_rating` still inserts normally for an ordinary failed job, so the carve-out stays narrow.
19. Grok and Muse remain present in `task_allocation` eligibility across an exclude/reinstate cycle (guards against exclusion being implemented as a policy edit).

**Shadow mode**

20. In `observe` mode, the exclusion filter logs its would-be effect and changes nothing about the selected harness.

Full-suite regression (`pytest -q`) runs on the implementation PR, not on this docs PR.

## 6. Rollout: shadow, then enforce

Both features follow the existing `.synlynk/policy.json` `*_mode` convention — `observe` / `enforce`, defaulting closed to the non-blocking value, exactly as `require_linked_goal_mode`, `cross_harness_review_required_mode` and `sub_floor_exploration_mode` already do.

| Stage | P3 | P8 | Exit criterion |
| --- | --- | --- | --- |
| 1. Shadow | Score computed and recorded. Nothing reads it. | `quota_exclusion_mode: observe`. Exclusion state is written and the filter's would-be effect logged, but the eligible set is unchanged. Rating exclusion (§4.4) is **live from stage 1** — it is a correctness fix, not a routing change. | 50 dispatches recorded; spot-check 10 scores against PM judgement; no dispatch-time regression |
| 2. Enforce | unchanged — P3 has no enforce mode, it never gates anything | `quota_exclusion_mode: enforce`. Excluded harnesses are filtered from the eligible set. | Repeat quota-error rate under 2%; at least one observed automatic reinstatement with no manual edit |
| 3. Review | At 200 scored jobs, test correlation between `complexity` and `pr_review_cycles`. **No correlation means the bands are dropped and P4 does not proceed.** | — | Reported at the next capability review |

Stage 1 → 2 is a config flip, not a deploy. Rollback for either is the same flip in reverse; the recorded columns stay and remain readable.

## 7. Risks

| Risk | Mitigation |
| --- | --- |
| **The score is a dressed-up heuristic.** Grok's point: P3's output becomes P4's training signal, so a weak score launders the same hand-assigned labels into something that looks measured. | The weights are versioned and explicitly labelled interim. The §6 stage-3 correlation check is a real kill switch — no correlation at 200 jobs means the bands are dropped, not re-tuned until they fit. |
| **Scoring drift makes history incomparable.** | `complexity_weights_version` on every row; aggregates group by it. |
| **Exclusion flapping** when quota reports `unknown` and a probe intermittently fails. | Unknown is available; exclusion requires an actual quota error; `excluded_until` is bounded below by the re-probe interval, so a flap cannot produce more than one exclusion per interval. |
| **Over-exclusion starves the fleet** — all harnesses excluded at once. | Router falls back to the unfiltered set rather than raising; admission defers rather than fails; §5 test 13 pins this. |
| **The rating carve-out is abused** — a harness escapes a bad rating by emitting a quota-ish string. | The detector is narrow (`RESOURCE_EXHAUSTED`, credit-balance sentences) and deliberately does not match a bare HTTP 429, per the comment already on `_log_is_provider_quota_exhausted`. Test 18 pins that ordinary failures still rate. |
| **Scoring slows dispatch.** | Pure in-process string/integer work over already-computed data; no network, no subprocess; wrapped in try/except. |
| **Columns added but never populated** because some dispatch path bypasses `resolve_dispatch_model`. | Coverage is itself a success criterion (§8). A sustained sub-90% reading is the signal that a path was missed. |
| **P8's admission write and the job deferral diverge** if one commits and the other does not. | Both happen inside the existing `_begin_immediate(dconn)` transaction in the dispatch quota block. |

## 8. Success criteria

From the decision record, these are the pass/fail test at the next capability review:

- **Coverage (P3):** at least 90–95% of dispatches since the migration carry a non-null `complexity` and `complexity_basis`.
- **Routing safety:** zero dispatches to a known-invalid model or a quota-excluded harness.
- **Quota hygiene (P8):** repeat quota-error failures against an already-exhausted harness under 2%, with at least one automatic reinstatement observed and no manual policy edit in either direction.
- **Correlation gate:** after 200 scored jobs, `complexity` versus `pr_review_cycles` is checked. No correlation means the bands are dropped and P4 does not proceed.

The broader outcome targets the panel set — implement/test done rate at or above 80%, cost per merged change falling against the audit baseline — are attributable mostly to P1/P2 and later to P4/P5. They are tracked at the same review but are not this spec's acceptance criteria.

## 9. Out of scope

**P4 — routing by `(task type, complexity band)`.** Extending `LiveQueryRouter`'s bucket key to `harness × task_type × band`, and the static band table from the proposal doc, are a separate spec. The panel gated P4 on three preconditions, none of which this spec satisfies or claims to: P3 scores must exist in volume, #6020 (the Codex `unpushed_branch` sandbox push gap) must be fixed and `unpushed_branch` excluded from ratings, and a band cell must reach the existing 5-sample floor. The §6 stage-3 correlation check is a fourth. P4 also owes a per-band exploration reserve so Grok and Muse are not starved by the feedback loop.

**P5 — automatic escalation retry.** One retry at the next tier on a different harness, excluding `unpushed_branch`, circuit-breaker kills, quota errors and cost-cap breaches from the trigger, within the first job's cost cap, logged as a linked row, and never handing a PR back to the implementing harness for review. P5 shares one retry ladder with P8, so **this spec builds no ladder** — P8's quota path defers to `queued` using the existing mechanism, and the P5 spec owns the ladder's construction. That is the single most important boundary between the two specs: if P8 grew a bespoke retry path here, P5 would have to unpick it.

Also out of scope: P6 (the Codex push gap, #6020), P7 (matching review depth to artefact kind), mirroring complexity onto `cost_entries`, backfilling historical jobs, and any `synlynk capability report` surface for the new columns.

---

## 10. Owner decisions

Three open questions. Tick one box per question; I read the ticks on the next tick and nothing below is actioned until then.

### Decision 1 — complexity weights for v1

**Question:** Ship the six-signal `v1` weighting in §3.2, or a deliberately simpler v1 using only task type and brief length?

**Blocked:** the P3 implementation dispatch. The scoring helper and its tests cannot be written until the signal set is fixed.

**Recommendation:** the six-signal v1 as proposed.

- [ ] **A. Six-signal v1 as proposed (§3.2)** — blast radius, footprint, brief quality, task type, risk words, dependencies.
  - *Pros:* uses signals already computed at the same call site, so marginal cost is near zero; risk words and blast radius are exactly what separated the audit's 7–8 band from its 5–6 band; a richer basis gives the stage-3 correlation check something to attribute a failure to.
  - *Cons:* six hand-chosen weights are six chances to be wrong; harder to explain a score to a human; a weak signal can mask a strong one inside a single clamped integer.
- [ ] **B. Simpler v1 — task type and brief length only.**
  - *Pros:* trivially explainable and auditable; fewer failure modes; if a two-signal score already correlates with `pr_review_cycles`, the other four were never needed.
  - *Cons:* cannot distinguish a thin brief on a schema migration from a thin brief on a typo fix, which is precisely the audit's worst cell; discards blast-radius data that is already computed.

**What happens after:** the chosen signal set is frozen as `complexity_weights_version = "v1"` and the §5 P3 tests are written against it. Either choice can be superseded by a `v2` later without rewriting history, because the version is stored per row.

<details><summary>Original text</summary>

From the proposal doc, P3: "Replace the keyword heuristic with a score recorded on the job row (new `complexity` and `complexity_basis` columns, nullable): Impact score / blast radius (existing `impact["score"]`, weight high); Files in the story footprint (story record, high); Brief length and whether it names files, tests, acceptance criteria (task text, medium); Task type (dispatch args, medium); Concurrency, state, schema, migration words (task text, medium); Dependencies on unmerged stories (story links, low). Output is a 1-10 integer plus the basis, stored with the job."

From the decision record, Claude: "Store the score and its basis, and log the weights as a version so scores stay comparable across changes." Grok: "P3's score becomes the training signal for P4; a weak automated score locks in the same circular 'fit' labels the audit used by hand."

</details>

### Decision 2 — default re-probe interval when the reset time is unknown

**Question:** When a provider reports a quota error without a reset window, should `excluded_until` default to `now + 15 minutes` or `now + 60 minutes`?

**Blocked:** the P8 implementation dispatch, and §5 tests 11 and 14 which assert on the interval.

**Recommendation:** 15 minutes.

- [ ] **A. 15 minutes.**
  - *Pros:* a harness that recovers quickly (a short rate-limit window, a transient provider error) comes back within the same working session; keeps Grok and Muse circulating, which the later exploration reserve depends on; worst case is one wasted probe job per 15 minutes per harness.
  - *Cons:* against a genuinely exhausted daily or weekly pool, it burns up to four probe dispatches an hour, each a real job that fails.
- [ ] **B. 60 minutes.**
  - *Pros:* at most one wasted probe per hour per harness; closer to the real reset granularity of a daily or weekly cap.
  - *Cons:* a harness that recovered after two minutes stays excluded for fifty-eight, which during a dense dispatch run can route a whole batch away from the best-fit harness.

**What happens after:** the value ships as a single `capability_policy` key in `.synlynk/policy.json`, so it is tunable without a code change either way. This applies **only** when the provider gave no `reset_at` — when it did, `excluded_until` honours the provider's own window and this interval is not consulted.

<details><summary>Original text</summary>

From the proposal doc, P8: "A harness that is exhausted, or above the 1.5x pace block threshold for non-critical work, is skipped for new dispatch and carries a `excluded_until` timestamp (from the reset window when known, otherwise a short re-probe interval)."

From the decision record, Agy: "P8's main risk is probe flapping when quota reports `unknown`; mitigate this with a bounded re-probe interval and by excluding quota errors from quality ratings."

</details>

### Decision 3 — do quota-error retries count toward the per-day cap?

**Question:** When a job is deferred or re-attempted because of a quota error, does that attempt consume budget against the per-day dispatch cap?

**Blocked:** nothing in this spec's implementation — P8 defers to `queued` and builds no retry ladder (§9). It blocks the **P5 spec**, which owns the shared ladder, and it needs answering now so P5 is not written against an assumption.

**Recommendation:** no — quota attempts do not count toward the per-day cap.

- [ ] **A. No — a quota-blocked attempt does not consume the per-day cap.**
  - *Pros:* consistent with the rest of P8, where a quota failure is not the harness's fault and is kept out of `capability_ratings`; a provider outage cannot silently consume a day's dispatch budget and halt real work; the attempt genuinely produced no tokens and no cost.
  - *Cons:* an unbounded number of quota-blocked attempts becomes invisible to the budget guard, so a pathological loop would not self-limit via the cap; the re-probe interval (decision 2) becomes the only brake.
- [ ] **B. Yes — every attempt counts, quota-blocked or not.**
  - *Pros:* one simple rule with no carve-out to reason about; the cap is a hard ceiling on attempts regardless of cause, which bounds any pathological loop by construction.
  - *Cons:* a single exhausted provider can consume the day's cap without a line of work being produced; contradicts the standing rule that a quota failure is a provider state, not job output; creates a second place where quota failures are penalised just after we removed the first.

**What happens after:** the answer is written into the P5 spec's ladder design as a stated constraint, and into whichever budget check reads the per-day cap. Under A, the §8 "repeat quota-error failures under 2%" metric becomes the sole guard against a probe loop, which is why decision 2's interval matters more under A than under B.

<details><summary>Original text</summary>

From the decision record, Claude: "**P5 cost multiplication.** A retry doubles spend on a hard failure. Require the retry to cost no more than the first job's cap... **P5 versus the cost-cap rule.** My memory says a cap breach is efficiency data, not a failure. A breach must not trigger escalation."

From the decision record, synthesis: "a job that fails with a quota error is retried once on the next eligible harness (shares the P5 ladder) and does not count against the failed harness's quality ratings." The quality-rating exclusion is settled; whether the *budget* cap is likewise exempt is not stated anywhere, and that is what this question asks.

</details>
