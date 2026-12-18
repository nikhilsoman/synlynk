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
