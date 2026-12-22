<!-- generated - source of truth is state.db -->
---
decision_id: dec-9383330d
topic: "Given synlynk's verified state on 2026-12-22 (measurement loop stale, sweeps not at L2, Native Skill 0 code, 210/417 specs without code, JHS Bifrost POC pending, Core+Personal launch now readiness-gated not date-gated), which finite goals and which combination of the 8 ranked priorities in docs/strategy/2026-12-22-retrospective-vs-gil-priority-list.md should be the Q1 2027 plan? Compare against the release sequences in docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md and 2026-12-19-release-sequence-revision.md and propose 2-3 coherent approaches with a recommendation, each with exit criteria. (Grok seat temporarily excluded: 402 quota, re-seat when restored.)"
date: 2026-12-22
panel: [claude, codex, agy]
status: approved
---

## Topic
Given synlynk's verified state on 2026-12-22 (measurement loop stale, sweeps not at L2, Native Skill 0 code, 210/417 specs without code, JHS Bifrost POC pending, Core+Personal launch now readiness-gated not date-gated), which finite goals and which combination of the 8 ranked priorities in docs/strategy/2026-12-22-retrospective-vs-gil-priority-list.md should be the Q1 2027 plan? Compare against the release sequences in docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md and 2026-12-19-release-sequence-revision.md and propose 2-3 coherent approaches with a recommendation, each with exit criteria. (Grok seat temporarily excluded: 402 quota, re-seat when restored.)

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: Approach B (Reliability-first, with a capped Bifrost POC), exited by measured gates rather than dates.**

**Approach A: Follow the 12-19 sequence as written.** This runs v0.41.3 → v0.42.0 → v0.42.1 → v0.43.0 Goals v2 → v0.44.0 Native Skill. It is coherent, and each release makes the next cheaper. The problem is that its exits are release labels. The verified state shows this is the same failure the 12-16 retro described: a green status that can't be trusted. Calibration was last run on 2026-09-07, `capability_incidents` is empty, and 210 of 417 specs have no code. Shipping Goals v2 on a stale measurement loop would build a ledger on unverified data.

**Approach B: Autonomy-first, with Bifrost as a side track (recommended).** Q1 covers priorities 1, 2, 3, 4, and 6, and priority 5 only in its smallest form.
- **Priority 1 (measurement loop):** first and blocking. It has the cheapest exit criteria and everything else depends on it.
- **Priority 2 (sweeps at L2):** gated on priority 1 passing. This needs a superseding decision on #6000. I'd supersede it with a staged rule: L2 for docs and low-risk merges only.
- **Priority 3 (conformance-gated routing):** must land before any gateway model enters routing.
- **Priority 4 (Bifrost POC):** run in parallel, but cap it to connectivity plus one governed dispatch. A customer is waiting, and it is mostly configuration. It must not enter routing until priority 3 lands.
- **Priority 6 (Core+Personal readiness gate):** adopted as the gate, with its 14-day clean window and zero unexplained failures in the last 50 jobs. This replaces a date.
- **Priority 5 (planning framework):** only doc status headers and spec TTL, which are cheap and address the 210 specs without code. Goals v2 (v0.43.0) slips to Q2 unless the measurement exit passes early.
- **Priority 7 (Native Skill and packs):** stays on the external Agy lanes as non-gating, after the lane installs are repaired.
- **Priority 8:** parked.

**Approach C: Preview-first.** Dev Preview as soon as the readiness criteria pass, with install and onboarding work pulled forward. This is attractive for external proof. But the sweeps aren't at L2 and the clean-machine install is unverified, so a stranger-facing release would expose the exact reliability gap the retro identified. I'd treat it as the Q2 outcome of B, not a competing plan.

**Exit criteria for Q1 (B):**
1. Calibration is under 14 days old, and under 5% of failures lack a reason.
2. Cost estimates are within 25% on a sample of 20 jobs.
3. The three sweeps run unattended for 14 days.
4. The Bifrost POC is demonstrated for the JHS meeting.
5. Conformance preflight is enforced in code.

**Recommendation:** adopt B. It reorders the 12-19 sequence so that v0.42.1 (measured routing) pulls ahead of v0.42.0 and Goals v2 slips to Q2. Gate each step on the measured exit criteria. Re-seat Grok once its quota is restored, and re-check the plan then.

### codex
[model=default; version=codex-cli 0.179.0]

The December 16 sequence put reliability and advisory operations ahead of Native Skill and Domain Packs, with public preview after cross-repo and hosted work. The December 19 revision kept v0.41.3 supervised under #6000, added Goals v2 before the feature releases, and moved Native Skill and Domain Packs to external lanes. The December 22 evidence supports making preview independent of those later releases. Stale calibration, empty incident capture, and sweeps below L2 are immediate gaps. Native Skill’s zero code and the December 14 snapshot showing 210 of 417 specs without mapped code argue for limiting new commitments.

