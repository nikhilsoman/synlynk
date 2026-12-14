# Release & Versioning Framework Redesign

**Date:** 2026-12-02
**Status:** Draft — pending DECIDE panel review
**Related:** gh:#5618 (mistagging root cause, Option B mitigation applied), gh:#5619/PR #5620 (maintainer promotion fix, merged), gh:#5647 (this review's tracking issue), gh:#2647 (closed — earlier PyPI trusted-publishing failure class)

## 1. Problem Statement

A routine release reconciliation (PyPI vs. GitHub tags vs. actual merged code) surfaced three distinct, previously-unconnected problems:

1. **Mistagging / `/latest` hijack (gh:#5618):** a spurious `v0.39.7` tag/release was created ~2.5h after `v0.40.0`, pointing at the identical commit (`8f8f9f62`). GitHub's `/releases/latest` endpoint returns the most-recently-*published* release, not the highest semver, so the lower-numbered tag briefly hijacked "latest." Any `synlynk upgrade`/`doctor` call on a stale machine resolved the wrong version. Immediate mitigation (demote/promote `make_latest` via the GitHub API) is already applied and verified; the durable code fix is not yet shipped.
2. **PyPI publish gaps:** of 32 git tags between `v0.27.5` and `v0.40.0`, only 23 were ever published to PyPI. Nine tags — including two `X.Y.0` Named Releases (`v0.38.0`, `v0.39.0`) that per the Named Release Policy should have published — never appeared on PyPI. Root cause: `release-pypi.yml`'s publish step is gated behind a repository variable (`vars.PYPI_PUBLISH`) that, when unset/false, silently no-ops with an echoed message rather than failing the workflow — so a toggle left off at the wrong moment produces an invisible gap, not a red CI run.
3. **Roadmap arc_version drift:** `roadmap_arcs` is a SQL view grouping `goals` by a free-text `arc_version` label that is *shaped like* a package version (`v0.26.9`) but tracks something unrelated — a planning epoch, not a release. Because no goal has been placed into a newer-looking arc_version since `v0.26.9`, the roadmap currently reports that as the only open arc while the actual shipped package is at `v0.40.0` — two independent numbering systems that collided by looking identical, triggering a reasonable but false assumption that the roadmap had rotted.

A fourth, structural problem emerged while scoping the fix: dispatching the code fix for problem 1 was blocked by `synlynk dispatch` preflight on `goal has no placed roadmap phase` — which contradicts this project's own stated design principle ("approval gates dispatch of a story, not its creation," CLAUDE.md § Design → Plan → Build Sequence). This is a live velocity-blocking bug, not a hypothetical.

## 2. Goals

- Make GitHub's "latest release" and PyPI's "latest published" trustworthy — max-semver always wins, publish-order/toggle-state never silently overrides it.
- Make a release pipeline atomic and single-writer: one command, one path, no manually-reconcilable steps left over (the `website/src/_data/release.json` staleness this session found is a symptom of multi-step releases with no atomicity guarantee).
- Decouple roadmap planning labels from package version numbers so they can't be visually conflated again.
- Fix the dispatch-preflight gate so GOVERNS linkage (velocity-critical) and roadmap placement (narrative/reporting, human-paced) are independently satisfiable — unblocking autonomous dispatch from waiting on human roadmap curation.
- Generalize the release-provenance contract so it is usable by any workspace/repo synlynk manages (its own PyPI package is the first consumer, not the only one), and so a single workspace spanning multiple repos (backend/web/mobile) with independent release cadences can express "this goal ships only when repo X AND repo Y have both released."

## 3. Non-Goals

- Retroactively publishing the 9 missing PyPI versions. `v0.40.0` already supersedes all of them; backfilling old versions risks `skip-existing` nondeterminism and confusing install resolution for no real benefit. This gap is recorded as an accepted, intentional non-fix (see §7), not silently dropped.
- Replacing `synlynk release` with third-party tooling (e.g. `release-please`) wholesale. Its *shape* — single-writer, manifest-driven, tag-as-sole-trigger, PR-gated — is adopted; the actual tool is not swapped, since `synlynk release` already carries project-specific behavior (`--check-docs`, named-release doc sync, roadmap closeout) that a generic tool doesn't know about.
- Changing how goals get placed onto roadmap arcs/phases (`synlynk governs start/rephase`) — only the label scheme used once placed, and whether placement blocks dispatch.
- Building out the poly-repo `release_requirements` goal-shipping logic (§6) beyond its data-model shape in this pass; it's additive and can land as a later PR once a real poly-repo workspace needs it.

## 4. Design — Release Pipeline

**Single source of truth:** the `VERSION` file remains authoritative (already wired through `pyproject.toml`'s `{file:["VERSION"]}`). No other artifact may independently declare a version.

**Single writer:** `synlynk release --auto-publish` becomes the only sanctioned path to a `v*` tag, enforced by:

- A new CI step on `push: tags: v*` that checks the tag's annotation for a provenance marker (e.g. `synlynk-release: <sha>`) written only by `synlynk release`. A tag lacking it fails CI loudly instead of silently building (today's behavior, which is how `v0.39.7` went unnoticed).
- The same step enforces three guards:
  - **Semver monotonicity** — reject if the new tag's version ≤ the max existing non-prerelease semver tag.
  - **Duplicate-commit check** — reject if this commit SHA already carries a tag with a *different* version (the exact `v0.39.7`/`v0.40.0` pattern).
  - **Version-match** — reject if the tag's version string doesn't match `VERSION` at that commit (catches hand-tagging mistakes and SemVer-vs-PEP-440 drift, per the research finding that a SemVer-valid tag can still be rejected or renormalized by PyPI).

**Atomic sequence**, all inside one `synlynk release --auto-publish` run:

```
bump VERSION → commit → annotated tag → push
  → GitHub release (make_latest resolved by max-semver across all releases, not creation order)
  → sync website/src/_data/release.json
  → roadmap/milestone closeout
```

**CI, not the CLI, owns the publish step.** `synlynk release --auto-publish` pushes the tag and cuts the GitHub release; the actual PyPI (or other target) upload happens exclusively in the `push: tags: v*` CI workflow, gated by the same provenance-marker/guard checks from this section — never run from both places, which would otherwise risk a double-publish race. This also directly closes the PyPI silent-skip gap from §1: `vars.PYPI_PUBLISH` is removed from `release-pypi.yml` entirely. A guard-passing tagged release always attempts publish and fails the workflow loudly (red CI) if the upload itself fails — there is no longer a toggle that can silently no-op a Named Release's publish step.

**`/latest` resolution fix:** `fetch_latest_remote_version` (`synlynk/upgrade.py`, `synlynk/doctor.py`) stops trusting `/releases/latest` as ground truth. It lists all non-draft, non-prerelease releases, computes max-semver itself, and only short-circuits to `/latest` when it already agrees with that computation. This is the direct, durable fix for gh:#5618.

## 5. Design — Roadmap Arc Decoupling

**Problem recap:** `arc_version` values look like package versions but are an independent planning-epoch label. This is purely a presentation/naming confusion, not a GOVERNS mechanics problem — see §6 for confirmation that nothing downstream depends on the string shape.

**Fix:** stop seeding `arc_version` with `vX.Y.Z`-shaped strings going forward; use a non-version-shaped scheme (`arc-1`, `arc-2`, … or short codenames). A one-time migration maps existing `arc_version` values to the new scheme, preserving every goal→arc link — no data loss, only a relabeling. `synlynk roadmap render` / `roadmap.md`'s template gains a small addition: show the arc label alongside the actual shipped-version range it historically corresponded to, so the historical narrative isn't lost, just no longer presented as if the label *were* the version.

**Migration scope includes every direct reader of the `arc_version`/`roadmap_arcs.version` string, not just the view itself.** A DECIDE-panel review of this spec found two real callers that treat the value as a literal, not just a label: `synlynk/tpm_sweep.py` (binds `rel_ver`/`clean_ver` against both `roadmap_arcs.version` and `goals.arc_version` to detect an in-flight release's active stories) and `synlynk/gh_sync.py`'s `_arc_sync_fields` (reads `roadmap_arcs.version` as the GitHub Milestone title for roadmap↔GitHub sync). Both must be updated in the same migration PR to read/write the new arc-label scheme, or they silently stop matching once seeding switches away from `vX.Y.Z`-shaped strings.

**Explicitly out of scope:** how goals get assigned to arcs (unchanged) — only what the resulting label looks like.

## 6. Design — GOVERNS / Proposal Studio / Velocity Protection

This section exists because the highest-priority constraint on this whole redesign is: **autonomous product development, Proposal Studio's scoped role-charter workflows, and human intent-to-spec conversion must not be slowed down by it.**

**Confirmed non-impact:** GOVERNS linkage and Proposal Studio's approve/hold/revise/drop/reorder/pin actions operate entirely on `goal_id`/`story_id`, never on the literal `arc_version` string value. Relabeling arcs per §5 is cosmetic to both systems — verified by inspection of the `roadmap_arcs` view and the dispatch-preflight code path; no behavior changes there.

**Confirmed real gap, fixed in this pass:** `synlynk dispatch` preflight currently fails closed with `goal has no placed roadmap phase` for *any* unplaced goal — meaning a goal can be fully GOVERNS-linked (a real goal, a story correctly pointing to it) and still be entirely blocked from dispatch until a human places it on the roadmap. This directly contradicts the already-documented principle that approval gates *dispatch*, not *story creation* — placement is a roadmap-narrative decision, dispatch-readiness is a GOVERNS-linkage decision, and the preflight gate currently conflates them.

**Fix:** split the single preflight condition into two independently-satisfiable ones:

1. **GOVERNS linkage** (story → goal exists) — unchanged, still hard-blocks dispatch. This is the actual correctness-critical gate and stays exactly as strict.
2. **Roadmap placement** (goal → arc/phase) — no longer blocks dispatch. An unplaced goal can dispatch immediately; it simply sits in the existing unplaced-goal pool (`governs reconcile-unplaced` / `governs sweep` already exist to support exactly this) until a human or Proposal Studio sweep resolves its placement asynchronously.

This is the single highest-leverage change in this spec for the stated velocity imperative: Maintainer, TPM, and sentinel-triage proposals can keep minting and dispatching GOVERNS-linked stories continuously, with roadmap placement becoming a periodic Proposal Studio curation pass rather than a per-dispatch blocking dependency.

**Role-charter scoping is unaffected.** Nothing in this redesign changes which harness/role is eligible for which task type (`.synlynk/policy.json`'s `task_allocation`) or how Proposal Studio surfaces proposals for approval — this spec only touches the release pipeline, the roadmap label scheme, and the one preflight-gate split above.

## 7. Design — Dual Lifecycle: synlynk-as-tool vs. workspace-as-product

The pipeline in §4 was scoped to synlynk's own repo and PyPI package. Synlynk's own release is the **first consumer**, not the only one — any workspace synlynk manages (a user's own product repos) needs the same provenance guarantees without being forced into PyPI specifically. The design separates two layers:

- **Provenance contract** (workspace-agnostic, reusable): the annotated-tag marker + the three CI guards (monotonicity, duplicate-commit, version-match) from §4. Ships as a reusable guard script/Action (`synlynk release guard` or equivalent) any repo's CI can adopt regardless of what it publishes.
- **Publish target** (pluggable per workspace/repo): PyPI for synlynk-the-tool today; Docker registry, npm, App Store Connect, or anything else for a given workspace's repos. Expressed as a config block (e.g. a `targets` list in `.synlynk/release.json`-equivalent per repo) rather than hardcoded publish steps — synlynk's own `release-pypi.yml` becomes the reference implementation of the generalized contract, not a special case.

**Accepted gap (non-goal, see §3):** the 9 pre-existing PyPI publish gaps are not backfilled. Recorded here and in `CHANGELOG.md` as a deliberate decision, not an oversight.

## 8. Design — Poly-Repo / Multi-Build-Cycle Workspaces

Stories already carry a `repo_id` column — the goal/story graph is already workspace-level and repo-agnostic, letting one goal span backend/web/mobile stories across repos. No change needed there.

**What's missing:** a defined "shipped" rule for a goal spanning repos with independent release cadences. Today, `roadmap_arcs`' computed status (`shipped`/`in_progress`/`planned`) derives purely from story/goal status, with no awareness that a poly-repo goal's real-world "shipped" might require multiple independent releases (e.g. backend v2.3.0 *and* mobile v1.1.0 both out).

**Proposed shape (data-model only, not built in this pass per §3):** an optional `release_requirements` mapping on a goal — `{repo_id: min_version_or_tag}` — checked by the same §7 provenance tooling per repo. A goal reports `shipped` only once every required repo's release has actually gone out, not merely once its stories are marked `done`. Additive: goals without the mapping behave exactly as they do today, so single-repo workspaces see no change.

## 9. Testing

- Unit test for `fetch_latest_remote_version` with a mocked releases list reproducing the exact `v0.39.7`/`v0.40.0` duplicate-commit, out-of-publish-order case.
- CI-guard test: a fixture tag push that trips each of the three guard conditions (monotonicity, duplicate-commit, version-mismatch) fails the workflow with a clear, correct message.
- `release.json` sync added to `synlynk release --check-docs`'s existing validation set (version/test-count/hero/install/links/commands) so drift is caught pre-merge.
- Preflight split (§6): a test dispatching a GOVERNS-linked story whose goal is unplaced succeeds; a test dispatching a story with no goal link still fails closed.

## 10. Rollout Order

1. **Preflight gate split (§6)** — lands first. It is a small, self-contained dispatch-preflight change with no dependency on anything else in this spec, and item 2 below is currently stuck behind it (`story-dcb4fc91` can't dispatch until this lands).
2. **Release pipeline + CI guards (§4)** — closes gh:#5618 for real, including the `PYPI_PUBLISH` toggle removal. Highest urgency after #1; its dispatch-ready story (`story-dcb4fc91`) unblocks as soon as #1 merges.
3. **Roadmap arc_version relabeling (§5)** — separate PR, different subsystem, non-urgent. Must include the `tpm_sweep.py`/`gh_sync.py` caller updates identified above in the same PR as the migration itself.
4. **Provenance-contract generalization (§7) and poly-repo shipping model (§8)** — follow-on work, not blocking the above; tracked as follow-up issues off gh:#5647 rather than built in the same PR.
