<!-- generated - source of truth is state.db -->
---
decision_id: dec-e62e46fb
topic: "What eval should gate whether a domain pack's content (mobile_applications 1.0.0, the shipped reference pack: 2 stacks, 1 function, schema 3) gives a synlynk workspace expert-level domain knowhow in architecture, tool choice, workflows and best practices, beyond the structural checks already in the plan? Consider: expert-rubric review by independent harnesses, task-based A/B (workspace with pack vs without on realistic mobile tasks, scored by blinded graders), coverage checklist against authoritative sources, and decision-quality probes (does the pack steer toward correct stack/tooling trade-offs). Recommend a concrete, repeatable eval design, a pass threshold, how it re-runs on every pack update, and its cost bound. Context: continuous eval framework design exists at docs/superpowers/specs/ (d75ef777 Phase 1)."
date: 2026-12-18
panel: [claude, agy, grok]
status: approved
---

## Topic
What eval should gate whether a domain pack's content (mobile_applications 1.0.0, the shipped reference pack: 2 stacks, 1 function, schema 3) gives a synlynk workspace expert-level domain knowhow in architecture, tool choice, workflows and best practices, beyond the structural checks already in the plan? Consider: expert-rubric review by independent harnesses, task-based A/B (workspace with pack vs without on realistic mobile tasks, scored by blinded graders), coverage checklist against authoritative sources, and decision-quality probes (does the pack steer toward correct stack/tooling trade-offs). Recommend a concrete, repeatable eval design, a pass threshold, how it re-runs on every pack update, and its cost bound. Context: continuous eval framework design exists at docs/superpowers/specs/ (d75ef777 Phase 1).

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: gate on a layered eval, with the task-based A/B as the deciding layer and cheap checks in front of it.**

**Analysis.** Each option measures something different, and each fails alone:
- A coverage checklist is cheap and deterministic. It proves the pack mentions things, not that it steers well.
- Expert-rubric review catches errors and omissions. It is subjective, and reviewers tend to reward a pack that sounds thorough.
- Decision-quality probes test the pack's real job, which is changing choices. They are only as good as the answer key.
- A task-based A/B is the only layer that measures uplift. It is also the most expensive and noisy.

**Design (four tiers).**
1. **Coverage (free, every update).** Build a checklist of about 60 items from pinned authoritative sources: Apple HIG and Swift docs, Android developer docs, Flutter and React Native docs, and the OWASP MASVS. Cover architecture, tooling, workflows, release and signing, testing, and security. Gate at ≥85% coverage, with no uncovered "critical" items.
2. **Decision probes (cheap).** Write 20 scenarios with a fixed key, for example "offline-first app, small team, needs iOS and Android: which stack and why?". Each probe has an acceptable-answer set and known traps such as outdated tooling. Run each with and without the pack, 3 samples each. Gate at ≥80% correct with the pack and a ≥15-point lift over baseline.
3. **Task A/B (the decider).** Use 8 realistic tasks, such as scaffolding a feature, setting up CI and release, or fixing a lifecycle bug. Run each arm 3 times. Have 2 blinded graders from harnesses other than the executor's score each output against a fixed rubric. Gate at a mean uplift ≥ +0.5 on a 5-point scale, with a paired bootstrap CI excluding 0 and no task regressing by more than 0.3.
4. **Expert rubric (nightly or per release only).** Two independent harnesses of different families review the pack against the rubric. A critical flaw is a hard fail. Disagreement between them escalates to a human.

**Re-run.** Use the Phase 1 continuous eval framework (d75ef777). Tiers 1 and 2 run on every pack-content diff in CI. Tier 3 runs only when the pack hash changes in a release candidate. Tier 4 runs at release. Pin the grader model and prompts, store the baseline arm and results keyed by pack hash, and flag any grader-version change as a recalibration event.

**Cost bound.** Tier 3 is about 8 tasks × 3 runs × 2 arms plus grading, or roughly 100 calls. Cap the total at about $25 per full run and about $2 for tiers 1 and 2. Abort a run that exceeds 1.5× budget. This is a bound, not a failure, per the cost-cap policy.

**Final position.** Adopt the A/B uplift on blinded graders as the gating criterion, with decision probes as a mandatory pre-gate. Coverage and rubric review are advisory and cheap-fail only. A pack ships only when probes pass and the A/B shows statistically credible uplift with no regression.

### agy
[model=default; version=1.5.29]

