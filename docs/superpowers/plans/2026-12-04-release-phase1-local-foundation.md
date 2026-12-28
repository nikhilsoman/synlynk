---
status: implemented
---

# Release Phase 1 Local Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or the repository's approved dispatch/review workflow. Steps use checkbox syntax.

**Goal:** Let a user inspect an immutable local stable-candidate draft in Vizor without implying that verification, a GitHub release issue, human approval, or publication exists.

**Architecture:** An explicitly invoked read-only snapshot operation resolves a local Git commit and tree, returning a canonical draft record. A separate Release Studio projection displays that record and its unverified, blocked states. This is a foundation for the Maintainer wake and single GitHub issue, not a release proposal, durable approval ledger, or publication coordinator; all Phase 0 publication holds stay in place. A later committed plan must specify trust, persistence, issue synchronization, independent QA, human authentication, and durable recovery before enabling real release actions.

**Tech Stack:** Python 3.10+, Git 2.24+ (`rev-parse --end-of-options`), pytest, existing Vizor server and HTML generation. Bound each Git subprocess to 15 seconds.

**Spec:** `docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md`; parent #5706; positioning baseline `docs/strategy/2026-12-03-product-positioning-brainstorm.md`.

## Global Constraints

- No tag, branch, GitHub issue, release, package, remote call, or publication; no replacement or bypass of the Phase 0 holds.
- Work-start `release_proposal` tickets are not release-cut proposals; do not reuse their approval state.
- Local draft creation is explicit and read-only; do not automatically create drafts or change goals, stories or roadmaps in Maintainer/TPM wake cycles.
- No claim of independent QA or authenticated human approval from an agent report, role name, issue status or browser action.
- Release Studio is a projection; the eventual human approval action links to the one release issue on GitHub and does not approve within Vizor.
- Candidate tree identity does not change when the integration branch advances; a new candidate has a new identity.
- GitHub URL output must validate scheme, hostname, repository and issue number; untrusted values must be escaped in HTML and never produce script or arbitrary links.
- Capture each task on a feature branch with the executing harness's trailer and obtain independent QA review; do not merge to a protected branch directly.

## Review Focus

- An invalid ref, unborn repository, non-commit object or Git failure returns a clear blocked state; it must not silently use HEAD or a different ref.
- A dirty working tree does not alter the candidate tree or accidentally include uncommitted files; the projection states this explicitly.
- Missing, malformed, inaccessible or stale local data and issue links show unknown or blocked, never verified or approved.
- A malicious title, ref or issue URL cannot inject HTML or navigate outside the expected GitHub repository.
- Simultaneous development and new commits do not mutate an already resolved candidate; no candidate draft authorizes a release.

## Task 1: Local immutable candidate snapshot

**Files:** Create `synlynk/release_candidate.py`; create `tests/test_release_candidate.py`.

**Interface:** `snapshot_candidate(repo_root: str, ref: str, version: str) -> dict`. Invoke Git with an argument vector and `cwd=repo_root`, resolving `ref^{commit}` and its tree with `git rev-parse --verify`; validate nonempty ref/version and full 40- or 64-hex OIDs. Return schema version 1, explicit stable track, exact commit/tree, requested version, `source_ref` as display-only, `candidate_id` = SHA-256 of canonical UTF-8 JSON (`sort_keys=True`, compact separators) of `{schema_version, track, version, commit, tree}`, plus `verification`, `human_approval`, `publication` all `not_available`. Include `working_tree` as `clean`, `dirty`, or `unknown`, excluded from identity; obtain it via bounded argv-only `git status --porcelain`, returning `unknown` on error or timeout. It is an observation at read time, not part of the candidate. The returned draft is data, not a durable receipt. Raise `ValueError` for invalid input and a typed candidate error for Git/repository failures. Do not accept an issue URL or attach approval state to this function.

- [ ] Write tests using temporary Git repositories: same commit/tree/version gives same identity; changing version or tree changes identity; advancing the branch or adding dirty/untracked files leaves a previously returned draft unchanged; no subprocess mutates Git. Test clean, dirty and status-check failure (`unknown`) without changing candidate identity; missing ref, unborn repo, tree/blob refs and malformed input.
- [ ] Run `pytest -q tests/test_release_candidate.py` and verify failures are due to the absent implementation.
- [ ] Implement only the interface and validation above. Use bounded Git invocations with no shell; protect option-like refs by placing them in a safe revision expression and using Git's supported end-of-options behavior.
- [ ] Run the new tests and `pytest -q tests/test_release_sop.py tests/test_release.py`; verify holds still reject real publication.
- [ ] Commit with conventional message and required harness attribution. Open a PR referencing #5706.

## Task 2: Read-only local Release Studio

**Dependency:** Task 1 merged or explicitly stacked and reviewed; consume `snapshot_candidate`, never duplicate identity logic.

**Files:** Create `synlynk/viz/release_studio.py`; modify the existing Vizor route/navigation modules identified by inspecting `synlynk/viz/server.py`, `synlynk/viz/nav.py`, and the workspace route registry; create `tests/test_viz_release_studio.py` and extend the applicable route/navigation tests.

**Interface:** A local-only read endpoint accepts explicitly supplied `ref` and `version`, invokes `snapshot_candidate` for the resolved workspace, and returns the draft or a structured blocked error. Derive `repo_root` solely from server-side workspace resolution; reject any request-supplied repository path or workspace identity override rather than ignoring it. The HTML view displays version, track, commit, tree, candidate ID, clean/dirty/unknown working-tree observation and caveat, verification unavailable, human approval unavailable, publication blocked, and a placeholder explaining that the eventual GitHub issue has not been created. No `POST`, approval, issue creation, publication, or cross-workspace fallback. Invalid refs and inaccessible repositories must not render a success state.

- [ ] Write failing service and route tests for valid draft, bad ref/version, unborn Git repo, dirty and unknown working-tree states, unavailable workspace, cross-workspace isolation, rejected client-supplied repository/workspace overrides, HTML escaping, and no write or approval endpoints. Confirm the route returns blocked, not an empty success, for errors.
- [ ] Implement the view and GET endpoint using the existing workspace resolution and navigation patterns. Client-side dynamic text must use text nodes or equivalent escaping; no arbitrary links from input. Do not fetch remote GitHub issue data in this task.
- [ ] Run `pytest -q tests/test_viz_release_studio.py tests/test_viz_roadmap_studio.py tests/test_viz_roadmap_studio_routes.py tests/test_viz_nav_roadmap_studio.py tests/test_release_candidate.py` and relevant existing server route tests.
- [ ] Commit, open a PR and request independent QA review. Demonstrate local display with a temporary repository, not a live release.

## Integration and follow-on

- [ ] QA verifies Task 1 and Task 2 together, ordinary Maintainer/TPM wakes continue, and all publication holds remain effective. Report local draft limitations clearly.
- [ ] Update parent #5706 with task/PR links, verification, and remaining work. Do not close the parent or mark Phase 1 complete.
- [ ] Before implementing a real issue-backed proposal or publisher, commit the detailed authentication/evidence design required by the approved spec: trusted build-once handoff, independent verifier control and revocation, exact human approver and expiry, GitHub evidence validation, idempotent issue creation/recovery, CI enforcement and target reconciliation. The stable soak and any preview automation remain explicit human decisions; no defaults here imply approval.
