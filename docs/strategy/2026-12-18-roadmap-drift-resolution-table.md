# Roadmap drift resolution table (gh:#5962)

Status: Proposed, pending owner review (assigned to nikhilsoman)
Source: `synlynk roadmap check` on 2026-12-18 from a worktree at origin/main (5ba0443d), a snapshot. Updated 2026-12-19 after PR #6027 (shipped/done exemption) and QA review: live `ARC_NO_DECISION` is now 12 (5 in 2b, 6 in 2c, plus `v0.44.0` in 2b). Snapshot: 23 findings (4 `DECISION_GOAL_UNPLACED`, 19 `ARC_NO_DECISION`). The count was 22 when #5962 was filed; the extra finding is `goal-aa48c456`, which carries two decisions and so counts twice.

No change in this document alters the roadmap. Each row is a proposal; the owner ticks the category answers on #5962 and I then apply them.

## 1. Unplaced goals (4 findings, 3 goals)

| Finding | Goal | Goal status / placement | Proposed fix |
| --- | --- | --- | --- |
| dec-026ffa30, dec-1ea791ac | goal-aa48c456 "Keep the capability & cost metric real" | active / `unresolved` | Place on the arc that owns measured routing, v0.42.1 ("Measured routing and cost truth"): `synlynk roadmap add`. Two findings clear at once. |
| dec-aee26f54 | goal-20bb3987 "Pre-launch Synaptic AI Capability Index as standalone" | active / `unresolved` | Place as `post_launch` (GTM item, not part of the core release train). Needs owner confirmation of intent. |
| dec-29b55fe1 | goal-e79062e8 "Developer Experience v2.0" | planned / `unplaced` | Already noted at v0.42.0 in memory; place at v0.42.0 if still intended, otherwise `post_launch`. |

## 2. Arcs whose goal has no approved decision (19 findings)

All 19 goal ids exist in `goals`; none has a linked decision at all (0 decisions of any status). They fall into three groups.

### 2a. Already shipped or done (8): exemption SHIPPED in #6027 (2026-12-19)

arc-10, arc-12, arc-15, arc-2, arc-5, arc-6, arc-8 are `shipped` (goal-85656c82 on arc-2 is also `done`); arc-4 is still `planned` but its goal-23e395fa is `done`.

Their authority is historical: the work is released. Shipped: `ARC_NO_DECISION` now ignores arcs whose derived status is `shipped` and goals whose status is `done` or `historical`, mirroring the exemption `DECISION_GOAL_UNPLACED` already has (#5972). These 8 rows no longer appear in `synlynk roadmap check`; no owner tick is needed for them.

### 2b. Active or planned work with a real goal id (6): need a decision, not an exemption

| Arc | Goal | What it is | Proposed fix |
| --- | --- | --- | --- |
| arc-25 | goal-a222b393 | Charter v3.0 Schema Unification (active) | Record the decision that approved it: `synlynk decide --record --goal goal-a222b393`, citing the existing spec. |
| v0.42.0 | goal-d407aadc | Muse eligible, correctly identified, isolated harness (active) | Same: link the Muse activation decision from the activation stack PRs (#5825-#5832). |
| v0.41.3 | phase-goal-7F671A29 | TPM and MAINTAINER sweeps operational | Link the PM Sweep design decision (PR #5875/#5878, panel recorded 2026-12-13). |
| v0.41.1 | arc-goal-A261CE28 | Governed release approval gate (#5895) | Link the spec decision recorded with PR #5896. |
| v0.41.2 | arc-goal-E83E0F86 | Release hardening and package publish | Needs a decision (not yet recorded); record when its spec is drafted. |
| v0.44.0 | goal-19738500 | Domain Pack Creator and Updater (graph-first v4), planned | Link the decision recorded for the pack content mode and v4 spec (2026-12-18 decision files). Added after QA review; not in the 2026-12-18 snapshot. |

### 2c. Auto-generated `arc-goal-*` placeholders on planned or in-progress arcs (6): propose owner triage

arc-20 (Core + Personal GA and Task Receipt Handover Ledger, in progress), arc-22 (Fly Dev Boost), arc-24 (Multi-Repo Autonomous Engine), v0.15.0 ("Feature Release", generic title), v0.42.1 (Measured routing and cost truth), v1.0.0 (General availability).

These ids look generated when the arc was created, not authored. Proposal: for each, either (a) record a decision confirming the arc as planned, or (b) drop the arc if it is obsolete. v0.15.0 titled only "Feature Release" is the likeliest to drop. The owner decides per arc; I do not guess intent.

## 3. Owner answers needed (category level)

1. ~~Exempt shipped/done goals~~ (2a): already shipped in #6027; no answer needed.
2. Section 1 placements: confirm aa48c456 to v0.42.1, 20bb3987 to `post_launch`, e79062e8 to v0.42.0.
3. Section 2c: keep or drop each of the six arcs (arc-20, arc-22, arc-24, v0.15.0, v0.42.1, v1.0.0).

Section 2b needs no owner input beyond recording the already-made decisions; I can do it as a follow-up PR.
