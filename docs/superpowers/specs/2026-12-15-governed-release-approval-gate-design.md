# Governed release approval gate

Status: draft for owner review. Tracking: gh:#5895. Date: 2026-12-15.
Related: gh:#5706 (closed, never unlocked the stub), #5701, #5723, #5894, #5713, #5714.

## Intent

Release publication is held closed unconditionally. v0.41.0 is merged (`VERSION` 0.41.0, #5894) but has no tag and no GitHub Release. This design replaces the hardcoded hold with a governed gate: publication proceeds only for an exact candidate that a named human approved, and every other state fails closed. It is the sustainable path chosen on 2026-12-15 instead of a one-off manual tag.

## Verified baseline (origin/main, 2026-12-15)

Publication is held in two independent layers:

1. **Python stub.** `assert_release_publication_enabled()` in `synlynk/release_sop.py` always raises `ReleasePublicationBlocked`. Call sites: `release_publish.py` (`cmd_release`, the auto-publish branch), `release_sop.py` (three paths) and `tpm_sweep.py` (post-release path, which catches the exception).
2. **CI.** `.github/workflows/release-pypi.yml` and `release-vscode.yml` each begin with a `publication-hold` job that runs `exit 1`; every other job `needs` it. A pushed `v*` tag triggers the PyPI workflow, and PyPI publication cannot be undone. `tests/test_release_pypi_workflow.py` pins the hold.

Existing policy: `.synlynk/policy.json` `overrides.release_authority` has `can_cut_release: ["pm"]` and `requires_human_approval: true`. #5701's `cmd_release` already hard-fails auto-publish when `authority.requires_approval` is set; this gate is what satisfies that requirement.

Existing approval ticket (`approval_gate.raise_approval_ticket`) asks for a reply of `approve`. It is not bound to a version or commit and does not say who may approve, so it is not sufficient for a release.

## Decision

Approach A, chosen by the owner: **an exact-candidate approval record checked by one shared verifier**, called by both the Python gate and the CI hold. Rejected for now: GitHub Environment reviewers (CI only, does not cover local tag/release steps) and a signed approval artifact (later upgrade; needs key management).

## Design

### 1. Candidate manifest and digest

A release candidate is `(version, commit_sha, changelog_digest)`:

- `version`: `X.Y.Z` from `VERSION`.
- `commit_sha`: the full SHA the tag will point at (the commit on `main` that contains the release collateral).
- `changelog_digest`: sha256 of the `## [vX.Y.Z]` CHANGELOG section.

`manifest_digest = sha256(version \n commit_sha \n changelog_digest)`; the first 12 hex characters are the **short digest** shown to the human. Any change to the version, commit or release notes changes the digest and invalidates a prior approval.

### 2. Requesting approval

`synlynk release request-approval --version X.Y.Z` (role `pm` or `tpm`, a role App identity, never the personal token) opens a ticket titled `[RELEASE-APPROVAL] vX.Y.Z`. The body contains the manifest, the short digest, the README docs-check result, CI status of `commit_sha`, constituent PR count and the exact approve and revoke phrases. The command is idempotent: if an open ticket for the same digest exists it returns that ticket.

### 3. Approving

The approver posts, from their own GitHub session:

```
approve vX.Y.Z <short-digest>
```

and may later withdraw with `revoke vX.Y.Z <short-digest>`. No agent posts approvals.

### 4. Verifier

New module `synlynk/release_approval.py` exposes `verify_release_approval(version, commit_sha, *, now) -> ApprovalResult`. It returns approved only if all hold:

1. Gate mode is `enforce` (see 6); in `dry_run` it computes and reports the result but the caller still blocks.
2. A comment on the matching open or closed approval ticket matches `approve vX.Y.Z <short-digest>` and its short digest equals the digest recomputed from the local candidate.
3. The comment author's `type` is `User` (not `Bot`/App) and their login is in `release_authority.approvers`.
4. The approval is not expired (`release_authority.approval_ttl_hours`, default 72) and not revoked by a later `revoke` from an approver.
5. The approval is not already consumed by a different publication (see 5).
6. The candidate `commit_sha` is reachable from `origin/main` and the working tree matches it.

Any exception, network failure, missing ticket, ambiguity or malformed data returns not-approved. There is no code path that approves on error.

### 5. Single use and resume

State lives in `state.db` table `release_approvals` (`approval_comment_id` UNIQUE, `version`, `commit_sha`, `manifest_digest`, `claimed_at`, `completed_at`). The publisher claims the approval before pushing the tag. A claim for the same `(version, commit_sha)` may resume after a partial failure, which composes with the pending-marker rollback and resume from #5701. A claim for a different candidate is refused. After success `completed_at` is set; the approval cannot publish again.

### 6. Modes and the human-only switch

`release_authority.approval_gate_mode` takes `off`, `dry_run` or `enforce`; default `off`, which preserves today's behavior (publication blocked). There is no mode that allows publication without approval. Changing the mode is a policy edit authored and merged by the owner; agents must not flip it, and a test pins that `enforce` requires a non-empty `approvers` list. The setting is expressed as a task-type entry compatible with the task ownership registry foundation (per-task-type mode and `owner_role`) so it can be reassigned later without code changes.

### 7. Wiring

- Replace the body of `assert_release_publication_enabled()` with a call to the verifier when invoked with a candidate; keep the exception type so existing callers and `tpm_sweep`'s handler still work. Callers pass the candidate.
- CI: replace the `publication-hold` job with an `approval-check` job that runs `scripts/release_guard.py --require-approval ${GITHUB_REF_NAME}` using the read-only `GITHUB_TOKEN`. The guard additionally requires the tag to be annotated with the `synlynk-release:` marker (from #5701) and the tag commit to equal the approved `commit_sha`. Mode `off` or `dry_run` makes this job fail, so CI stays closed until enforce.
- Update `tests/test_release_pypi_workflow.py` to assert the new contract: every publishing job still `needs` the check, and the check fails closed without a valid approval.

### 8. Identity and security properties

- The approver is authenticated by GitHub itself (author login and `User` type); agents hold only `Bot` identities and cannot satisfy the check.
- The verifier is read-only against GitHub; it never uses the personal token.
- A digest mismatch, an edited changelog, a rebased commit or a different SHA all invalidate approval.
- Replay across candidates is blocked by single-use claims.

## Rollout (each step a small TDD PR; none changes behavior until the final human step)

1. Verifier, policy fields (`approvers`, `approval_ttl_hours`, `approval_gate_mode`), `release_approvals` migration, unit tests. Mode `off`.
2. `release request-approval` command and ticket template.
3. Wire the four Python call sites and the CI `approval-check`, with workflow tests. Mode still `off`.
4. Rehearsal: owner sets `dry_run`, a real approval comment is posted for v0.41.0, the verifier reports approved while publication remains blocked.
5. Owner sets `enforce` in a human-authored policy PR; then publish v0.41.0 through the normal flow (tag, `gh release create`, roadmap closeout), the first use of the gate.

## Acceptance criteria

- With mode `off` or `dry_run`, no publication path can complete (Python and CI), verified by tests.
- With `enforce`, publication succeeds only for a candidate with a valid, unexpired, unrevoked, unconsumed approval from a listed human; each failure condition has a test that fails if the check is removed (mutation-tested).
- Approval by a bot identity, a non-listed user, a wrong digest, a stale SHA, an expired or revoked approval, a consumed approval, and a GitHub outage are all refused.
- v0.41.0 is tagged and released through this gate with no manual bypass.

## Out of scope

Signed approvals, GitHub Environment reviewers, PyPI trusted-publisher configuration, changing who may approve beyond the `approvers` list, and rewriting the existing `[APPROVAL]` story-dispatch tickets.

## Open items for the DECIDE panel

- Default approval TTL (72 h proposed).
- Whether `request-approval` may be run by `tpm` as well as `pm`.
- Whether the CI check should fetch the approval via the API or consume a pre-uploaded attestation from the publishing machine.