- **Measured autonomy with a bounded customer pilot.** Commit to priorities **1–4 and 6**, take only the doc index and 60-day spec triage from **5**, keep **7** optional on repaired external lanes, and verify the concepts in **8** before parking them. Exit measurement with calibration under 14 days old, a real incident recorded, fewer than 5% of failed jobs missing reasons, and cost estimates within 25% across 20 jobs. Recheck quota freshness. Once the owner explicitly supersedes #6000 for docs and low-risk merges, demonstrate all three sweeps using GitHub steering. Gate the JHS pilot on conformance and dispatch preflight, then close it with connectivity and one governed dispatch. Ship preview after 14 consecutive days meeting the measurement thresholds, unattended sweeps with owner involvement limited to proposals and checkboxes, zero unexplained failures in the last 50 jobs, clean macOS and Linux install and first-run checks, and no open Sev1.
- **Enterprise-led quarter.** Lead with **1, 3, and 4**, run **2** in supervised or advisory mode under #6000, and retain **6** as the launch gate. Exit with the same measurement thresholds, a JHS-reviewed governed dispatch receipt and documented go/no-go, and repeatable runs of all three advisory sweeps. Defer **5 and 7**, and verify and park **8**. This prioritizes customer evidence while pushing out the L2 demonstration and preview.

**I recommend measured autonomy with the bounded JHS pilot.** It gives Q1 finite outcomes even if preview readiness takes longer than March. Keep broader Goals v2 and feature delivery outside the quarter’s commitments, preserve the existing GA gates, and re-seat Grok when its quota is restored.

### agy
[model=default; version=1.6.1]

Comparing the prior sequences against verified 2026-12-22 reality exposes a structural flaw: both [2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+retro-gil-priorities/docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md) and [2026-12-19-release-sequence-revision.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+retro-gil-priorities/docs/strategy/2026-12-19-release-sequence-revision.md) push Core+Personal public preview to the end (`v0.47.0` / `v0.48.0`), behind unbuilt layers like Native Skill (0 code nodes) and hosted services. While the 12-19 revision wisely collapsed shipped patches (`v0.41.0`–`v0.41.2`), inserted Goals v2, and offloaded Native Skill/Domain Packs to external lanes, continuing that march on a stale 2026-09-07 calibration, empty `capability_incidents`, and 210/417 unimplemented specs risks compounding unverified status.

Three coherent Q1 2027 approaches emerge from [2026-12-22-retrospective-vs-gil-priority-list.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+retro-gil-priorities/docs/strategy/2026-12-22-retrospective-vs-gil-priority-list.md):

1. **Reliability-First Gate (Priorities 1, 2, 3, 6; defer 4, 5, 7, 8):** Freeze new feature tracks to close the measurement loop, bring PM/TPM/MAINTAINER sweeps to staged L2 (superseding `gh:#6000` for docs/low-risk merges only) with `#6069` GitHub steering, and enforce conformance-gated routing (`#5992`). **Exit criteria:** calibration <14 days old, non-empty `capability_incidents`, <5% unexplained failures, cost MAE ≤25% (n=20), zero unexplained failures across the last 50 jobs, clean macOS/Linux install, and 14 consecutive unattended sweep days.
2. **Dual-Track Reliability + Bifrost POC (Priorities 1, 2, 3, 6 + time-boxed 4 & light 5; park 8, defer 7):** Same reliability spine and Core+Personal readiness gate as Approach 1, adding only a strictly time-boxed JHS Bifrost POC (`#6096`, connectivity plus one governed dispatch) and 60-day spec-TTL pruning to halt the 210/417 spec-debt bleed. **Exit criteria:** all Approach 1 gates, plus one verified governed Bifrost dispatch and automated TTL archive/approval flags on stale `proposed` docs.
3. **Full 12-19 Sequence in Parallel (Priorities 1–7):** Execute reliability, Bifrost, Goals v2 (`v0.43.0`), and external-lane Native Skill simultaneously. **Exit criteria:** Approach 2 gates plus Goals v2 foundation stories merged and broken lane installs (`ceeborg`, `j8fuel`) repaired.

I recommend **Approach 2 (Dual-Track Reliability + Bifrost POC)** as the Q1 2027 plan. It honors the empirical gap—closing the measurement loop and proving reliable autonomy before shipping headline features—while still meeting a live customer need (`#6096`) and curbing spec sprawl (Priority 5) without dragging Core+Personal behind Native Skill or hosted services. Native Skill/Domain Packs (Priority 7) should stay non-gating until Approach 1's 14-day readiness gate holds, and the three unverified zero-code concepts (Priority 8) should be parked once confirmed.

