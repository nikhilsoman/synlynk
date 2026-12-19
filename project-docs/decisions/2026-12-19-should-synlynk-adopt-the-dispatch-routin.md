<!-- generated - source of truth is state.db -->
---
decision_id: dec-00dfc543
topic: "Should synlynk adopt the dispatch routing changes P3 (complexity score recorded at dispatch), P4 (route by task type and complexity band using the existing 5-sample floor), P5 (one automatic escalation retry on failure at next tier on a different harness) and P8 (temporary quota exclusion with automatic reinstatement, Grok and Muse stay eligible)? Read docs/strategy/2026-12-18-dispatch-model-fit-audit.md (last 100 dispatches: Haiku 0 of 22 implement done, invalid agy opus-4-6-thinking 0 of 4, Grok reviews 18 of 19 done at about 0.30 USD, Codex 12 of 13 implement jobs unpushed_branch) and docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md on branch chore/dispatch-model-fit-audit (PR 6018). P1 and P2 are already approved and dispatched. Evaluate risks, sequencing, whether band routing overfits a 100-job sample, and what the measurable success criteria should be."
date: 2026-12-19
panel: [claude, agy, grok]
status: approved
---

## Topic
Should synlynk adopt the dispatch routing changes P3 (complexity score recorded at dispatch), P4 (route by task type and complexity band using the existing 5-sample floor), P5 (one automatic escalation retry on failure at next tier on a different harness) and P8 (temporary quota exclusion with automatic reinstatement, Grok and Muse stay eligible)? Read docs/strategy/2026-12-18-dispatch-model-fit-audit.md (last 100 dispatches: Haiku 0 of 22 implement done, invalid agy opus-4-6-thinking 0 of 4, Grok reviews 18 of 19 done at about 0.30 USD, Codex 12 of 13 implement jobs unpushed_branch) and docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md on branch chore/dispatch-model-fit-audit (PR 6018). P1 and P2 are already approved and dispatched. Evaluate risks, sequencing, whether band routing overfits a 100-job sample, and what the measurable success criteria should be.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Recommendation: adopt P3, P4, P5 and P8, in a staged order. Ship P4 in shadow mode first, and don't let the static band table drive routing until data supports it.**

