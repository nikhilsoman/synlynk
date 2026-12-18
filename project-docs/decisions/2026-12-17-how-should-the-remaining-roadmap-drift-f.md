<!-- generated - source of truth is state.db -->
---
decision_id: dec-37768a16
topic: "How should the remaining roadmap drift findings (gh:#5962) be resolved: 7 decisions linked to goals classified historical or legacy (goal-d3333441 done v0.24.0, goal-eacab0dc done GOVERNS enforcement, goal-aa48c456, goal-20bb3987, goal-e79062e8) with placement_status unplaced or unresolved, and 14 roadmap arcs (2,4,5,6,8,10,12,15,20,22,24,25,v0.41.1,v0.42.0) claiming a goal with no approved decision. Options: (A) extend the drift gate to treat completed/historical goals as placed; (B) add roadmap placements and decisions per goal; (C) hybrid: historical done goals exempt, active legacy goals placed on a roadmap phase, arcs get one batch decision recorded against their goals. Recommend one with rationale and a per-goal action table."
date: 2026-12-17
panel: [claude, agy, codex]
status: approved
---

## Topic
How should the remaining roadmap drift findings (gh:#5962) be resolved: 7 decisions linked to goals classified historical or legacy (goal-d3333441 done v0.24.0, goal-eacab0dc done GOVERNS enforcement, goal-aa48c456, goal-20bb3987, goal-e79062e8) with placement_status unplaced or unresolved, and 14 roadmap arcs (2,4,5,6,8,10,12,15,20,22,24,25,v0.41.1,v0.42.0) claiming a goal with no approved decision. Options: (A) extend the drift gate to treat completed/historical goals as placed; (B) add roadmap placements and decisions per goal; (C) hybrid: historical done goals exempt, active legacy goals placed on a roadmap phase, arcs get one batch decision recorded against their goals. Recommend one with rationale and a per-goal action table.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Analysis**

The drift gate exists to catch decisions or arcs that point at goals with no live planning home. Two different populations are flagged, and they need different treatment.

**Population 1: 7 decisions on historical/legacy goals.** For goals already `done` (goal-d3333441 shipped v0.24.0, goal-eacab0dc GOVERNS enforcement), "unplaced" is not drift. The goal's work is complete, and placing it on a roadmap phase would invent a future commitment. The gate is wrong to flag these. Fixing the gate (option A's idea) is correct here. The exemption should key on goal status (`done`/`historical`), not on a blanket list, so it stays principled. For the still-active legacy goals (goal-aa48c456, goal-20bb3987, goal-e79062e8), exemption would hide real unplaced work. Per memory, goal-e79062e8 is already slated for v0.42.0, so placement is cheap. These need an arc then phase placement (option B behaviour).

