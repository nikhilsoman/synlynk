<!-- generated - source of truth is state.db -->
---
decision_id: dec-23c19353
topic: "Should revision 3 of docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md be approved for planning, or does it still need changes? Earlier panel (claude/agy/codex) and a standalone Muse review requested changes on revisions 1 and 2; check that their blocking defects and gaps are genuinely resolved and flag anything new."
date: 2026-12-16
panel: [claude, agy, codex, muse]
status: approved
---

## Topic
Should revision 3 of docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md be approved for planning, or does it still need changes? Earlier panel (claude/agy/codex) and a standalone Muse review requested changes on revisions 1 and 2; check that their blocking defects and gaps are genuinely resolved and flag anything new.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Position: approve for planning, with a short list of conditions to carry into the plan.** I read the spec and the rev 2 → rev 3 diff. I did not re-run the code claims.

**Earlier blocking defects**
- **One goal per ticket (rev 1 defect 1):** resolved. 5.1 keys each ticket on `(goal, part)`, and parts are first-class with dependency ordering.
- **Tentative version (defect 2):** resolved. The ticket id is the identity. `provisional://<id>` survives a rename. The release gate alone binds the final version.
- **Status guard and external effects (defect 3):** resolved. 5.4 puts the "activate first" guard before any mutation. It also specifies intent row, then effect, then commit, with an idempotency marker. Per-ticket scoping is required rather than deferred.
- **Muse's four gaps:** all four are genuinely closed.
  - Batch atomicity is now split into a DB-only phase and a per-item GitHub phase.
  - `--by` takes a ticket id, with a hold cascade and `--reset-stories`.
  - The collision guard runs in plan replay, and there is a NULL-rank tie-break.
  - The audit schema and retention are fixed, with busy-timeout retry.

**New issues in rev 3** (none blocking, all fixable in the plan or a small edit)
1. **Test-numbering typo.** Section 8 has two items numbered 9. Muse's gaps also added no tests: two-phase batch partial failure, `--by` validation, part-hold cascade, tie-break determinism, and the busy-retry limit.
2. **Phase 2 gap.** It lets some GitHub items complete while others are pending, but the plan doesn't say whether `stage-sequence` may re-order or supersede held tickets mid-way. Say that a re-run recomputes from current state.
3. **`supersede_reason` vs `--by`.** Storing the replacement's label in `superseded_by_version` can go stale, because labels are renamable. The audit event's id is authoritative, so state that.
4. **Registry mode "strictest of the three" for Studio:** if `stage` is in `dry_run`, a Studio caller might silently no-op. The spec should say how the user is told.
5. **Scope.** The spec bundles stage, supersede, activate, batch, rank, status guard, per-ticket polling and the migration into one v0.41.1 patch. Q1's split fallback (rank to v0.41.2) should be the default plan sequencing, so the schema migration doesn't gate the verbs.
6. **Unverified claims.** Several code claims are "read from code, not run", for example the approve helpers filtering on `status='open'`. The plan's first task should be a characterization test of those.

**Process note:** the spec says a fresh panel is required. This panel is that pass. Approval should be recorded as an owner decision, with Muse still shadow-only.

**Recommendation:** approve rev 3 for planning. Fold items 1–6 into the plan as explicit tasks or tests, and sequence rank last.

### agy
[model=default; version=1.5.29]

Revision 3 of [2026-12-16-tpm-stage-and-supersede-release-proposals-design.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md) genuinely resolves the three blocking defects from [dec-6336160a](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/project-docs/decisions/2026-12-16-should-the-design-in-docs-superpowers-sp.md) and the four Muse calibration gaps:

