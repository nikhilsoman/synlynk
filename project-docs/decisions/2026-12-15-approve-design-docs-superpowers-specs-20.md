<!-- generated - source of truth is state.db -->
---
decision_id: dec-843e43ae
topic: "Approve design docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md: governed human-approval gate for release publication (exact-candidate approval comment bound to version+SHA+changelog digest, human approver allowlist, single-use, TTL, shared verifier for Python gate and CI approval-check, mode off|dry_run|enforce default off). Open items: 72h TTL; tpm may request-approval; CI fetch via API vs attestation."
date: 2026-12-15
panel: [claude, agy, codex]
status: approved
---

## Topic
Approve design docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md: governed human-approval gate for release publication (exact-candidate approval comment bound to version+SHA+changelog digest, human approver allowlist, single-use, TTL, shared verifier for Python gate and CI approval-check, mode off|dry_run|enforce default off). Open items: 72h TTL; tpm may request-approval; CI fetch via API vs attestation.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Recommendation: approve the design, with three open-item resolutions.** I assessed this from the design summary and didn't re-read the full spec.

**Why approve.** Release publication is irreversible and outward-facing, and the repo's own record shows agent-driven merges and releases can go wrong. The cases are PR #963's false "docs-only" claim and the Agy-owned v0.40.1 / v0.41.0 renumbering. Binding approval to version + SHA + changelog digest means a human approves exactly what ships, and any drift voids the approval. The human allowlist, single-use and TTL controls close replay and stale-approval gaps. A shared verifier for the Python gate and the CI check avoids two implementations that disagree. `off|dry_run|enforce` with default `off` matches the observe-then-enforce pattern already used for `require_linked_goal_mode`, so rollout is safe. That staging also covers the "invariants always hold" principle, because enforcement is structural rather than discretionary.

**Open items:**

1. **72h TTL: accept, but make it configurable.** 72h tolerates a weekend gap between approval and cut. The binding to SHA and digest already invalidates stale approvals when content changes, so TTL is only a secondary control. A policy key with a 72h default and a hard maximum (for example 168h) is enough.

2. **`tpm` may request approval: yes, request only.** Requesting is not approving. TPM or PM roles can post the candidate and ask for approval, but the allowlist must contain human logins only. The verifier must reject any approval comment whose author is a role App or bot, or whose login matches the requester. That follows the personal-token and same-identity rules already in the repo's policy.

3. **CI fetch via API vs attestation: API now, attestation later.** The API fetch of the PR or issue comment is simple and auditable. It also reuses the Python verifier, so there is no second trust root. Attestation is stronger against comment edits or deletion, but it adds signing infrastructure. If you take the API route:
   - Verify `author_association` and the allowlist.
   - Pin to the comment's immutable ID.
   - Re-check `updated_at` against `created_at` to catch edits after approval.
   - Fail closed on API errors.

   Record attestation as a follow-up issue.

**Conditions on approval:**
- `enforce` is gated on a clean `dry_run` streak, as with the other gates.
- Single-use consumption is atomic in `state.db`.
- Every approval and consumption emits an audit event.
- A GOVERNS goal and a parent issue exist before dispatch, per the PM-session linkage rule.

**Position:** Approve. Take the 72h TTL as a configurable default with a cap. Allow `tpm` to request only, with human-only approvers. Use API fetch with edit and ID checks now, and defer attestation.

### agy
[model=default; version=1.5.29]

**Analysis**

The design in [2026-12-15-governed-release-approval-gate-design.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/chore+release-approval-gate-spec/docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md) establishes a sound, fail-closed release gate. Binding approval to `sha256(version \n commit_sha \n changelog_digest)` prevents stale sign-offs across rebases or changelog edits, while requiring `author.type == User` against `release_authority.approvers` blocks agent or App self-approval. Sharing one verifier between `assert_release_publication_enabled()` and CI `approval-check`, defaulting `approval_gate_mode` to `off`, and staging rollout through a `dry_run` rehearsal before an owner-authored `enforce` change cleanly avoids premature unlock risk.

**Open Items**

1. **72h TTL:** Accept 72 hours. It spans weekends and timezone gaps without creating a long-lived standing approval, and any commit or changelog change immediately invalidates the digest.
2. **Allow `tpm` to run `request-approval`:** Accept. `request-approval` only opens or returns an idempotent `[RELEASE-APPROVAL]` ticket; it grants neither approval authority nor release-cutting authority. Allowing `tpm` removes an unnecessary handoff bottleneck.
3. **CI fetch via API vs. attestation:** Choose **CI fetch via GitHub API** (`GITHUB_TOKEN`). Consuming a publisher-uploaded attestation would trust the local publishing machine and require key management that is explicitly out of scope. Querying the GitHub API directly keeps CI as an independent verifier of human `User` identity and digest match. (While CI cannot access local `state.db` for single-use claims, Git tag and PyPI version uniqueness bound replay in CI.)

**Position**

