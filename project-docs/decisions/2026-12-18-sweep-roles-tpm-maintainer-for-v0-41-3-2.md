<!-- generated - source of truth is state.db -->
---
decision_id: dec-a4563a05
topic: "# Sweep roles (TPM + MAINTAINER) for v0.41.3: mechanism decision brief (2026-12-18)

Question for the DECIDE panel: choose among options 1, 2, 3 and the proposed hybrid (option 4) below, and decide whether permission should be one mechanism (autonomy level) rather than four overlapping vocabularies.

## Owner statements (2026-12-18)
- TPM and MAINTAINER were previously operational at L1/L2/L3 autonomy postures and generated proposals from their charter scopes. They were derailed last week by roadmap drift and related issues.
- MAINTAINER must triage bugs, tech debt and sentinel alerts and keep synlynk in good shape. TPM must pick up ready specs and plans and dispatch them per the release plan.
- The owner asked whether a single mechanism should serve PM and all other roles when activated.
- Decision already taken: TPM promoted L1_ADVISORY to L2_GATED (same as MAINTAINER) on 2026-12-18.

## Verified current state (code and state.db, 2026-12-18)
- Four permission vocabularies exist: global `autonomy_mode` (manual/supervised/autonomous; currently supervised), per-agent `AutonomyLevel` L1/L2/L3 in `workspace_agents`, per-action MAINTAINER config (`enabled`, `dry_run`/`promote`), and the unbuilt registry (#5912) modes off/dry_run/observe/enforce.
- `run_tpm_wake_cycle` at L1 only sweeps when a story already has an approved proposal; otherwise it files an advisory proposal. L2/L3 run `run_sweep_pass`. TPM was at L1 (cause and date unknown) until promotion today.
- `can_auto_advance("execute", SUPERVISED)` is false, so the scheduler runs `cmd_schedule(execute=False)`: even an L2 TPM does not launch scheduled execution while the global mode is supervised. Open owner decision.
- MAINTAINER is L2 with `sentinel_triage` and `backlog_burndown` in promote mode and `mesh_sweep` dry_run. Tickets are filed but not closed or routed (12-01 batch #5634-#5640, #5914 still open).
- 4,480 `tpm_drafted` items vs 358 promoted; miner defect fixed (#5911) but old items not cleaned. #5950: TPM cannot stage a held release_proposal. TPM jobs failed with local-oMLX-unreachable fallbacks or `completed_without_changes`.
- Promotion requires `authorized_by == "human"`; L3 is restricted to TPM only.
- Coordination ledger (epic #5821, spec 2026-12-13, 7 stories): root defect is `acquire_task_lease` read-then-insert with no `BEGIN IMMEDIATE`; two same-story claims reproduced. PR-1 is open as #5999. The daemon launched PR-2 to PR-7 jobs without waiting for PR-1 (dependency order not enforced); PR-3, PR-5 and PR-6 produced unpushed commits based on main without PR-1, PR-2 and PR-4 produced nothing. Sweep stories cost $3.88 so far.
- Registry spec (#5912, 2026-12-16) is merged, nothing implemented; its own open owner questions: pilot workspace and cadence, incident owner per sweep, patch-train selection rule, UTC accounting boundaries. It declares all entries ship off and its modes duplicate L1-L3.

## Week context to weigh (retrospectives, decisions, analyses)
- v0.41.0 release retro (docs/strategy/2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md): the owner was the executor, not the decider; rehearsal differed from the real path; preconditions discovered late; state split across git, state.db and GitHub; target model is advisory L1 with two owner engagement points (initiative proposals and release proposals) and everything else role-owned. Released v0.41.1 afterwards; #5997/#5998 fixed the CI-owned done ref.
- Velocity retrospective synthesis (docs/investigations/velocity-retrospective-synthesis.md, #5926): merge volume held at 82/week but median open-to-merge rose from 18 minutes to 5 hours and p90 from 4.9 hours to 11.9 days; Agy silent exits (#5918) and misleading job status (#5919) are real; GOVERNS slowdown is directional, not proven.
- PM Sweep Claude/Muse panel (docs/strategy/2026-12-13-pm-sweep-claude-muse-panel.md): both reviewers said amend; atomic ownership, fenced external writes, an explicit authority matrix, overlap ordering, and numeric pilot thresholds are must-fix.
- Sweep roles brainstorm decisions (2026-12-15): intake split by type (bug/debt to MAINTAINER, feature and ambiguous to PM, ready items to TPM); TPM slots patch releases; human gate reuses proposal-comment polling; caps $3/job, $60/day, $300/week with slices PM $15, TPM $25, MAINTAINER $20; grouping by module path plus failure type.
- Roadmap drift decision (dec-37768a16, 2026-12-17): hybrid; exempt done/historical goals, place active ones, one batch decision for 14 arcs; no convenience exceptions to gates.
- Reliable-execution decision (dec-1f08e66b, 2026-12-18): conformance probe per harness x model x route and policy enforced in code at dispatch preflight rather than instruction prose; this supports putting permission in one code-enforced place.
- Standing owner principles: invariants always hold, structural enforcement over discipline, no convenience exceptions to review/merge gates, cross-harness review, cost cap breach is efficiency data not failure.

## Options
1. **Restore at prior level.** Diagnose why each role stopped, fix, run at L1-L3, no new modes. Ledger PR-1..7 proceed in parallel but do not block v0.41.3; registry deferred. Pros: fastest, directly restores what the owner is missing, no new vocabulary. Cons: four vocabularies persist; PM and later roles repeat the problem; TPM dispatch can still double-claim.
2. **Restore plus ledger-gated dispatch.** TPM dispatch goes through the ledger's atomic admission; ledger PRs become a hard prerequisite. Pros: closes the double-claim race, one authority across PM, TPM, interactive sessions and workers. Cons: 7 PRs on the critical path, v0.41.3 slips; does not fix the L1/supervised causes.
3. **Restore plus registry as specced.** Implement #5912 with off/dry_run/observe/enforce. Pros: one place for ownership and caps. Cons: fifth vocabulary on top of four, largest surface, unresolved owner questions.
4. **Proposed hybrid (recommended by PM):** v0.41.3 = option 1 (TPM L2 done; decide global mode; MAINTAINER route-and-close loop; clean the 4,480 backlog). Ledger PR-1..7 continue in parallel with enforced dependency order, gating dispatch in a later release. Amend #5912 so the registry holds ownership, enabled, caps and a dry_run flag, with effect permission derived from the owner's autonomy level (L1 proposes, L2 acts after the human gate, L3 acts), placed in v0.42.x after a DECIDE panel.

## Questions for the panel
1. Which option (1, 2, 3 or the hybrid) should v0.41.3 follow, and why?
2. Should permission collapse into one mechanism (autonomy level plus registry ownership/caps) and the registry's off/dry_run/observe/enforce vocabulary be removed or mapped onto L1-L3?
3. Should the global `autonomy_mode` stay supervised, blocking scheduled execution even for L2 roles, or move to autonomous for specific roles only?
4. How should PM, Architect and later roles activate under the chosen mechanism, and what is the minimum authority matrix?
5. What prevents recurrence of this regression (what detects a role silently stalled at L1 or looping with no output)?"
date: 2026-12-18
panel: [claude, codex, agy]
status: approved
---

## Topic
# Sweep roles (TPM + MAINTAINER) for v0.41.3: mechanism decision brief (2026-12-18)

Question for the DECIDE panel: choose among options 1, 2, 3 and the proposed hybrid (option 4) below, and decide whether permission should be one mechanism (autonomy level) rather than four overlapping vocabularies.

## Owner statements (2026-12-18)
- TPM and MAINTAINER were previously operational at L1/L2/L3 autonomy postures and generated proposals from their charter scopes. They were derailed last week by roadmap drift and related issues.
- MAINTAINER must triage bugs, tech debt and sentinel alerts and keep synlynk in good shape. TPM must pick up ready specs and plans and dispatch them per the release plan.
- The owner asked whether a single mechanism should serve PM and all other roles when activated.
- Decision already taken: TPM promoted L1_ADVISORY to L2_GATED (same as MAINTAINER) on 2026-12-18.

## Verified current state (code and state.db, 2026-12-18)
- Four permission vocabularies exist: global `autonomy_mode` (manual/supervised/autonomous; currently supervised), per-agent `AutonomyLevel` L1/L2/L3 in `workspace_agents`, per-action MAINTAINER config (`enabled`, `dry_run`/`promote`), and the unbuilt registry (#5912) modes off/dry_run/observe/enforce.
- `run_tpm_wake_cycle` at L1 only sweeps when a story already has an approved proposal; otherwise it files an advisory proposal. L2/L3 run `run_sweep_pass`. TPM was at L1 (cause and date unknown) until promotion today.
- `can_auto_advance("execute", SUPERVISED)` is false, so the scheduler runs `cmd_schedule(execute=False)`: even an L2 TPM does not launch scheduled execution while the global mode is supervised. Open owner decision.
- MAINTAINER is L2 with `sentinel_triage` and `backlog_burndown` in promote mode and `mesh_sweep` dry_run. Tickets are filed but not closed or routed (12-01 batch #5634-#5640, #5914 still open).
- 4,480 `tpm_drafted` items vs 358 promoted; miner defect fixed (#5911) but old items not cleaned. #5950: TPM cannot stage a held release_proposal. TPM jobs failed with local-oMLX-unreachable fallbacks or `completed_without_changes`.
- Promotion requires `authorized_by == "human"`; L3 is restricted to TPM only.
- Coordination ledger (epic #5821, spec 2026-12-13, 7 stories): root defect is `acquire_task_lease` read-then-insert with no `BEGIN IMMEDIATE`; two same-story claims reproduced. PR-1 is open as #5999. The daemon launched PR-2 to PR-7 jobs without waiting for PR-1 (dependency order not enforced); PR-3, PR-5 and PR-6 produced unpushed commits based on main without PR-1, PR-2 and PR-4 produced nothing. Sweep stories cost $3.88 so far.
- Registry spec (#5912, 2026-12-16) is merged, nothing implemented; its own open owner questions: pilot workspace and cadence, incident owner per sweep, patch-train selection rule, UTC accounting boundaries. It declares all entries ship off and its modes duplicate L1-L3.

## Week context to weigh (retrospectives, decisions, analyses)
- v0.41.0 release retro (docs/strategy/2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md): the owner was the executor, not the decider; rehearsal differed from the real path; preconditions discovered late; state split across git, state.db and GitHub; target model is advisory L1 with two owner engagement points (initiative proposals and release proposals) and everything else role-owned. Released v0.41.1 afterwards; #5997/#5998 fixed the CI-owned done ref.
- Velocity retrospective synthesis (docs/investigations/velocity-retrospective-synthesis.md, #5926): merge volume held at 82/week but median open-to-merge rose from 18 minutes to 5 hours and p90 from 4.9 hours to 11.9 days; Agy silent exits (#5918) and misleading job status (#5919) are real; GOVERNS slowdown is directional, not proven.
- PM Sweep Claude/Muse panel (docs/strategy/2026-12-13-pm-sweep-claude-muse-panel.md): both reviewers said amend; atomic ownership, fenced external writes, an explicit authority matrix, overlap ordering, and numeric pilot thresholds are must-fix.
- Sweep roles brainstorm decisions (2026-12-15): intake split by type (bug/debt to MAINTAINER, feature and ambiguous to PM, ready items to TPM); TPM slots patch releases; human gate reuses proposal-comment polling; caps $3/job, $60/day, $300/week with slices PM $15, TPM $25, MAINTAINER $20; grouping by module path plus failure type.
- Roadmap drift decision (dec-37768a16, 2026-12-17): hybrid; exempt done/historical goals, place active ones, one batch decision for 14 arcs; no convenience exceptions to gates.
- Reliable-execution decision (dec-1f08e66b, 2026-12-18): conformance probe per harness x model x route and policy enforced in code at dispatch preflight rather than instruction prose; this supports putting permission in one code-enforced place.
- Standing owner principles: invariants always hold, structural enforcement over discipline, no convenience exceptions to review/merge gates, cross-harness review, cost cap breach is efficiency data not failure.

## Options
1. **Restore at prior level.** Diagnose why each role stopped, fix, run at L1-L3, no new modes. Ledger PR-1..7 proceed in parallel but do not block v0.41.3; registry deferred. Pros: fastest, directly restores what the owner is missing, no new vocabulary. Cons: four vocabularies persist; PM and later roles repeat the problem; TPM dispatch can still double-claim.
2. **Restore plus ledger-gated dispatch.** TPM dispatch goes through the ledger's atomic admission; ledger PRs become a hard prerequisite. Pros: closes the double-claim race, one authority across PM, TPM, interactive sessions and workers. Cons: 7 PRs on the critical path, v0.41.3 slips; does not fix the L1/supervised causes.
3. **Restore plus registry as specced.** Implement #5912 with off/dry_run/observe/enforce. Pros: one place for ownership and caps. Cons: fifth vocabulary on top of four, largest surface, unresolved owner questions.
4. **Proposed hybrid (recommended by PM):** v0.41.3 = option 1 (TPM L2 done; decide global mode; MAINTAINER route-and-close loop; clean the 4,480 backlog). Ledger PR-1..7 continue in parallel with enforced dependency order, gating dispatch in a later release. Amend #5912 so the registry holds ownership, enabled, caps and a dry_run flag, with effect permission derived from the owner's autonomy level (L1 proposes, L2 acts after the human gate, L3 acts), placed in v0.42.x after a DECIDE panel.

## Questions for the panel
1. Which option (1, 2, 3 or the hybrid) should v0.41.3 follow, and why?
2. Should permission collapse into one mechanism (autonomy level plus registry ownership/caps) and the registry's off/dry_run/observe/enforce vocabulary be removed or mapped onto L1-L3?
3. Should the global `autonomy_mode` stay supervised, blocking scheduled execution even for L2 roles, or move to autonomous for specific roles only?
4. How should PM, Architect and later roles activate under the chosen mechanism, and what is the minimum authority matrix?
5. What prevents recurrence of this regression (what detects a role silently stalled at L1 or looping with no output)?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Analysis**

The evidence points to a coordination and observability failure more than a missing-mode failure. The roles stalled silently: TPM sat at L1 for an unknown cause and date, tickets were filed but never routed or closed, and 4,480 drafted items sat uncleaned. The v0.41.0 retro says the same thing: state was split across git, state.db and GitHub, and preconditions surfaced late. A fifth vocabulary (option 3) makes that worse. Making ledger PR-1..7 a hard prerequisite (option 2) puts seven PRs on the critical path, and the daemon has already shown it can't enforce their dependency order.

**1. Option.** Follow the hybrid. v0.41.3 should be option 1 plus two guard fixes that cost little. First, enforce dependency order in the daemon, because PR-3, PR-5 and PR-6 were built on main without PR-1. Second, cap TPM at one concurrent dispatch per story until #5999 lands. That removes the double-claim risk without making the ledger a blocker. The ledger gates dispatch in a later release.

**2. One mechanism.** Yes. Autonomy level L1/L2/L3 should be the only effect-permission axis. L1 proposes, L2 acts after the human gate, and L3 acts autonomously. The registry should hold ownership, enabled, caps and a dry_run flag only. Remove off/dry_run/observe/enforce from #5912, and map `enforce` to "the owner's level permits the effect". Per-action MAINTAINER config (`promote`/`dry_run`) folds into the registry's dry_run flag. Resolve #5912's open questions in that same amendment.

**3. Global mode.** Don't let a global switch silently override per-role levels. That is the current bug: an L2 TPM does nothing under supervised. Keep `autonomy_mode` as a ceiling, but make it visible. Either set it to autonomous and let per-role levels bind, or keep supervised and make `doctor` and `status` print "TPM L2 but execution blocked by global supervised". My recommendation is the first. Use the stricter ceiling only for L3 and cost-cap breaches, with the $3/job, $60/day and $300/week caps as the real safety net.

**4. Activation and authority matrix.** Each role gets one owner per object type, an L-level, a cap slice and a list of permitted effects. PM owns intake and proposals, TPM owns dispatch and release slotting, MAINTAINER owns triage and close, and Architect owns specs and review. New roles start at L1 with dry_run on, and promotion requires `authorized_by == "human"`.

**5. Recurrence.** Add a stall detector to `doctor` and the sentinel. It should alert when a role has no state-changing action for N cycles, when proposals sit unpromoted past a threshold, when a role has been at L1 for more than X days without a recorded reason, and when jobs end in `completed_without_changes` repeatedly. Also log every level or mode change with its author.

**Position:** v0.41.3 should follow the hybrid. Restore TPM and MAINTAINER at L2 with the two guards, collapse permission into autonomy level plus registry ownership and caps, drop the registry's four modes, make the global-mode ceiling visible, and add stall detection so silent regressions get caught.

### codex
[model=default; version=codex-cli 0.174.0]

**Vote for the hybrid, with atomic admission as a prerequisite for unattended dispatch.** v0.41.3 should restore TPM intake and staging at L2, fix the held-release-proposal path, and give MAINTAINER a route-and-verify loop that closes tickets once resolution is verified. Reconcile the 4,480 drafts in batches, preserving approved and active work. Land ledger changes in dependency order and gate dispatch on verified atomic admission and fenced writes for the enabled path. The full seven-PR epic can continue independently of the release.

Keep global `autonomy_mode` supervised in v0.41.3. In v0.42.x, replace the global execution switch with role-scoped authority enforced at dispatch preflight. Use one permission model: L1 proposes, L2 performs an authorized effect after recorded human approval, and L3 performs explicitly delegated effects. The registry should hold ownership, enabled state, caps, and a dry-run flag that suppresses writes. Remove the registry’s four-mode enum from the spec. Preserve initiative and release approvals, independent review, and merge authority at every level.

| Role | Minimum authority |
|---|---|
| PM | Own feature and ambiguous intake. Start at L1 and submit initiative proposals for owner approval. |
| Architect | Own technical design and dependency review. Start at L1. Review authority requires a separate role grant and an independent reviewer. |
| TPM | Own ready-work intake and patch-train staging. At L2, dispatch only approved work with satisfied dependencies and an atomic claim. |
| MAINTAINER | Own bug, debt, and sentinel triage. At L2, route and close within the scope of recorded approval after verifying resolution. |

Require explicit activation, an expected posture, and an allowed-action list for each future role. Alert on posture drift or two missed wakes. With eligible work present, alert after two consecutive wakes without a verified state change, and distinguish blocked, failed, and empty runs. Before enabling scheduled dispatch, exercise the real scheduler path and require zero duplicate admissions or dependency violations in the pilot.

**My position is to ship the bounded hybrid in v0.41.3, keep global supervision in place, and adopt one role-scoped autonomy model in v0.42.x.** The dispatch gate should follow verified safety properties on the live path, while triage, staging, and backlog recovery proceed now.

### agy
[model=default; version=1.5.29]

Last completed: Roadmap drift: treat post_launch as placed (gh:#5962).
Next in [todo.md](file:///Users/nikhilsoman/dev/synlynk/project-docs/todo.md): DPC T5: Reviewed reference and release evidence (spec S5).

**1. Option Choice:** v0.41.3 should follow **Option 4 (Hybrid)**. Option 1 leaves the 4,480-item `tpm_drafted` backlog, MAINTAINER route-and-close gap, and four-vocabulary sprawl untouched. Option 2 puts 7 ledger PRs (#5821)—already misfiring via out-of-order PR-2..7 dispatches—on the critical path, delaying v0.41.3 without fixing L1/`supervised` or `#5950`. Option 3 adds a fifth vocabulary before `#5912`'s open owner questions are settled. Hybrid restores operational sweep value in v0.41.3 while letting the ledger land cleanly in dependency order for v0.42.x.

**2. Single Permission Mechanism:** Yes—collapse permission into **one code-enforced preflight mechanism** (`dec-1f08e66b`). `AutonomyLevel` (L1 advisory, L2 gated, L3 autonomous) should be the sole effect-permission axis; the registry should hold only `enabled`, ownership, caps, and a `dry_run` flag. Remove `off/dry_run/observe/enforce` and MAINTAINER's `dry_run/promote` split (`off` → `enabled=False`, `observe` → L1, `enforce` → L2/L3).

**3. Global `autonomy_mode`:** Do not let global `supervised` silently neuter L2 roles via `cmd_schedule(execute=False)`. Keep `supervised` as the default ceiling for unpromoted roles, but allow `can_auto_advance("execute", ...)` for explicitly human-promoted L2+ roles once their human gate (approved proposal) is satisfied.

**4. Role Activation & Minimum Authority Matrix:** New roles (PM, Architect) onboard into the registry with `enabled=True` at `L1_ADVISORY`, promoted only by `authorized_by == "human"`. Minimum matrix: **MAINTAINER** owns bug/debt/sentinel triage and ticket closure; **PM** owns feature/ambiguous intake; **Architect** owns specs/architecture; **TPM** owns ready-plan dispatch and patch slotting (sole L3 candidate). L1 proposes; L2 acts post-gate; L3 acts within caps; cross-harness review/merge gates always hold.

**5. Preventing Recurrence:** Enforce three structural checks: (a) alert when a role's `AutonomyLevel` regresses or global mode overrides L2 execution; (b) detect consecutive `completed_without_changes`, oMLX-unreachable fallbacks, or unclosed triage batches; (c) enforce dispatch preflight conformance and dependency ordering (e.g., blocking PR-2..7 until PR-1 `#5999` merges).

**Position:** I recommend **Option 4 (Hybrid)** for v0.41.3, collapsing all permission vocabularies into `AutonomyLevel` (with registry ownership, caps, and `dry_run`), scoping scheduled execution to L2+ gated roles rather than a blanket global `supervised` block, and enforcing preflight dependency and zero-progress checks before v0.42.x.

## Synthesis
**Synthesis**

All three panelists chose the hybrid, and they agree on most of the rest. They disagree on one point, the global mode, which I resolve below.

**Where they agree**
- **Option 3 is rejected.** It adds a fifth permission vocabulary while #5912's owner questions are still open.
- **Option 2 is rejected as a v0.41.3 blocker.** It puts seven PRs on the critical path. The daemon has already launched PR-2 to PR-7 out of order, so it can't enforce their dependencies yet.
- **Autonomy level is the only effect-permission axis.** L1 proposes, L2 acts after the recorded human gate, and L3 acts within delegated scope and caps. The registry holds ownership, enabled, caps and a `dry_run` write-suppression flag. Its off/dry_run/observe/enforce enum is removed. MAINTAINER's `promote`/`dry_run` split folds into the same flag.
- **Promotion stays human-only** (`authorized_by == "human"`). Review, merge and cross-harness gates hold at every level.
- **New roles start at L1 with `dry_run` on.**
- **The recurrence fix is stall detection and audit logging, not more modes.**

**The disagreement: global `autonomy_mode`**
- **Claude** wants it moved to autonomous, or made visible.
- **Codex** wants it kept supervised in v0.41.3 and replaced by role-scoped authority in v0.42.x.
- **Agy** wants a carve-out so human-promoted L2+ roles can execute once their gate is met.

I side with Codex on the timing. Flipping the global mode, or adding a carve-out, now would be a convenience exception to a gate. Your standing principles rule that out, and the ledger's atomic admission isn't live yet, so a double-claim is still possible. Claude is right about the failure itself, though. An L2 TPM silently does nothing under supervised, and that is how the regression went unnoticed. So the block must be visible, and the scheduler must not drop the work silently.

**Minimum authority matrix**

| Role | Owns | Starts at |
|---|---|---|
| PM | Feature and ambiguous intake, initiative proposals | L1 |
| Architect | Specs, dependency review. Review authority needs a separate grant and an independent reviewer. | L1 |
| TPM | Ready-work intake, patch-train staging. At L2, dispatches only approved work with satisfied dependencies and an atomic claim. | L2 (promoted 2026-12-18) |
| MAINTAINER | Bug, debt and sentinel triage. At L2, routes and closes after verifying resolution, within recorded approval. | L2 |

**Decision:** v0.41.3 follows the hybrid, which is option 1 plus three cheap guards. TPM stays at L2, with the #5950 held-release-proposal staging fix. MAINTAINER gets a route-and-verify-then-close loop for the open 12-01 batch (#5634–#5640) and #5914. The 4,480 `tpm_drafted` items are reconciled in batches, preserving approved and active work. The guards are: (1) the daemon enforces ledger dependency order, so PR-2 to PR-7 cannot launch before PR-1 (#5999) merges. (2) TPM is limited to one concurrent dispatch per story until #5999 lands. (3) `doctor` and `status` print any role whose level permits an effect that the global mode blocks. For example, they would show "TPM L2, execution blocked by supervised". Global `autonomy_mode` stays supervised in v0.41.3. I am not adding exceptions to it, and scheduled execution of approved work stays a manual or owner-gated step until the ledger gates dispatch. In v0.42.x, after a follow-up DECIDE panel, #5912 is amended so permission is autonomy level plus registry ownership, caps and `dry_run`, with the four-mode enum removed. The global switch is then replaced by role-scoped authority enforced at dispatch preflight (per dec-1f08e66b). The amendment also answers #5912's open questions (pilot workspace, incident owner, patch-train rule, UTC boundaries). Scheduled dispatch is enabled only after a pilot on the real scheduler path shows zero duplicate admissions and zero dependency violations. To catch silent regressions, `doctor` and the sentinel alert on four conditions:
- A role's level drifts from its expected posture.
- A role misses two wakes.
- A role has eligible work but no verified state change for two consecutive wakes, with blocked, failed and empty runs reported separately.
- Jobs repeatedly end in `completed_without_changes` or hit oMLX-unreachable fallbacks.

Every level or mode change is logged with its author and reason.

## Decision
Every level or mode change is logged with its author and reason.

> Signatures: see 2026-12-18-sweep-roles-tpm-maintainer-for-v0-41-3-2.json
