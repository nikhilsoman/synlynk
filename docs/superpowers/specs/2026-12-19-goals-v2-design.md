# Goals v2: long-lived goals with history, measures and progression

**Date:** 2026-12-19
**Status:** Proposal, pending owner review (assigned to nikhilsoman). No implementation authorized.
**Related:**
- `docs/superpowers/specs/2026-11-13-intent-based-product-development-design.md` (IBPD, approved)
- `docs/superpowers/specs/2026-11-13-intent-based-engineering-and-roadmap-drift-governance-design.md` (intent → goal → ... → PR invariant, drift gate)
- `docs/superpowers/specs/2026-11-14-ib-pmeo-pass2-generalized-intent-pipeline-design.md`
- `docs/strategy/2026-12-18-roadmap-drift-resolution-table.md` (the placement limit that prompted this)

## 1. Why this exists

On 2026-12-19 the owner defined a goal as a stated objective that keeps being delivered through new initiatives, stories and related goals, measured by a success metric, and that can stay open for a long time. That is how companies and products grow. synlynk does not model goals that way today.

### What the system does today (read from `state.db`, 2026-12-19)

- A goal is a row in `goals`: `outcome`, a free-text `criterion`, optional `deadline`, `status`, `kind`, and placement fields (`arc_version`, `phase_title`, `placement_status`).
- Status values in use: active 87, planned 31, done 53, shipped 20, superseded 9, completed 1. The roadmap drift gate treats `done` and `shipped` goals as finished (it was changed to do so in #6027).
- `kind` is `feature` (198), `loop` (2) or `strategic` (1). The `loop` kind (for example goal-aa48c456, "Keep the capability & cost metric real") is already a standing goal in everything but name, but nothing treats it differently.
- There is no metric column and no measurement history. `criterion` is prose.
- Stories link to a goal two ways: `stories.goal_id` and `goal_contributions` (2,732 rows, `link_status` and `resolution_reason`). There is no goal-to-goal link.
- A goal sits in one arc: `goals.arc_version` is a single value, and `roadmap_arcs` is a view that groups goals by it. So several goals per arc already work at the schema level. The one-goal-per-arc limit found on 2026-12-19 is in `synlynk roadmap add --goal-id`, not in the table. (I have not read the CLI code; the spec for that fix must confirm it.)
- `intent_captures` (505 rows) records intents and their goal associations, but nothing records what a goal accumulated over time.

So a goal is a deliverable with a terminal state, a prose criterion, and no memory beyond its linked stories.

## 2. Principles (from the owner)

1. **Goals live longer.** A goal is a standing objective. Long life is what produces richer context: a history and a progression of related work.
2. **Two work types only: goals and stories.** No new "initiative" type. An initiative is a child goal, or a group of stories under a goal.
3. **Stories are the atomic unit and always finish.** Every story ends `done`, `dropped` or `superseded`. Nothing about goal longevity changes that.
4. **Goals are measured.** A standing goal carries a measure and a target, and a history of readings.
5. **Structural, not disciplinary.** Gates enforce the model (`feedback_invariants_always_hold`).

## 3. Design

### 3.1 Lifespan: deliverable vs standing

Add `goals.lifespan` with two values.

| Lifespan | Meaning | Ends when |
| --- | --- | --- |
| `deliverable` | A bounded outcome. Today's behaviour. | Its criterion is met: `done` or `shipped`. |
| `standing` | An objective sustained over time, measured by a metric. | Never by delivery alone. It is `met` while its metric is at target, reopens if the metric regresses, and ends only by `retired` or `superseded`. |

Migration: `feature` becomes `deliverable`, `loop` and `strategic` become `standing`. `kind` is left alone (it says what type of work; `lifespan` says how long). Owner may rename; see decision 1.

Standing goal statuses: `proposed`, `active`, `met`, `paused`, `retired`, `superseded`. `met` is not terminal.

### 3.2 Hierarchy: goals contain goals and stories

- `goals.parent_goal_id` (nullable). A child goal is what other tools would call an initiative. Depth is capped at three levels.
- A deliverable child under a standing parent completes normally. The parent records it as a progression event and keeps going.
- Stories keep `stories.goal_id` as the owner goal. `goal_contributions` stays for secondary links.
- A story can never be a parent. Stories have no lifespan; they finish.

### 3.3 Measures

New tables, all additive.

- `goal_metrics(goal_id, name, unit, direction, target, source, cadence_days)`. `source` is a command or query that returns a number (for example `synlynk capability report --json`), or `manual`.
- `goal_measurements(goal_id, metric_name, value, measured_at, source_ref)`. Append only.

A standing goal needs at least one metric (see decision 2). A deliverable goal may have one.

### 3.4 History: the goal ledger

New append-only table `goal_events(event_id, goal_id, event_type, ref, payload_json, actor, at)`.

Event types: `created`, `status_changed`, `target_changed`, `child_goal_added`, `story_linked`, `story_done`, `decision_linked`, `intent_linked`, `measured`, `placed` (arc placement), `reviewed`.

Backfill from existing rows: `goals.created_at`, `goal_contributions`, story completion times, `decisions.goal_id`, `intent_captures.associations_json`. Backfilled events are marked `backfilled=1` so nobody mistakes them for live telemetry.

The ledger is the goal's memory. It is derived context for dispatch and for the PM, not a second source of truth for status.

### 3.5 Arcs: a goal spans many

New `goal_placements(goal_id, arc_version, role, placed_at)` so a standing goal can appear in several arcs over time (for example "measured routing" in v0.42.1 now and a later arc next). `goals.arc_version` stays as the current placement for compatibility. The `roadmap_arcs` view reads the latest placement. This is the part that also fixes the three placements blocked on #5962, and the narrow CLI fix (several goals per arc) ships separately and sooner.

### 3.6 Linking to Intent-Based Product Development

IBPD's Phase 3 sells outcomes: Tier 3 is billed per verified outcome. Outcome billing needs an outcome that can be verified. A goal with a metric, a target and a measurement history is that outcome, and the ledger is the audit trail a customer reviews. Concretely:

- **Intent → goal → work → PR** is unchanged. `intent_captures` resolution can now attach an intent to a standing goal as an `intent_linked` event instead of minting a new goal for each related idea. That is the main source of richer context.
- **Verification:** a story proves its own completion; a standing goal proves progress through `measured` events. The non-author verification principle applies to measurements: a measurement from an automated `source` is attributed to the tool, a `manual` one to its author.
- **Tier 3 (fully managed):** the customer's brief becomes a standing goal with a metric and a target. Billable units are verified stories and verified metric movement. Goals v2 is therefore a prerequisite for Tier 3, not a parallel track.
- **PM/Ops layer:** the PM role reviews standing goals on `cadence_days`, which is what "replace the PM/Ops layer" needs in practice.

### 3.7 Drift gate changes

`roadmap_drift.py` keeps its current rules and adds, all in observe mode first:

- `STANDING_GOAL_NO_METRIC`: standing goal with no metric.
- `STANDING_GOAL_STALE`: no measurement within two cadence periods.
- `STANDING_GOAL_IDLE`: active standing goal with no linked work in 90 days (report only).
- The `ARC_NO_DECISION` exemption for `done`/`historical` goals applies to deliverables only. A standing goal needs a linked approved decision.

### 3.8 Dispatch context

Jobs linked to a standing goal receive a short ledger summary: current metric against target, the last five events, and the outcomes of recent sibling stories. Capped at a fixed token budget, and omitted when empty. This is the "richer context" payoff; it is also where cost risk lives (section 6).

## 4. Rollout

1. **Schema and ledger:** `lifespan`, `parent_goal_id`, `goal_events`, `goal_metrics`, `goal_measurements`, `goal_placements`. Backfill. No behaviour change.
2. **Writers:** every existing write path (story link, status change, decide, intent capture, roadmap add) emits events. Observe only.
3. **CLI:** `synlynk goal show --history`, `synlynk goal measure`, `synlynk goal child add`, `synlynk goal review`.
4. **Drift checks** in observe mode; promote to enforce after a clean streak, per the existing `require_linked_goal_mode` pattern.
5. **Dispatch context injection**, behind a flag, measured on cost and `pr_review_cycles`.
6. **Convert** the three existing standing candidates (goal-aa48c456, goal-eacab0dc, goal-d3333441) as the pilot.

Each step is its own story, GOVERNS-linked, after the owner approves this spec.

## 5. Out of scope

- Any new work-item type (initiative, epic).
- Changing GOVERNS linkage rules for stories.
- Billing and the Tier 3 commercial model (IBPD's spec owns that).
- Vizor presentation of the ledger (follow-up once the data exists).

## 6. Risks

- **Goal sprawl:** longer-lived goals attract unrelated work. Mitigation: `STANDING_GOAL_IDLE` plus PM review cadence, and the depth cap.
- **Vanity metrics:** a metric can be gamed or meaningless. Mitigation: `source` must be a command for automated metrics, and the owner approves target changes (`target_changed` is an event).
- **Context cost:** ledger injection could repeat the cost-inflation pattern. Mitigation: fixed token cap, off by default, measured before enabling.
- **Backfill noise:** old goals have thin history. Mitigation: `backfilled` flag; do not derive metrics retroactively.
- **Scale of the change:** `goals` touches roadmap, drift, decisions and intent code. The implementation plan must start with an audit of every reader and writer. I have not done that audit.

## 7. Owner decisions

How to answer: tick one box per decision. The PM reads ticks on the next tick, acts, posts a resolution comment, then closes. Original text of each is in the collapsed block.

### Decision 1: how to represent standing versus bounded goals

**Blocked:** the schema story. Everything else builds on it.
**Recommendation:** add a new `lifespan` column and leave `kind` alone.

- [ ] **A. New `lifespan` column (`deliverable` / `standing`), keep `kind`.** Pros: no breakage of code that reads `kind`; two clear axes. Cons: two fields to keep consistent.
- [ ] **B. Reuse `kind`, mapping `loop` and `strategic` to standing.** Pros: no new column. Cons: `kind` already means something else in places, so meanings collide.
- [ ] **C. Other (write in).**

**What happens after:** I create the schema story and the migration mapping.

### Decision 2: must a standing goal have a metric?

**Blocked:** the drift check `STANDING_GOAL_NO_METRIC` and the goal-creation CLI.
**Recommendation:** yes, at least one metric, with `manual` allowed as a source.

- [ ] **A. Required, `manual` allowed.** Pros: every standing goal is measurable, even if by hand. Cons: some goals get a weak manual metric just to pass.
- [ ] **B. Required, automated sources only.** Pros: strongest evidence. Cons: blocks goals that can't be measured by a command yet.
- [ ] **C. Optional, warn only.** Pros: lowest friction. Cons: reproduces today's problem of unmeasured goals.

**What happens after:** the drift check and CLI validation follow the chosen rule.

### Decision 3: sequencing against IBPD and the current roadmap

**Blocked:** scheduling the spec-to-plan step and the milestone placement.
**Recommendation:** treat Goals v2 as the foundation for IBPD Phase 3 and plan it before Tier 2/3 work, after the in-flight P3/P8 and Domain Pack v4 items.

- [ ] **A. Foundation for IBPD, plan next after P3/P8 and Domain Pack v4.** Pros: outcome billing has something to stand on; no overlap with in-flight work. Cons: IBPD-facing work waits for it.
- [ ] **B. Fold into the IBPD spec as one larger effort.** Pros: one design, one review. Cons: bigger scope, slower to start, mixes a core data model with a commercial model.
- [ ] **C. Defer until after v0.44.0.** Pros: no competition for capacity. Cons: the placement and drift problems keep recurring meanwhile.

**What happens after:** I draft the implementation plan on the chosen schedule and place the goal on the roadmap.

### Decision 4: arc placement model

**Blocked:** the placement story and the `roadmap_arcs` view.
**Recommendation:** a placements table, so one goal can span arcs.

- [ ] **A. `goal_placements` many-to-many, `arc_version` kept as current.** Pros: matches long-lived goals, history of where a goal sat. Cons: the view and `roadmap add` change.
- [ ] **B. Keep one arc per goal; model long goals as parent plus per-arc child goals.** Pros: no placement change. Cons: pushes bookkeeping into extra child goals.

**What happens after:** the placement story is written to the chosen model.
