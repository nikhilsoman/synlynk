---
name: release-conductor
ceremony-contract: v1
description: Use when a cluster of merged PRs looks ready to ship, when asked to cut, tag, publish or announce a release, when a version bump or CHANGELOG entry is requested, or when a release attempt failed partway and left a tag, a milestone, or release collateral in a half-finished state.
---

# Release Conductor

## Overview

Conducting a release is not running `synlynk release`. It is deciding whether a
release should exist at all, proving the repo's own claims about itself are true,
cutting it, propagating the collateral, and closing the work items out — in that
order, because each step depends on the one before.

**Core principle: the version number is a promise about scope.** If you cannot write
the one-sentence pitch for the release, the scope is not coherent and the answer is
"not yet", not "pick a number".

This is the reference ceremony for the Workspace Ceremonies Canon. Design rationale
and the opt-in ceremony authoring contract:
[the design spec](../../../docs/superpowers/specs/2026-11-30-release-conductor-reference-ceremony-design.md).

## The gate (read this before anything else)

Cut a Named Release when **any** of these holds:

- 3+ thematically related PRs have merged, or
- a single PR hits a user-facing milestone (new command, new agent, breaking change), or
- an explicit milestone is due: developer preview, beta, GA.

**Do not** cut for: internal refactors, test-only additions, doc-only PRs, or a
mid-cycle checkpoint. Those merge silently into the next Named Release.

If the gate does not open, stop here. The correct outcome of this ceremony is often
"no release today" — say so and leave the version alone.

## Phase map

Run in order. Each phase has one tier-2 reference; load only the one you are in.

| # | Phase | Load |
|---|---|---|
| 1 | Decide: is this a release, which version, and does the scope need splitting? | [cut-decision.md](references/cut-decision.md) |
| 2 | Prove the repo's self-description is accurate (fail-closed gate) | [readme-sync.md](references/readme-sync.md) |
| 3 | Cut, tag, publish | [cut-and-publish.md](references/cut-and-publish.md) |
| 4 | Propagate collateral and close out work items | [collateral-and-closeout.md](references/collateral-and-closeout.md) |
| 5 | Anything surprising, half-finished or repeated | [failure-modes.md](references/failure-modes.md) |

Phase 5 is not sequential. Read it the moment a phase behaves unexpectedly, and
**before** retrying any phase — several of this ceremony's failure modes are caused
by the retry, not by the original failure.

## Hard rules

These are not negotiable and are not re-derived per release:

1. **Release prep gets its own branch** — `release/vX.Y.0`. Never on `main`; never
   bundled with feature work.
2. **`vX.Y.0` = Named Release. `vX.Y.Z` = hotfix only** (bug fix, no new surface
   area). Never bump the version on an ordinary PR.
3. **Never retrofit a reserved-but-unshipped version.** Gaps in the public version
   arc are acceptable; renumbering shipped history is not.
4. **The README gate is fail-closed.** Unwaived findings block the cut. The `version`
   check can never be waived.
5. **Evidence, not assertion.** A phase is complete when a command's exit code or a
   `gh` query says so. "The script printed a checkmark" is not evidence that the tag
   was pushed — check the tag.
6. **Cost traceability.** Release sessions are native/interactive work with no
   automatic capture. Log it with `synlynk cost log` or state explicitly that zero
   cost was incurred outside dispatched work.

## Completion state

The ceremony is done when all of these are observably true — verify each, do not
infer them from a successful command:

- `VERSION` holds the new version and the README version badge agrees with it.
- `CHANGELOG.md` has a `[vX.Y.0] - YYYY-MM-DD` entry with real sections.
- An annotated tag `vX.Y.0` on the remote resolves to the verified release commit.
- A GitHub Release exists for that tag with notes.
- The milestone/roadmap arc for the release is closed/shipped in `state.db`.
- Release collateral (README, docs bundles, website) reflects the new version.
- A cost row exists for the release session, or its absence is explained.

If any item is false, the release is half-finished — go to
[failure-modes.md](references/failure-modes.md) rather than re-running the cut.

## Authority

Cutting a release is authority-gated: `check_authority("release_cut", role=...)` is
evaluated against `.synlynk/policy.json` before anything is written, and a role
without that authority gets a hard refusal. `--check-docs` deliberately skips the
authority check, so validation is always available to any role. If you only need to
know whether the README would pass, you do not need release authority.

Publication has a separate gate. Both `--auto-publish` and `--post-release`
call `assert_release_publication_enabled()` before real publication. The hold
applies unless policy is in enforce mode and the exact committed candidate has
live approval. On refusal, stop at preparation and report the blocker.
