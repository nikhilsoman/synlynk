# Design Spec: TPM stages and supersedes release proposals

**Date:** 2026-12-16
**Status:** Revision 3 plus errata (section 13), not owner-approved. DECIDE panel on revision 3 (claude, agy, codex, muse; `project-docs/decisions/2026-12-16-should-revision-3-of-docs-superpowers-sp.md`) approved it for planning conditional on that errata, with no new panel round. Revision history: rev 2 answered the first panel; rev 3 folded in the standalone Muse review (section 12). DECIDE panel (claude/agy/codex) recorded `request changes` on revision 1 (`project-docs/decisions/2026-12-16-should-the-design-in-docs-superpowers-sp.md`); this revision answers its three blocking defects and eight questions (section 10) and reconciles the design with earlier strategy, decisions and specs (section 3). A fresh panel pass is required before any plan.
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
- **Goal-cohesive packaging spec (2026-11-25, dec-fb8ce5f7):** a goal ships whole; over the ceiling it splits only at a phase boundary with dependency closure; a continuation "<theme> (part N)" is idempotent on goal+theme+part, exempt from `max_active_proposals`, and part 2 depends on part 1. Staging must carry this through rather than flatten it: **one ticket carries one goal's packaged part**, and parts are first-class (5.1).
- **Release versioning framework (2026-12-02, gh:#5647):** arc labels must not look like package versions, `tpm_sweep.py` and `gh_sync.py` read the arc/version string literally, and version is a single-writer fact bound at cut. A staged version is therefore a tentative label that never claims a real version (5.3).
- **Release tracks and candidate selection (2026-12-04):** a release is a frozen immutable candidate; the Maintainer creates the single release issue, QA verifies, the owner approves exactly that revision; TPM cannot trigger a cut. A staged ticket is an **initiative-level plan, not a candidate**, and staging or activation never creates, freezes or authorizes one. The charter conflict this exposes (TPM `release_trigger`) is tracked in section 11.
- **Autonomy release operating proposal (2026-12-12):** `tpm wake` takes no release identifier and stages one proposal at a time. `stage` and `stage-sequence` are additive planning verbs and do not change the wake contract.
- **Invariants always hold** (`feedback_invariants_always_hold`): no convenience exceptions to review or merge gates, structural enforcement over discipline. Hand-inserting rows is the failure mode this replaces.

## 4. Goals and non-goals

**Goals**
1. A TPM-callable, audited way to create a **held** release proposal (one goal, or one part of a goal, per ticket) under a tentative version, with no GitHub issue and no effect on the open-proposal cap.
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

**`synlynk tpm stage --version vX.Y.Z --goal goal-a [--part N] [--theme TEXT] [--release-group TEXT] [--rank N] [--reason TEXT] [--dry-run]`**

One goal per ticket (panel blocking defect 1). A multi-goal release is several tickets sharing a `release_group` label, ranked adjacently. This keeps the packager's single-goal contract, makes continuation parts addressable, and avoids merging across themes (dec-fcec4295).

1. Validate role: caller must resolve to `tpm` (or `pm`). Role comes from role identity, never from a flag.
2. Validate the version is a well-formed working title (`vMAJOR.MINOR.PATCH`) that is **not** already released (no matching shipped ticket, no matching git tag).
3. Validate the goal exists and is not `done` or `archived`.
4. Compute constituents by calling the existing packager for that goal in "stage" mode, using the packaging-spec rules (ceilings from `policy.json` `release_packaging`, phase-boundary splits, escalation on an unsafe cut). A goal over the ceiling yields part 1 plus continuation parts named `<theme> (part N of M)`, each its own held ticket keyed by `(goal, theme, part)`, with part N depending on part N-1 and ranks kept contiguous. Re-staging after story membership changes recomputes N of M and preserves any owner edits (drops, pins, reorders) on stories that remain.
5. Insert one `approval_tickets` row: `action='release_proposal'`, `status='held'`, `issue_url='provisional://<ticket-id>'` (keyed by the immutable ticket id, not the version, so renumbering never breaks the reference), `tentative_version` holding the label (and `story_id` set to the same label only so existing readers keep working, see 13.2), `theme`, `constituent_story_ids`, plus the rank, goal, `release_group` and provenance columns (5.3, 13.3).
6. Idempotent on `(goal, part)`: identical inputs report "unchanged"; a different theme, rank, `release_group` or version **updates the same held ticket** and records prior values in the audit event. Never a second held ticket for one `(goal, part)`.
7. Version-claim uniqueness: refuse if any `open` ticket already claims the same tentative version (even with the same `release_group`), or if another `held` ticket for a different `(goal_id, part_no)` already claims it **unless** both tickets carry the same non-null, non-empty `release_group`. Unrelated tickets (`release_group` is NULL/empty or has a different value) are always excluded from sharing a tentative version.
8. `--dry-run` prints what would be written and writes nothing. Effective mode comes from the registry for **every entry point** (CLI, batch, TPM wake, any future Studio caller) via one shared guard, so a direct CLI call cannot bypass `dry_run` or `off` (5.6).

**`synlynk tpm supersede --ticket N --reason TEXT [--by TICKET_ID] [--collision-cleanup]`**

`--by` names the replacement **ticket id** (not a version, since labels are tentative), is optional, and is stored in `superseded_by_version` as the replacement's label plus its id in the audit event; a replacement must exist and be `held` or `open`. Superseding part N of a goal **cascades a hold**: later parts of the same goal stay `held` and cannot activate until a replacement part N is `open` or later, or the owner explicitly supersedes them too. Auto-supersede (5.5) never touches part chains.

`synlynk tpm stage ... --reset-stories` clears stale `deferred` and pin flags on stories being re-used from a superseded ticket, with the cleared flags recorded in the audit event; it is off by default.

1. Allowed only from `held` or `open`. Refuses `shipped`, `consumed`, `resolved`, `cancelled`, `closed`, and `superseded`. A held or open ticket whose version already has a matching git tag is refused unless the call carries `--collision-cleanup`, which is allowed only for a `held` ticket, overrides the matching-tag refusal, and records `reason_code=collision_with_shipped` (5.7, 13.4).
2. Sets `status='superseded'`, `resolved_at`, and records the reason, actor role, and optional replacement version.
3. For an `open` ticket that has a real GitHub issue, posts one comment stating it was superseded and why, and closes it as "not planned". It never edits or deletes the issue body. Ordering is defined in 5.4 (GitHub effects first, DB commit last, retry-safe).
4. Does **not** change story readiness. Stories in a superseded proposal go back to the backlog exactly as they were; `deferred` and `ready` flags set by earlier owner actions are left alone.

### 5.2 Batch entry point

`synlynk tpm stage-sequence --manifest docs/strategy/<file>.yaml [--dry-run] [--apply]`

The manifest lists releases in order; each entry names one goal (a multi-goal release repeats `release_group`), with `version`, `theme`, optional `part`, `rank`, and an optional `supersedes` list of ticket ids. The command computes a plan (create, update, unchanged, supersede) and prints it. `--apply` executes it in two phases (DB-only items in one transaction, then GitHub items one at a time; see section 7 and 13.1). The manifest is committed, so the sequence the owner reviews in Studio is reviewable as a git diff, and a re-stage after PM reprioritizes is a manifest edit plus one command. Rank is assigned from manifest order unless a release sets `rank` explicitly.

The default is dry-run. `--apply` is refused for any role other than `tpm`.

Replay semantics (panel blocking defect 3b): the plan is computed against current state and classifies each item as create, update, rank-only change, unchanged, supersede or refuse. A rank-only change is a first-class action with its own audit event, not an "unchanged". Re-applying an identical manifest is a no-op; applying after a mid-batch failure resumes idempotently because every item is keyed by `(goal, part)` and GitHub effects are retry-safe (5.4). The batch checks role and registry mode once up front and again per item against the same shared guard. The migration collision guard of 5.7 also runs in this plan step: any held ticket whose tentative label collides with a shipped tag is a `refuse` item unless the same manifest supersedes it.

### 5.3 Release-level rank and provenance (the one schema change)

Add to `approval_tickets`, all nullable and additive, via the existing migration mechanism:

| Column | Type | Meaning |
|---|---|---|
| `sequence_rank` | INTEGER | Owner-visible order across proposals. NULL for tickets that predate this change |
| `goal_id` | TEXT | The single goal this ticket packages (null for legacy mixed-pool tickets) |
| `part_no` / `part_total` | INTEGER | Continuation part, per the packaging spec |
| `tentative_version` | TEXT | Working label shown as `vX.Y.Z-proposed`. `story_id` keeps the legacy version slot for old rows only |
| `staged_by` | TEXT | Role that staged it (`tpm`) |
| `supersede_reason` | TEXT | Why it was superseded |
| `superseded_by_version` | TEXT | Replacement version, if any |

`studio_data()` sorts by `sequence_rank` ascending with NULLS LAST, then by version (the current key) as a tiebreaker, so existing data renders exactly as before. Reordering releases becomes "write new ranks", which is one small Studio write (`reorder_proposals`) that is out of scope here but unblocked by this column.

Version numbers on held tickets are **tentative labels**, never claims on a real version (panel blocking defect 2). The ticket id is the immutable identity; the label is display. Activation may set or confirm a tentative version only after checking authoritative state (git tags, shipped tickets, other live claims). The **release approval gate alone binds the final version** at cut (version, commit sha, changelog digest), so renumbering or reordering a staged ticket can never change a bound version. If a staged label is later renamed or renumbered, the ticket keeps its id, `provisional://<id>` stays valid, and the audit event records old and new label. Studio shows held proposals as `vX.Y.Z-proposed` (answers Q7).

Rank is nullable in v0.41.1 and `studio_data()` stays version-ordered when rank is NULL. The rank-writing Studio action is out of scope. The packaging and tracks specs gave no precedent for release-level ordering, so this is new surface; it is recorded as such (Q8).

### 5.4 Activation: held to open

New `synlynk tpm activate --ticket N`: the only path from a staged proposal to something the owner can approve. It re-validates (goal still live, no matching git tag for `tentative_version`, `tentative_version` not claimed by any non-terminal ticket outside the ticket's own non-null `release_group`, constituents recomputed and diffed against the staged list, ticket still `held`), opens the GitHub issue through the existing filing code, sets `status='open'`, and counts against `max_active_proposals`. Continuation parts are exempt from the cap per the packaging spec but only part 1 is activated first; part N+1 cannot activate until part N is `open` or later. For a ticket with a non-null, non-empty `release_group`, activation applies to the whole group together (all-or-refuse, in `sequence_rank` order with the 5.5 tie-break): all `held` members of that `release_group` must share one `tentative_version` and pass validation, unrelated tickets (NULL/empty or different `release_group`) claiming that version cause refusal, and already-`open` peers in the same `release_group` do not block remaining `held` peers during group rollout or Phase 2 retry (13.3). Activation is what the sweep does on its own when a slot opens, so the unattended flow is:

- PM orders priorities, TPM stages (held, no cap, no issue).
- When the slot opens or the owner pulls one forward, TPM activates the next ranked ticket.
- The owner approves or revises it through the existing E2 flow, which is unchanged.

**Status guard (panel blocking defect 3a).** Today the story-promotion loop runs even when the ticket UPDATE matches no row. This release adds one guard in the shared approval helper, run **before any mutation**: if the ticket is not `open`, raise a typed "not approvable: activate first" error from both the CLI and the Studio write path, and promote nothing. Tests cover both entry points and assert no story changed status.

**Recoverable external effects.** SQLite rollback cannot undo a GitHub issue or comment. Sequence for `activate` and for supersede of an open ticket: (1) write an intent row, (2) perform the GitHub effect with an idempotency key (a hidden marker `synlynk-ticket:<id>` in the body or comment, probed before retry), (3) commit the DB status change only after the effect is confirmed, (4) on crash, the next run finds the marker and completes step 3. A GitHub failure leaves the DB unchanged and the command exits non-zero.

**Per-ticket scoping.** `poll_and_process_proposal_comments` (`synlynk/tpm_sweep.py:692`) continues to exclude `held` and `provisional://` tickets (evaluating only `status='open'` rows with a real `/issues/N` URL), but instead of selecting only `ORDER BY id DESC LIMIT 1` (`synlynk/tpm_sweep.py:713–729`) and calling `process_proposal_comments` without a ticket id (which causes `_apply_approve` and `_apply_hold` at `synlynk/tpm_sweep.py:2038–2088, 2128, 2150` to update all open `release_proposal` rows), it selects `id` for each eligible `open` ticket and passes `ticket_id` through `process_proposal_comments` to `_apply_approve` and `_apply_hold`. That guarantees every open ticket is polled and a comment on one ticket's issue never approves or holds another open ticket (required for the two-open-ticket regression test in section 8).

### 5.5 Interaction with existing behavior

- **Auto-supersede stays.** The version-stale pass in `dispatch_tpm_advisory_proposal` is untouched. It considers only `open` tickets, so it will not fight staged held tickets.
- **Horizon text.** `_derive_dynamic_bookends` takes the first two held-or-open proposals when it builds horizon text for every new proposal. Staged tickets would now feed that text. This is intended, because it is the sequence the owner approved to *see*, but it is the reason stale tickets 18 to 23 must be superseded in the same release, or the new proposals will keep quoting them. Decided with the panel: only `open` tickets plus the single next-ranked held ticket feed horizon text (Q3). Tie-break when `sequence_rank` is NULL: order by tentative label (semantic version order), then ticket id ascending, so the choice is deterministic.
- **Polling.** Exclusion of `held` and `provisional://` tickets is unchanged (`status='open'` with a real `/issues/N` URL only). Per 5.4, polling is updated from today's `ORDER BY id DESC LIMIT 1` + `ticket_id=None` path (`synlynk/tpm_sweep.py:713–729, 2128, 2150`) to iterate each eligible open ticket by `id` and pass `ticket_id` through `process_proposal_comments` to `_apply_approve` and `_apply_hold`, preventing cross-approval when multiple tickets are open.
- **Cap.** `max_active_proposals` counts only `open` tickets, so any number of held staged tickets is allowed. Staging 13 held proposals does not reduce capacity for the live one.

### 5.6 Authority, modes and audit

- **Ownership registry.** Register `stage`, `supersede` and `activate` as TPM actions with the standard modes off, dry_run, observe, enforce (the registry from the sweep-roles brainstorm, `maintainer_registry.register_action`). Ship in `dry_run`; promote to `enforce` only after a clean-pass streak, matching how other gates mature (policy-enforcement-maturity design). One guard function resolves role and mode and is called from the CLI, the batch, the wake loop and any Studio caller.
- **gh:#5952.** Do not add `tpm` to `can_create_goals`. Goals are a PM and Architect act: they define outcomes and acceptance criteria. TPM *stages* goals PM has created. The fix is to correct the TPM charter text and to make `tpm stage` name goals only, never create them. The staging job's use of the `pm` role was the correct reading of policy; the charter was wrong. (Q4 asks the panel to confirm.)
- **Audit.** Every stage, update, rank change, supersede and activate emits one event with a fixed schema: `event_id`, `ts`, `actor_role`, `entry_point` (cli, batch, wake, studio), `action`, `ticket_id`, `goal_id`, `part_no`, `before` and `after` (JSON of changed columns), `reason`, `mode` (registry mode in force) and `external_effect` (none, pending, confirmed, with the GitHub marker). Events are append-only in the existing audit table and retained as long as the ticket row; deletion of a ticket is not supported, only supersede. Supersede and update require `--reason`. Registry mode for the Studio caller is resolved by the same shared guard with `entry_point='studio'`, defaulting to the strictest mode of the three actions.
- **Identity.** All GitHub effects (issue comment, close) go through `synlynk gh --role tpm`. The personal token is never used. A missing role token is a hard error, not a fallback.
- **No hand edits.** The `provisional://` rows from 2026-11-17 are the last rows that may exist outside this path. After this ships, a doctor check flags any `provisional://` ticket that has no matching stage audit event, not merely a NULL `staged_by` (a column alone can be written by hand).

### 5.7 Migration of the six existing held tickets

Ids 18 to 23 (v0.40.0, v0.41.0, v0.42.0, v0.43.0, v0.44.0, v0.40.1) are superseded by the TPM job using `synlynk tpm supersede --ticket <id> --collision-cleanup --reason "version collides with shipped release; replaced by sequence 2026-12-16"` for each ticket `18..23`. `--collision-cleanup` is required because the remote already has git tags for shipped versions (at least `v0.40.0` and `v0.41.0`); without it, `supersede` refuses those tickets and the batch guard continues to block `stage-sequence --apply`. This is part of the migration, ordered **before** the first `stage-sequence --apply`, and enforced by a guard: apply is refused while any held ticket's tentative version collides with a shipped tag. Their themes are not lost: the sequence doc carries them (Cloud Wedge, Intent-Based Engineering, Sovereign Silicon, Ambient Co-Pilot, Capability Index) and the manifest re-stages each under its new working title, per dec-fcec4295's rule to re-package the held queue by `goal_id`.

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
- **Batch atomicity is split by effect type** (Muse gap 1). `--apply` runs in two phases. Phase 1 validates every item and applies all **DB-only** changes (stage, update, rank, supersede of held tickets) in one transaction; any refusal rolls back all of phase 1 and nothing external has happened. Phase 2 performs **GitHub-effect** items (activate, supersede of open tickets) one at a time using the intent, effect, commit sequence of 5.4; each item is individually retry-safe and a failure stops phase 2 with a report of completed and pending items, never a silent partial. Phase 2 items are never rolled back, they are completed on re-run. The manifest plan labels each item `db-only` or `github` so the diff shows which phase it belongs to.
- GitHub failure during `supersede` of an open ticket: the DB change is **not** committed unless the issue comment succeeded (so state and mirror cannot diverge); retry is safe.
- Concurrent writers: use the existing `state.db` writer discipline (single transaction, `BEGIN IMMEDIATE`) with the existing busy-timeout, and retry a locked write up to 3 times with backoff before failing with a clear "state.db busy" error; GitHub effects are never performed while a write transaction is open. LIVE-17 and `[[uncommitted-transaction-ci-cascade]]` are the cautionary precedents; the plan must include the commit and a test that fails if it is missing.

## 8. Testing

1. Unit: stage creates held, no issue, no cap effect; idempotent re-run; changed goals update in place; refuses released version; refuses duplicate open version; empty-goal goal stages with needs-grooming.
2. Unit: supersede allowed from held and open only; refuses shipped, consumed, resolved; reason required; story readiness untouched.
3. Unit: `studio_data()` ordering with rank set, with rank NULL (legacy order preserved), and mixed.
4. Unit: held ticket not selected by `poll_and_process_proposal_comments`; `_apply_approve` on a held ticket leaves it held and the CLI says "activate first".
5. Integration: stage then activate then approve end to end on a temp `state.db`, asserting exactly one GitHub issue call, the cap count, and story promotion.
6. Integration: `stage-sequence --manifest` dry-run prints a plan and writes nothing; apply twice is a no-op the second time; one bad item rolls back all.
7. Regression: the migration is additive and old rows render unchanged (golden Studio payload).
8. Authority: `stage` as `qa` or `dev` is refused; goal creation by `tpm` remains refused.
9. Status guard: Studio and CLI approve of a held ticket raise "activate first" and promote zero stories.
10. Parts: a goal over the ceiling stages part 1..N, re-stage after membership change recomputes N of M and keeps owner edits; part N+1 cannot activate before part N.
11. Tentative version: activation refuses a label with a matching tag or another live claim; renaming a staged label keeps the ticket id and `provisional://<id>` valid.
12. External effects: crash after the GitHub comment but before the DB commit is completed on retry via the marker; GitHub failure leaves the DB unchanged.
13. Scoping: two open tickets, a comment on one never approves the other.
14. Mode guard: `dry_run`/`off` is honored identically from CLI, batch and wake; rank-only manifest change is reported as its own action.
15. Migration guard: apply is refused while a held ticket's label collides with a shipped tag.
16. Run `pytest -q`, not `-v` (see `[[feedback_dispatch_verbose_test_suite_cost]]`).

## 9. Release placement

Candidate for v0.41.1 alongside the release-path fixes, because without it the Studio sequence cannot exist and every later release proposal inherits the stale horizon text. It is independent of #5948 (the tag check), so it can ship in the same release without blocking it. If the panel judges the schema change too large for a patch, split: stage, supersede and activate ship in v0.41.1 without rank (Studio keeps version order), and rank follows in v0.41.2. Open question Q1.

## 10. DECIDE panel answers (revision 1) and how this revision applies them

Panel verdict: request changes. Three blocking defects are answered in 5.1 to 5.4 (one goal per ticket with parts; tentative version, release gate binds; status guard plus recoverable external effects plus per-ticket scoping). Answers to the eight questions:

1. **Placement.** Ship stage, supersede, activate and the status guard in v0.41.1. Rank is nullable; split rank-writing out only if the migration review finds risk.
2. **Rank vs renumber.** Rank column, nullable, additive; renumbering is rejected because it changes labels under the owner.
3. **Horizon text.** Open tickets plus the single next-ranked held ticket only.
4. **gh:#5952.** Confirmed: keep `can_create_goals` at PM and Architect, fix the TPM charter.
5. **Activation.** Manual first (owner or `tpm activate`); automatic when a slot opens only after a clean-pass streak.
6. **Supersede scope.** Never changes story readiness, but `stage` offers `--reset-stories` to clear stale `deferred`/pin flags when re-using stories.
7. **Version namespace.** Tentative labels display as `vX.Y.Z-proposed`; identity is the ticket id.
8. **Precedent.** The strategy and decision review (section 3) found no governed precedent for provisional proposals; recorded here.

Muse calibration: see section 12.

## 11. Relationship to open work

- Replaces hand-staging in the 2026-12-16 sequence doc ("How this reaches Roadmap Studio"): that section becomes "`tpm stage-sequence --manifest`".
- Story `story-769239f3` (staging) is finished by this feature; its job covered goal creation only.
- Constituent goal overlap: goals 4c20a25c and 5bc9889f (drift gate) are touched only in that held proposals reference goals; this design does not change the drift gate.
- Not addressed here and tracked separately: the roadmap placement blocker (`goal-483f99a3` on `arc-27` with no `roadmap_arcs` row, plus arc anchors that would renumber live arcs). Staging does not write arc anchors.
- **Charter conflict to resolve with the tracks spec:** the tracks spec makes the Maintainer the creator of the single stable-release issue, while the operating proposal and this design have TPM staging and activating release proposals. Reconciliation used here: TPM owns the *initiative-level proposal* (what goals ship together, in what order); the Maintainer owns the *candidate and release issue* once a proposal is approved. Activation therefore files the proposal issue, not the release-cut issue. The charter text for both roles needs a matching edit, tracked with gh:#5952.
- **Arc relabeling (versioning framework section 5):** staging must not read or write the `arc_version` string as a version. It uses `goal_id` and ticket id only, so the later arc-label migration does not touch it.
- **Open story-count caution:** goals with very large open-story counts (Native Skill 29, GOVERNS checkpoints 27) will stage as multi-part; sizing review is TPM's, per the sequence doc.

## 12. Muse calibration

Muse was added to the review as calibration data, not as a member of the recorded decision. A panel run including Muse (`synlynk decide --panel claude,agy,codex,muse`) failed: the Meta model stream timed out and the panel refuses to synthesize without every member. A standalone `muse exec --trust-workspace` run then completed. Verdict: request changes on revision 2; it judged the three blocking defects fixed in design and raised four gaps, all folded into this revision:

1. Batch atomicity contradicted the GitHub-first ordering: now split into a DB-only phase and a per-item GitHub phase (section 7).
2. Supersede and activate lifecycle: `--by` is a ticket id, part chains cascade a hold, `--reset-stories` is in the command spec (5.1).
3. Collision guard and horizon tie-break: guard is a plan step in batch replay (5.2), NULL-rank tie-break defined (5.5).
4. Concurrency and audit: busy-timeout retry and no GitHub effect inside a write transaction (section 7), fixed audit schema and retention, Studio entry point in the mode guard (5.6).

Muse shadow review remains held. A fresh claude/agy/codex pass on this revision is still required before any plan.

## 13. Errata from the revision 3 panel

Required by the recorded decision before a plan may be written.

**13.1 Batch is two-phase.** Sections 5.2 and 7 now agree: phase 1 is one DB transaction for DB-only items, phase 2 is per-item GitHub effects. Replay after a completed phase 1 **skips** supersedes and stages whose recorded state already matches the plan (classified `unchanged`), so a retry never refuses its own earlier work.

**13.2 Version storage contract.** `tentative_version` is the source of truth for staged tickets. `story_id` is written with the same label for staged tickets solely so unchanged readers (Studio's `story_id AS release_version`) still work; new code reads `COALESCE(tentative_version, story_id)`. Activation or cut never reads `story_id` as a claim on a real version. A test asserts Studio renders staged tickets as `vX.Y.Z-proposed`.

**13.3 `release_group`.** Added to the 5.3 column table as nullable TEXT. A group has **no version claim of its own**: each member ticket carries its own `tentative_version` label. Two or more `held` tickets for different `(goal_id, part_no)` entries may share a `tentative_version` **only** when both carry the same non-null, non-empty `release_group` and no `open` ticket claims that version (5.1 step 7); tickets with NULL/empty or differing `release_group` values are unrelated and are always excluded. Members of one `release_group` must share one `tentative_version` label to be activated together; activation of a group (5.4) is all-or-refuse in `sequence_rank` order (tie-break per 5.5), rejects any claim by an unrelated `held` or `open` ticket outside that `release_group`, and treats already-`open` peers within the same `release_group` as non-conflicting during group rollout and retry. Part chains (13.5) are within a goal, groups are across goals.

**13.4 Migration versus supersede refusal.** Tickets 18 to 23 are legacy `held` tickets whose labels collide with shipped tags (the remote has tags for at least `v0.40.0` and `v0.41.0`) or with the new release sequence. They are retired through `synlynk tpm supersede --ticket <id> --collision-cleanup --reason ...` (held tickets only; overrides the matching-tag refusal, records `reason_code=collision_with_shipped`, and is permitted across the full held cleanup batch 18–23 even where a label has no remote tag), which is the single named exception to the tag refusal (5.1, 5.7). An `open` ticket with a matching tag still cannot be superseded.

**13.5 Further hardening.**
- **Marker race:** the GitHub marker probe and the intent row are taken under the same `BEGIN IMMEDIATE`; a second worker that finds a pending intent for the ticket waits or exits, never files a second issue.
- **Stale-open sweep:** `_is_version_stale` auto-supersede skips any ticket with `part_no` set whose earlier part is not yet terminal, so it cannot bypass the part hold of 5.1.
- **Studio under `dry_run`:** a Studio-originated stage or supersede in `dry_run` returns an explicit "dry run, nothing written" result to the UI, never a silent success.
- **Replacement label:** `superseded_by_version` is advisory; the authoritative link is the replacement ticket id in the audit event.
- **Re-run semantics:** `stage-sequence` always recomputes from current state; a manifest is a desired state, not a log.

**13.6 Plan acceptance tests (in addition to section 8):** tagged legacy cleanup; replay after phase 1 commits; simultaneous activation (marker race); two-phase partial failure with resume; `--by` validation; part-hold cascade; tie-break determinism with NULL rank; busy-retry limit. First plan task: a characterization test of the unverified code claims (the approve helpers' `status='open'` filter, the unconditional story promotion). Rank is sequenced last so its migration does not gate the verbs. Sign-off by Nikhil is recorded as an owner decision; Muse remains shadow-only.

**13.7 Relationship to the continuous eval framework.** The eval spec (`docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md`, PR #5929, unmerged at the time of writing; it folds in Harness² T_trk and V_har and epic gh:#2547) is a **soft dependency**: staging and supersede work without it, and nothing here blocks on its merge. Alignment points:
1. **Registry promotion.** The ownership registry leaves `dry_run` for `observe` and `enforce` only on evidence from `synlynk eval promotion --gate <name>`, using that spec's bar (at least 20 verdicts over 14 days, false-block rate at most 5%, escape rate at most 2%). Until it ships, promotion stays an owner decision with the same bar applied by hand.
2. **Role yield.** TPM stage and supersede cycles are scored by its `role_yield` grader. Signals: staged tickets the owner holds, drops or reorders (reject), and supersedes later reversed (rework). Items surfaced and accepted give precision. Staging thresholds live in owner-controlled paths; TPM cannot edit its own graders or thresholds, consistent with the owner-only registry in 5.6.
3. **Trace events.** Stage, update, activate and supersede are collectable as `eval_stage_event` rows from `approval_tickets` and the 5.6 audit events. The audit `entry_point` maps to the eval `initiator` (`cli` or `batch` by TPM to `sweep:tpm`, `wake` to `daemon`, `studio` to `human`, an interactive harness session to `interactive:<harness>`); an unmappable value is `unknown`.
4. **Metric health.** Any staging metric cited in a promotion report must pass the eval spec's `metric_health` check (non-empty, fresh); an empty column is ineligible evidence.
5. **Status fidelity.** The two-phase batch result (phase 2 completed or pending items) must be reported truthfully so `status_fidelity` can compare claimed against verified effect.

**13.8 Added acceptance test.** Every stage, update, activate and supersede produces an audit event that a collector can map to one `eval_stage_event` row with a non-`unknown` initiator, covering all four entry points.