Structural schema validation only proves a pack parses; it cannot verify whether `mobile_applications` (1.0.0) imparts expert-level mobile engineering judgment. Evaluating the four options against synlynk’s Phase 1 Continuous Eval Framework ([2026-12-16-continuous-eval-framework-design.md](file:///Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md))—which mandates deterministic checks first and cross-harness judges only for fuzzy properties—points to a **two-tier gating eval** rather than a single heavy test.

**Analysis of Mechanisms:**
- **Coverage checklists** against authoritative sources (Android/Compose and Apple/SwiftUI guides) are cheap and deterministic, catching blind spots (e.g., `mobile_applications` 1.0.0 currently defines only one competency per stack), but they measure presence, not reasoning lift.
- **Decision-quality probes** paired with **independent cross-harness rubric review** directly test whether the pack’s 1,500-token context slice steers an agent toward sound architecture, tool choice, workflows, and anti-pattern avoidance over a bare model.
- **Blinded task-based A/B** gives the highest-fidelity signal on realistic execution, but running full repository tasks on every patch update is too slow and expensive.

**Recommended Eval Design & Re-run Cadence:**
Every pack update (triggered automatically by content-digest change in the Creator/Updater `qa` gate) runs **Tier 1**:
1. *Deterministic Source Coverage*: Verify 100% of required core domain topics map to non-stale evidence claims.
2. *Decision-Quality Probe Suite*: Run 10 fixed mobile trade-off scenarios (with-pack vs. no-pack), scored blindly by two independent, non-authoring harnesses on a 0–3 rubric across architecture, tooling, workflows, and anti-patterns.

On **minor/major version bumps** (or reference-pack release), **Tier 2** adds a **4-task blinded A/B suite** (2 Android/Kotlin, 2 iOS/Swift realistic tasks) combining deterministic build/test checks with blinded cross-harness grading. Post-activation, Phase 1’s continuous `eval_stage_event` (`loops`, `role_yield`, rework) monitors production drift.

**Pass Thresholds & Cost Bounds:**
- *Tier 1*: 100% core coverage; ≥ 80% probe rubric score; ≥ +15% lift over no-pack baseline; zero anti-pattern regressions. Cost bound: **≤ $0.50/update**.
- *Tier 2*: Pack wins or ties no-pack on ≥ 75% of tasks with ≥ +15% net quality lift. Cost bound: **≤ $5.00/release**.

**Position:** Gate every domain pack update on deterministic authoritative-source coverage plus a cross-harness decision-quality probe suite (≤ $0.50/run), and gate minor/major or reference-pack promotions on a blinded 4-task A/B eval (≤ $5.00/run) backed by Phase 1 continuous production telemetry.

### grok
[model=default; version=grok 1.0.112 (87734434fd21) [stable]]

I'll ground the recommendation in the existing continuous-eval spec and the mobile_applications pack shape before recommending a gate.

The continuous-eval spec admits an eval only when it drives a decision, keeps graders deterministic unless the property is fuzzy, and then requires a judge harness different from the one that produced the work. Phase 1 spends nothing on model calls. Pack activation is a promotion decision: the eval should return `promote`, `hold`, or `demote` and leave the pointer swap to a human. Any model probe stays inside the RSI bounds: at most $5, a recorded pack digest, `task_hash`, harness, model, and config hash, and a gain of at least 10 points with no regression.

`mobile_applications` 1.0.0 is two stacks and one function, with a few rules on Compose hoisting, SwiftUI data flow, and Gradle, adb, and Xcode tooling. That pack can steer a trade-off. It cannot carry a full screen-implementation contest: harness skill would dominate, and compiling or running instrumented tests would break the $5 cap. Three layers fit the framework.

A citation checklist is the deterministic pre-gate, re-run on every update at no model cost. Every rule, anti-pattern, and tool must point at a pinned Android, Apple, or tool-doc source whose content hash still matches. A frozen 12-item decision-quality bank, six items per stack, is the knowhow gate. Each item is a short trade-off: state owner, tool, or test layer. One arm receives the pack sub-slice; the other receives `software_generic` or an empty context. A different harness, blind to the arm, scores against a human gold key the pack author does not own: correct, acceptable, incorrect, or harmful. Pass means at least 10 of 12 correct-or-acceptable on the pack arm, at most one harmful mark, and at least a 10-point lift over the baseline with no rise in harmful marks. Anything else is `hold`. An unchanged canonical digest skips the model run. Any edit to a competency, rule, tool, or anti-pattern re-runs the full bank. The cap is $5 per pack version and $25 per week, logged as `category='rsi'`. A task-level with/without build stays a quarterly sample under that same cap.

Gate expert knowhow on that decision-quality bank. Use the citation checklist as the pre-gate and cross-harness blinded scoring as the grader. Keep the full task comparison as a sampled follow-up, not the activation bar.

## Synthesis
Decision synthesis for the `mobile_applications` pack eval gate.

**Where the three agree**
- Every position puts a deterministic, zero-model-cost check in front of any model-graded one.
- Every position compares a pack arm against a no-pack arm.
- Every position uses blinded graders from a different harness than the executor, which matches the Phase 1 framework (d75ef777).

**Where they differ**
- **Gating layer:** Claude makes the task A/B the decider. Agy gates every update on probes and puts the A/B at minor/major bumps. Grok gates on probes and keeps the A/B as a sampled follow-up.
- **Cost bound:** the bounds are $25, $0.50/$5 and $5 per pack version.

I side with Grok and Agy on the gate. This pack is small: 2 stacks, 1 function, and a handful of rules on Compose, SwiftUI and the build tooling. On a full-screen implementation task, harness skill would swamp the pack's effect. Grading it would also run into the framework's $5 RSI cap. The pack's job is to steer trade-offs, so a decision-quality bank measures that directly.

**Eval design**
1. **Pre-gate (free, every update).**
   - Every rule, anti-pattern and tool must cite a pinned authoritative source (Android, Apple or tool docs) whose content hash still matches.
   - Core topics must have no uncovered critical items.
   - Any failure here stops the run before model spend.
2. **Gate: decision-quality bank.**
   - 12 frozen trade-off items, 6 per stack, covering state ownership, tool choice, test layer and workflow.
   - A human gold key, owned by someone other than the pack author, grades each item as correct, acceptable, incorrect or harmful.
   - Each item runs with the pack and without it (`software_generic` or empty context).
   - A harness and model different from the executor's score both arms, blind to which is which.
   - **Pass:** at least 10 of 12 correct-or-acceptable with the pack, and at most 1 harmful mark. The pack arm must also beat the baseline by at least 2 items (about 17 points), with no rise in harmful marks.
   - **Output:** `promote`, `hold` or `demote`. A human swaps the pointer, as the framework requires.
3. **Advisory, not gating.**
   - **Task A/B:** 4 tasks (2 Android, 2 iOS), run at release candidates and as a quarterly sample. It uses deterministic build and test checks plus blinded cross-harness grading.
   - **Expert rubric:** two harnesses of different families review the pack at release. A critical factual flaw escalates to a human.
   - Neither can block activation alone.

**Re-run rules**
- An unchanged canonical digest skips the model run.
- Any edit to a competency, rule, tool or anti-pattern re-runs the full bank.
- The harness, model, prompts, pack digest and config hash are pinned and recorded. A grader or key change triggers recalibration.
- A fifth of the bank is held out and rotated each release so the pack can't be tuned to the key.
- Phase 1 `eval_stage_event` telemetry (loops, rework) watches for drift after activation.

**Cost bound**
- The bank costs at most $5 per pack version and $25 per week, logged as `category='rsi'`.
- The advisory A/B and rubric run under a separate release budget of about $5 per release.
- Going over 1.5× budget aborts the run and returns `hold`. That is an efficiency signal, not a failure.

Decision: Gate activation of `mobile_applications` on a frozen 12-item decision-quality bank graded blind by a different harness against a human gold key. It passes only with at least 10 of 12 correct-or-acceptable, at most 1 harmful mark, and a lift of at least 2 items over the no-pack baseline. A free citation and coverage pre-gate runs first on every update, and an unchanged digest skips the model run. Spend is capped at $5 per pack version and $25 per week. The task A/B and cross-family expert rubric are advisory release and quarterly samples, not gates, because at this pack size they cost more and add noise without adding signal.

## Decision
Decision: Gate activation of `mobile_applications` on a frozen 12-item decision-quality bank graded blind by a different harness against a human gold key. It passes only with at least 10 of 12 correct-or-acceptable, at most 1 harmful mark, and a lift of at least 2 items over the no-pack baseline. A free citation and coverage pre-gate runs first on every update, and an unchanged digest skips the model run. Spend is capped at $5 per pack version and $25 per week. The task A/B and cross-family expert rubric are advisory release and quarterly samples, not gates, because at this pack size they cost more and add noise without adding signal.

> Signatures: see 2026-12-18-what-eval-should-gate-whether-a-domain-p.json
