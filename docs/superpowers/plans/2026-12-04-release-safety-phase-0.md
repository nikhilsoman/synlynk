---
status: implemented
---

# Release Safety Phase 0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or the repository's approved dispatch/review workflow. Steps use checkbox syntax.

**Goal:** Prevent unverified release publication while preserving normal planning, dispatch, PR review, and merging; produce a read-only inventory for the governed release system.

**Architecture:** Until the approved candidate, QA, human-authorization and recovery contract exists, release-capable entry points fail closed before modifying release state or making remote publication calls. Both Python and VS Code publication workflows fail explicitly for every triggering event; disabling steps is insufficient because skipped workflows can appear successful. The inventory records observations and unknowns without changing live settings.

**Tech Stack:** Python 3.10+, pytest, GitHub Actions, GitHub API read-only, Synlynk role/policy and existing CLI.

**Spec:** `docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md` at `df992a9d`; parent gh:#5706; related gh:#5690 and PR #5701.

## Global Constraints

- Phase 0 blocks real release and hotfix publication until a separately verified authorized path exists; it does not stop ordinary work or PR merges.
- Emergency response: Maintainer escalates to Nikhil with the affected candidate, evidence and proposed narrowly scoped hold change. A separately reviewed PR and explicit human authorization are required before changing or removing the hold; QA verifies it and the release evidence. No bypass or release is authorized by this plan, and no time-to-publish SLA is promised.
- Existing TPM and Maintainer charter text and release policy still advertise prior authority. Runtime holds contain the inspected paths, but do not correct those instructions or prove server-side credential separation. Their migration and enforcement are required before Phase 1 publication; record the residual risk and do not treat charter text as an authorization.
- PR #5701's auto-publish repair must not merge as an independent publication path during the hold. Phase 0 supersedes its auto-publish behavior; reconcile or close #5701 only after its useful non-conflicting changes and #5690 are accounted for. Phase 0 must remain authoritative regardless of merge order, and conflicting assertions must be updated to assert the hold.
- Do not publish, tag, push release branches, change GitHub rulesets/secrets, modify historical artifacts, or delete branches during testing.
- Use isolated worktrees, independent reviewer, QA merge authority and repo attribution rules; no bypass flags.
- Do not use work-start proposal approval as permission to publish.
- No solution is complete if tag push, GitHub-release event, workflow dispatch, CLI, TPM or a helper offers an unguarded publication path.

## Review Focus

- Tag push and release-published triggers must both fail visibly, including manual dispatch on branches and tags.
- Calls from TPM, `--post-release`, direct helpers, and normal `--auto-publish` must not publish even when role/authorization is otherwise allowed.
- Dry-run and read-only diagnostics remain usable, and ordinary TPM story dispatch remains functional.
- Neither GitHub credentials nor artifact metadata are copied into test output or the inventory.
- Unknown server-side protection and downstream publishers must be reported as unknown; this change cannot promise protection against credentials or publishing systems outside inspected paths.

## Task 1: Characterize publisher entry points and hold them closed

**Files:** Modify `synlynk/release_sop.py`, `synlynk/__init__.py`, `synlynk/tpm_sweep.py`, `synlynk/cli.py` only where needed; modify `tests/test_release.py`, `tests/test_release_sop.py`, `tests/test_tpm_sweep.py` and, where conflicting behavior exists, `tests/test_release_checklist.py`.

**Interfaces:** Introduce `ReleasePublicationBlocked(RuntimeError)` and `assert_release_publication_enabled() -> None` in `synlynk/release_sop.py`; in this phase it always raises with a concise message identifying #5706 and that publication is disabled pending an authorized release coordinator. Calling it must not open the database, write files, invoke git, or contact a network.

