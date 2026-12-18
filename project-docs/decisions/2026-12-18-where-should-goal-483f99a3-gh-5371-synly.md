<!-- generated - source of truth is state.db -->
---
decision_id: dec-cb08235f
topic: "Where should goal-483f99a3 (gh:#5371, synlynk-native skill pack, Stage 0) sit on the roadmap? Currently placement_status=post_launch, arc-27, no phase. Prior panel dec-d8475e8f (2026-12-15, agy+codex only) already settled scope (no operating-node-health skill; Runtime + Skill Pack is the primary surface) but SPLIT on placement: agy said promote to the active pre-launch queue as a parallel non-gating track; codex said keep post_launch. The slot decision dec-db39a676 still says v0.39.0 with a superseded inventory and needs a parking or placement decision under the strict post_launch rule. Current state (2026-12-18): v0.41.1 released; v0.41.3 = sweep roles TPM/MAINTAINER and reliable-execution probe; v0.42.x = permission registry amendment; v0.44.0 = domain pack v4 grounding graph (7 stories) and Creator/Updater. Coordination ledger epic #5821 PR-1..7 in flight. Main holds a partial skills/synlynk/ tree (13 ceremonies, using-synlynk, 4 unique skills) that predates the surface spec and is NOT Stage 0; 24 ready stories carry stale task titles and the revised plan has new tasks with no stories. Stage 0 inventory: 13 forked ceremonies, using-synlynk, nine unique skills. Reliable-execution decision dec-1f08e66b favors code-enforced policy over instruction prose; skills are the prose-procedure layer.
Decide: (1) which release arc and phase should the goal be placed in (v0.41.3, v0.42.x, v0.43.x, v0.44.0, or remain post_launch/arc-27) and why; (2) does it gate or get gated by sweep roles, the permission registry, the coordination ledger, or domain pack v4; (3) what must happen to the 24 stale stories and the new revision tasks before any dispatch; (4) what disposition for dec-db39a676 (supersede with this decision, park, or amend). Give a single recommended placement."
date: 2026-12-18
panel: [claude, agy, codex]
status: approved
---

