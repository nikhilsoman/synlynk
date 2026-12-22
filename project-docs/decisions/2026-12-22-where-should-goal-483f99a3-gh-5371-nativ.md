<!-- generated - source of truth is state.db -->
---
decision_id: dec-5e350d2d
topic: "Where should goal-483f99a3 (gh:#5371 Native Skill) sit on the roadmap: v0.44.0 arc parallel non-gating to Core+Personal, earlier, or parked post-launch? Context: 0 code nodes, 29 docs, external lanes Agy-only, reliability/measurement loop is priority 1."
date: 2026-12-22
panel: [claude, codex, agy]
status: approved
---

## Topic
Where should goal-483f99a3 (gh:#5371 Native Skill) sit on the roadmap: v0.44.0 arc parallel non-gating to Core+Personal, earlier, or parked post-launch? Context: 0 code nodes, 29 docs, external lanes Agy-only, reliability/measurement loop is priority 1.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Recommendation: place goal-483f99a3 in the v0.44.0 arc as a parallel, non-gating lane. Don't pull it earlier, and don't park it post-launch.**

**Why not earlier.** Reliability and measurement is priority 1, and the Core+Personal path is what gates launch. Pulling Native Skill forward would compete for the same review and merge capacity. Our own history shows that capacity is the real constraint: the PR #6094 stall and the cross-harness review gate both point to it. The goal also has 0 code nodes and 29 docs. It is still a design and planning artifact, so nothing is ready to ship early. Several decisions are still open too (the domain-pack content mode revision, and the eval that should gate a pack). Moving it earlier would force those decisions before the measurement loop can inform them.

**Why not parked post-launch.** Parking it has costs:
- Native Skill is about distribution, since it lets synlynk's behavior reach harnesses as installed skills. Deferring it past launch means we ship without the surface that makes the product portable across harnesses. That is the harness-independence thread (gh:#2126).
- External lanes are Agy-only nodes with their own quota, outside the central Claude, Codex and Grok budget. Docs-heavy and skill-authoring work suits that lane, and it is otherwise idle capacity. Parking the goal wastes it.
- The roadmap-drift gate treats unplaced goals as findings. "Parked post-launch" with no arc is more likely to cause drift than an explicit parallel slot.

**Conditions that keep it safe:**
1. **Non-gating is explicit.** The v0.44.0 release criteria must not depend on this goal. If it slips, the release ships anyway.
2. **Agy-only execution.** Review stays central, and the cross-harness+model review rule still applies. Agy implements and a different harness reviews. The review load is small because the output is mostly docs.
3. **Code-node gate.** No dispatch until the eval-gate decision is recorded and at least one measured baseline exists from the reliability loop. Until then the lane stays at spec and plan only.
4. **Review checkpoint.** At v0.44.0 mid-arc, check delivered stories against the Core+Personal critical path. If Native Skill is consuming central review slots, demote it to post-launch then, with data.

**Position:** Put goal-483f99a3 in the v0.44.0 arc as a parallel, non-gating lane. Run it only on the Agy-only external lane. Hold code dispatch until the eval-gate decision is recorded and the reliability baseline exists. Revisit at mid-arc and demote to post-launch if it competes with Core+Personal for central review capacity.

### codex
[model=default; version=codex-cli 0.179.0]

Native Skill should have a planned slot because it gives operators a shared procedure layer across harnesses. Bringing it forward would compete with the reliability and measurement loop, which has the stronger claim on engineering and verification capacity. The goal has 29 documents and zero tracked code nodes. Main already contains a partial skill tree, but Stage 0 still requires install and refresh behavior, host compliance checks, and verification that the documented procedures point to code-enforced gates. The document count gives us material to scope the work. It does not establish delivery readiness. [Native Skill initiative](/Users/nikhilsoman/dev/synlynk/docs/strategy/2026-12-11-native-skill-initiative.md)

A v0.44.0 parallel slot gives Stage 0 a planning window while protecting Core+Personal. The Agy-only external lanes make capacity a real constraint even when the dependency graph shows parallel work. Before dispatch, reconcile the stale ready stories against the revised Stage 0 plan, size the remaining integration and verification work, and confirm Agy capacity. If Native Skill draws capacity from the reliability loop or the Core+Personal critical path, defer the unfinished work past launch and release Core+Personal on its own criteria.

The December 16 release proposal lists Native Skill under v0.43.0 and Domain Pack Creator and Updater under v0.44.0. A placement decision should explicitly reconcile that proposal and supersede the obsolete v0.39.0 slot so planning and dispatch use the same target. [Proposed release sequence](/Users/nikhilsoman/dev/synlynk/docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md)

My vote is to **place goal-483f99a3 in the v0.44.0 arc as a parallel, non-gating track alongside Core+Personal**. Keep reliability and measurement first, and use post-launch as the fallback if Stage 0 readiness or Agy capacity slips.

### agy
[model=default; version=1.6.1]

### Analysis

The given state of **goal-483f99a3 (gh:#5371 Native Skill)**—**0 code nodes, 29 docs, external lanes Agy-only**, while the **reliability/measurement loop is priority 1**—makes the roadmap placement straightforward when evaluated against risk, sequencing, and capacity.

**Why "earlier" is the wrong choice:**
Pulling a zero-code, documentation-heavy initiative ahead of Core+Personal directly competes with priority 1 (the reliability and measurement loop). Because Native Skill has no code foundation yet, accelerating it would divert engineering and review capacity into speculative implementation before the telemetry needed to evaluate skill performance, regressions, and reliability actually exists. Shipping an unmeasured surface area early only compounds operational debt.

**Why "parked post-launch" is too conservative:**
With 29 docs already authored, significant design and alignment work is paid for. Fully parking the goal risks doc rot and forces a cold-start context reload after launch. Because the external lanes are **Agy-only**, there is also a natural containment boundary: exploratory or foundational work can be isolated without pulling cross-harness capacity away from Core+Personal or blocking the critical path.

**Why "v0.44.0 arc, parallel non-gating to Core+Personal" fits best:**
This option preserves momentum on the 29-doc investment while strictly protecting priority 1. Making it **non-gating** guarantees that Core+Personal and the reliability/measurement loop dictate the v0.44.0 release schedule. Running it in parallel allows Agy-only lanes to convert the existing docs into a minimal, measurable first slice (or testable scaffolding) without becoming a release blocker. If capacity tightens or priority 1 slips, the non-gating status lets the team pause Native Skill cleanly with zero schedule fallout.

### Recommendation

Place **goal-483f99a3 (gh:#5371 Native Skill)** in the **v0.44.0 arc as a parallel, non-gating track alongside Core+Personal**, strictly gated by spare capacity so it never steals cycles from the reliability/measurement loop. Keep execution scoped to Agy-only lanes with explicit exit criteria tied to measurement readiness; if it threatens priority 1 milestones, defer its remaining scope to post-launch automatically without delaying v0.44.0.

## Synthesis
The three panelists reached the same recommendation. They differ on the guardrails that keep it safe.

**Where they agree**
- **Not earlier.** The reliability and measurement loop is priority 1, and Core+Personal gates launch. The goal has 0 code nodes and 29 docs, so it isn't ready to ship. Pulling it forward would compete for the same review and merge capacity.
- **Not parked post-launch.** Parking risks doc rot and leaves the goal unplaced, which the roadmap-drift gate flags. The Agy-only external lanes have their own quota and don't draw on central Claude/Codex/Grok budget, so they are otherwise idle capacity.
- **Placement.** A parallel, non-gating lane in the v0.44.0 arc, run on the Agy-only external lane.

**Guardrails from each panelist**
- **Claude:**
  - v0.44.0 release criteria must not depend on this goal.
  - No code dispatch until the eval-gate decision is recorded and a measured baseline exists from the reliability loop.
  - Check at mid-arc. If the goal is consuming central review slots, demote it to post-launch.
  - The cross-harness+model review rule still applies, so Agy implements and a different harness reviews.
- **Codex:**
  - Before dispatch, reconcile the stale ready stories against the revised Stage 0 plan.
  - Size the remaining integration and verification work, and confirm Agy capacity.
  - The 2026-12-16 release proposal lists Native Skill under v0.43.0, and the old v0.39.0 slot is obsolete. The placement decision should explicitly supersede both, so planning and dispatch use one target.
- **Agy:**
  - Run the goal only on spare capacity.
  - Set exit criteria tied to measurement readiness.
  - If it threatens priority 1 milestones, defer the remaining scope automatically, with no change to the v0.44.0 date.

**Points to reconcile**
- Codex says the December 16 proposal puts Native Skill in v0.43.0. The other two panelists assume it is unplaced or in v0.44.0. The decision record should name which slot it supersedes. I haven't checked that proposal myself.
- Claude gates dispatch on the eval-gate decision. Codex gates it on reconciling the stale stories. These don't conflict, so I'd keep both as pre-dispatch conditions.

Decision: Place goal-483f99a3 (gh:#5371 Native Skill) in the v0.44.0 arc as a parallel, non-gating lane alongside Core+Personal. It runs only on the Agy-only external lane, with central cross-harness+model review. It must not gate the v0.44.0 release, and it must not compete with the reliability and measurement loop (priority 1). Before any code dispatch, three things must hold. The eval-gate decision must be recorded, and a measured baseline from the reliability loop must exist. The stale ready stories must be reconciled against the revised Stage 0 plan, with Agy capacity confirmed. The record must also state which earlier slot it supersedes (the obsolete v0.39.0 slot and the v0.43.0 listing in the 2026-12-16 proposal). Until those conditions are met, the lane stays at spec and plan only. At mid-arc, check delivered stories against the Core+Personal critical path. If Native Skill is drawing central review capacity or Agy capacity slips, defer its remaining scope to post-launch automatically, with no change to the v0.44.0 date.

## Decision
Decision: Place goal-483f99a3 (gh:#5371 Native Skill) in the v0.44.0 arc as a parallel, non-gating lane alongside Core+Personal. It runs only on the Agy-only external lane, with central cross-harness+model review. It must not gate the v0.44.0 release, and it must not compete with the reliability and measurement loop (priority 1). Before any code dispatch, three things must hold. The eval-gate decision must be recorded, and a measured baseline from the reliability loop must exist. The stale ready stories must be reconciled against the revised Stage 0 plan, with Agy capacity confirmed. The record must also state which earlier slot it supersedes (the obsolete v0.39.0 slot and the v0.43.0 listing in the 2026-12-16 proposal). Until those conditions are met, the lane stays at spec and plan only. At mid-arc, check delivered stories against the Core+Personal critical path. If Native Skill is drawing central review capacity or Agy capacity slips, defer its remaining scope to post-launch automatically, with no change to the v0.44.0 date.

> Signatures: see 2026-12-22-where-should-goal-483f99a3-gh-5371-nativ.json
