<!-- generated - source of truth is state.db -->
---
decision_id: dec-0807a32c
topic: "Should v0.46.0 DevEx v2 studios proceed as scoped, and in what order?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should v0.46.0 DevEx v2 studios proceed as scoped, and in what order?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed, but resequenced and gated, not exactly as scoped.** I haven't read the v0.46.0 scope doc or its stories, so this rests on the project's current state and recorded constraints.

**Why proceed.** DevEx studios (Roadmap Studio and similar surfaces) are the human-facing control plane. The v0.43.0 Goals v2 foundation and v0.45.0 autonomous delivery pipeline both need a place for the owner to approve, hold, reorder and review. Without those studios, the approval gates in the CLAUDE.md sequence (plan, stories, milestone review, dispatch) stay CLI-only and easy to bypass.

**Risks in the current scope.**
1. **Dependency inversion.** v0.46.0 is a studio layer on top of v0.43.0 and v0.45.0. Those two releases have open decisions in this arc batch. If either is dropped or reshaped, studios built first would be reworked.
2. **Data-contract risk.** `state.db` is the sole authority for roadmap, todo and costs. State consolidation (#1926) and the lane `state.db` gap (#6123) are unresolved. A studio reading fragmented state would show wrong data, and wrong data in an approval UI is worse than no UI.
3. **Several studios at once.** Dispatching them in parallel tends to produce PR proliferation, cost inflation and review-cycle churn, which the memory records from earlier waves. Cross-harness review also needs a non-authoring reviewer for each.
4. **Brainstorm-first.** Every studio needs an approved spec and a DECIDE panel before a plan. Stories should be created from the plan but dispatched only after milestone approval.

**Recommended order.**
1. **Shared foundation first:** the read-only data layer and API over `state.db`, plus the `status --json` contract. Do this before any studio.
2. **Roadmap Studio next.** It's the highest-value approval surface and is already referenced in the governance rules. It must hold, revise, drop and reorder via the existing event-log audit, with no override path.
3. **Review/PR Studio:** it feeds the cross-harness review gate and PR-check results.
4. **Cost/capability studio:** it needs ≥5-sample data, so it comes last.
5. **Anything else** (onboarding, content) stays deferred.

**Conditions.**
- Each studio ships as its own small PR, with a spec and a GOVERNS-linked goal.
- Dispatch cost caps and a pre-release README and docs sync check apply.
- v0.45.0's pipeline is not blocked on studios.

**Final position:** proceed with v0.46.0, but build the shared data layer first, then Roadmap Studio, then Review Studio, with the cost studio last. Gate the start on v0.43.0 and v0.45.0 decisions being settled, and don't build the studios in parallel.

### agy
[model=default; version=1.6.3]

### Analysis

`v0.46.0 DevEx v2 studios` should not proceed blindly as an unconstrained, all-at-once bundle. Because no committed design spec or plan exists in `docs/superpowers/specs/` for `v0.46.0 DevEx v2 studios` in this workspace, approving immediate build execution would violate the repo's brainstorm-first and design→plan→build gates—especially while roadmap-drift hygiene (`gh:#6114`, `gh:#6127`) and preceding arcs (`v0.41.2`, `v0.43.0`, `v0.45.0`) are still actively moving through decision panels.

Even if the target studios are individually valuable, bundling multiple developer-experience surfaces into a single release creates three avoidable risks:
1. **Unsequenced dependency churn:** Studio UX and workflow wrappers depend on stable underlying CLI/state contracts. Shipping them before `v0.43.0` (Goals v2) and `v0.45.0` (autonomous delivery pipeline) settle forces rework.
2. **Scope creep without falsifiable acceptance criteria:** Without a committed spec per studio, "DevEx v2" easily expands into overlapping templates, dashboards, and automation hooks with no clear release boundary.
3. **Verification drag:** Bundling studios multiplies review and QA surface area, delaying feedback on the highest-leverage workflow.

### Recommended Order

Proceed in thin, gated slices rather than as a monolith:
1. **Spec & contract lock (first):** Commit a brief design spec per studio in `docs/superpowers/specs/` defining its single user job, CLI/data dependencies, and explicit out-of-scope boundaries.
2. **Core workflow studio (second):** Ship the studio with the highest daily developer leverage and fewest unstable upstream dependencies first, behind standard PR review and drift checks.
3. **Secondary/specialized studios (third):** Sequence remaining studios only after the first studio validates the shared layout, telemetry, and ergonomics patterns in real use.
4. **Polish and cross-studio integration (last):** Unify navigation and shared helpers once two or more studios are stable.

### Position

**My position: Conditional go, sequenced—do not proceed as an unspec'd v0.46.0 monolith.** Gate `v0.46.0 DevEx v2 studios` behind committed per-studio specs, confirm upstream contract stability from preceding releases, and ship one core studio first before funding the rest in follow-on slices.

### codex
[model=default; version=codex-cli 0.179.0]

Keep all six studios and five surfaces in the DevEx v2 epic, and deliver them in waves. Build and Goal/Plan are the two genuinely new workflows. The other four have Vizor precedents, so their design studies should start with what users already do there. Use the information architecture studies to decide whether kanban, gantt, or another presentation suits each workflow. [DevEx v2 epic and owner resolution](https://github.com/nikhilsoman/synlynk/issues/6034#issuecomment-7861297872)

Before implementation, verify that v0.42.1 provides usable routing and cost data and that the v0.43.0 Goals v2 ledger supports the standing DevEx goal, version goals, and studio goals. Agree on how to measure daily active use and time in activity per surface through the planned Evals and RSI telemetry work. Capture locally and make periodic sharing opt-in. Design studies can proceed while those dependencies mature. [Revised release sequence](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/strategy/2026-12-19-release-sequence-revision.md) · [DevEx v2 epic](https://github.com/nikhilsoman/synlynk/issues/6034)

Start in Vizor with **Goal/Plan → Build → Roadmap/Release**. That sequence tests whether a user can turn a goal into work and see its release disposition through the existing proposal and approval flow. Follow with **Observation Deck → Agent → Architecture/Workflow**. Observation Deck can use events from the first three workflows, and the last two can build on the role and workflow relationships those workflows expose. Extend to GitHub, then TUI, then VSX and Fence, using the design studies and pilot evidence to decide which interactions belong on each surface.

**My position is to approve the full DevEx v2 scope as an epic and stage the v0.46.0 rollout.** Gate implementation on measured data and the Goals v2 ledger, ship the Goal/Plan-to-release workflow in Vizor first, and use evidence from that workflow to sequence the remaining studios and surfaces.

## Synthesis
## Synthesis

**Where all three panelists agree**
- Proceed, but staged and gated. Don't build all studios in parallel.
- v0.46.0 sits on top of v0.43.0 (Goals v2 ledger) and v0.45.0 (autonomous delivery). Building studios before those settle risks rework and wrong data in approval UIs.
- Each studio needs its own spec, GOVERNS-linked goal and small PR, per the brainstorm-first policy.
- The first slice should validate shared patterns before the rest are funded.

**Where they differ**
- **Scope.** Codex approves the full epic (gh:#6034: six studios, five surfaces) and stages the rollout. Claude and Agy would hold back until per-studio specs exist.
- **First studio.** Claude picks Roadmap Studio, Agy picks whichever has the highest leverage and the fewest unstable dependencies, and Codex picks Goal/Plan → Build → Roadmap/Release in Vizor.
- **Caveat on evidence.** Claude and Agy say they didn't read the v0.46.0 scope. Only Codex cites the epic and the release-sequence revision, and I haven't verified those citations myself. The disagreement on scope is mostly a gap in who had the source material.

**Resolution**
The first-studio picks mostly converge. Roadmap Studio is the approval surface that the Goal/Plan → Build → Roadmap/Release flow ends in, so Codex's wave contains Claude's pick. Agy's "fewest unstable dependencies" test favors that wave too, since it exercises the existing proposal and approval flow. Codex's later order (Observation Deck → Agent → Architecture/Workflow, then GitHub, TUI, VSX and Fence) fits Claude's point that the cost and capability studio comes last, because it needs ≥5-sample data. Agy's "spec before build" gate is a precondition for every wave.

Decision: Approve the DevEx v2 studios as the v0.46.0 epic, but stage the rollout and don't build them as one parallel bundle. The gates are:
1. v0.43.0 Goals v2 ledger and v0.45.0 decisions are settled.
2. v0.42.1 routing and cost data is confirmed usable.
3. A committed spec and GOVERNS-linked goal exists for each studio before its plan.
4. Opt-in, locally captured usage telemetry is agreed.

Wave 1 is the Vizor flow Goal/Plan → Build → Roadmap/Release, built on a shared read-only data layer over `state.db`. Roadmap Studio's hold, revise, drop and reorder actions go through the existing event-log audit, with no override path. Wave 2 follows only after Wave 1 proves the layout and telemetry patterns in real use: Observation Deck, then Agent, then Architecture/Workflow. The cost and capability views come last, once the ≥5-sample bar is met. Extension to GitHub, then TUI, then VSX and Fence comes after that, sequenced by pilot evidence. Each studio ships as its own small PR with cross-harness review, and the epic is not complete until all waves have shipped.

## Decision
Decision: Approve the DevEx v2 studios as the v0.46.0 epic, but stage the rollout and don't build them as one parallel bundle. The gates are:

> Signatures: see 2026-12-24-should-v0-46-0-devex-v2-studios-proceed.json