- [ ] Write failing tests that invoke `cmd_release(auto_publish=True, dry_run=False)`, `execute_post_release_sop(dry_run=False)`, `create_and_push_git_tag(..., dry_run=False)` and `publish_github_release(..., dry_run=False)` with spies for Git, network and file writes; assert each fails before any side effect. Confirm dry-run tag/release functions still return dry-run results. Exercise `check_and_trigger_post_release` with a ready proposal and assert it cannot call a publishing helper.
- [ ] Run `pytest -q tests/test_release.py tests/test_release_sop.py tests/test_tpm_sweep.py`; verify new tests fail for the missing hold rather than setup errors.
- [ ] Add the hold to each public mutation boundary before release-file generation or external effects; ensure TPM reports blocked publication without aborting its unrelated wake-cycle work. Retain dry-run behavior. Do not assume a caller-specific guard covers direct helper calls.
- [ ] Re-run the same command and `pytest -q tests/test_policy.py tests/test_release_checklist.py`; require all to pass. Check no real repository or external service was modified.
- [ ] Commit on the task branch with a conventional message and the executing harness's required attribution trailer.

## Task 2: Make CI publisher holds explicit and test event coverage

**Files:** Modify `.github/workflows/release-pypi.yml`, `.github/workflows/release-vscode.yml`, `tests/test_release_pypi_workflow.py` and `tests/test_release_vscode_workflow.py`. Update the earlier unconditional-publish assertions to encode the explicitly superseding temporary hold.

**Interfaces:** A required `publication-hold` job exits nonzero with `Release publication disabled pending gh:#5706` for every event configured for the workflow. Publishing jobs cannot run while the hold is active. Preserve unrelated PR CI workflows.

- [ ] Write tests parsing both workflow files and covering `push` tag, `release: published`, and `workflow_dispatch`; assert the hold has no event-specific `if`, visibly fails, and every publishing job depends on it. Assert no `continue-on-error` or alternative job can bypass the hold.
- [ ] Run the two workflow test files and verify the new assertions fail on the current workflows.
- [ ] Add the explicit failing hold to both workflows and make all publisher jobs depend on it. Preserve future publisher definitions for later replacement, but do not let them run.
- [ ] Re-run both test files plus `tests/test_release_guard.py`; verify pass. Inspect rendered workflow graph/event expressions; no live workflow dispatch or tag push.
- [ ] Commit with conventional message and attribution trailer.

## Task 3: Read-only release-control inventory

**Files:** Create `project-docs/reports/2026-12-04-release-safety-inventory.md` on the task branch; no runtime code.

**Interfaces:** The report has timestamp, evidence source, observed value, and known/unknown status for each configured publisher, trigger, role/credential scope, branch/tag/environment protection, latest stable/prerelease artifact, and each supported installer source. Do not include credentials or tokens.

- [ ] Inventory repository workflows and code paths using `rg`; record exact file paths and call chains.
- [ ] Query GitHub/PyPI metadata read-only where permitted. Distinguish inaccessible protection settings and unverified package publication from negative findings. Do not create resources or request secrets.
- [ ] State whether independently controlled QA and Maintainer credentials are demonstrated, absent, or unknown; role names alone are not evidence of independent control.
- [ ] Compare observations with the approved spec and enumerate which phase-0 paths are contained and which external bypasses remain unknown.
- [ ] Review the report against the Review Focus and run `git diff --check`.
- [ ] Commit the report and required attribution trailer.

## Integration gate

- [ ] Independent reviewer checks the combined result on the PR's own checked-out worktree, runs `synlynk pr check`, and verifies policy merge authority.
- [ ] Run all focused tests from Tasks 1 and 2 together and demonstrate with fake endpoints that neither CLI nor CI can publish. Report any environment-limited tests and unresolved publisher paths.
- [ ] Record completion and links on parent #5706; do not mark the release system complete. Phase 1 requires its own committed implementation plan covering exact authorization evidence, candidate/QA identity, durable recovery, one-ticket synchronization, and local Release Studio. The maintainer proposal, QA verification, and human GitHub approval must share one release issue; Vizor links to it for approval.
