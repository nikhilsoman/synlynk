<!-- generated - source of truth is state.db -->
---
decision_id: dec-2f677663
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

**Recommendation: place goal-483f99a3 in v0.42.x, as a late-phase, non-gating track, with Stage 0 beginning only after the permission registry amendment lands. Move it out of post_launch/arc-27.**

**(1) Placement.** v0.41.3 is already crowded: sweep roles and the reliable-execution probe are the critical path. v0.44.0 is too late, and tying a skill pack to domain pack v4 invites scope creep. Codex's keep-post_launch position leaves the primary surface unscheduled indefinitely. I read Agy's "promote to the active queue" as the better of the two positions. It should still be a parallel track and not a gate. The v0.42.x slot is the best fit because Stage 0 is a content migration: forked ceremonies, using-synlynk, and nine unique skills. It needs no new runtime machinery.

**(2) Dependencies.**
- **Sweep roles:** neither gates the other. Skills describe procedure and roles enforce it.
- **Permission registry:** the pack gates *on* it, softly. Skills that name permissions or gates should cite the registry's final vocabulary. That is why the start sits behind the v0.42.x amendment.
- **Coordination ledger (#5821):** no gate. Ledger-aware skills can be a Stage 1 addition.
- **Domain pack v4:** no dependency. Domain packs are a separate content type.
- **Reliable-execution (dec-1f08e66b):** this shapes the content. Skills must not be the only enforcement of any invariant, so each skill that mentions a gate should point to the code-enforced check. That makes skills a thin prose layer and keeps the stage small.

**(3) Stale stories and revision tasks.**
- Before any dispatch, freeze the 24 ready stories. Don't edit them in place.
- Close or supersede them against the revised plan, and keep the old IDs linked in the closing notes so the record is traceable.
- Generate new GOVERNS-linked stories for the new revision tasks.
- Reconcile the partial `skills/synlynk/` tree on main against the Stage 0 inventory. That means a diff of what is Stage 0 versus what predates the surface spec, and an explicit decision on keeping or removing each piece.
- Put the revised stories through the milestone review, since approval gates dispatch and not story creation.

**(4) dec-db39a676.** Supersede it with this decision. Its v0.39.0 slot and its inventory are both wrong, and amending would leave a confusing history. Record dec-d8475e8f as settling scope, and this decision as settling placement.

**Position:** Place goal-483f99a3 in v0.42.x as a non-gating parallel track. Start it after the permission registry amendment. Supersede dec-db39a676 and replace the 24 stale stories with stories generated from the revised plan before any dispatch.

### agy
[model=default; version=1.5.29]

**1. Placement (`post_launch` / `arc-27`)**
`goal-483f99a3` (`gh:#5371`, Stage 0) should **remain `post_launch` in `arc-27` (unphased)** rather than being promoted into `v0.41.3`, `v0.42.x`, `v0.43.x`, or `v0.44.0`. Under `dec-1f08e66b`, code-enforced policy takes precedence over instruction prose, and skills constitute the prose-procedure layer. Promoting a 24-story prose surface into the pre-launch queue violates the strict `post_launch` rule without a launch-blocking justification and would inject churn while `v0.41.3` (sweep roles and reliable-execution probe), `v0.42.x` (permission registry), `#5821` (coordination ledger), and `v0.44.0` (domain pack v4) stabilize the underlying runtime contracts.

**2. Gating Relationships**
Stage 0 **gates none** of sweep roles (`v0.41.3`), the permission registry (`v0.42.x`), the coordination ledger (`#5821`), or domain pack v4 (`v0.44.0`). Conversely, Stage 0 **is downstream-gated** by `v0.41.3`, `v0.42.x`, and `#5821`: its 13 forked ceremonies and 9 unique skills must encode finalized role, permission, and ledger contracts rather than pre-stabilization assumptions. It does not strictly depend on `v0.44.0`, though the grounding graph and Creator/Updater work can inform later skill-pack maintenance.

**3. Pre-Dispatch Story Hygiene**
Before any dispatch, **halt execution on all 24 stale stories**. Reconcile the backlog against the revised Stage 0 inventory (13 forked ceremonies, `using-synlynk`, 9 unique skills) and diff against the partial, pre-spec `skills/synlynk/` tree on `main` (which carries only 4 unique skills). Retire or rewrite the 24 stale stories, and author stories for all new unstoried revision tasks so every Stage 0 deliverable has a current, spec-aligned story.

**4. Disposition of `dec-db39a676`**
**Supersede `dec-db39a676`** with this decision. Both its `v0.39.0` target (already passed by `v0.41.1`) and its skill inventory are obsolete; superseding cleanly retires the stale slot under the strict `post_launch` rule.

**Recommended Placement:** Keep `goal-483f99a3` in **`post_launch` / `arc-27` (unphased)**, gated downstream of `v0.41.3`, `v0.42.x`, and `#5821`, with all 24 stale stories retired or rewritten and all new revision tasks storied before any dispatch, and **`dec-db39a676` superseded**.

### codex
[model=default; version=codex-cli 0.174.0]

Keep Stage 0 in **`post_launch` / `arc-27`, with no roadmap phase or release version assigned**. Runtime + Skill Pack remains the primary Stage 0 surface. That design decision establishes what users will use, while release placement depends on what the launch requires. The partial tree on `main` is implementation evidence to audit against the approved inventory of 13 forked ceremonies, `using-synlynk`, and nine unique skills. The proposed v0.43.0 slot is the closest thematic fit, but assigning it now would override the strict post-launch placement without evidence of a launch dependency.

Stage 0 has **no release gate in either direction** with the v0.41.3 sweep roles and reliable-execution probe, the v0.42.x permission registry, coordination ledger epic #5821, or v0.44.0 domain pack v4. Skills document procedures. The runtime owns enforcement, consistent with `dec-1f08e66b`. Where an individual skill teaches a command or workflow that depends on one of those tracks, record the specific dependency on that story. If first-run qualification demonstrates a launch blocker, bring only the verified prerequisite forward through an explicit scope amendment.

Before any dispatch, take all 24 stale stories out of the ready queue and reconcile them against the approved revised plan and the tree on `main`. Update stories that still match, verify and record work already satisfied, and close or supersede obsolete stories with links to their replacements. Create GitHub-linked stories under #5371 for uncovered revision tasks, with plan references, acceptance criteria, and explicit dependencies. Confirm the committed plan and story set agree before returning eligible stories to ready. Reconciliation and host-qualification preparation can proceed in parallel with launch work.

**My vote is `post_launch` / `arc-27`, no phase, with Stage 0 implementation dispatch held until post-launch eligibility and story reconciliation are both satisfied. Supersede the v0.39.0 placement in `dec-db39a676` with this decision and cross-link the records so the expired slot cannot drive release packaging.**

## Synthesis
The three inputs split two to one on placement (two for post_launch, one for v0.42.x), so I weighed each against the constraints.

**Placement.** Claude would put it in v0.42.x. Agy and Codex both vote to stay `post_launch`/`arc-27`. Claude's v0.42.x argument is that Stage 0 is a content migration that needs no new runtime machinery. But that doesn't show a launch dependency, and the strict `post_launch` rule needs one before a goal can be promoted. Agy's 2026-12-15 vote to promote was also a non-gating parallel track, with no launch justification either. Two of the three current votes keep it post_launch. They also agree with the reliable-execution principle in dec-1f08e66b: skills are the prose layer, and code-enforced policy comes first. Promoting now would add churn on top of v0.41.3, the permission registry and coordination ledger #5821, whose contracts the skills would have to encode. The cost of staying put is low. The partial `skills/synlynk/` tree already exists on main, and reconciliation work can proceed without a release slot.

**Gating.** All three agree that Stage 0 gates none of sweep roles, the permission registry, the coordination ledger or domain pack v4. It is softly downstream of the first three. Skills that name roles, permissions or ledger commands should cite the finalized vocabulary, and each such dependency is recorded on the specific story and not as a goal-level gate. Domain pack v4 is independent. If a verified launch blocker appears, only that prerequisite is brought forward, through an explicit scope amendment.

**Stories.** All three agree on the same steps, in this order, before any dispatch:
1. Pull all 24 stale stories out of the ready queue.
2. Diff the partial `skills/synlynk/` tree on main against the Stage 0 inventory: 13 forked ceremonies, `using-synlynk`, and nine unique skills. For each piece, decide whether to keep, rewrite or remove it.
3. Close or supersede the obsolete stories with links to their replacements. Update or verify the ones that still match.
4. Create GOVERNS-linked stories under #5371 for the revision tasks that have none. Each one needs acceptance criteria and explicit dependencies.
5. Confirm the committed plan and the story set agree, then return the stories to ready. Per the project's rule, creation needs no approval and dispatch does.

**dec-db39a676.** All three agree to supersede it. Its v0.39.0 slot has already passed and its inventory is stale. Cross-link the records, with dec-d8475e8f settling scope and this decision settling placement, so the expired slot can't drive release packaging.

Decision: Keep goal-483f99a3 (gh:#5371, synlynk-native skill pack, Stage 0) in `post_launch` / `arc-27` with no phase and no release version. It gates none of sweep roles, the permission registry, the coordination ledger or domain pack v4. It is softly downstream of the first three, with dependencies recorded per story and not as goal-level gates. Before any implementation dispatch, take the 24 stale stories out of the ready queue. Reconcile them and the partial `skills/synlynk/` tree on main against the revised Stage 0 inventory. Supersede or close the obsolete stories, and create GOVERNS-linked stories for the uncovered revision tasks. Hold dispatch until post-launch eligibility is met and the plan and story set agree. Supersede dec-db39a676 with this decision, and cross-link it to dec-d8475e8f.

## Decision
Decision: Keep goal-483f99a3 (gh:#5371, synlynk-native skill pack, Stage 0) in `post_launch` / `arc-27` with no phase and no release version. It gates none of sweep roles, the permission registry, the coordination ledger or domain pack v4. It is softly downstream of the first three, with dependencies recorded per story and not as goal-level gates. Before any implementation dispatch, take the 24 stale stories out of the ready queue. Reconcile them and the partial `skills/synlynk/` tree on main against the revised Stage 0 inventory. Supersede or close the obsolete stories, and create GOVERNS-linked stories for the uncovered revision tasks. Hold dispatch until post-launch eligibility is met and the plan and story set agree. Supersede dec-db39a676 with this decision, and cross-link it to dec-d8475e8f.

> Signatures: see 2026-12-18-where-should-goal-483f99a3-gh-5371-synly-2.json