I **approve** [2026-12-15-governed-release-approval-gate-design.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/chore+release-approval-gate-spec/docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md) for implementation, resolving the open items as: **72h default TTL**, **`tpm` permitted to run `request-approval`**, and **CI verification via direct GitHub API fetch** rather than uploaded attestations.

### codex
[model=default; version=codex-cli 0.174.0]

Binding human approval to the version, full commit SHA, and changelog digest gives the approver a specific publication decision. A shared verifier keeps the Python and CI rules aligned, and defaulting to `off` preserves the current publication hold while `dry_run` lets the owner rehearse the process. [Design spec](/Users/nikhilsoman/dev/synlynk/worktrees/chore+release-approval-gate-spec/docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md)

**Keep the 72-hour default.** It gives the team time to recover from a failed run while limiting how long approval remains valid. Start the clock at GitHub’s comment creation time, require a fresh comment after expiry, and specify that edits cannot renew approval. Let both `pm` and `tpm` request approval through their role App identities. Keep release-cut authority with `pm` and approval authority with the named humans on the allowlist.

**Have CI fetch approval directly from GitHub in v1.** A live read lets CI see a revocation posted after the publisher pushes the tag. Use narrowly scoped read permissions and fail closed if the API is unavailable or the record is ambiguous. A pre-uploaded attestation would need its own trust and revocation rules.

The remaining design gap is single use across the publisher and CI. The local `state.db` can coordinate callers that share it, but the spec gives CI no way to distinguish a legitimate resume from a completed publication being replayed. Require a durable claim visible to both, bind it to one publication attempt for the exact candidate, and define when that attempt can resume and when it is complete. Test concurrent claims, CI reruns after completion, and revocation between tag push and publication.

**I recommend conditional approval.** Adopt the 72-hour TTL, allow `tpm` to request approval, and use live GitHub API verification in CI. Resolve the shared claim and retry semantics in the spec before implementation planning, and keep enforcement off until the dry run and failure-path tests pass.

## Synthesis
Three advisors reviewed the design, and all three recommend approval. I resolved each open item and added conditions.

**Where they agreed**
- Binding approval to version, full commit SHA and changelog digest is right. A human approves exactly what ships, and any drift voids the approval.
- Approvers are human logins only. The verifier rejects approvals from role Apps or bots, and from the requester.
- The Python gate and the CI approval-check share one verifier. `approval_gate_mode` defaults to `off`, and `dry_run` comes before `enforce`.

**Open items**
1. **TTL:** keep 72h as the default. Make it a policy key with a hard cap of 168h. The clock starts at the approval comment's creation time. Edits never renew an approval, and a new comment is needed after expiry.
2. **`tpm` requesting approval:** allowed. `pm` and `tpm` may both run `request-approval` through their role App identities. Requesting grants no approval authority. Release-cut authority stays with `pm`, and approval authority stays with the human allowlist.
3. **CI fetch:** CI reads the approval live from the GitHub API in v1.
   - Live reads see a revocation posted after the tag push.
   - CI fails closed on API errors, ambiguous records, or a comment that was edited (`updated_at` differs from `created_at`).
   - CI pins to the comment's immutable ID and checks `author.type == User` against the allowlist.
   - CI uses narrowly scoped read permissions.
   - Attestation becomes a follow-up issue.

**Gap to close before the implementation plan (Codex's catch)**
The spec's single-use claim lives in the local `state.db`. CI can't see it, so CI can't tell a legitimate resume from a replay of a completed publication. The spec needs a durable claim that both the publisher and CI can see.
- The claim is bound to one publication attempt for the exact candidate.
- The spec must say when an attempt can resume and when it is complete.
- Claim consumption is atomic.
- Tests cover concurrent claims, CI reruns after completion, and revocation between tag push and publication.

Agy suggested that git tag and PyPI version uniqueness would bound replay in CI. I don't think that is enough. It stops a second publish, but it doesn't distinguish a resume from a replay.

**Further conditions**
- `enforce` requires a clean `dry_run` streak, and only the owner can switch it on.
- Every approval and consumption emits an audit event.
- A GOVERNS goal and a parent tracking issue exist before dispatch.

Decision: Approve the governed release approval gate design, conditional on amending the spec to define the shared single-use claim and resume semantics before the implementation plan is written. Adopt a 72h default TTL, configurable up to a 168h cap. Let `pm` and `tpm` request approval, with approval limited to human allowlisted logins. Have CI verify approvals through a live GitHub API fetch, with attestation deferred to a follow-up. Keep `approval_gate_mode` at `off` until `dry_run` and the failure-path tests pass.

## Decision
Decision: Approve the governed release approval gate design, conditional on amending the spec to define the shared single-use claim and resume semantics before the implementation plan is written. Adopt a 72h default TTL, configurable up to a 168h cap. Let `pm` and `tpm` request approval, with approval limited to human allowlisted logins. Have CI verify approvals through a live GitHub API fetch, with attestation deferred to a follow-up. Keep `approval_gate_mode` at `off` until `dry_run` and the failure-path tests pass.

> Signatures: see 2026-12-15-approve-design-docs-superpowers-specs-20.json