**Population 2: 14 arcs claiming a goal with no approved decision.** Writing 14 separate decisions is ceremony without information. Most are old arcs (2–25, v0.41.1, v0.42.0) whose scope was settled long ago. A single batch decision that explicitly ratifies "these arcs ↔ these goals" gives an auditable approval without fabricating 14 deliberations. Risk: `decide --record` leaves `goal_id` NULL (gh:#5792), so the batch decision must be verified to actually link each goal, or the gate will still flag all 14.

**Why not pure A:** it silences the gate on active goals and the arcs population, which weakens the invariant. Memory says no convenience exceptions to gates. **Why not pure B:** high effort for completed goals, and it forces fake placements.

**Per-goal action table**

| Item | Action |
|---|---|
| goal-d3333441 (done) | Exempt via gate: status done is treated as placed |
| goal-eacab0dc (done) | Same exemption |
| goal-aa48c456 | Verify status. If active, place on a phase. If done, exempt |
| goal-20bb3987 | Same as above |
| goal-e79062e8 | Place at v0.42.0 (already identified) |
| 14 arcs | One batch decision listing arc↔goal pairs. Then verify `goal_id` is populated on the record, not NULL |
| Gate code | Add status-based exemption with a test. Don't exempt unplaced active goals |

**Position:** I recommend **Option C (hybrid)**. Narrowly extend the gate so goals with status `done`/`historical` count as placed. Place the remaining active legacy goals on real roadmap phases. Record one batch decision for the 14 arcs, and confirm each decision's goal link persisted (watch gh:#5792). This resolves all 21 findings without weakening the gate for live work or inventing 14 decisions.

### agy
[model=default; version=1.5.29]

### Analysis

Resolving the remaining roadmap drift findings (`gh:#5962`) requires balancing auditability with low operational overhead:

- **Option A** (exempt completed/historical goals in the drift gate) cleanly handles finished history, but leaves active/unresolved legacy goals and the 14 decisionless roadmap arcs unaddressed.
- **Option B** (per-goal placements and individual decisions) maximizes granularity, but forces retroactive roadmap placement onto already-shipped work and creates 14 redundant decision ceremonies.
- **Option C (Hybrid)** separates historical fact from active governance:
  1. **Exempt historical `done` goals** in the drift gate so shipped work is not artificially re-placed onto current phases.
  2. **Place active legacy goals** onto an explicit roadmap phase (or close/exempt them if verification shows they are already `done` or superseded).
  3. **Record one batch approved decision** covering the 14 roadmap arcs (`2, 4, 5, 6, 8, 10, 12, 15, 20, 22, 24, 25, v0.41.1, v0.42.0`) against their linked goals, satisfying the decision-linkage invariant in a single auditable step.

### Per-Goal & Arc Action Table

| Target | Classification / State | Action |
| :--- | :--- | :--- |
| `goal-d3333441` | Historical (`done`, v0.24.0) | Exempt via drift gate (`done` = no active placement needed). |
| `goal-eacab0dc` | Historical (`done`, GOVERNS enforcement) | Exempt via drift gate (`done` = no active placement needed). |
| `goal-aa48c456` | Legacy (unplaced/unresolved) | If active, place on target roadmap phase; if `done`, exempt. |
| `goal-20bb3987` | Legacy (unplaced/unresolved) | If active, place on target roadmap phase; if `done`, exempt. |
| `goal-e79062e8` | Legacy (unplaced/unresolved) | If active, place on target roadmap phase; if `done`, exempt. |
| 14 Roadmap Arcs (`2,4,5,6,8,10,12,15,20,22,24,25,v0.41.1,v0.42.0`) | Claiming goals without approved decision | Record one batch approved decision linked to all 14 arcs' goals. |

### Recommendation

**I recommend Option C (Hybrid).** It eliminates false-positive drift on completed historical goals (`goal-d3333441`, `goal-eacab0dc`), enforces real roadmap accountability for any still-active legacy goals (`goal-aa48c456`, `goal-20bb3987`, `goal-e79062e8`), and closes the 14-arc decision gap with a single, auditable batch decision rather than high-churn boilerplate.

### codex
[model=default; version=codex-cli 0.174.0]

The 21 remaining findings in [#5962](https://github.com/nikhilsoman/synlynk/issues/5962) cover two obligations: placing work that still has a roadmap commitment and documenting why each arc claims its goal. Option A addresses completed work, but a blanket historical exemption could hide active commitments and would leave all 14 arc findings open. Option B gives every goal an explicit record, but backfilling placements for shipped work adds misleading roadmap entries.

| Goal | Proposed action |
|---|---|
| `goal-d3333441` | Exempt both linked decisions from the placement check after verifying completion in v0.24.0. Keep their links to the delivery record. |
| `goal-eacab0dc` | Exempt the linked decision for completed GOVERNS enforcement. Keep any ongoing GOVERNS obligation tracked through its sustain loop. |
| `goal-aa48c456` | Place under measured routing and capability metrics, proposed for v0.42.1. Reuse the two existing decisions. |
| `goal-20bb3987` | Place the public Capability Index under the proposed v1.0.0 GA phase and reuse its existing decision. |
| `goal-e79062e8` | Put DevEx v2.0 in an explicitly parked roadmap phase, consistent with the draft release sequence. Reuse `dec-29b55fe1` and reconcile the older v0.42.0 claim. |

The phase targets come from the [proposed release sequence](docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md) and require confirmation. For arcs 2, 4, 5, 6, 8, 10, 12, 15, 20, 22, 24, 25, v0.41.1, and v0.42.0, approve one batch decision that lists each arc and its verified goal. Correct stale goal IDs before linking. The current check reads one `goal_id` per decision row, so record an audited approval link for every distinct goal, using per-goal records referencing the batch if needed. [Decision-linking gap #5792](https://github.com/nikhilsoman/synlynk/issues/5792)

**I recommend C.** Limit the exemption to verified completed work, give active legacy goals explicit placements, and use one approval to reconcile the 14 arcs with traceable links. Rerun `synlynk roadmap check` to verify that all 21 targeted findings clear.

## Synthesis
All three panelists chose Option C (hybrid), so the only real work is reconciling the details.

**Where they agree**
- **Historical done goals** (goal-d3333441, goal-eacab0dc): "unplaced" isn't drift for finished work. Placing it on a roadmap phase would invent a future commitment. The gate should treat goals as placed when their status is `done` or `historical`.
- **The 14 arcs:** writing 14 separate decisions would be ceremony without new information. One batch decision that ratifies each arc↔goal pair is enough.
- **Why not A or B alone:** A silences the gate on active goals and leaves all 14 arc findings open. B forces fake placements for shipped work.

**Where they differ**
- **Active legacy goals** (goal-aa48c456, goal-20bb3987, goal-e79062e8). Claude and Agy only say to verify status, then place or exempt. Only Codex proposes specific phases:
  - goal-aa48c456 → v0.42.1.
  - goal-20bb3987 → v1.0.0 GA.
  - goal-e79062e8 → a parked phase.
  - Codex took these from the draft release sequence in `docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md` and says they need confirmation.
- **goal-e79062e8:** Claude's memory says it is already slated for v0.42.0. Codex wants it parked and the older v0.42.0 claim reconciled. This conflict has to be resolved before placing it.
- **Decision linking:** Claude and Codex both flag gh:#5792, where `decide --record` leaves `goal_id` NULL. Codex adds that the gate reads one `goal_id` per decision row. A single batch decision therefore won't clear 14 findings unless a goal link persists for each distinct goal.

**Synthesis**
The hybrid has three parts:
1. Add a gate rule that exempts goals whose status is `done` or `historical`. It should key on status, not a hardcoded list, and it needs a test showing that active unplaced goals are still flagged.
2. Place the three active legacy goals on real phases. Verify each goal's status first, using Codex's proposed phases as the starting point, and settle the goal-e79062e8 v0.42.0-versus-parked conflict explicitly.
3. Record one batch decision for the 14 arcs. Correct any stale goal IDs first. Create a per-goal link or record for each distinct goal, referencing the batch. Then rerun `synlynk roadmap check` and confirm all 21 findings clear.

**Decision:** Adopt Option C (hybrid). Extend the drift gate so goals with status `done` or `historical` count as placed (goal-d3333441, goal-eacab0dc), with a test confirming active unplaced goals are still flagged. Verify the status of goal-aa48c456, goal-20bb3987 and goal-e79062e8. Place any that are active on roadmap phases, using Codex's proposals (v0.42.1, v1.0.0 GA, a parked phase) as candidates pending confirmation. Resolve the v0.42.0-versus-parked conflict for goal-e79062e8 before placing it. Record one batch decision covering the 14 arcs (2, 4, 5, 6, 8, 10, 12, 15, 20, 22, 24, 25, v0.41.1, v0.42.0) against their goals, with stale goal IDs corrected first. Give each distinct goal a persisted link, working around gh:#5792 as needed. Close out by rerunning `synlynk roadmap check` and confirming all 21 findings clear.

## Decision
**Decision:** Adopt Option C (hybrid). Extend the drift gate so goals with status `done` or `historical` count as placed (goal-d3333441, goal-eacab0dc), with a test confirming active unplaced goals are still flagged. Verify the status of goal-aa48c456, goal-20bb3987 and goal-e79062e8. Place any that are active on roadmap phases, using Codex's proposals (v0.42.1, v1.0.0 GA, a parked phase) as candidates pending confirmation. Resolve the v0.42.0-versus-parked conflict for goal-e79062e8 before placing it. Record one batch decision covering the 14 arcs (2, 4, 5, 6, 8, 10, 12, 15, 20, 22, 24, 25, v0.41.1, v0.42.0) against their goals, with stale goal IDs corrected first. Give each distinct goal a persisted link, working around gh:#5792 as needed. Close out by rerunning `synlynk roadmap check` and confirming all 21 findings clear.

> Signatures: see 2026-12-17-how-should-the-remaining-roadmap-drift-f.json
