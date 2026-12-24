<!-- generated - source of truth is state.db -->
---
decision_id: dec-588753d1
topic: "Should v0.43.0 Goals v2 foundation proceed as scoped, and in what order?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should v0.43.0 Goals v2 foundation proceed as scoped, and in what order?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed, but re-sequence so the data model and migration land first and nothing user-facing ships until they're proven.**

I haven't seen the v0.43.0 scope doc in this session. This analysis rests on what the repo's memory and policies already record, so treat the specifics as provisional.

**Why proceed**
- Several open problems come from a weak goal and roadmap foundation. Decisions have left `goal_id` NULL (gh:#5792). Goals exist without roadmap placement. The roadmap drift gate flags decision, goal and arc mismatches. Release packaging by whole goals (#5525) depends on goals being first-class. A Goals v2 foundation addresses a real, recurring cost.
- The recent `roadmap drop`, `goal place` and `decide --goal` work (#6137–#6139) already points in this direction, so v2 builds on shipped groundwork.

**Risks to manage**
1. **State authority.** `state.db` is now the sole authority for roadmap data, and it is already fragmented across per-job shards (#1831, #1926). A schema change to goals before consolidation could write to the wrong store. Verify the canonical DB first.
2. **Migration.** About 38 stories hang off goal-079e2f37, and existing decisions and arcs reference goals by the old shape. Without an idempotent, reversible migration, the drift gate will start blocking PRs when it's in enforce mode.
3. **Enforcement coupling.** Don't flip `require_linked_goal_mode` or related gates to enforce in the same release as the schema change.
4. **Process.** The brainstorm-first policy and the DECIDE-panel-for-specs rule both apply. The spec must be committed and approved before a plan, and stories must be GOVERNS-linked before dispatch.

**Recommended order**
1. Confirm the `state.db` canonical location and fix the shard issue, or explicitly scope around it.
2. Make schema and migration changes behind tests: additive columns, backfill, and a dry-run diff.
3. Update the CLI (`goal`, `decide --goal`, `roadmap check`) to read and write v2 while still accepting v1.
4. Align the drift gate and `synlynk doctor` with the new model, staying in observe mode.
5. Run a clean-pass streak on observe, then enforce in a later patch release.
6. Do the docs, blog and release housekeeping last.

**Final position:** Proceed with v0.43.0 as scoped, in the order above: store authority, then migration, then CLI, then gates in observe mode, then enforcement later. If the scope bundles enforcement or UI work into the same release, split those out. They add risk without being needed for the foundation.

### agy
[model=default; version=1.6.3]

**v0.43.0 Goals v2 Foundation — Analysis & Recommendation**

The Goals v2 design ([2026-12-19-goals-v2-design.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/superpowers/specs/2026-12-19-goals-v2-design.md)) and implementation plan ([2026-12-19-goals-v2.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/superpowers/plans/2026-12-19-goals-v2.md)) are unusually well-scoped for a foundational data-model change. All four owner decisions are already approved (`gh:#6030`), the schema additions are strictly additive (`parent_goal_id`, `lifespan`, `goal_metrics`, `goal_measurements`, `goal_events`, `goal_placements`), existing `kind` and `arc_version` compatibility is preserved, drift checks start in non-blocking observe mode, and ledger dispatch context defaults to off. Furthermore, billing and Vizor ledger presentation are explicitly excluded from this rollout, keeping blast radius contained.

The sequencing in the plan is also sound and directly mitigates migration and telemetry risk:

1. **Task 1 — Schema and idempotent historical backfill (`m0053_goals_v2.py`, `goal_ledger.py`):** Must land first so all downstream writers have authoritative tables and legacy rows (`feature`/`loop`/`strategic`, placements, and historical events flagged `backfilled=1`) are normalized before live telemetry begins.
2. **Task 2 — Mutation event emission and arc placement parity:** Wire writers across goals, stories, contributions, intents, decisions, and arc moves so `goal_events` and `goal_placements` stay consistent with authoritative state.
3. **Task 3 — Standing goal metrics, measurements, and reversible `met` status:** Enforce metric requirements (including `manual` sources) and three-level hierarchy bounds before any governance check inspects them.
4. **Task 4 — Observe-mode drift checks (`roadmap_drift.py`):** Add `STANDING_GOAL_NO_METRIC`, `STANDING_GOAL_STALE`, and `STANDING_GOAL_IDLE` only after live measurement and event paths exist, keeping them non-blocking while real cadence data accumulates.
5. **Task 5 — Opt-in, token-bounded dispatch context (`dispatch.py`):** Enable last, gated behind a fixed budget and off by default, since this is the primary cost-risk surface.

The main caveat is scheduling discipline: the plan's global constraint explicitly sequences Goals v2 **after P3/P8 and Domain Pack v4** as the prerequisite for IBPD Phase 3. Proceeding with `v0.43.0` should not pull Goals v2 ahead of those dependencies.

**Position:** **Proceed as scoped, in the exact plan order (Tasks 1 → 2 → 3 → 4 → 5), gated behind completion of P3/P8 and Domain Pack v4.** Do not expand scope to billing, Vizor presentation, blocking drift gates, or default-on dispatch context until the foundation has run cleanly in observe mode.

### codex
[model=default; version=codex-cli 0.179.0]

Goals v2 earns its place in v0.43.0 because IBPD Phase 3 needs durable evidence of outcomes. A standing goal can span several releases, and closing a story or moving an arc says little about whether its measure improved. The scoped combination of goal lifespan, attributed measurements, an append-only ledger, and multi-arc placement makes that distinction visible. The implementation plan records owner approval of all four design choices, while the release-sequence document still marks the roadmap order as proposed. [Implementation plan](docs/superpowers/plans/2026-12-19-goals-v2.md) · [Release sequence](docs/strategy/2026-12-19-release-sequence-revision.md)

Start with the additive SQLite migration and historical backfill. Verify that legacy goal behavior survives the upgrade and that rerunning it preserves the same history. Then wire goal, story, and decision mutations and arc placement into the ledger. Verify that failed writes leave no events, retries produce no duplicates, and moving a goal preserves its previous membership. These checks should pass before CLI or dispatch consumers rely on the ledger.

Next, expose history and cadence review, attributed measurements, and child-goal progression. Add standing-goal drift checks in observe mode and bounded context for explicitly linked dispatches. Finish by converting the three pilot goals with approved measures. Use the pilot to demonstrate that an operator can trace an outcome from the recorded measurement through the goal’s history, including after an arc move. [Implementation plan](docs/superpowers/plans/2026-12-19-goals-v2.md)

**My vote is to proceed with the scoped Goals v2 foundation in v0.43.0**, after the reliability and measurement work through v0.42.1 and before IBPD Phase 3 depends on it. Make migration integrity and the pilot walkthrough release criteria. Keep Native Skill and Domain Pack work on independent lanes so their schedules can overlap without delaying the foundation.

## Synthesis
## Synthesis

**Where the panel agrees.** All three say to proceed with Goals v2 in v0.43.0. They also agree on four points:
- The change is additive and low-blast-radius.
- Migration and backfill must land first.
- Drift checks stay in observe mode.
- Billing, Vizor presentation, blocking gates, and default-on dispatch context stay out of this release.

**Weight of the evidence.** Agy and Codex read the committed design and plan (`docs/superpowers/specs/2026-12-19-goals-v2-design.md` and `docs/superpowers/plans/2026-12-19-goals-v2.md`). Claude said it had not seen the scope doc and worked from memory and policy. I take the plan's task order as authoritative. Claude's contribution is the risk list, not the sequence. Its sequence matches the plan anyway: schema and migration, then writers, then CLI, then observe-mode gates, then enforcement later.

**Where they differ.**
- **Dependency gating.** Agy gates v0.43.0 behind P3/P8 and Domain Pack v4. Codex says it follows v0.42.1 and that Native Skill and Domain Pack work can overlap on independent lanes. These fit together: the hard dependency is P3/P8, and IBPD Phase 3 is what depends on Goals v2. Domain Pack work can run in parallel as long as it doesn't block the foundation.
- **State authority.** Only Claude raised the risk that `state.db` is fragmented (#1831, #1926), so a migration could hit the wrong store. Neither of the other two refuted it, so I'm adding it as a preflight check.
- **Approval status.** The plan records owner approval of all four design choices (gh:#6030). The release-sequence doc still marks the roadmap order as "proposed". The scope is approved, but the release ordering isn't yet.

**Execution order.**
0. Preflight: confirm the canonical `state.db` and that the migration targets it.
1. Schema and idempotent backfill (`m0053_goals_v2.py`, `goal_ledger.py`), with a dry-run diff. Rerunning it must give identical history.
2. Mutation events and arc placement parity. Failed writes leave no events, retries create no duplicates, and an arc move preserves prior membership.
3. Standing-goal metrics, measurements, and reversible `met` status.
4. Observe-mode drift checks (`STANDING_GOAL_NO_METRIC`, `STANDING_GOAL_STALE`, `STANDING_GOAL_IDLE`).
5. Opt-in, token-bounded dispatch context, off by default.

**Release criteria:**
- Migration integrity passes.
- The pilot walkthrough passes: three goals converted, and an operator can trace an outcome from its measurement through the goal's history, including after an arc move.
- Enforcement is deferred to a later patch, after a clean observe-mode streak.
- Process gates still apply: spec committed and approved, plan committed, and GOVERNS-linked stories created before any dispatch.

Decision: Proceed with the Goals v2 foundation in v0.43.0 as scoped, executing the plan's Tasks 1 through 5 in order after a state.db-authority preflight. Gate the start on P3/P8 completion and v0.42.1 reliability work, and let Native Skill and Domain Pack lanes overlap without blocking it. Keep billing, Vizor presentation, blocking drift gates, and default-on dispatch context out of this release. Make migration integrity and the three-goal pilot walkthrough the release criteria, and defer enforcement to a later patch after a clean observe-mode streak.

## Decision
Decision: Proceed with the Goals v2 foundation in v0.43.0 as scoped, executing the plan's Tasks 1 through 5 in order after a state.db-authority preflight. Gate the start on P3/P8 completion and v0.42.1 reliability work, and let Native Skill and Domain Pack lanes overlap without blocking it. Keep billing, Vizor presentation, blocking drift gates, and default-on dispatch context out of this release. Make migration integrity and the three-goal pilot walkthrough the release criteria, and defer enforcement to a later patch after a clean observe-mode streak.

> Signatures: see 2026-12-24-should-v0-43-0-goals-v2-foundation-proce.json
