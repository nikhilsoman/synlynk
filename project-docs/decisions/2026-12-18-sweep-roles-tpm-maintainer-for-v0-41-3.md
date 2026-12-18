<!-- generated - source of truth is state.db -->
---
decision_id: dec-6b8fa114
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

**Position: adopt the PM hybrid (option 4) for v0.41.3. Collapse permission into autonomy level plus registry ownership/caps, and remove the off/dry_run/observe/enforce vocabulary.**

**Q1: Which option.** Option 1 is the right v0.41.3 scope, because the owner is missing working TPM and MAINTAINER loops now. Option 2 puts seven PRs on the critical path, and the ledger run showed dependency order isn't enforced. PR-3, PR-5 and PR-6 were built without PR-1. Option 3 adds a fifth vocabulary on top of unresolved owner questions. The hybrid takes option 1's speed and keeps the ledger and registry on a path to later releases. One condition: the double-claim race is real. So v0.41.3 should cap TPM at one active dispatch per story, using a plain unique constraint or `BEGIN IMMEDIATE` as a stopgap, and ship PR-1 (#5999) first as a small fix.

**Q2: One mechanism.** Yes. Autonomy level is the effect permission: L1 proposes, L2 acts after the human gate, L3 acts. The registry should hold only facts about the work: owner, enabled, caps, and a dry_run flag for rehearsal. Mapping `observe` and `enforce` onto L1–L3 is the wrong move. They are policy-gate modes, a different axis, and they should keep the names the code already uses. Delete the registry's mode vocabulary and per-action MAINTAINER `dry_run`/`promote` once L-levels cover them.

**Q3: Global mode.** Don't leave supervised as a silent blocker. A role at L2 that cannot execute is the same stall at a different layer. Replace the global switch with per-role execution grants, so TPM at L2 can run scheduled execution and the global mode stays a ceiling. That follows structural enforcement over discipline, and it avoids a convenience exception.

**Q4: Activation and matrix.** PM, Architect and later roles start at L1 with owner, caps and a dry_run flag in the registry. They move up only on a human promotion, with `authorized_by == "human"` as today. The minimum matrix has one row per role and four columns: may propose, may dispatch, may merge, and a cost slice. Merge stays with the cross-harness reviewer for every role. L3 stays TPM-only until it has measured evidence.

**Q5: Recurrence.** Add a stall detector in code. It flags any role that is enabled but has had no promoted output, or only `completed_without_changes` jobs, for N cycles. It also flags any role whose level differs from its configured level, and records every level change with a date and an actor. The 4,480-item `tpm_drafted` backlog would have tripped this. Surface it in `synlynk doctor` and in the sentinel feed, which MAINTAINER already triages.

**Final position:** v0.41.3 follows the hybrid. It restores TPM and MAINTAINER with the route-and-close loop, the backlog cleanup, per-role execution grants and the stall detector. The ledger continues in parallel with enforced ordering. The registry is amended to ownership and caps, with permission derived from autonomy level, and goes to a DECIDE panel for v0.42.x.

### codex
[model=default; version=codex-cli 0.174.0]

**Choose the hybrid with one release condition: keep automated TPM execution paused until dispatch has atomic admission and enforces prerequisite order.** v0.41.3 can restore TPM’s L2 intake, release staging, and approved handoff, restore MAINTAINER’s triage through routing and verified closure, and reconcile the 4,480 drafts while preserving active work. The reproduced double claim and out-of-order ledger jobs justify gating execution. Any ledger work beyond that safety boundary can proceed in dependency order outside the release critical path.

Use one code-enforced permission mechanism across roles. L1 proposes, L2 performs a scoped effect after a recorded human approval for that effect, and L3 performs preauthorized effects within its charter. Keep the registry for ownership, activation, caps, and dry-run simulation. Remove `observe` and `enforce` as permission modes. An inactive entry is disabled, and observation without effects is covered by dry-run. Keep global `autonomy_mode` supervised for v0.41.3. Once admission is safe, make scheduled execution use the same role-and-action preflight as interactive execution. An L2 role can then execute an approved action while the workspace stays supervised.

The minimum authority matrix should assign PM feature and ambiguous intake plus initiative proposals, Architect architecture decisions and conformance review, MAINTAINER bug, debt, and sentinel triage through routing and closure, and TPM ready-work dispatch and patch-train staging. Activate PM, Architect, and later roles at L1 with explicit charters and named owners. Require human approval for posture changes, initiatives, and releases. Preserve independent review and merge gates at every level.

Record each wake’s expected and effective posture, gate decision, eligible work count, and durable outcomes. Alert immediately on posture drift and after two consecutive wakes with eligible work but no outcome or recorded blocker. Track fallback failures separately and verify route health with the agreed harness × model × route probes.

My vote is the guarded hybrid for v0.41.3, with global supervision retained and automated TPM dispatch gated on atomic admission and dependency enforcement. In v0.42.x, adopt role autonomy as the sole effect-permission mechanism and keep the registry focused on ownership and operating limits.

### agy
[model=default; version=1.5.29]

**1. Option Choice**
Follow the **Proposed Hybrid** for v0.41.3, with one amendment: land ledger PR-1 (`#5999`, adding `BEGIN IMMEDIATE` to `acquire_task_lease`) alongside v0.41.3, while deferring ledger PRs 2–7 (with enforced dependency ordering) to v0.42.x. Option 3 introduces a fifth vocabulary and blocks on unresolved owner questions; Option 2 puts seven PRs on the critical path; pure Option 1 leaves the reproduced same-story double-claim race open. The hybrid restores TPM (L2) and MAINTAINER (route-and-close loop plus cleaning the 4,480 `tpm_drafted` backlog) immediately while closing the root atomicity defect.

**2. Single Permission Mechanism**
**Yes—collapse permission into one code-enforced mechanism.** `AutonomyLevel` (`L1`/`L2`/`L3`) should be the sole authority vocabulary. Remove the registry's `off`/`dry_run`/`observe`/`enforce` modes and per-action `promote` strings; amend `#5912` so the registry holds only `enabled`, a `dry_run` boolean, charter ownership, and cost caps, with effect permission derived strictly from `L1` (propose), `L2` (act after human gate), and `L3` (act autonomously, TPM-only).

**3. Global `autonomy_mode`**
**Stop letting global `supervised` block L2 scheduled execution.** Leaving `can_auto_advance("execute", SUPERVISED)` false nullifies TPM's L2 promotion. Scope scheduler execution to role `AutonomyLevel` (allowing L2/L3 roles to launch gated/approved work) or exempt promoted roles from the global `supervised` block rather than flipping global mode to `autonomous` for all roles.

**4. New Role Activation & Minimum Authority Matrix**
Activate PM, Architect, and later roles at `L1_ADVISORY` (`enabled=true`, `dry_run=false`), requiring `authorized_by == "human"` for L2 promotion. Minimum authority matrix per role:
- `charter_scope` (owned intake/work types)
- `autonomy_level` (`L1`/`L2`/`L3`)
- `fenced_writes` (allowed external mutations)
- `cost_caps` (job/day/week)
- `human_gate` (derived from level)

**5. Preventing Recurrence**
Add automated health invariants that alert when: (a) a role's `AutonomyLevel` changes without a human audit record, (b) `completed_without_changes` or unreachable-fallback failures repeat across consecutive runs, or (c) an enabled role records zero state transitions across its cadence window.

**Position**
I recommend the **Proposed Hybrid (with PR-1 `#5999` included in v0.41.3)**, collapsing all permission vocabularies into **one code-enforced `AutonomyLevel` (L1–L3)** backed by a metadata-only registry, scoping scheduled execution to role level rather than global `supervised`, activating new roles at L1, and adding stall and empty-loop detection invariants.

## Synthesis
Synthesis of the three panel positions (claude, codex, agy):

**Where they agree**
- **Q1:** All three pick the hybrid for v0.41.3. Option 2 puts seven PRs on the critical path, and the ledger run showed dependency order isn't enforced. Option 3 adds a fifth permission vocabulary on top of unresolved owner questions.
- **Q2:** All three collapse permission into one mechanism. L1 proposes, L2 acts after a recorded human gate, and L3 acts within a preauthorized charter. The registry keeps ownership, enabled, caps and a `dry_run` flag. Its `off/dry_run/observe/enforce` modes and MAINTAINER's per-action `promote` strings go away. Codex and Agy make the removal explicit. Claude adds a caveat: `observe`/`enforce` are policy-gate modes on a different axis, so they shouldn't be mapped onto L1–L3. They should keep the names the code already uses.
- **Q3:** All three say a role at L2 must be able to execute even while the workspace is supervised. Otherwise TPM's promotion is nullified. Claude and Agy make execution a per-role grant, with the global mode as a ceiling. Codex keeps the global mode supervised and applies the same role-and-action preflight to scheduled runs.
- **Q4:** PM, Architect and later roles start at L1 with a named owner, a charter and caps. Moving up requires a human promotion (`authorized_by == "human"`). Merge stays with the cross-harness reviewer at every level. L3 stays TPM-only until there is measured evidence.
- **Q5:** All three want a stall detector in code. It should flag posture drift, repeated `completed_without_changes` or fallback failures, and an enabled role with no durable outcome over its cadence window.

**Where they differ**
- **Double-claim race.** Claude and Agy want PR-1 (#5999, `BEGIN IMMEDIATE` in `acquire_task_lease`) in v0.41.3 as a small fix, with PRs 2–7 following in v0.42.x. Codex goes further: automated TPM execution stays paused until atomic admission and dependency ordering are enforced.
- **Global mode.** Codex keeps global `supervised` for now. Claude and Agy would replace it with per-role execution grants.

**Resolution.** The reproduced same-story double claim and the out-of-order ledger jobs are real, so Codex's gate is right. Restoring TPM's L2 intake and staging doesn't depend on it. Only automated execution does. PR-1 is small, so it can land in v0.41.3 and the gate lifts when it does. The per-role versus global-mode question follows from the single-mechanism decision: the global mode stays as a ceiling and a role's level determines what it may execute under it.

Decision: Follow the guarded hybrid for v0.41.3. TPM stays at L2, and MAINTAINER gets its route-and-close loop. The 4,480-item `tpm_drafted` backlog is cleaned up while active work is preserved. Ledger PR-1 (#5999) lands in v0.41.3, and TPM's automated execution stays paused until it merges. Ledger PRs 2–7 continue in dependency order outside the release critical path. Permission becomes one code-enforced mechanism. Autonomy level (L1 proposes, L2 acts after a recorded human gate, L3 acts within its charter and is TPM-only) is the sole effect permission. The registry (#5912) is amended to hold only ownership, enabled, caps and a `dry_run` flag, and its `off/dry_run/observe/enforce` vocabulary is dropped. It goes to a DECIDE panel for v0.42.x. Global `autonomy_mode` stays supervised as a ceiling for v0.41.3. Once admission is atomic, scheduled execution uses the same role-and-action preflight as interactive runs, so an L2 role can execute approved work while the workspace stays supervised. PM, Architect and later roles activate at L1 with a named owner, charter and cost slice. They need a human promotion to rise, and merge and cross-harness review gates hold at every level. A code-level stall detector surfaces in `synlynk doctor` and the sentinel feed. It alerts on any change to a role's autonomy level without a human audit record, on two consecutive wakes with eligible work but no outcome or recorded blocker, and on repeated `completed_without_changes` or fallback failures.

## Decision
Decision: Follow the guarded hybrid for v0.41.3. TPM stays at L2, and MAINTAINER gets its route-and-close loop. The 4,480-item `tpm_drafted` backlog is cleaned up while active work is preserved. Ledger PR-1 (#5999) lands in v0.41.3, and TPM's automated execution stays paused until it merges. Ledger PRs 2–7 continue in dependency order outside the release critical path. Permission becomes one code-enforced mechanism. Autonomy level (L1 proposes, L2 acts after a recorded human gate, L3 acts within its charter and is TPM-only) is the sole effect permission. The registry (#5912) is amended to hold only ownership, enabled, caps and a `dry_run` flag, and its `off/dry_run/observe/enforce` vocabulary is dropped. It goes to a DECIDE panel for v0.42.x. Global `autonomy_mode` stays supervised as a ceiling for v0.41.3. Once admission is atomic, scheduled execution uses the same role-and-action preflight as interactive runs, so an L2 role can execute approved work while the workspace stays supervised. PM, Architect and later roles activate at L1 with a named owner, charter and cost slice. They need a human promotion to rise, and merge and cross-harness review gates hold at every level. A code-level stall detector surfaces in `synlynk doctor` and the sentinel feed. It alerts on any change to a role's autonomy level without a human audit record, on two consecutive wakes with eligible work but no outcome or recorded blocker, and on repeated `completed_without_changes` or fallback failures.

> Signatures: see 2026-12-18-sweep-roles-tpm-maintainer-for-v0-41-3.json
