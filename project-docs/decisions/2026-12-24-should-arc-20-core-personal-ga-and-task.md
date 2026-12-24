<!-- generated - source of truth is state.db -->
---
decision_id: dec-fd460e80
topic: "Should arc-20 Core + Personal GA and Task Receipt Handover Ledger stay on the roadmap as scoped, and in what order relative to neighbouring arcs?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should arc-20 Core + Personal GA and Task Receipt Handover Ledger stay on the roadmap as scoped, and in what order relative to neighbouring arcs?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Caveat:** I haven't inspected the arc-20 spec or the roadmap rows. This analysis rests on the arc names and on project memory.

**Analysis**

The two items have different risk profiles.

- **Core + Personal GA** is a scope boundary. It says the single-user, local-first substrate is production-ready. GA scoped to Personal fits the product position in memory: local-first first, Team/Enterprise later through the NATS gate and sync. It avoids promising multi-tenant guarantees.
- **Task Receipt Handover Ledger** is a verifiable record of what a harness did and what it handed off. That matches the "intent-transmission gap" test in the product identity memo. It also targets problems the project has hit repeatedly:
  - jobs reporting success without real side effects (#202, #1377, #5352);
  - wrong-PR-target false negatives (#5349);
  - missing cost provenance for reviewers.

  A receipt is the structural fix, not more discipline. That fits the "invariants always hold" rule.

**Ordering risk**

The ledger is a dependency of a trustworthy GA, not a post-GA extra. If GA ships first, the receipt schema will probably change afterward. Receipts also feed the cost-capture and `pr check` provenance paths. The ledger should therefore land before the GA label, or at minimum its schema should be frozen before GA.

Two other points affect ordering:

- Several adjacent efforts are still open: PM Sweep, the Team/Enterprise gate, and the roadmap drop and placement work (#6127, #5792). Arc-20 should sit behind the roadmap integrity work and the sweep roles. Those define how receipts get consumed.
- GA needs a defined exit checklist, such as install, `doctor` clean, the README sync gate, and a stable `status --json` contract. Without one, GA will absorb unbounded scope.

**Recommendation**

Keep both on the roadmap. Reorder them and tighten the scope:

1. Place the Task Receipt Handover Ledger first, or as GA's gating sub-goal. Scope it to a minimal schema, emission from `dispatch_agent`, and `pr check` consumption.
2. Place Core + Personal GA second. Make its scope explicit: single-user only, with the exit criteria written down. Defer Team/Enterprise claims to a later arc.
3. Sequence both after the roadmap-integrity and PM Sweep work they depend on. Don't let them jump ahead of those.
4. Run a decision record linking each goal to its arc, so the roadmap drift gate passes.

**Position:** Keep both. The ledger goes first or becomes a GA gate. GA stays Personal-only with written exit criteria.

### agy
[model=default; version=1.6.3]

`arc-20` ("Core + Personal GA and Task Receipt Handover Ledger") is currently marked `in progress`, yet it carries an auto-generated `arc-goal-*` placeholder with no recorded decision (`gh:#5962` `ARC_NO_DECISION`). It should not continue drifting without an explicit charter.

The two halves of `arc-20` carry different levels of urgency and risk. The **Task Receipt Handover Ledger** and clean-install export are immediately load-bearing: they turn internal execution into something an independent operator can verify on another machine—reconstructing approval, work, verification, disposition, and cost gaps from a digest-bound receipt. Without that artifact, claims of autonomous reliability remain self-reported. By contrast, full **Core + Personal GA** (clean-VM 5×2 onboarding matrix, zero-friction Personal UX, and public support loop) is a broader public-preview commitment that depends on measured cost/routing truth (`v0.42.1`) and repeatable unattended operation.

Relative to neighbouring arcs, sequencing should follow evidence rather than calendar ambition:
- **`arc-3` and `arc-18` (first / paired):** Resume a scheduled, bounded single-repository cycle under `arc-3` with `arc-18` convergence evidence (Git, job state, and canonical ledger, exercising quota pause, failed publication, and restart). Fold in the `arc-17` and `arc-26` checks that protect this workflow.
- **`arc-20` (immediately on that workflow):** Close the narrow handover-ledger milestone on the same completed candidate so an independent operator can reconstruct it on a second machine. A thin first-run probe can run in parallel, while the full 5×2 matrix remains the public-preview gate.
- **`arc-27` / `goal-483f99a3` (parallel, non-gating):** Consistent with `dec-d8475e8f`, native skills must not block `arc-20` or the Governed Autonomy Proof; promote only a minimal dependency if qualification exposes a concrete blocker.
- **`arc-24` (after `arc-20`):** Keep the Multi-Repo Autonomous Engine gated behind both the single-repo cycle and independent receipt reconstruction before widening to a second repository and operator.

**Position:** Keep `arc-20` on the roadmap and record an explicit decision confirming it, **not** as an unbounded GA bundle as currently titled, but narrowed first to a digest-bound Task Receipt Handover Ledger milestone. Sequence it directly on the back of the `arc-3`/`arc-18` single-repository proof, keep `arc-27` parallel and non-gating, and make `arc-20` reconstruction a hard gate before opening `arc-24`.

### codex
[model=default; version=codex-cli 0.179.0]

Keep arc-20 on the roadmap and deliver it in stages. Clean-VM onboarding, Personal defaults, the support loop, and the Task Receipt Handover Ledger belong together. Onboarding gets a new operator to the first governed task. The receipt lets a second operator pick up that task and verify what was approved, what ran, what changed, and what it cost. Keep GOVERNS and Agent Studio off by default in Personal. [November roadmap decision](project-docs/decisions/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md)

Start the narrow arc-20 clean-install and first-run probe in parallel with the arc-3 and arc-18 single-repository reliability proof. Once that cycle completes, have an independent operator use a receipt bound to the exact candidate to reconstruct the approval, execution, verification, final disposition, and cost on a second machine. Include the arc-17 and arc-26 checks that protect this workflow. Native Skill Stage 0 can qualify its own entry point while the core probe and receipt export proceed. [December autonomy reconciliation](docs/strategy/2026-12-12-autonomy-progress-and-roadmap-reconciliation.md)

Keep the clean-VM 5×2 matrix as the public-preview gate, with Personal defaults and the support loop exercised as part of readiness. Make GA a separate release decision. Arc-22 Fly Dev Boost can proceed independently where capacity permits. Arc-24 can begin read-only discovery early, then pilot execution in one additional repository after both the single-repo proof and the independent handover pass. That pilot can proceed before public preview because it tests a bounded expansion of an already qualified workflow. [December autonomy reconciliation](docs/strategy/2026-12-12-autonomy-progress-and-roadmap-reconciliation.md) · [Roadmap drift review](docs/strategy/2026-12-18-roadmap-drift-resolution-table.md)

**My position is to retain arc-20’s product scope and stage its release.** Start first-run qualification alongside arc-3 and arc-18, require independent receipt reconstruction before granting arc-24 write authority, and require the 5×2 matrix before opening public preview. Keep arc-22 and Native Skill Stage 0 off arc-20’s critical path.

## Synthesis
## Synthesis

**Where the panel agrees**
- Keep arc-20 on the roadmap. No one argued to drop or defer it.
- The Task Receipt Handover Ledger is the load-bearing half. It turns self-reported reliability into something a second operator can verify, and it is the structural fix for the false-success and missing-provenance failures the project keeps hitting.
- GA should not be an open-ended bundle. It needs written exit criteria, and Personal-only scope is the right boundary.
- Arc-27 (native skills) must not gate arc-20, which matches `dec-d8475e8f`.
- Arc-24 (multi-repo) should wait on the receipt proof.

**Where they differ, and how I resolve it**
- **Ledger vs. GA ordering.** Claude wants the ledger first. Agy and Codex tie it to the arc-3/arc-18 single-repo proof. These fit together, because the ledger needs a completed, real candidate cycle to bind its receipt to.
- **Narrow vs. staged.** Agy wants arc-20 retitled and narrowed to the ledger. Codex keeps the full product scope but staged. I take Codex's structure with Agy's gating. The ledger milestone is the near-term gate, and the clean-VM matrix and GA are later milestones inside the same arc. Retitling stays optional.
- **Parallelism.** Codex starts a thin first-run probe alongside arc-3/arc-18, and Agy agrees it can run in parallel. I accept it as non-gating.
- **Arc-24 read-only discovery.** Codex allows it early, but write authority waits for the receipt proof. I accept both halves.
- **Evidence quality.** Claude's input says it did not inspect the specs or roadmap rows. Agy and Codex cite `gh:#5962` `ARC_NO_DECISION`, the November roadmap decision, and the December reconciliation docs. I weighted their sequencing over Claude's, and kept Claude's point that the receipt schema should be frozen before anything is called GA.

**Required housekeeping**
- Arc-20 is marked in progress but has only an auto-generated `arc-goal-*` placeholder and no decision (`ARC_NO_DECISION`, `gh:#5962`). This decision record fixes that. The roadmap drift gate will keep flagging it until the arc links to a real goal.
- I have not verified the cited docs or the roadmap rows myself, so I took them from the panel.

**Decision:** Keep arc-20 on the roadmap and stage it in three milestones. (1) **Ledger milestone, the gate.** Deliver a digest-bound Task Receipt Handover Ledger with a minimal frozen schema, emitted from dispatch and consumed by `pr check`. Prove it on the completed arc-3/arc-18 single-repo candidate: an independent operator reconstructs approval, execution, verification, final disposition, and cost on a second machine. Include the arc-17 and arc-26 protecting checks. A thin clean-install and first-run probe may run in parallel. (2) **Public-preview gate.** The clean-VM 5×2 onboarding matrix, with Personal defaults (GOVERNS and Agent Studio off) and the support loop exercised. (3) **GA.** A separate release decision, scoped to Personal only and judged against written exit criteria. Team and Enterprise claims move to a later arc. Order relative to neighbours: arc-3 and arc-18 come first or alongside. Arc-24 gets read-only discovery early, but write authority needs the independent receipt reconstruction. Arc-27 Stage 0 and arc-22 stay parallel and off arc-20's critical path. Record this as an explicit decision linked to a real arc-20 goal so the `ARC_NO_DECISION` drift finding clears.

## Decision
**Decision:** Keep arc-20 on the roadmap and stage it in three milestones. (1) **Ledger milestone, the gate.** Deliver a digest-bound Task Receipt Handover Ledger with a minimal frozen schema, emitted from dispatch and consumed by `pr check`. Prove it on the completed arc-3/arc-18 single-repo candidate: an independent operator reconstructs approval, execution, verification, final disposition, and cost on a second machine. Include the arc-17 and arc-26 protecting checks. A thin clean-install and first-run probe may run in parallel. (2) **Public-preview gate.** The clean-VM 5×2 onboarding matrix, with Personal defaults (GOVERNS and Agent Studio off) and the support loop exercised. (3) **GA.** A separate release decision, scoped to Personal only and judged against written exit criteria. Team and Enterprise claims move to a later arc. Order relative to neighbours: arc-3 and arc-18 come first or alongside. Arc-24 gets read-only discovery early, but write authority needs the independent receipt reconstruction. Arc-27 Stage 0 and arc-22 stay parallel and off arc-20's critical path. Record this as an explicit decision linked to a real arc-20 goal so the `ARC_NO_DECISION` drift finding clears.

> Signatures: see 2026-12-24-should-arc-20-core-personal-ga-and-task.json
