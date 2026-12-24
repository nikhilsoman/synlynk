<!-- generated - source of truth is state.db -->
---
decision_id: dec-db795cf8
topic: "Should v0.41.2 Release hardening and package publish proceed as scoped?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should v0.41.2 Release hardening and package publish proceed as scoped?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed, with conditions. Hardening ships first and publish is gated on it.**

I haven't seen the v0.41.2 scope document. This analysis rests on the topic title and on repo history I know of. If the actual scope differs, treat my conditions as the checklist to test it against.

**Why proceed**

- Hardening and publish belong in one release. Publishing an unhardened package makes its flaws public and hard to retract, because PyPI versions are immutable. Hardening first means the version users get is the one you verified.
- A v0.41.x patch line is the right place for this. The line is already past v0.41.0, so v0.41.2 is a small step in a series that is already moving. It isn't a milestone that needs a themed named release.
- Delaying costs something. Each unreleased PR makes the eventual release bigger and riskier. The v0.40.1 release, at about 176 PRs, shows how that goes.

**Risks I'd put conditions on**

1. **Scope drift.** "Hardening" is open-ended. The scope should be a closed list of tickets, and anything else is deferred to v0.41.3 or later.
2. **Publish is irreversible.** The package can be yanked but not replaced. A dry run (TestPyPI, or `synlynk release --dry-run`) should pass before the real publish.
3. **README sync gate.** `synlynk release --check-docs` must pass before the cut. Version, test count and command taxonomy are the usual failures.
4. **Review independence.** The release PR needs cross-harness review and `synlynk pr check` must pass. No `--admin` override, and no self-merge.
5. **Open governance questions.** The roadmap drift gate and the GOVERNS linkage must be clean for the release's stories. Some earlier decisions, such as the contributor-lanes D1-D4, were never owner-approved, and the release shouldn't depend on them.
6. **Ownership.** Check that nobody else already holds the release. v0.40.1 was Agy's, and cutting over another harness's release caused trouble before.
7. **Cost capture.** Log any native PM work with `synlynk cost log --pr`.

**Conditions for go**

- The scope is frozen as a ticket list, and CI on `main` is green.
- The full test suite passes, run as `pytest -q`.
- The dry-run build and install of the artifact succeeds, including a smoke test of `synlynk --version` and `synlynk init` from a clean environment.
- The CHANGELOG entry and the version bump are consistent across every version-bearing file.
- A rollback plan exists: yank the release, then publish a v0.41.3 hotfix.

**Recommendation:** proceed as scoped. Freeze the scope, run the dry run and docs check, and publish only after cross-harness review passes. If any condition fails, delay the publish and keep the hardening merged. Don't ship a partial version of either half.

### agy
[model=default; version=1.6.3]

**Analysis**

The repository history shows `v0.41.2` carrying multiple competing scopes. While recent documentation (`docs/synlynk-official-reference.html` and `docs/synlynk-watching-at-work-guide.html`) already stamps `v0.41.2` as *Measurement & Reliability*, the reconciliation report (`project-docs/reports/2026-12-03-release-roadmap-reconciliation.md`) maps it to `arc-26` (code graph fidelity and role-identity Git), and the December 16 decision panel deferred `sequence_rank` schema migration work into `v0.41.2`. Most importantly, `project-docs/devlogs/claude.md` currently lists `v0.41.2` as an open `ARC_NO_DECISION` arc, and neither `project-docs/roadmap.md` nor `todo.md` records an approved, bounded "Release hardening and package publish" manifest for it.

Publishing a package before resolving that ambiguity carries real operational risk. Bundling release hardening and packaging with incomplete feature or schema work (`arc-26` or `sequence_rank`) expands the blast radius of a patch release and makes rollbacks harder. Conversely, delaying a pure hardening-and-publish patch indefinitely slows delivery of fixes already merged to `main` (including the recent CLI and Agy catalog fixes).

**Conditions for Safe Execution**

1. **Freeze patch scope explicitly:** Limit `v0.41.2` strictly to release hardening and package publishing; move any incomplete `arc-26` items or `sequence_rank` schema changes to a subsequent release.
2. **Clear the decision gate:** Record the formal decision to close the `ARC_NO_DECISION` entry for `v0.41.2` and align `roadmap.md`, `todo.md`, and the release notes with the actual shipped commit set.
3. **Verify release gates:** Require green CI, a clean build/install check of the packaged artifact, and non-authoring reviewer sign-off before tagging and publishing.