## Topic
Where should goal-483f99a3 (gh:#5371, synlynk-native skill pack, Stage 0) sit on the roadmap? Currently placement_status=post_launch, arc-27, no phase. Prior panel dec-d8475e8f (2026-12-15, agy+codex only) already settled scope (no operating-node-health skill; Runtime + Skill Pack is the primary surface) but SPLIT on placement: agy said promote to the active pre-launch queue as a parallel non-gating track; codex said keep post_launch. The slot decision dec-db39a676 still says v0.39.0 with a superseded inventory and needs a parking or placement decision under the strict post_launch rule. Current state (2026-12-18): v0.41.1 released; v0.41.3 = sweep roles TPM/MAINTAINER and reliable-execution probe; v0.42.x = permission registry amendment; v0.44.0 = domain pack v4 grounding graph (7 stories) and Creator/Updater. Coordination ledger epic #5821 PR-1..7 in flight. Main holds a partial skills/synlynk/ tree (13 ceremonies, using-synlynk, 4 unique skills) that predates the surface spec and is NOT Stage 0; 24 ready stories carry stale task titles and the revised plan has new tasks with no stories. Stage 0 inventory: 13 forked ceremonies, using-synlynk, nine unique skills. Reliable-execution decision dec-1f08e66b favors code-enforced policy over instruction prose; skills are the prose-procedure layer.
Decide: (1) which release arc and phase should the goal be placed in (v0.41.3, v0.42.x, v0.43.x, v0.44.0, or remain post_launch/arc-27) and why; (2) does it gate or get gated by sweep roles, the permission registry, the coordination ledger, or domain pack v4; (3) what must happen to the 24 stale stories and the new revision tasks before any dispatch; (4) what disposition for dec-db39a676 (supersede with this decision, park, or amend). Give a single recommended placement.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Recommendation: place goal-483f99a3 in v0.43.x as a new phase, with no gating in either direction. Do not promote it to the pre-launch queue.**

**(1) Placement.** Take v0.43.x, which sits after the permission registry (v0.42.x) and before domain pack v4 (v0.44.0).
- v0.41.3 is already full. It carries sweep roles and the reliable-execution probe, and the ledger PR-1..7 is still in flight.
- Agy's "parallel non-gating track" has no owner or capacity. It would compete for the same implementation harnesses as work that is already committed.
- Codex's "stay post_launch" leaves a scoped, decided goal in a bucket where nothing ever dispatches. Under the strict post_launch rule that is effectively a no-op.
- v0.43.x fits the dependency order. Skills are the prose layer on top of code-enforced policy (dec-1f08e66b). They should be written after the permission registry and sweep roles settle, so the skills don't encode procedures that are about to change.

**(2) Gating.** Nothing gates the skill pack and the skill pack gates nothing.
- It should be *informed by* sweep roles and the permission registry, because the ceremonies reference roles and permissions. That is a soft ordering and not a hard dependency.
- The coordination ledger (#5821) and domain pack v4 are independent. The only overlap with domain pack v4 is that both ship skill-like content. Keep them separate, and have Stage 0 avoid claiming domain pack v4 territory.
- A hard gate would let a prose artifact block code-enforced work. That inverts the priority dec-1f08e66b sets.

**(3) Before any dispatch.**
- Take all 24 stale stories out of the ready queue. Update or verify those that still match, retire only the obsolete ones, and don't retitle any in place, because their titles describe the superseded inventory. dec-2f677663 controls story handling.
- Generate new GOVERNS-linked stories from the revised plan only for tasks no existing story covers. The plan is committed, so creating them doesn't need a separate approval. Dispatching them does, and dispatch stays held until post-launch eligibility and plan/story agreement are both confirmed.
- Make the partial `skills/synlynk/` tree on main an explicit baseline. Record what it covers (13 ceremonies, using-synlynk, 4 unique skills) and which of the nine Stage 0 unique skills remain.
- Create the parent tracking issue and link it, since memory notes show GOVERNS linkage gaps recurring.
- Leave the goal unphased in post_launch / arc-27 for now; assign a release phase when placement is revisited after the permission registry and ledger land.

**(4) dec-db39a676.** Supersede it with this decision. Its v0.39.0 slot and inventory are both stale. Amending would keep a dead inventory alive, and parking would leave it in conflict with the placement made here. Record the supersession link in both directions, and set `goal_id` explicitly, because `decide --record` leaves it NULL (gh:#5792).

**Position:** place goal-483f99a3 in v0.43.x under a new phase. It has no hard gates in either direction. Supersede dec-db39a676. Close the 24 stale stories and generate new ones from the revised plan before any dispatch.

### agy
[model=default; version=1.5.29]

**1. Placement and Rationale**
`goal-483f99a3` (`gh:#5371`, Stage 0 skill pack) should **remain `post_launch` in `arc-27` (no phase)**. Under `dec-1f08e66b`, code-enforced policy takes precedence over instruction prose, and skills are the prose-procedure layer. `v0.41.3` (sweep roles TPM/MAINTAINER, reliable-execution probe) and `v0.42.x` (permission registry amendment) are actively hardening those code-enforced runtime contracts, while `#5821` (coordination ledger PR-1..7) is still in flight. Promoting Stage 0 into `v0.41.3`–`v0.43.x` would either compete with reliability work or author prose procedures against shifting permission and coordination semantics. Keeping it `post_launch` also respects the strict `post_launch` rule without disrupting `v0.44.0` (domain pack v4 grounding graph and Creator/Updater).

**2. Gating Relationships**
Stage 0 **does not gate** sweep roles, the permission registry, the coordination ledger, or domain pack v4—none of those code-level subsystems depend on prose skills. Conversely, Stage 0 **is gated by** the permission registry (`v0.42.x`), the coordination ledger (`#5821`), and stabilized sweep-role boundaries (`v0.41.3`), because the 13 forked ceremonies, `using-synlynk`, and 9 unique skills must encode settled authority and handoff contracts. It is **not** strictly gated by domain pack v4 (`v0.44.0`), though Creator/Updater may later align with it.

**3. Pre-Dispatch Story & Plan Hygiene**
Before any dispatch occurs, freeze the queue and **close or supersede all 24 ready stories** carrying stale task titles so none are executed. Reconcile the partial, pre-spec `skills/synlynk/` tree on `main` (13 ceremonies, `using-synlynk`, 4 unique skills) against the Stage 0 inventory (13 forked ceremonies, `using-synlynk`, 9 unique skills) to prevent collisions. Then mint new, cleanly scoped stories for every task in the revised plan—especially the new revision tasks that currently lack stories.

**4. Disposition of `dec-db39a676`**
**Supersede `dec-db39a676` with this decision.** Its `v0.39.0` target is obsolete (`v0.41.1` is already released) and its inventory is superseded, making an amendment messy and parking insufficient to clear the stale slot record.

**Recommendation:** Keep `goal-483f99a3` (`gh:#5371`) in **`post_launch` / `arc-27` (unphased)**, **supersede `dec-db39a676`**, gate Stage 0 behind `v0.42.x` and `#5821`, and block all dispatch until the 24 stale stories are retired and new stories are generated from the revised plan.

### codex
[model=default; version=codex-cli 0.174.0]

Keep Stage 0 **post-launch in `arc-27`, with no phase assigned**. The v0.43.0 proposal is the clearest case for a dedicated release, but assigning that slot now would conflict with the strict `post_launch` rule. The partial tree on `main` gives the eventual implementation a head start. Stage 0 still requires the full inventory of 13 forked ceremonies, `using-synlynk`, and nine unique skills, plus the installation and host-compliance work. The prior panel settled scope, including Runtime + Skill Pack as the primary surface and the exclusion of `operating-node-health`. That scope stands. [Native skill initiative](../../docs/strategy/2026-12-11-native-skill-initiative.md) · [Proposed release sequence](../../docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md)

Stage 0 has **no release gate in either direction** with sweep roles, the permission registry, the coordination ledger, or domain pack v4. Individual skills should reflect the shipped interfaces they invoke. A specific story can depend on a runtime change if its acceptance criteria require that change. Consistent with `dec-1f08e66b`, the runtime owns policy enforcement and the skills describe the procedures for using it.

Before any Stage 0 dispatch, land the revised plan on `main` and reconcile all 24 ready stories against it. Update the titles, scope, and acceptance criteria of retained stories. Close or mark superseded stories and link their replacements where applicable. Create stories for revision tasks 25–30 under the same goal, verify their `GOVERNS` links and dependencies, and keep the reconciled queue out of dispatch until placement and implementation are explicitly authorized.

**My recommendation is `post_launch` / `arc-27` / no phase.** Supersede `dec-db39a676` with this placement decision, preserving it as history and retiring its v0.39.0 slot and obsolete inventory. Assign a release phase only through an explicit post-launch placement decision.

## Synthesis
**Synthesis.** Agy and Codex both say to keep the goal `post_launch`, and Claude says to move it to v0.43.x. I side with keeping it `post_launch`, for three reasons:

- **Strict rule:** The strict `post_launch` rule is the standing policy. Promoting a goal needs a positive reason to override it.
- **No capacity:** No capacity is free. v0.41.3 is full, and v0.42.x and the coordination ledger are still in flight.
- **Prose after policy:** Under dec-1f08e66b, skills are the prose layer on top of code-enforced policy. Writing the 13 ceremonies against permission and coordination semantics that are about to change would mean rewriting them.

I take one thing from Claude's objection. A `post_launch` goal that nothing ever revisits is dead weight. So the decision includes an explicit revisit trigger.

**(1) Placement.** The goal stays `post_launch`, in arc-27, with no phase. The prior scope decision (dec-d8475e8f) is unchanged. Runtime + Skill Pack is the primary surface, there is no `operating-node-health` skill, and the Stage 0 inventory is 13 forked ceremonies, `using-synlynk` and nine unique skills. The release phase is assigned later through a deliberate placement decision. The trigger for that decision is the v0.42.x permission registry shipping and ledger PR-1..7 landing. That is the point where the settled interfaces the skills describe exist.

**(2) Gating.** There are no hard gates in either direction. Stage 0 blocks none of sweep roles, the permission registry, the ledger or domain pack v4, because none of those depend on prose. Stage 0 is not hard-gated by them either. Codex's version is the one I follow: a specific story may depend on a runtime change only if its acceptance criteria require it. As a soft ordering, ceremonies and skills that reference roles, permissions or ledger handoffs should be written after those interfaces ship. Domain pack v4 is independent, so Stage 0 should not claim its territory.

**(3) Before any dispatch.**
- Close or supersede the 24 stale stories, with links to their replacements. Do not retitle them in place, since their titles describe the superseded inventory.
- Create GOVERNS-linked stories for every task in the revised plan, including the new revision tasks that have none. Codex numbered these 25–30, which I haven't verified. The plan is committed, so creating these doesn't need approval. Dispatching them does.
- Record the partial `skills/synlynk/` tree on main as an explicit baseline. It covers 13 ceremonies, `using-synlynk` and 4 unique skills, and it predates the surface spec, so it is not Stage 0. List the nine unique skills that are still missing.
- Create or confirm the parent tracking issue and the GOVERNS goal link.
- Keep the whole reconciled queue out of dispatch until a placement decision authorizes it.

**(4) dec-db39a676.** Supersede it with this decision, and keep it as history. Its v0.39.0 slot and its inventory are both obsolete. Parking would leave a stale slot record in place, and amending would keep a dead inventory alive. Record the supersession link in both directions. Set `goal_id` explicitly, since `decide --record` leaves it NULL (gh:#5792).

Decision: Keep goal-483f99a3 (gh:#5371, Stage 0 skill pack) in `post_launch`, arc-27, with no phase. Supersede dec-db39a676 with this decision, and set `goal_id` explicitly. Impose no hard gates in either direction, but sequence authoring of the skills after the permission registry and ledger interfaces settle. Take all 24 stale stories out of the ready queue; retire only those that are obsolete, and generate new GOVERNS-linked stories only for revised-plan tasks no existing story covers, holding them undispatched. Controlling record for story handling: dec-2f677663 (update or verify matching stories, retire obsolete ones, new stories only for uncovered tasks). Baseline the partial `skills/synlynk/` tree on main. Revisit placement once the v0.42.x permission registry ships and ledger PR-1..7 lands, and assign a release phase only through that explicit decision.

## Decision
Decision: Keep goal-483f99a3 (gh:#5371, Stage 0 skill pack) in `post_launch`, arc-27, with no phase. Supersede dec-db39a676 with this decision, and set `goal_id` explicitly. Impose no hard gates in either direction, but sequence authoring of the skills after the permission registry and ledger interfaces settle. Take all 24 stale stories out of the ready queue; retire only those that are obsolete, and generate new GOVERNS-linked stories only for revised-plan tasks no existing story covers, holding them undispatched. Controlling record for story handling: dec-2f677663 (update or verify matching stories, retire obsolete ones, new stories only for uncovered tasks). Baseline the partial `skills/synlynk/` tree on main. Revisit placement once the v0.42.x permission registry ships and ledger PR-1..7 lands, and assign a release phase only through that explicit decision.

> Signatures: see 2026-12-18-where-should-goal-483f99a3-gh-5371-synly.json
