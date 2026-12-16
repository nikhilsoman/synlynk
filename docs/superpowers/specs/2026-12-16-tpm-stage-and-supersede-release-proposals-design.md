# Design Spec: TPM stages and supersedes release proposals

**Date:** 2026-12-16
**Status:** Draft for review. Not approved. A DECIDE panel is required before any plan (Brainstorm-First).
**Tickets:** gh:#5950 (no way to stage held proposals), gh:#5951 (no way to supersede stale proposals), gh:#5952 (TPM charter vs `can_create_goals` policy). Parent for the release path: gh:#5895 / goal-12917323.
**Target:** v0.41.1 candidate (see "Release placement").
**Companion docs:** `docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md` (the sequence this has to carry), `docs/strategy/2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md` (why).

## 1. Problem

The owner wants every future release, minor and major, to exist as a **proposal** that can be reordered and reprioritized in Roadmap Studio, with PM prioritizing and TPM staging, unattended. On 2026-12-16 we tried to do exactly that for the 13-release sequence and a TPM/PM staging job (`job-31400dac`) got as far as creating six goals, then stopped, because the CLI cannot do the staging step:

1. **No staging verb.** `tpm sweep` is the only writer of `release_proposal` rows that the CLI exposes. It picks the next version and its stories itself, files a real GitHub issue, and enforces an open-proposal cap. A caller cannot say "stage v0.41.2 with goal X and goal Y as a held proposal".
2. **No supersede verb.** Six held tickets (ids 18 to 23, versions v0.40.0 to v0.44.0 and v0.40.1, opened 2026-11-17/18) carry version numbers that collide with releases that have since shipped. Nothing sets them to `superseded` except an automatic pass that only considers *open* tickets with an older version.
3. **Policy contradiction.** The TPM charter has TPM owning release slotting, but `roadmap_authority.can_create_goals` in `synlynk/policy.py:36` allows only `pm` and `architect`. The staging job had to create goals as `pm`.

How the six held tickets got into `state.db` is the telling part. Their `issue_url` is `provisional://vX.Y.Z` and no code in `synlynk/` writes that string. They were inserted outside any governed path. The Roadmap Studio design (dec-48ca190a) says Studio drives "the existing TPM-sweep mechanism". It does not say how a provisional proposal comes to exist. This spec gives that a governed home.

## 2. What exists today (verified in code, 2026-12-16)

| Piece | Behavior | Where |
|---|---|---|
| Ticket table | `approval_tickets(id, story_id=version, action, issue_url, status, opened_at, resolved_at, consumed_at, constituent_story_ids, theme)`. Statuses in use: open, held, resolved, consumed, shipped, superseded, cancelled, closed | `state.db` |
| Packaging | `package_next_release_proposal(conn, repo_root, target_goal_id=None)` already accepts a target goal and is goal-aware per dec-fcec4295 (independent phases, packaging plan, continuation parts) | `tpm_sweep.py:1326` |
| Filing | `dispatch_tpm_advisory_proposal` packages, auto-supersedes older *open* tickets via `_is_version_stale`, counts open tickets against `max_active_proposals=3`, opens a GitHub issue | `tpm_sweep.py:1633` |
| Polling | `poll_and_process_proposal_comments` reads only the newest `status='open'` ticket that has a real `/issues/N` URL, so `provisional://` held tickets are ignored | `tpm_sweep.py:692` |
| Studio reads | `studio_data()` returns tickets in `open` and `held`, sorted by version | `roadmap_studio.py:139` |
| Studio writes | approve, hold, revise, drop (story), reorder (stories within a ticket), pin (story) | `roadmap_studio.py:199-301` |
| Apply helpers | `_apply_approve` and `_apply_hold` update only rows with `status='open'` | `tpm_sweep.py:2038-2090` |

Two consequences matter for this design.

