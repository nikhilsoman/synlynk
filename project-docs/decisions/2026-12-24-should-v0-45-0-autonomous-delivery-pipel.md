<!-- generated - source of truth is state.db -->
---
decision_id: dec-3a940740
topic: "Should v0.45.0 Autonomous delivery pipeline proceed as scoped, and what gates it?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should v0.45.0 Autonomous delivery pipeline proceed as scoped, and what gates it?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed, but only as a gated, staged rollout. Don't treat the scope as approved wholesale.**

I haven't read the v0.45.0 spec. This analysis rests on project memory and the recorded decisions.

**Why proceed.** The prerequisites are largely in place or in flight. Flow-control PR-A through D merged, the roadmap drop and placement CLI is shipping, and the PM Sweep design is merged. An autonomous delivery pipeline is the natural next arc toward the stated goal of full autonomous multi-agent dispatch.

**Why gate it.** Autonomy multiplies whatever failure modes already exist, and several of those are open:

1. **Autonomy mode is supervised.** The 2026-12-18 owner decision (gh:#6000) carved out no L2 autonomy. v0.45.0 can't ship anything that contradicts it without a new explicit owner decision. This is the hard gate.
2. **Cost control.** Cost-inflation incidents (#1937, $133 on a genuine job) were closed without a hard cap. The week-run caps ($3/job, $60/day, $300/week) must be enforced in code, not by discipline.
3. **Status truthfulness.** Job-status false negatives and false positives are still recurring (#1429, #1825). Circuit-breaker bugs (#5349, #5352) killed jobs that had already succeeded. An autonomous merge path built on unreliable completion signals will merge or abort the wrong things. Verify side effects directly (`gh pr view`, diff against origin/main) instead of trusting job status.
4. **Review independence.** The solo-harness cross-review gap (#5355) and the Claude review dispatch failure (#5876) mean a non-author review path isn't yet reliable. Invariants must hold structurally: no convenience exceptions, and review only after CI has COMPLETED.
5. **GOVERNS linkage.** Every autonomous story needs a goal and parent issue created at plan-save time, not at dispatch time.

**Recommended gating sequence.**
- Gate A: owner sign-off on the autonomy level, with the decision recorded and linked to the goal on the roadmap.
- Gate B: hard cost caps and the status-truthfulness fixes closed.
- Gate C: a non-author review and merge path proven end-to-end on at least 5 samples, per the empirical policy.
- Ship the first increment in observe or dry-run mode (propose but don't merge), then promote to enforce only after a clean-pass streak.

**Scope.** Split v0.45.0 so the observe-mode pipeline ships first. Defer any unattended merge authority to a follow-on release behind Gate C.

**Final position:** Proceed with v0.45.0, restructured as observe-first. The gates are the owner's autonomy decision, enforced cost caps, reliable completion signals, and a proven cross-harness review and merge path. Unattended merge authority doesn't ship until all four are met.

### agy
[model=default; version=1.6.3]

**Analysis**

As scoped in the release sequence (`docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md` and `docs/strategy/2026-12-19-release-sequence-revision.md`), **v0.45.0** extends the Advisory L1 autonomous delivery model beyond `synlynk` to external repositories in sequence: `rxcc` first (per the 2026-12-16 owner decision), then `vdowrx`, then `hitchcock`. Its core constituents are the `arc-24` phase goals (`75CE74B9`, `721333D7`, `5D639C7A`), cross-repo dispatch (`693618FF`), autonomy models (`goal-cb4e9769`), and per-project roles (`goal-06758149`).

The sequencing logic is sound: validating autonomy on one controlled external repo (`rxcc`) before fanning out prevents multiplying failure modes across three codebases. However, proceeding as a single un-gated minor release carries real risk because the underlying substrate is not yet proven unattended even inside `synlynk`:

1. **Upstream reliability and cost truth (v0.41.3–v0.42.1):** Unexplained job failures, stale capability calibration (last run 2026-09-07), empty `capability_incidents`, and ~2× cost-estimation error must be resolved before dispatching unattended across repo boundaries. Cross-repo failures amplify triage cost and silent half-states.
2. **Advisory L1 proof (v0.42.0):** PM, TPM, and MAINTAINER sweeps must run unattended inside `synlynk` with the owner touching only proposals. Without L1 working reliably in-house, exporting it to `rxcc` exports unresolved operational debt.
3. **Cross-repo dispatch and role isolation (`693618FF`, `goal-06758149`):** Autonomous delivery on external repos requires verified cross-repo dispatch semantics, per-project role boundaries, and push-capable role identity so agents cannot leak state or permissions between repositories.
4. **Sequential evidence gate inside v0.45.0:** `vdowrx` and `hitchcock` are explicitly gated on `rxcc` clearing the **L2 evidence bar**, not merely on code merge. Treating all three as parallel deliverables would violate the release contract.
5. **Goal and spec readiness:** While `v0.45.0` is well-anchored in strategy docs, `state.db` sizing and dependency tracking (including how `Goals v2` in v0.43.0 feeds outcome verification) need TPM grooming before kickoff.

**Position**

**Proceed with v0.45.0 as scoped, but conditionally gated — do not start execution until its prerequisites pass.** Treat `v0.45.0` as a staged rollout rather than a bundled release: require (a) v0.41.3 harness reliability/calibration and v0.42.0 unattended L1 operations in `synlynk` as hard entry gates, (b) verified cross-repo dispatch (`693618FF`) and per-project roles (`goal-06758149`) before touching `rxcc`, and (c) `rxcc` clearing the L2 evidence bar as a hard internal gate before `vdowrx` or `hitchcock` begins.

### codex
[model=default; version=codex-cli 0.179.0]

v0.45.0 should proceed as a staged rollout of the existing L1 delivery model. The owner selected `rxcc` as the first repository on December 16. That establishes the rollout order, while the recorded arc decision should establish the authority, budget, and promotion criteria. `rxcc` is a useful first test because it exercises both cross-repo dispatch and a Pulumi deployment through the Infra role. [December 19 release sequence](docs/strategy/2026-12-19-release-sequence-revision.md)

**Gate the first live run on an end-to-end rehearsal.** Require working cross-repo dispatch under `rxcc`’s own role identities and permissions, project-specific policy defaults, and a passing preflight on a throwaway tag. The rehearsal should demonstrate that the pipeline stops when a required approval or check is missing, resumes safely after a partial failure without duplicating side effects, and verifies the published artifacts and deployed state. Bind release approval to the exact candidate and preserve the owner’s reserved approval gates. [Autonomy recovery plan](docs/strategy/2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md)

**Gate expansion on measured `rxcc` performance.** I recommend adopting the recovery plan’s proposed threshold of five consecutive releases with human touches confined to the designated E1/E2 approvals, zero partially completed releases, and zero manual recoveries. Capture those measures in the release record. Once `rxcc` clears the threshold, bring on `vdowrx` and then `hitchcock`, with a project-specific rehearsal before each goes live. Use the L2 evidence bar to decide when L1 is ready to expand. [Proposed rollout sequence](docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md)

My vote is **approve v0.45.0 as scoped, with `rxcc` as the only initial rollout**. Record the owner’s decision and the promotion threshold, require the rehearsal before the first live run, and keep `vdowrx` and `hitchcock` gated until the `rxcc` release record meets that threshold.

## Synthesis
## Synthesis

All three panelists agree on the core answer: **proceed, staged and gated, not as one bundled release.** They differ mainly in which gates they emphasize.

**Where they converge**
- **Staged rollout with `rxcc` first.** This matches the owner's 2026-12-16 selection. `vdowrx` and `hitchcock` stay blocked until `rxcc` clears the L2 evidence bar.
- **Entry gates before touching `rxcc`.** The substrate isn't yet proven unattended inside synlynk. That means v0.41.3 reliability and calibration, and v0.42.0 advisory L1 sweeps running with the owner touching only proposals. Cross-repo dispatch (`693618FF`) and per-project roles (`goal-06758149`) also have to be verified.
- **Observe before enforce.** Claude's version is to ship the first increment in propose-only mode. Codex's version is a rehearsal on a throwaway tag. Both mean no unattended merge authority until the evidence exists.
- **Preserve the owner's reserved approval gates.** Autonomy mode stays supervised (gh:#6000) unless a new explicit owner decision changes it.

**Where they differ, and how I resolve it**
- **Promotion threshold.** Only Codex names one: 5 consecutive `rxcc` releases with human touches limited to the designated E1/E2 approvals, zero partial releases, and zero manual recoveries. Claude's 5-sample bar for the review and merge path is compatible with it. I adopt both and make the threshold part of the recorded decision.
- **Cost and status truthfulness.** Only Claude raises these: hard cost caps in code, and completion signals verified by side effects rather than job status. Agy's "cost truth" gate covers the same ground. I include them as gates, because autonomous merging on false-positive or false-negative job status is the most concrete failure risk in the project record.
- **Caveat on Claude's input.** It explicitly didn't read the spec and relied on project memory. Agy and Codex cited the strategy docs. Where they conflict, I weight the doc-grounded positions, and I use Claude's points only as additional gates, not as scope claims.

**Gates, in order**
1. **Entry (all required):**
   - v0.41.3 harness reliability and calibration are done.
   - v0.42.0 L1 sweeps have run unattended inside synlynk.
   - Cross-repo dispatch and per-project role isolation are verified.
   - Cost caps are enforced in code.
   - Status-truthfulness bugs are closed or mitigated by direct side-effect verification.
2. **First live run:** a passing end-to-end rehearsal on a throwaway tag. It must show that the pipeline halts on a missing approval or check, resumes without duplicating side effects, and verifies artifacts and deployed state. Release approval is bound to the exact candidate.
3. **Expansion:** `vdowrx`, then `hitchcock`, each with its own rehearsal, only after `rxcc` meets the promotion threshold in the release record.

Decision: Approve v0.45.0 as scoped, executed as a staged, observe-first rollout with `rxcc` as the only initial target. Execution may not begin until the entry gates above are met. Unattended merge authority and the owner's reserved approval gates stay as they are until a new explicit owner decision, and the first live run requires a passing end-to-end rehearsal. `vdowrx` and `hitchcock` stay blocked until `rxcc` completes 5 consecutive releases with human touches limited to the E1/E2 approvals, zero partial releases, and zero manual recoveries, as captured in the release record.

## Decision
Decision: Approve v0.45.0 as scoped, executed as a staged, observe-first rollout with `rxcc` as the only initial target. Execution may not begin until the entry gates above are met. Unattended merge authority and the owner's reserved approval gates stay as they are until a new explicit owner decision, and the first live run requires a passing end-to-end rehearsal. `vdowrx` and `hitchcock` stay blocked until `rxcc` completes 5 consecutive releases with human touches limited to the E1/E2 approvals, zero partial releases, and zero manual recoveries, as captured in the release record.

> Signatures: see 2026-12-24-should-v0-45-0-autonomous-delivery-pipel.json