**Where the evidence is thin.** The audit's big losses come from defects P1 and P2 already fix: Haiku as the fallthrough, the invalid Agy model, and Codex's reasoning tier being the same as its fast tier. The 100-job sample can't justify a per-band routing table. The band table cuts it into 3 bands × several task types × 4+ harnesses, and most cells will hold fewer than 5 samples. Complexity scores in the sample were also hand-assigned by the PM, so the bands are subjective. Two findings are confounded. Codex's "12 of 13 unpushed_branch" is a sandbox push bug (#6020), not a quality signal. Grok's 18 of 19 reviews come mostly from band 1-3 docs work, so they say little about code review.

**Sequencing.**
1. **P3 first.** It is cheap and nullable. It makes every later decision measurable. Store the score and its basis, and log the weights as a version so scores stay comparable across changes.
2. **P8 in parallel.** It is independent of the others and removes certain waste. Two guards matter. Unknown quota counts as available, and a quota error flips the harness to excluded immediately. Quota failures must not count against `capability_ratings`.
3. **P5 once P3 and P8 are in.** P5 and P8 share one retry ladder, so build it once.
4. **P4 last, in two steps.** First record what the band router *would* pick without acting on it. Enable it only after the pairs it uses reach the 5-sample floor. The static table stays a labelled interim default, as the policy already says for `task_allocation`. Don't add a new threshold.

**Risks.**
- **P5 cost multiplication.** A retry doubles spend on a hard failure. Require the retry to cost no more than the first job's cap, and skip it when the failure is deterministic (a brief or spec defect). A different harness can also hit the same task-level problem.
- **P5 versus the cost-cap rule.** My memory says a cap breach is efficiency data, not a failure. A breach must not trigger escalation.
- **Retry identity.** A retry must not break the cross-harness review rule, which excludes the harness of any PR number named in the brief. Check that escalation doesn't hand the same implementer back to review.
- **Escalation attribution.** Log the retry as a linked row so the first harness isn't blamed for the escalation's cost, and the second isn't credited for work it only finished.
- **P4 feedback loop.** Routing by measured results starves low-sample harnesses. Grok and Muse need exploration, so reserve a small share of jobs per band for them, in line with the policy that exhaustion is only temporary.

**Success criteria, measured on the next 100 dispatches.**
- Done rate for implement/test at or above 80%, from about 45% now.
- Cost per merged change down by a stated percentage, which is the real target. Per-job cost may rise.
- Zero dispatches to a known-invalid or quota-excluded harness.
- Escalation retries succeed at least 50% of the time, and at most 15% of jobs use one.
- At least 90% of jobs carry a complexity score. After 200 jobs, check whether score correlates with `pr_review_cycles`. If it doesn't, drop the bands.

**Position:** Adopt all four. Ship P3 and P8 now, then P5. Run P4 in shadow mode and gate its activation on the 5-sample floor and the P3 correlation check, not on this audit.

### agy
[model=default; version=1.5.29]

**Analysis**

**Overfitting and P4:** Enabling live band routing (`harness × task_type × complexity band`) immediately would overfit the 100-job audit. In the audit, complexity (1–10) was a post-hoc PM heuristic, and splitting 100 jobs across task types, harnesses, and three bands leaves most buckets below the 5-sample floor (for example, `gemini-4-hydrogen-high` had 2 jobs, `claude-sonnet-5` had 1, and `grok-4.6` had 3). Furthermore, 12 of 13 Codex `implement` jobs ended `unpushed_branch` due to a sandbox push-path gap (#6020) rather than model quality. Until #6020 is resolved and `unpushed_branch` is excluded from `capability_ratings`, live band routing risks misranking Codex.

**Sequencing and Risks:**
1. **P3 and P8 first:** P3 (recording `complexity` and `complexity_basis` at dispatch) is low-risk observability and a prerequisite for P4. P8 (temporary `excluded_until` state with automatic reinstatement) is immediately needed so Grok and Muse remain eligible without wasting dispatches on exhausted accounts. P8's main risk is probe flapping when quota reports `unknown`; mitigate this with a bounded re-probe interval and by excluding quota errors from quality ratings.
2. **P5 second:** One automatic escalation retry at the next tier on a different harness cuts manual rerouting once P1/P2 eliminate the deterministic 0/22 Haiku and 0/4 `claude-opus-4-6-thinking` failures. Its primary risk is double-spending when failure is environmental (`unpushed_branch` or broken repo tests) rather than model weakness; enforce the per-job cost cap and do not trigger cross-harness retries on push-path failures.
3. **P4 last:** Adopt P4's static band table as an interim default (replacing the single `review: codex` entry, where 3 of 8 docs reviews hit the breaker), but defer live `LiveQueryRouter` band switching until P3 collects clean post-P1/P2/#6020 data.

**Measurable Success Criteria** (over the next 100–200 dispatches):
- **Observability (P3):** ≥95% of dispatches record non-null `complexity` and `complexity_basis`.
- **Quota hygiene (P8):** Repeat quota-error failures on an already-exhausted harness drop below 2%, with automatic reinstatement verified.
- **Escalation yield (P5):** ≥50% of single-retry escalations reach `done` within the per-job cost cap.
- **Outcome economics (P4):** Total cost per merged change falls and median `pr_review_cycles` holds steady or improves relative to the baseline audit.

**Recommendation**

I recommend **adopting P3 and P8 immediately, adopting P5 with an environmental-failure guard, and deferring live P4 band routing** until P3 accumulates clean, post-#6020 samples across bands. Use P4's static table only as an interim default so Grok and Muse stay eligible without overfitting a 100-job heuristic audit.

### grok
[model=default; version=grok 1.0.112 (87734434fd21)]

I'll read the audit and proposal docs on the dispatch-routing branch, then give a panel recommendation on P3–P5 and P8.

## Decision panel: P3, P4, P5, P8

The audit’s damage is mostly defaults and invisible complexity, not harness quality: Haiku 0/22 implement, invalid Agy opus-thinking 0/4, Grok reviews 18/19 at ~$0.30, Codex 12/13 `unpushed_branch` (#6020). P1/P2 already attack the largest losses. The remaining question is how much routing machinery to add on a 100-job, PM-scored sample.

**Risks.** P3’s score becomes the training signal for P4; a weak automated score locks in the same circular “fit” labels the audit used by hand. P4’s key is harness × task_type × band, so cells stay sparse for a long time and the static table can dominate while looking “data-driven.” P5 can double spend on infra failures (breaker, push gap, quota) unless those statuses are excluded from the ladder and from quality ratings. P8 is lower risk if quota errors skip ratings and never kill running jobs; treating `unknown` as available is right, with fail-fast exclusion on the first quota error.

**Sequencing.** Ship P3 and P8 with or right after P1/P2. Hold P5 until P1/P2 are live so retries do not climb out of broken defaults, and exclude `unpushed_branch` / breaker / quota from the retry trigger. Keep P4’s static table advisory until P3 has populated scores and #6020 stops poisoning Codex implement ratings; only then let the 5-sample floor override the table per band.

**Overfit.** Yes for P4 if the audit table becomes permanent policy. The 5-sample floor is the right guard: below floor, static prior; at floor, measured medians. Do not treat the 100-job hand scores as ground truth for enforcement.

**Success criteria (next ~100 jobs after P3):** ≥95% of jobs have `complexity` + `complexity_basis`; zero deny-listed model dispatches; implement FAST-default rate near zero without `--model`; cost per merged change down vs pre-P2 (fewer redo loops); P5: ≤1 auto-retry, retry-success rate tracked, no rating hit for quota/`unpushed_branch`; P8: exhausted harnesses skipped and auto-reinstated with zero manual policy edits; P4: band cells that hit n≥5 beat the static prior on median `pr_review_cycles` and `total_cost_usd` without routing thrash.

**Position:** Approve P3 and P8 now. Approve P5 with infra/quota/`unpushed_branch` excluded from the ladder and from ratings. Defer P4 live band routing until P3 data and #6020 exist; keep the audit table as an interim static prior under the existing 5-sample floor, not as enforced policy from this sample alone.

## Synthesis
## Synthesis

All three panelists agree on the core points, and they differ only on how to word P4.

**Evidence.** The audit's biggest losses are defaults and configuration defects: Haiku 0 of 22, the invalid Agy model 0 of 4, and Codex 12 of 13 `unpushed_branch`, which is the #6020 sandbox push bug rather than a model-quality signal. P1 and P2 already address most of these. A 100-job sample with PM-assigned complexity scores can't support a harness × task type × band table, because most cells will fall under the 5-sample floor. The Grok 18 of 19 review result mostly reflects docs work.

**Disagreement.**
- Claude would run P4 in shadow mode, logging the band router's pick without acting on it.
- Agy and Grok would defer live P4 and use the static table as an interim prior.
- These are compatible. Shadow logging adds data without changing routing.

**Sequencing.**
1. **P3 and P8, now.**
   - P3 is nullable and makes every later decision measurable. Store `complexity`, `complexity_basis` and a weights version.
   - P8 is independent. Unknown quota counts as available, and the first quota error excludes the harness immediately. Reinstatement is automatic and uses a bounded re-probe interval.
   - Quota errors never count against `capability_ratings`.
2. **P5, after P1/P2 are live and P3/P8 are in.**
   - It shares one retry ladder with P8.
   - Allow at most one retry, on a different harness at the next tier.
   - Environmental and policy failures must not trigger it: `unpushed_branch`, circuit-breaker kills, quota errors, and cost-cap breaches. Per the standing rule, a cap breach is efficiency data, not a failure.
   - The retry must stay within the first job's cost cap.
   - Log the retry as a linked row, so the first harness isn't blamed for it and the second isn't credited for work it only finished.
   - The retry must not hand a PR back to the implementing harness for review. This matters because the review brief excludes harnesses by PR number.
3. **P4, last, in two steps.**
   - Step 1 is the static band table plus shadow logging, labelled an interim default. It adds no new threshold beyond the existing 5-sample floor.
   - Step 2 is live band switching through `LiveQueryRouter`, only for cells that reach n≥5. It also requires #6020 to be fixed and `unpushed_branch` excluded from ratings.
   - Reserve a small exploration share per band so Grok and Muse aren't starved by the feedback loop.

**Success criteria, measured over the next 100–200 dispatches.**
- **P3:** at least 95% of jobs carry `complexity` and `complexity_basis`. After 200 jobs, check whether score correlates with `pr_review_cycles`. If it doesn't, drop the bands.
- **P1/P2 baseline:** zero dispatches to deny-listed models, and no implement job defaulting to a fast tier without an explicit `--model`.
- **P8:** repeat quota-error failures on an exhausted harness fall below 2%. Exhausted harnesses are skipped and auto-reinstated with no manual policy edits.
- **P5:** at least 50% of escalations reach `done` within the cost cap, and no more than 15% of jobs use one. There are no rating penalties for quota or push-path failures.
- **P4:** cells at n≥5 beat the static prior on median `pr_review_cycles` and `total_cost_usd`, with no routing thrash.
- **Overall:** implement/test done rate of at least 80%, up from about 45%. Cost per merged change falls against the audit baseline. Per-job cost may rise.

Decision: Adopt P3, P4, P5 and P8 in staged order. Ship P3 and P8 now, then P5 once P1/P2 are live. P5 is limited to one retry on a different harness within the original cost cap, and quota, `unpushed_branch`, circuit-breaker and cost-cap-breach failures are excluded from the trigger and from capability ratings. P4 starts as shadow logging plus a static band table labelled as an interim default. It does not drive live routing until P3 has populated scores, #6020 is fixed, and a band cell reaches the existing 5-sample floor. Live band routing is also gated on a check that complexity score correlates with `pr_review_cycles`. Grok and Muse stay eligible throughout, with a small reserved exploration share and temporary exclusion only, never removal. The success criteria above are the pass/fail test for the next review.

## Decision
Decision: Adopt P3, P4, P5 and P8 in staged order. Ship P3 and P8 now, then P5 once P1/P2 are live. P5 is limited to one retry on a different harness within the original cost cap, and quota, `unpushed_branch`, circuit-breaker and cost-cap-breach failures are excluded from the trigger and from capability ratings. P4 starts as shadow logging plus a static band table labelled as an interim default. It does not drive live routing until P3 has populated scores, #6020 is fixed, and a band cell reaches the existing 5-sample floor. Live band routing is also gated on a check that complexity score correlates with `pr_review_cycles`. Grok and Muse stay eligible throughout, with a small reserved exploration share and temporary exclusion only, never removal. The success criteria above are the pass/fail test for the next review.

> Signatures: see 2026-12-19-should-synlynk-adopt-the-dispatch-routin.json
