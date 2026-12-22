<!-- generated - source of truth is state.db -->
---
decision_id: dec-6336160a
topic: "Should the design in docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md (PR #5953; gh:#5950 #5951 #5952) be approved? Review the full spec against dec-48ca190a (Roadmap Studio), dec-fcec4295 (goal-aware packaging), the governed release approval gate spec, and the TPM proposal pipeline reconciliation spec. Give a verdict and a recommended answer for each of the eight questions in section 10 (placement/split of rank, rank vs renumber, horizon text, gh:#5952 resolution, activation ownership, supersede scope, version namespace, provisional-row precedent), plus any blocking defects."
date: 2026-12-16
panel: [claude, agy, codex]
status: approved
---

## Topic
Should the design in docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md (PR #5953; gh:#5950 #5951 #5952) be approved? Review the full spec against dec-48ca190a (Roadmap Studio), dec-fcec4295 (goal-aware packaging), the governed release approval gate spec, and the TPM proposal pipeline reconciliation spec. Give a verdict and a recommended answer for each of the eight questions in section 10 (placement/split of rank, rank vs renumber, horizon text, gh:#5952 resolution, activation ownership, supersede scope, version namespace, provisional-row precedent), plus any blocking defects.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Verdict: approve with conditions.** The design is sound. It reuses the goal-aware packager from dec-fcec4295 and doesn't touch the Studio write semantics from dec-48ca190a. It also keeps proposal approval separate from the release-candidate gate. I found no defect that blocks approval, but three items need fixing before the plan is written. I reviewed the spec text only. I did not check its code claims against the repo.

**Conditions (should be fixed before the plan):**
1. §5.5 and §5.7 conflict on horizon text. §5.5 says staged tickets feed `_compute_bookends`, so stale tickets 18–23 must be superseded in the same release. The supersede in §5.7 is a manual TPM job, so it isn't guaranteed to run in that release. Make the supersede part of the migration, or add an ordering guard.
2. `staged_by` is the only provenance for the doctor check in §5.6. A NULL `staged_by` flags stale rows, but a hand-inserted row can set it to any value. Tie provenance to the audit event instead.
3. The activation path needs a defined behavior for a version that was renamed or renumbered after staging. §5.3 says the rename happens in the same transaction as activation, but §5.4 doesn't repeat this.

**Answers to §10:**
1. **Split.** Ship stage, supersede and activate in v0.41.1. Ship `sequence_rank` in v0.41.2. Without rank, Studio keeps its current version order, so nothing regresses, and the schema change goes in separately.
2. **Rank vs renumber.** Use rank. Renumbering changes version numbers under the owner and collides with the gate's version binding, which is the failure that produced the stale tickets.
3. **Horizon text.** Let held tickets feed the horizon text, but only through rank order. If rank is split out, version order is the fallback. Document the dependency on rank.
4. **gh:#5952.** Confirm the spec's resolution. Keep `can_create_goals` at PM and Architect, fix the TPM charter text, and have `tpm stage` accept only existing goals.
5. **Activation ownership.** Make activation manual for the first release. Make it automatic once `activate` has a clean-pass streak in the maturity ladder.
6. **Supersede scope.** Leave story readiness untouched. Add a `--reset-stories` option rather than changing the default. Make the report list any stories with owner edits (dropped or pinned) so the next proposal doesn't surprise anyone.
7. **Version namespace.** Use a distinct form such as `vX.Y.Z-proposed`, and rename it at activation. This stops the collision at its source, and the doctor check can match the suffix.
8. **Provisional-row precedent.** Search git history and the decisions table once more, for 15 minutes at most. If nothing turns up, record "no precedent found" in the decision and proceed.

**Position:** Approve, conditional on the three fixes above and the split in Q1. Rank follows in v0.41.2, and the rest of the design stands as written.

### agy
[model=default; version=1.5.29]

**Verdict: Conditional Approval (Hold for 2 Blocking Defects)**

The [staging/supersede spec](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/docs/superpowers/specs/2026-12-16-tpm-stage-and-supersede-release-proposals-design.md) aligns well with **dec-48ca190a** (preserves Approach C views, Pattern-A mirror, and single-writer `state.db` semantics via additive `approval_tickets` columns) and the **TPM reconciliation spec** (leaves `_is_version_stale` on `open` tickets). However, two blocking defects must be resolved before planning:

1. **dec-fcec4295 conflict (Section 5.1):** Allowing `--goals goal-a,goal-b` into one `approval_tickets` row violates dec-fcec4295's rule against merging across themes. Additionally, Section 5.1 states a large goal yields "a first part plus same-theme continuation parts" while also specifying "Insert one `approval_tickets` row" and "never creates a second held ticket for one version"—these cannot both hold. Restrict `stage` to one goal per ticket (or define explicit continuation-part naming/indexing).
2. **Release-gate timing mismatch (Section 5.3 vs. [governed release approval gate](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md)):** Section 5.3 claims release governance assigns the final version and renames the ticket "in the same transaction as activation." Activation (`held`→`open`) occurs *before* implementation and merge, whereas the release gate binds `(version, commit_sha, changelog_digest)` at cut time on `main`. Decouple proposal activation from cut-time version binding. *(Minor: Section 5.5 cites `_compute_bookends`; [tpm_sweep.py](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/synlynk/tpm_sweep.py#L939) defines `_derive_dynamic_bookends`.)*

**Section 10 Recommendations:**
1. **Placement/split:** Ship `stage`, `supersede`, and `activate` in `v0.41.1`; split `sequence_rank` to `v0.41.2` only if migration risk threatens patch scope.
2. **Rank vs. renumber:** Use `sequence_rank` (`NULLS LAST`); renumbering churns working titles and risks version-gate collisions.
3. **Horizon text:** Feed `_derive_dynamic_bookends` from `held`+`open` ordered by `sequence_rank` (not `id ASC`), gated on superseding tickets 18–23 first.
4. **gh:#5952:** Confirm—keep `can_create_goals` at `pm`/`architect`, fix the TPM charter, and have TPM stage existing goals only.
5. **Activation ownership:** Require explicit owner pull for v1; enable automatic TPM slot-filling only after `enforce` maturity.
6. **Supersede scope:** Leave story readiness untouched; emit a report warning when stories carry prior `deferred`/owner edits.
7. **Version namespace:** Require a distinct suffix (e.g., `v0.41.2-proposed`) on held working titles to prevent tag/release collisions.
8. **Provisional precedent:** [Roadmap Studio v2](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+stage-supersede-proposals-spec/docs/superpowers/specs/2026-11-16-roadmap-studio-v2-theming-provisional-ux-design.md) established provisional UI language without a backend writer; the proposed `staged_by` doctor check reconciles legacy rows cleanly.

**Position:** I recommend **holding approval** until the multi-goal/continuation-part contradiction (dec-fcec4295) and the activation-vs-cut version-binding mismatch (release approval gate) are corrected in the spec, then approving for planning.

### codex
[model=default; version=codex-cli 0.174.0]

The design belongs in the existing TPM pipeline and `approval_tickets`, consistent with dec-48ca190a. Preserve Approach C and the Pattern A mirror. The linked PR and three issues had no comments when checked.

- **Placement.** Keep the v0.41.1 release-path fixes independent. Ship staging, supersede, and activation there if the blockers below are resolved. Include rank with staging so the manifest order reaches Studio. Defer drag-and-drop.
- **Rank.** Use nullable `sequence_rank` with deterministic fallback ordering. Reprioritization leaves version labels stable.
- **Horizon.** Include eligible staged proposals in rank order and label them provisional. Exclude stale and superseded rows before generating copy.
- **#5952.** Keep goal creation with PM and Architect, correct the TPM charter, and let TPM stage existing goals.
- **Activation.** Let TPM automatically activate the next eligible proposal once enforcement is enabled and capacity exists. Owner approval remains required for proposal contents and, separately, for the exact release candidate.
- **Supersede.** Limit it to held and open release proposals. Preserve readiness and owner edits. Retain legacy open-ticket reconciliation with the same audit and issue-handling guarantees.
- **Version namespace.** Use an immutable ticket ID and a separate tentative version field. Bind the open proposal’s version at activation after checking authoritative tags and live claims. The publication gate still binds the exact version, commit, and changelog digest.
- **Provisional precedent.** Dec-fcec4295 recognizes the held queue and directs repackaging by goal. Pipeline reconciliation covers stale open tickets. Neither establishes a governed provisional writer. Verify each legacy row’s goal and collision before migration.

**Blocking defects.** The shared approval helper promotes stories before checking ticket status. Guard before any mutation and test Studio and CLI paths in the same release. Per-goal packaging into one ticket can merge themes, exceed sizing limits, and lose continuations. Persist goal and part provenance, enforce distinct claims, and define how restaging preserves edits. Scope polling and approval to each open ticket. Specify recoverable GitHub filing, commenting, and closure, since SQLite rollback cannot undo those effects. Reconcile batch replay, rank-only changes, and role and mode enforcement across entry points.

**Verdict: request changes on PR #5953.** Endorse the architecture and approve the design once it defines and tests these invariants.

## Synthesis
The panel agrees on the architecture. All three reviewers endorse building this inside the existing TPM pipeline and `approval_tickets`, reusing dec-fcec4295's goal-aware packager, and leaving dec-48ca190a's Studio write semantics alone. They split on whether the spec is ready: Claude says approve with conditions, Agy says hold, and Codex says request changes. I'm going with the stricter reading. Three defects are blocking, and Claude missed at least two of them. I haven't checked the panel's code claims against the repo myself.

**Blocking defects (fix in the spec before the plan)**
1. **Multi-goal tickets (§5.1).** `--goals a,b` in one ticket breaks dec-fcec4295's rule against merging across themes. §5.1 also says a large goal gets "continuation parts" but "never a second held ticket per version," and both can't be true. Restrict `stage` to one goal per ticket, and record goal and part provenance. If continuation parts stay, give them distinct claims and define how restaging keeps owner edits.
2. **Activation vs. version binding (§5.3/§5.4).** Activation (`held`→`open`) happens before implementation. The release gate binds `(version, commit_sha, changelog_digest)` at cut time. Activation must set only a tentative version, after checking authoritative tags and live claims. The gate alone binds the final version. The rename-on-activation path must also say what happens when a staged version was renamed or renumbered.
3. **Approval helper ordering.** The shared approval helper promotes stories before it checks ticket status. Add a status guard before any mutation, and test the Studio and CLI paths in the same release.

**Further fixes in the same revision**
- **Supersede ordering (§5.5/§5.7).** Run the supersede of stale tickets 18–23 as part of the migration. Horizon text must not read those tickets, and a manual TPM job doesn't guarantee that.
- **Doctor-check provenance (§5.6).** `staged_by` can be hand-set, so tie provenance to the audit event.
- **External side effects.** GitHub filing, commenting and closure can't be undone by a SQLite rollback, so specify recovery for them.
- **Enforcement and replay.** Reconcile batch replay and rank-only changes. Make role and mode enforcement consistent across all entry points.
- **Function name.** Agy says the code defines `_derive_dynamic_bookends`, not `_compute_bookends`. Verify this and correct the spec.

**§10 answers**
1. **Placement/split.** Ship `stage`, `supersede` and `activate` in v0.41.1. Put a nullable `sequence_rank` in the same release, because the horizon text depends on it. Split rank to v0.41.2 only if migration risk threatens the patch scope. Defer drag-and-drop.
2. **Rank vs. renumber.** Use `sequence_rank`, with a deterministic fallback order. Renumbering churns version labels and collides with the gate's version binding.
3. **Horizon text.** Build it from `held` and `open` tickets in rank order, labelled provisional. Exclude stale and superseded rows first.
4. **gh:#5952.** Confirm the spec's resolution. `can_create_goals` stays with PM and Architect, the TPM charter text gets fixed, and `tpm stage` accepts only existing goals.
5. **Activation ownership.** Activation is manual (owner pull) in the first release. It becomes automatic only after a clean-pass streak under the maturity ladder. Owner approval of proposal contents and of the release candidate stays separate either way.
6. **Supersede scope.** Limit it to `held` and `open` release proposals. Leave story readiness and owner edits untouched. The report lists stories carrying drops, pins or `deferred` edits, and a `--reset-stories` option is available. Legacy open-ticket reconciliation keeps the same audit and issue-handling guarantees.
7. **Version namespace.** Use an immutable ticket ID plus a separate tentative-version field. Display the tentative version as `vX.Y.Z-proposed`, so the doctor check can match the suffix.
8. **Provisional-row precedent.** No governed provisional-row writer precedent exists. dec-fcec4295 recognizes the held queue and Studio v2 has only provisional UI. Record this as a new precedent, and verify each legacy row's goal and collision before migrating it.

Decision: Request changes on PR #5953. Approve the design for planning once the spec is revised to fix the three blocking defects and the follow-on fixes above, and to adopt the §10 answers as written. No plan or dispatch may start until the revised spec is committed and re-confirmed.

## Decision
Decision: Request changes on PR #5953. Approve the design for planning once the spec is revised to fix the three blocking defects and the follow-on fixes above, and to adopt the §10 answers as written. No plan or dispatch may start until the revised spec is committed and re-confirmed.

> Signatures: see 2026-12-16-should-the-design-in-docs-superpowers-sp.json