1. **Panel blocking defects:** Section 5.1 restricts `stage` to one goal per ticket with explicit `(goal, theme, part)` continuation parts and edit-preserving re-staging, eliminating the `dec-fcec4295` cross-theme conflict. Sections 5.3–5.4 decouple tentative labels (`vX.Y.Z-proposed`) from cut-time version binding at the release approval gate. Section 5.4 adds a pre-mutation status guard before story promotion—verified needed in [`_apply_approve`](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/synlynk/tpm_sweep.py#L2038-L2068), which currently promotes all `constituent_story_ids` before filtering `status='open'`—alongside per-ticket scoping and idempotent GitHub markers.
2. **Panel follow-ons and Muse gaps:** Legacy collision cleanup (tickets 18–23) is enforced as a pre-apply guard rather than a manual step (§5.7), doctor provenance checks audit events instead of `staged_by` (§5.6), [`_derive_dynamic_bookends`](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/synlynk/tpm_sweep.py#L939) is cited accurately with a deterministic NULL-rank tie-break (§5.5), and `can_create_goals` remains restricted to `pm` and `architect` as confirmed in [`policy.py`](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/synlynk/policy.py#L36). Muse's batch-atomicity, part-cascade (`--by` ticket id, `--reset-stories`), collision-plan, and SQLite concurrency/audit-schema gaps are all addressed in Sections 5.1–5.2, 5.6, and 7.

Three minor internal discrepancies remain, none architectural:
- **§5.2 vs. §7:** §5.2 still states `--apply` executes "in one transaction," whereas §7 specifies a two-phase apply (DB-only transaction first, per-item GitHub effects second).
- **§5.1 vs. §5.3:** §5.1 step 5 writes the tentative label to `story_id`, while §5.3 introduces `tentative_version` and reserves `story_id` for legacy rows; [`studio_data`](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/synlynk/roadmap_studio.py#L146-L150) currently aliases `story_id AS release_version`, so the read/write contract should be aligned.
- **`release_group` persistence:** §§5.1–5.2 reference `release_group` for multi-goal releases, but §5.3 omits a `release_group` column.

**Recommendation:** **Approve Revision 3 for planning.** The blocking defects, panel conditions, and Muse gaps are resolved, and the three remaining discrepancies are minor clarifications best settled directly in the implementation plan without another spec revision cycle.

### codex
[model=default; version=codex-cli 0.174.0]

Revision 3 addresses the panel’s approval-ordering defect. It requires an `open` ticket before any story promotion and tests both CLI and Studio. It also separates tentative proposal labels from cut-time version binding, keeps goal creation with PM and Architect, and ties staging provenance to an audit event. I assessed the Muse findings from the summary in §12. [Original panel decision](/Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/project-docs/decisions/2026-12-16-should-the-design-in-docs-superpowers-sp.md)

- **Packaging and version identity.** One goal part per ticket preserves theme boundaries, but the exclusive version claim leaves no coherent rule for multiple tickets in one `release_group`. §§5.1 and 5.3 also disagree on whether new rows store their version in `story_id`, which is required and still used by sweep and Studio. The schema already has `goal_id`, `part_index`, and `total_parts`. Define the group’s version claim, the per-ticket fields, and which predecessor states permit activation. [Spec §5.1](docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md#51-new-tpm-actions)
- **Migration and replay.** §§5.2 and 5.7 require retiring colliding held tickets, but §5.1 refuses to supersede tickets whose versions are tagged. That blocks the migration and leaves stale rows eligible for horizon text. Muse’s two-phase batch is sensible, but §5.2 still promises one transaction, and replay can refuse supersedes already completed in phase 1.
- **Concurrency and lifecycle.** Busy retries and audit fields address part of Muse’s concern. A marker lookup still lets both workers see no marker and file an issue. Specify exclusive intent ownership, cap and version reservations, and separate confirmation of comment and closure. §§5.4–5.5 also conflict on per-ticket polling, and the unchanged stale-open sweep can bypass the promised continuation protection. §10’s manual-first rollout needs to govern sweep explicitly.

**My vote is request changes before planning.** Keep the architecture. Resolve the version-claim, migration, and lifecycle contradictions, then require acceptance cases for tagged legacy cleanup, replay after phase 1 commits, and simultaneous activation.

### muse
[model=default; version=Muse Code 1.5.0 (1.5.0-R11039.1)]

Revision 3 closes the `request changes` on revision 1 and the four Muse calibration gaps on revision 2 without reopening prior defects.

**Blocking defects — genuinely resolved:**
1. **Multi-goal/continuation contradiction (§5.1).** Now `one goal per ticket`; multi-goal release = multiple tickets sharing `release_group`; ceiling overflow produces `(goal,theme,part)` tickets with `part N -> N-1` dependency, `part_total` and re-stage preservation of drops/pins. Idempotent on `(goal,part)`, duplicate-version refusals defined. This satisfies dec-fcec4295 (no cross-theme merge).
2. **Activation vs. version binding (§5.3/5.4).** Held version is explicitly tentative (`vX.Y.Z-proposed`, identity is ticket id / `provisional://<id>`). Activation only confirms tentative version after tag/shipped/live-claim checks; final `(version, commit, digest)` binds only at the release approval gate cut. Rename keeps id stable and audits old/new label.
3. **Approval helper ordering.** New guard before any mutation in shared helper,Typed `not approvable: activate first`, no story promotion, tested on both CLI and Studio `reorder_proposals` paths. Per-ticket scoping for `poll_and_process_proposal_comments` and approval also added.

**Panel follow-on fixes:** Horizon supersede ordering now enforced as migration-before-stage with `apply` refusal guard (§5.7+5.2), doctor check tied to audit event not `staged_by` alone (§5.6), and GitHub recoverability specified (intent -> idempotent `synlynk-ticket:<id>` marker -> DB commit, §5.4). Function name corrected to `_derive_dynamic_bookends`.

**Muse 4 gaps:** (1) two-phase batch (`db-only` transaction then per-item GitHub, §7), (2) `--by TICKET_ID` + cascade-hold for parts + `--reset-stories` (§5.1), (3) collision guard in plan + NULL-rank tie-break `version then id` (§5.2/5.5), (4) `BEGIN IMMEDIATE` + 3x busy-timeout retry, no GitHub inside transaction, fixed audit schema with `entry_point/mode/external_effect` (§7/§5.6) — all present. Section 10 Q1-8 now matches the synthesis text.

**New / residual:** Editorial only — §8 numbering duplicates `9`, §5.3 briefly describes version in both `story_id` and `tentative_version`; not blocking. No new source of truth, no change to Approach C/mirror, no auto-approval.

**Position: Approve for planning.** No blocking defect remains; the design is auditable, idempotent, retry-safe, and correctly stages v0.41.1 governance. Proceed to plan on this revision.

## Synthesis
## Synthesis

**Verdicts:** Claude, Agy and Muse approve for planning. Codex requests changes. Nobody disputes that the earlier blocking defects and Muse's four gaps are closed. Codex's objection is that rev 3 contains internal contradictions that the plan would otherwise inherit.

**Resolved.** All four reviewers agree on these points:
- Each ticket covers one goal, with continuation parts ordered by dependency.
- The ticket id is the identity. The tentative version is separate, and the final version binds only at the release gate.
- The "activate first" guard runs before any story promotion, and approval is scoped per ticket.
- Muse's four gaps are closed: the two-phase batch, `--by` with the hold cascade, the collision guard with a NULL-rank tie-break, and the audit schema with busy-retry.

**Contradictions that several reviewers raised independently:**
1. **§5.2 vs §7.** §5.2 still says `--apply` runs "in one transaction". §7 specifies a DB phase and then a per-item GitHub phase. (Agy, Codex)
2. **Version storage.** §5.1 writes the tentative label to `story_id`, and §5.3 adds `tentative_version` and reserves `story_id` for legacy rows. Studio aliases `story_id AS release_version`, so the read/write contract needs aligning. (Agy, Codex, Muse)
3. **`release_group`.** §§5.1–5.2 use it, but §5.3 has no column for it. The spec doesn't say what version claim a group makes. (Agy, Codex)

**Raised by one reviewer, and worth verifying before planning:**
- **Migration vs supersede refusal** (Codex). §5.7 requires retiring colliding held tickets, and §5.1 refuses to supersede tagged versions. That could block the migration.
- **Replay after phase 1** (Codex). Replay could refuse supersedes that phase 1 already completed.
- **Marker race** (Codex). Two workers can both see no marker and both file an issue.
- **Per-ticket polling vs stale-open sweep** (Codex). §§5.4–5.5 disagree on per-ticket polling, and the unchanged stale-open sweep can bypass the continuation protection.
- **Studio in `dry_run`** (Claude). A Studio caller could silently no-op when `stage` is in `dry_run`.
- **Stale replacement label** (Claude). The replacement's label stored in `superseded_by_version` can go stale after a rename.
- **Mid-run re-ordering** (Claude). The spec doesn't say whether a `stage-sequence` re-run recomputes from current state.
- **Typo and tests** (Claude). §8 has two items numbered 9, and Muse's gaps added no tests.

I weigh Codex's dissent as substantive but fixable. It doesn't challenge the architecture. It does mean the plan can't be written from rev 3 as it stands, because it would have to guess at the §5.1/§5.3 contradiction. Our rule is that the spec must be committed before the plan, and a clean spec is cheaper than a plan built on contradictions. A full fresh panel isn't needed, because the fixes are clarifications, not design changes.

Decision: Approve revision 3 for planning, conditional on one short errata commit to the spec before the plan is written, with no new panel round. The errata must do the following:
- Make §5.2 say `--apply` runs in two phases.
- Define the version contract (`tentative_version` vs `story_id`, and the Studio alias).
- Add `release_group` to the schema, with the group's version-claim rule.
- Resolve the tagged-legacy migration vs supersede-refusal conflict.
- Say that replay skips supersedes already completed in phase 1.
- Fix the §8 numbering.

The plan then needs these acceptance tests: tagged legacy cleanup, replay after phase 1 commits, simultaneous activation, two-phase partial failure, `--by` validation, part-hold cascade, tie-break determinism, and busy-retry limits. Its first task should be a characterization test of the unverified code claims, such as the approve helpers' `status='open'` filtering. It should sequence rank last, so the schema migration doesn't gate the verbs. The spec should also state the Studio `dry_run` behavior. Nikhil's sign-off is recorded as an owner decision, and Muse stays shadow-only.

## Decision
Decision: Approve revision 3 for planning, conditional on one short errata commit to the spec before the plan is written, with no new panel round. The errata must do the following:

> Signatures: see 2026-12-16-should-revision-3-of-docs-superpowers-sp.json