- **Approve and hold do nothing to a held ticket.** Both helpers filter on `status='open'`. A Studio "approve" on a held provisional ticket would promote its stories to `ready` (the story loop is unconditional) while leaving the ticket `held`. This is read from code, not run. The design must define the held-to-open transition rather than leave it implicit.
- **Releases cannot be reordered at ticket level.** Studio sorts columns by version (`_version_sort_key`), and reorder acts on stories inside one ticket. The owner's requirement "subject to reordering and reprioritization" at release level has no mechanism. Reordering releases today means renumbering them.

## 3. Prior decisions this must respect

- **dec-48ca190a (2026-11-15, panel claude/agy/codex, approved):** Studio reuses the TPM-sweep write semantics, adds only the additive `stories.proposal_order` column, leaves Approach C's derived roadmap and the GitHub Pattern-A read-only mirror alone. Staging must not add a second source of truth or touch those.
- **dec-fcec4295 (2026-11-18, panel claude/agy/codex/grok, approved):** packaging is goal-aware, bounded at a phase-sized ceiling of about 12, theme derived from the winning goal, never merge across themes, re-package the held queue by `goal_id`. Staging must reuse that packager, not reimplement selection.
- **Release approval gate (gh:#5895, `2026-12-15-governed-release-approval-gate-design.md`):** approving a *proposal* (which stories are in a release) is a different act from approving a *release candidate* (the frozen commit that gets tagged and published). This spec concerns only the first. It must not weaken or shortcut the second.
- **L1 advisory model (retro doc):** the owner touches exactly two surfaces, initiative proposals and release proposals. A staged proposal is a release proposal. Everything that gets it there is role work.
- **Invariants always hold** (`feedback_invariants_always_hold`): no convenience exceptions to review or merge gates, structural enforcement over discipline. Hand-inserting rows is the failure mode this replaces.

## 4. Goals and non-goals

**Goals**
1. A TPM-callable, audited way to create a **held** release proposal for a named version and named goals, with no GitHub issue and no effect on the open-proposal cap.
2. A TPM-callable, audited way to **supersede** a proposal with a recorded reason, never touching shipped history.
3. A release-level **sequence rank** so the owner can reorder releases in Studio without renumbering, with version numbers treated as working titles until a release is actually cut.
4. A defined, tested **activation** path from held to open, so the existing approve flow works on a staged proposal.
5. One manifest-driven batch entry point so the 13-release sequence can be staged and re-staged idempotently, reviewed as a diff in git.
6. Resolve gh:#5952 without widening goal-creation authority.

**Non-goals**
- No new roadmap schema, no change to Approach C views, no change to the GitHub mirror.
- No Studio UI work in this release. Studio needs only to render rank; the write path is CLI first.
- No change to how an *open* proposal is approved or published, and no change to the release approval gate.
- No auto-approval of anything. Staging cannot produce an approved or open proposal.

## 5. Design

### 5.1 New TPM actions

Added in a new module `synlynk/proposal_staging.py` and exposed as `synlynk tpm stage` and `synlynk tpm supersede`. The module is small, imports `package_next_release_proposal` and the existing DB helper, and holds no packaging logic of its own.

**`synlynk tpm stage --version vX.Y.Z --goals goal-a,goal-b [--theme TEXT] [--rank N] [--reason TEXT] [--dry-run]`**

1. Validate role: caller must resolve to `tpm` (or `pm`). Role comes from role identity, never from a flag.
2. Validate the version is a well-formed working title (`vMAJOR.MINOR.PATCH`) that is **not** already released (no matching shipped ticket, no matching git tag).
3. Validate each goal exists and is not `done` or `archived`.
4. Compute constituents by calling the existing packager once per goal in "stage" mode. Goal-aware selection and the ceiling of about 12 are unchanged. Overflow follows the existing continuation rule, so a goal with 74 open stories yields a first part plus same-theme continuation parts, and the staging report says so.
5. Insert one `approval_tickets` row: `action='release_proposal'`, `status='held'`, `issue_url='provisional://<version>'`, `story_id=<version>`, `theme`, `constituent_story_ids`, plus the new rank and provenance columns (5.3).
6. Idempotent on `(version, sorted goals)`: re-running with identical inputs reports "unchanged". Re-running with different goals or theme **updates the same held ticket** and records the prior values in the audit event. It never creates a second held ticket for one version.
7. Refuse if the version already has an `open` ticket, to avoid two live proposals for one release.
8. `--dry-run` prints what would be written and writes nothing. This is the default when run under `--as-agent` automation until the registry mode for this action is `enforce` (5.6).

**`synlynk tpm supersede --ticket N --reason TEXT [--by vX.Y.Z]`**

1. Allowed only from `held` or `open`. Refuses `shipped`, `consumed`, `resolved`, `cancelled`, `closed`, and `superseded` (already superseded).
2. Sets `status='superseded'`, `resolved_at`, and records the reason, actor role, and optional replacement version.
3. For an `open` ticket that has a real GitHub issue, posts one comment on the issue stating it was superseded and why, and closes it as "not planned". It never edits or deletes the issue body.
4. Does **not** change story readiness. Stories in a superseded proposal go back to the backlog exactly as they were; `deferred` and `ready` flags set by earlier owner actions are left alone.

### 5.2 Batch entry point

`synlynk tpm stage-sequence --manifest docs/strategy/<file>.yaml [--dry-run] [--apply]`

The manifest lists releases in order, each with `version`, `theme`, `goals`, and an optional `supersedes` list of ticket ids. The command computes a plan (create, update, unchanged, supersede) and prints it. `--apply` executes it in one transaction. The manifest is committed, so the sequence the owner reviews in Studio is reviewable as a git diff, and a re-stage after PM reprioritizes is a manifest edit plus one command. Rank is assigned from manifest order unless a release sets `rank` explicitly.

The default is dry-run. `--apply` is refused for any role other than `tpm`.

### 5.3 Release-level rank and provenance (the one schema change)

Add to `approval_tickets`, all nullable and additive, via the existing migration mechanism:

| Column | Type | Meaning |
|---|---|---|
| `sequence_rank` | INTEGER | Owner-visible order across proposals. NULL for tickets that predate this change |
| `staged_by` | TEXT | Role that staged it (`tpm`) |
| `supersede_reason` | TEXT | Why it was superseded |
| `superseded_by_version` | TEXT | Replacement version, if any |

`studio_data()` sorts by `sequence_rank` ascending with NULLS LAST, then by version (the current key) as a tiebreaker, so existing data renders exactly as before. Reordering releases becomes "write new ranks", which is one small Studio write (`reorder_proposals`) that is out of scope here but unblocked by this column.

Version numbers on held tickets are **working titles**. They become real only when a release is cut, at which point release governance assigns the version and the ticket is renamed in the same transaction as activation. Studio should display held proposals as "working title vX.Y.Z".

### 5.4 Activation: held to open

New `synlynk tpm activate --ticket N`: the only path from a staged proposal to something the owner can approve. It re-validates (goals still live, version still unreleased, constituents recomputed and diffed against the staged list), opens the GitHub issue through the existing filing code, sets `status='open'`, and counts against `max_active_proposals`. Activation is what the sweep does on its own when a slot opens, so the unattended flow is:

- PM orders priorities, TPM stages (held, no cap, no issue).
- When the slot opens or the owner pulls one forward, TPM activates the next ranked ticket.
- The owner approves or revises it through the existing E2 flow, which is unchanged.

`_apply_approve` and `_apply_hold` keep their `status='open'` filter. Approving a held ticket remains impossible by design, and Studio's approve control must be disabled for held tickets (a one-line change deferred to the Studio follow-up; until then the CLI refuses and says "activate first"). This closes the silent-promotion gap in section 2.

### 5.5 Interaction with existing behavior

- **Auto-supersede stays.** The version-stale pass in `dispatch_tpm_advisory_proposal` is untouched. It considers only `open` tickets, so it will not fight staged held tickets.
- **Horizon text.** `_compute_bookends` takes the first two held-or-open proposals when it builds horizon text for every new proposal. Staged tickets would now feed that text. This is intended, because it is the sequence the owner approved to *see*, but it is the reason stale tickets 18 to 23 must be superseded in the same release, or the new proposals will keep quoting them. Called out as a review question (Q3).
- **Polling.** Unchanged and already correct: held and `provisional://` tickets are ignored.
- **Cap.** `max_active_proposals` counts only `open` tickets, so any number of held staged tickets is allowed. Staging 13 held proposals does not reduce capacity for the live one.

### 5.6 Authority, modes and audit

- **Ownership registry.** Register `stage`, `supersede` and `activate` as TPM actions with the standard modes off, dry_run, observe, enforce (the registry from the sweep-roles brainstorm, `maintainer_registry.register_action`). Ship in `dry_run`; promote to `enforce` only after a clean-pass streak, matching how other gates mature (policy-enforcement-maturity design).
- **gh:#5952.** Do not add `tpm` to `can_create_goals`. Goals are a PM and Architect act: they define outcomes and acceptance criteria. TPM *stages* goals PM has created. The fix is to correct the TPM charter text and to make `tpm stage` name goals only, never create them. The staging job's use of the `pm` role was the correct reading of policy; the charter was wrong. (Q4 asks the panel to confirm.)
- **Audit.** Every stage, update, supersede and activate emits one event (actor role, ticket id, version, before and after values, reason). Supersede and update require `--reason`.
- **Identity.** All GitHub effects (issue comment, close) go through `synlynk gh --role tpm`. The personal token is never used. A missing role token is a hard error, not a fallback.
- **No hand edits.** The `provisional://` rows from 2026-11-17 are the last rows that may exist outside this path. After this ships, a doctor check flags any `provisional://` ticket with NULL `staged_by`.

### 5.7 Migration of the six existing held tickets

Ids 18 to 23 (v0.40.0, v0.41.0, v0.42.0, v0.43.0, v0.44.0, v0.40.1) are superseded by the TPM job using `tpm supersede --reason "version collides with shipped release; replaced by sequence 2026-12-16"`. Their themes are not lost: the sequence doc carries them (Cloud Wedge, Intent-Based Engineering, Sovereign Silicon, Ambient Co-Pilot, Capability Index) and the manifest re-stages each under its new working title, per dec-fcec4295's rule to re-package the held queue by `goal_id`.

## 6. Approaches considered

| | Approach | For | Against |
|---|---|---|---|
| **A (recommended)** | New TPM verbs plus manifest batch, reusing the packager, held-only, rank column | Smallest surface; no GitHub side effects; reviewable in git; reuses dec-fcec4295 packaging; one additive migration | Adds a rank column and a small module |
| B | Add `--version` and `--hold` flags to `tpm sweep` | No new module | Overloads an unattended, cap-governed loop with a staging mode; easy to open a live issue by accident; no supersede or rank |
| C | Studio-native create and supersede (UI writes) | Best owner experience | Needs Studio write endpoints, auth, and tests first; blocks the sequence on UI work; owner explicitly wants unattended staging |
| D | Keep hand-inserting rows for now | Zero work | The exact failure we are fixing; unaudited; broke silently at least once (six colliding tickets) |

C is the right long-term surface and A does not preclude it: the Studio writes become thin callers of the same functions.

## 7. Error handling

- Unknown goal, finished goal, malformed or already-released version, open ticket for the same version: refuse with the specific reason and exit non-zero, write nothing.
- Packager returns an escalation (goal has no ready stories): stage the ticket with an empty constituent list and `sizing=needs-grooming` in the report, since the sequence doc already has three such goals. Do not fail the batch.
- Batch is all-or-nothing under `--apply`; any refused item aborts and rolls back.
- GitHub failure during `supersede` of an open ticket: the DB change is **not** committed unless the issue comment succeeded (so state and mirror cannot diverge); retry is safe.
- Concurrent writers: use the existing `state.db` writer discipline (single transaction, `BEGIN IMMEDIATE`). LIVE-17 and `[[uncommitted-transaction-ci-cascade]]` are the cautionary precedents; the plan must include the commit and a test that fails if it is missing.

## 8. Testing

1. Unit: stage creates held, no issue, no cap effect; idempotent re-run; changed goals update in place; refuses released version; refuses duplicate open version; empty-goal goal stages with needs-grooming.
2. Unit: supersede allowed from held and open only; refuses shipped, consumed, resolved; reason required; story readiness untouched.
3. Unit: `studio_data()` ordering with rank set, with rank NULL (legacy order preserved), and mixed.
4. Unit: held ticket not selected by `poll_and_process_proposal_comments`; `_apply_approve` on a held ticket leaves it held and the CLI says "activate first".
5. Integration: stage then activate then approve end to end on a temp `state.db`, asserting exactly one GitHub issue call, the cap count, and story promotion.
6. Integration: `stage-sequence --manifest` dry-run prints a plan and writes nothing; apply twice is a no-op the second time; one bad item rolls back all.
7. Regression: the migration is additive and old rows render unchanged (golden Studio payload).
8. Authority: `stage` as `qa` or `dev` is refused; goal creation by `tpm` remains refused.
9. Run `pytest -q`, not `-v` (see `[[feedback_dispatch_verbose_test_suite_cost]]`).

## 9. Release placement

Candidate for v0.41.1 alongside the release-path fixes, because without it the Studio sequence cannot exist and every later release proposal inherits the stale horizon text. It is independent of #5948 (the tag check), so it can ship in the same release without blocking it. If the panel judges the schema change too large for a patch, split: stage, supersede and activate ship in v0.41.1 without rank (Studio keeps version order), and rank follows in v0.41.2. Open question Q1.

## 10. Questions for the DECIDE panel

1. **Placement and split.** Should this ship in v0.41.1 with the release-path fixes, or should rank be split into v0.41.2?
2. **Rank vs renumber.** Is a `sequence_rank` column the right way to make releases reorderable, versus keeping version-as-order and renumbering on reprioritization (cheaper, but versions then change under the owner and collide with the gate's version binding)?
3. **Horizon text.** Should staged held tickets feed `_compute_bookends`, or should only `open` tickets do? Feeding it shows the sequence but means staging order affects every new proposal's wording.
4. **gh:#5952.** Confirm the resolution: keep `can_create_goals` at PM and Architect, fix the TPM charter, and have TPM only stage goals.
5. **Activation ownership.** Should activation be TPM-automatic when a slot opens, or require the owner to pull one forward? Automatic matches L1 and the retro; manual is safer for the first release.
6. **Supersede scope.** Is it right that supersede never changes story readiness? A superseded proposal that was partially edited by the owner (dropped or pinned stories) keeps those edits on the stories, which might surprise a later proposal.
7. **Version namespace.** Should held working titles use a distinct form (for example `v0.41.2-proposed`) so they can never be confused with, or collide with, a released version, which is what happened to ids 18 to 23?
8. **Missing precedent.** The 2026-11-17 `provisional://` rows were inserted outside any governed path and we could not find the code or session that wrote them. Is there prior work or a decision on provisional proposals we should reconcile with before building a second mechanism?

## 11. Relationship to open work

- Replaces hand-staging in the 2026-12-16 sequence doc ("How this reaches Roadmap Studio"): that section becomes "`tpm stage-sequence --manifest`".
- Story `story-769239f3` (staging) is finished by this feature; its job covered goal creation only.
- Constituent goal overlap: goals 4c20a25c and 5bc9889f (drift gate) are touched only in that held proposals reference goals; this design does not change the drift gate.
- Not addressed here and tracked separately: the roadmap placement blocker (`goal-483f99a3` on `arc-27` with no `roadmap_arcs` row, plus arc anchors that would renumber live arcs). Staging does not write arc anchors.