## Synthesis
## Synthesis

**All three seats converge.** None of them recommends following the 12-19 sequence as written (Approach A in Claude's framing, Approach 3 in Agy's). Its exits are release labels, and it would put Goals v2 on a stale measurement loop. All three also agree on the following:
- **Reliability spine:** priorities 1, 2, 3 and 6 are the core of Q1.
- **Bifrost POC:** priority 4 runs as a bounded POC (connectivity plus one governed dispatch). It cannot enter routing until conformance-gated routing (priority 3) is enforced.
- **Priority 5:** only the doc status headers and the 60-day spec TTL, aimed at the 210/417 specs with no code.
- **Priority 7:** Native Skill and packs stay on the external Agy lanes and don't gate anything.
- **Priority 8:** verify the three zero-code concepts, then park them.
- **Core+Personal launch:** gated on readiness, not on a date.
- **Grok:** re-seat it when its quota is restored, and re-check the plan then.

**Where they differ:**
- **Ordering:** Claude moves measured routing (v0.42.1) ahead of v0.42.0. Codex and Agy leave the release ordering alone and just gate on the measurement thresholds. I take Claude's ordering, because every later step depends on trustworthy measurement.
- **Enterprise-led option:** Codex's alternative (priorities 1, 3, 4 with sweeps advisory-only) is the fallback if the owner won't supersede #6000. It's weaker, because it pushes the L2 demonstration and preview out.
- **Agy's reliability-only option:** it defers the Bifrost POC. I reject that because a customer is waiting and the POC is mostly configuration.

**Q1 2027 plan: measured autonomy with a bounded Bifrost POC**
1. **Measurement loop (priority 1), first and blocking:**
   - Calibration is under 14 days old.
   - `capability_incidents` contains a real recorded incident.
   - Under 5% of failed jobs lack a reason.
   - Cost estimates are within 25% across 20 jobs.
2. **Conformance-gated routing (priority 3):** the preflight is enforced in code.
3. **Sweeps at staged L2 (priority 2):**
   - This is limited to docs and low-risk merges, with GitHub steering (#6069).
   - It needs an explicit owner decision superseding #6000, which I can't make.
   - Exit: all three sweeps run unattended for 14 days, with owner involvement limited to proposals and checkboxes.
4. **JHS Bifrost POC (priority 4), parallel and time-boxed:** exit is connectivity plus one governed dispatch with a receipt and a go/no-go note.
5. **Light planning hygiene (priority 5):** doc status headers, the generated index, and the 60-day spec TTL.
6. **Core+Personal readiness gate (priority 6):**
   - Zero unexplained failures in the last 50 jobs.
   - Clean macOS and Linux install and first-run checks.
   - No open Sev1.
   - The 14-day clean window above.
7. **Out of Q1 commitments:** Goals v2 (v0.43.0) slips to Q2 unless the measurement exit passes early. Native Skill stays non-gating on repaired lanes (ceeborg, j8fuel).

Decision: Adopt the measured-autonomy plan as the Q1 2027 plan. Reliability comes first (measurement loop, conformance-gated routing, staged-L2 sweeps, and a readiness-gated Core+Personal preview). A capped JHS Bifrost POC runs in parallel but stays out of routing until conformance enforcement lands. Planning hygiene is limited to doc headers and spec TTL. Goals v2 moves to Q2, Native Skill and packs stay non-gating on external lanes, and the three zero-code concepts are verified and parked. Every step exits on the measured criteria above, not on a date. The staged-L2 step is blocked until Nikhil explicitly supersedes #6000. If they decline, fall back to the enterprise-led variant with sweeps advisory-only. Re-run the panel when Grok is re-seated.

## Decision
Decision: Adopt the measured-autonomy plan as the Q1 2027 plan. Reliability comes first (measurement loop, conformance-gated routing, staged-L2 sweeps, and a readiness-gated Core+Personal preview). A capped JHS Bifrost POC runs in parallel but stays out of routing until conformance enforcement lands. Planning hygiene is limited to doc headers and spec TTL. Goals v2 moves to Q2, Native Skill and packs stay non-gating on external lanes, and the three zero-code concepts are verified and parked. Every step exits on the measured criteria above, not on a date. The staged-L2 step is blocked until Nikhil explicitly supersedes #6000. If they decline, fall back to the enterprise-led variant with sweeps advisory-only. Re-run the panel when Grok is re-seated.

> Signatures: see 2026-12-22-given-synlynk-s-verified-state-on-2026-1.json
