<!-- generated - source of truth is state.db -->
---
decision_id: dec-4808dafb
topic: "Should v1.0.0 General availability proceed as scoped, and what are the GA exit criteria?"
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Should v1.0.0 General availability proceed as scoped, and what are the GA exit criteria?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed conditionally. Don't commit to a GA date until the exit criteria below are met.**

I haven't seen the v1.0.0 scope doc itself. This analysis rests on the open-risk record in project memory, so check it against the scope.

**What argues for caution**

1. **Correctness of the completion signal.** We've had repeated false-positive and false-negative job statuses (#1377, #1429, #1825) and a circuit breaker that killed jobs that had already succeeded (#5349, #5352). A 1.0 label promises that "done" means done.
2. **Cost is uncapped.** One genuine job cost $133 for 44M tokens (#1937). The earlier cost-inflation issues were closed without a hard cap. A paid or team GA without an enforced per-job and per-day cap is a liability.
3. **State integrity.** Canonical `state.db` is still fragmented across thousands of shards (#1831 and #1926), and the aggregate capability and cost data that routing depends on can't yet be queried reliably.
4. **Governance gaps.** `cross_harness_review_required` and `require_linked_goal_mode` run in `observe` mode. There's no solo-harness carve-out (#5355) and no audit event for host-auth fallback (#1992). Autonomy stays supervised (#6000). Parts of the contributor-lanes strategy (D1–D4) haven't had owner approval.
5. **Test reliability.** A known flaky test fails on main itself.

**Proposed GA exit criteria (all measurable)**

- **Gates:** both enforcement toggles run in `enforce` for at least 30 consecutive days with zero bypasses. Every host-auth use is audit-logged.
- **Cost:** a hard per-job and per-day cap is enforced, with a breach test. Zero uncaptured-cost PRs across the last 50 merges.
- **Status integrity:** zero false-completion incidents across the last 100 dispatched jobs, checked against `gh pr view`.
- **State:** `state.db` is consolidated and `synlynk capability report` ships (#1993).
- **CI:** the suite is green on main for 14 days with no known flakes. The upgrade and install path is tested from the previous release.
- **Docs and process:** the README passes `synlynk release --check-docs`, and the owner has signed off on D1–D4.
- **Support:** there are no open Sev1 issues, and every Sev1 RCA has shipped its action items.

**Scope advice:** if any criterion slips, cut scope by moving the feature to post-1.0 and keep the quality bar. Don't relax the bar to hold the scope. GA should mean "supervised autonomy, safe by default," not full autonomy.

**Recommendation:** proceed, but only as a gated release. Cut v1.0.0 when the criteria above are all met, and not on a calendar date.

### agy
[model=default; version=1.6.3]

**Analysis**

Proceeding to v1.0.0 General Availability (GA) as currently scoped hinges on a fundamental distinction between *feature completeness* and *operational readiness*. A v1.0.0 tag is a contract with users: it signals stability of public interfaces, predictable upgrade paths, and reliable failure modes. Shipping an ambitious scope with known edge-case instability erodes trust faster than deferring non-critical items to v1.1.0.

Conversely, indefinite scope creep carries its own cost. Holding GA open for speculative improvements or nice-to-have integrations delays real-world feedback and prolongs maintenance overhead across pre-release branches. The right balance is to lock the core scope now, ruthlessly defer any incomplete or unverified secondary features, and evaluate GA readiness against objective, measurable exit criteria rather than calendar dates or subjective confidence.

**Recommended GA Exit Criteria**

1. **Stability & Quality:** Zero open Severity-0/Severity-1 (blocker/critical) bugs; clean pass on the full automated test suite and regression benchmarks with no flaky core paths.
2. **Contract Stability:** Public CLI commands, APIs, schemas, and configuration formats frozen with documented deprecation and backward-compatibility guarantees for the 1.x line.
3. **Operational Readiness:** Verified clean-install and upgrade/rollback paths, reproducible release artifacts, working telemetry/logging, and clear error messaging for common failure modes.
4. **Documentation & Governance:** Up-to-date quickstart, migration guide, and changelog; completed non-author review and security/permission audit; named on-call or triage ownership for post-launch issues.
5. **Soak Verification:** At least one release candidate (RC) run through realistic end-to-end workloads without unmitigated regressions or unhandled crashes.

**Position**

**Proceed with v1.0.0 GA as scoped conditionally—do not expand scope, and do not ship until every exit criterion above is objectively met.** Lock the feature set immediately, move any unfinished or non-essential work to v1.1.0, and promote the current release candidate to GA only after stability, contract freeze, upgrade verification, documentation, and soak checks are all green.

### codex
[model=default; version=codex-cli 0.179.0]

Keep v1.0.0 focused on Core + Personal. The public promise should be that a developer can install Synlynk, complete a real task on a supported harness, and hand off a receipt another person can verify. Existing users should be able to upgrade without losing state. The December 19 release sequence retains three GA gates and is still marked as a proposal. I would make those gates auditable and keep Fly burst execution and the public Capability Index in scope with explicit, evidence-backed support claims. [Release sequence revision](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/strategy/2026-12-19-release-sequence-revision.md)

I would require the following evidence at the release decision.

- **Five consecutive clean releases.** Each has recorded approval, passing release checks, and a smoke test against the published artifact. A release that requires rollback or an emergency corrective release resets the count.
- **Two other repositories operating at L1.** Each demonstrates a real delivery cycle under the documented L1 controls, with an independent reviewer able to trace the outcome and any operator intervention.
- **All supported public-preview configurations pass.** Test the candidate artifact across the declared OS, Python, and harness matrix. Verify an unaided first task, a receipt showing the actual harness, outcome, and cost provenance, and a lossless upgrade from supported populated workspaces. Exercise recovery from an interrupted upgrade. Require zero unresolved data-loss or incorrect-harness defects and publish the tested configurations, upgrade instructions, and support path. [Product and architecture review](/Users/nikhilsoman/dev/synlynk/worktrees/chore+arc-decisions/docs/reviews/2026-11-21-product-and-architecture-review.md)

**My position is to proceed with the scoped GA work and hold publication until all three gates have documented evidence and the release owner signs off.** The repository documents establish the proposed criteria. They do not establish that the criteria have been met.

## Synthesis
## Synthesis

All three panelists land on the same position: proceed with the scoped work, but gate publication on evidence rather than a date. They disagree on which evidence to require and how much scope to commit to.

**Where they agree**
- GA is a contract, so "done" must mean done.
- Scope is locked now. Anything unverified moves to post-1.0 and the quality bar stays where it is.
- Exit criteria must be measurable and checked against the artifact. A passing doc or a green status label doesn't count.
- The owner signs off, and the criteria are documented, not yet met.

**Where they differ**
- **Claude** focuses on internal integrity: completion-signal correctness, cost caps, `state.db` consolidation, enforcing the governance gates, and flaky tests. Its caveat is that it hasn't seen the v1.0.0 scope doc.
- **Codex** is grounded in the 2026-12-19 release-sequence doc. It focuses on external proof: five consecutive clean releases, two other repos operating at L1, and a tested OS/Python/harness matrix with lossless upgrade.
- **Agy** is generic but adds two points the others lack: freezing the public contract for the 1.x line and a release-candidate soak.

I resolved these by taking Codex's scope and gates as the spine, since they trace to the repo's own docs. Claude's integrity criteria go in as release blockers, because they're the failure modes this project has actually hit. Agy's contract freeze and RC soak go in as well.

**Scope:** Core + Personal. Fly burst execution and the public Capability Index stay in scope only if each has an evidence-backed support claim. Otherwise they move to 1.1. GA means supervised autonomy, safe by default (#6000), not full autonomy.

**Exit criteria (all required)**
1. **Release track record:** five consecutive clean releases, each with recorded approval, passing `synlynk release --check-docs`, and a smoke test on the published artifact. A rollback or emergency fix resets the count.
2. **External proof:** two other repos complete a real delivery cycle at L1, and an independent reviewer can trace each one.
3. **Supported matrix:** the declared OS, Python and harness matrix passes on the candidate artifact. That covers an unaided first task, a receipt with the true harness, outcome and cost provenance, a lossless upgrade from populated workspaces, and recovery from an interrupted upgrade. There must be zero open data-loss or wrong-harness defects. At least one RC soaks on realistic workloads.
4. **Completion integrity:** zero false-completion incidents across the last 100 dispatched jobs, verified against `gh pr view`, not job status.
5. **Cost control:** a hard per-job and per-day cap is enforced with a breach test, and the last 50 merges have zero uncaptured-cost PRs.
6. **Governance:** `cross_harness_review_required` and `require_linked_goal_mode` run in `enforce` for 30 days with no bypasses. Host-auth fallback is audit-logged (#1992), and the solo-harness carve-out is resolved (#5355).
7. **State and CI:** `state.db` is consolidated (#1926) and `synlynk capability report` ships (#1993). Main is green for 14 days with no known flakes.
8. **Contract and docs:** the public CLI, schema and config are frozen with a documented 1.x deprecation policy. The README, migration guide and changelog are current.
9. **Support:** no open Sev1 issues, every Sev1 RCA action item has shipped, and someone owns triage.
10. **Sign-off:** the owner has explicitly approved the release sequence (still a proposal) and the contributor-lanes decisions D1–D4.

**Risks to check before adopting this**
- Criteria 1 and 6 take calendar time to satisfy: five releases and 30 days of `enforce`. They could push GA out by weeks, which is the intended effect of gating on evidence.
- Claude's panel input was built from the memory record, not the scope doc. Check the scope list against criteria 3 and 7 before treating them as complete.

Decision: Proceed with v1.0.0 GA as a gated release, scoped to Core + Personal. Don't set a calendar date. Lock scope now and defer anything lacking evidence-backed support claims to v1.1. Publish only when all ten exit criteria above are met with documented evidence and the owner signs off, including approval of the release sequence and D1–D4. If a criterion slips, cut scope and don't lower the bar.

## Decision
Decision: Proceed with v1.0.0 GA as a gated release, scoped to Core + Personal. Don't set a calendar date. Lock scope now and defer anything lacking evidence-backed support claims to v1.1. Publish only when all ten exit criteria above are met with documented evidence and the owner signs off, including approval of the release sequence and D1–D4. If a criterion slips, cut scope and don't lower the bar.

> Signatures: see 2026-12-24-should-v1-0-0-general-availability-proce.json