**Position**

**Approve with conditions.** `v0.41.2` release hardening and package publish should proceed as a narrowly scoped patch once its `ARC_NO_DECISION` status is formally closed, competing feature/schema items are explicitly deferred, and standard build, CI, and review gates pass.

### codex
[model=default; version=codex-cli 0.179.0]

The repository records v0.41.2 as shipped on December 19, 2026, and the local Git tag exists. The roadmap drift table from December 18 still lists “Release hardening and package publish” as awaiting a decision. The December 19 release-sequence revision gives a newer account of the release, while the tag identifies the source version. I could verify both in the repository. Package registry publication remains unverified. [Roadmap drift table](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/strategy/2026-12-18-roadmap-drift-resolution-table.md:34) · [Release-sequence revision](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/strategy/2026-12-19-release-sequence-revision.md:6)

The hardening work was appropriate. Refreshing tag annotations before validation, enforcing VS Code extension version parity, and leaving release completion to CI address concrete failure modes in the release path. The changelog also includes coordination ledger and domain-pack changes, so any remaining publication check should validate the full tagged package. The evidence I would require is a successful publish workflow for the tag, registry artifacts that match that build, and a clean install that reports `0.41.2`. [v0.41.2 changelog](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/CHANGELOG.md:12)

**Position: Approve the hardening scope and make any remaining publication conditional on verification.** If the registry artifacts and install check pass, reconcile the roadmap entry and close the arc. If publication is incomplete, resume the governed workflow from the existing tag once the release gate is satisfied. If the tagged source needs a correction, ship it under a new patch version.

## Synthesis
**Synthesis**

The three panelists answered different questions. Claude and Agy treated v0.41.2 as an upcoming release to approve or hold. Codex found it had already shipped, and I checked that in the repo:

- The `v0.41.2` tag exists locally.
- `CHANGELOG.md:12` has a `[v0.41.2] - 2026-12-19` entry.
- GitHub shows a published, non-draft release for `v0.41.2` at 2026-12-19T10:53:56Z.

Claude said outright that it hadn't seen the scope. Agy relied on older docs that still list v0.41.2 as an open `ARC_NO_DECISION` arc. Those docs are the stale record Codex noted, so the arc's open status is a bookkeeping gap, not a live go/no-go question.

I haven't verified that the PyPI artifacts match the tag. I also haven't verified a clean install that reports `0.41.2`. Codex flagged both as unverified, and I agree.

The panelists agree on the substance. Hardening comes before publish. Scope stays closed. Publish needs cross-harness review, green CI and a clean-install check. Anything that fails goes into a new patch, because published versions can't be replaced. Agy's point about leaving the `arc-26` and `sequence_rank` work out of this release holds, and the already-published scope appears to respect it.

Decision: Don't re-run or re-scope v0.41.2, because the hardening and the GitHub release are already done. Treat the proposal as approved retroactively, with the hardening scope confirmed. Before the arc is closed, verify that the PyPI artifacts match the v0.41.2 tag and that a clean install reports `0.41.2`. If either check fails, publish a correction as v0.41.3 and don't move the existing tag. If both pass, record the decision that closes the `ARC_NO_DECISION` entry and update `roadmap.md` and the drift table to show v0.41.2 as shipped. Move the `arc-26` and `sequence_rank` items to a later release.

## Decision
Decision: Don't re-run or re-scope v0.41.2, because the hardening and the GitHub release are already done. Treat the proposal as approved retroactively, with the hardening scope confirmed. Before the arc is closed, verify that the PyPI artifacts match the v0.41.2 tag and that a clean install reports `0.41.2`. If either check fails, publish a correction as v0.41.3 and don't move the existing tag. If both pass, record the decision that closes the `ARC_NO_DECISION` entry and update `roadmap.md` and the drift table to show v0.41.2 as shipped. Move the `arc-26` and `sequence_rank` items to a later release.

> Signatures: see 2026-12-24-should-v0-41-2-release-hardening-and-pac.json
