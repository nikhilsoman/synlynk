<!-- generated - source of truth is state.db -->
---
decision_id: dec-ee55cdec
topic: "Muse activation at par + interactive harness identity isolation (spec 2026-12-10, gh:#5821)"
date: 2026-12-10
panel: [claude, codex]
status: approved
---

## Topic
Muse activation at par + interactive harness identity isolation (spec 2026-12-10, gh:#5821)

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Position: approve with changes. Ship P1 (isolation) now and on its own. Treat the rest as staged work, not "at par."**

**What's strong.** The spec separates par in eligibility, identity and instrumentation, which is deliverable now, from par in measured quality, which isn't. Muse has n=14, q=4.57, and per gh:#2590 it spends roughly 5-10x Grok's tokens per task. Opening eligibility only through round-robin below the 5-sample floor, with per-job ($3) and ladder ($15) cost caps, is the right empirical posture. Putting the security item (P1) first also fits the standing "personal token off-limits" rule.

**Concerns.**

1. **Approach A for identity is the weakest link.** It relies on the model choosing the right row of a table in a shared `AGENTS.md`. The F1 probe showed Muse already ignores `MUSE.md`, so a "also load MUSE.md" pointer may be ignored too. Approach A is also a prompt-level fix to an identity-correctness problem. I'd make P0 (find a rules-file override) a hard gate before P2. If it finds nothing, take Approach B in a narrower form that avoids the tracked-file risk: a dispatch-time overlay that is injected into the job prompt but never written to a tracked path. The `SYNLYNK_HARNESS_NAME` header line is cheap and should ship regardless. Commit-trailer attribution can also be validated structurally with a commit-msg hook that checks the trailer against the harness env.

2. **Stage 1 bundles too much.** Opening implement, test, review and gh_write together, at q=4.57 with all 57 lifetime samples in role `dev`, is premature. Review is the riskiest duty because a bad APPROVE can pass a gate. I'd open review-only (C1/C2) first, with Muse's APPROVE not counting toward the merge gate until the ladder passes. This answers Open Question 2. Muse implement/test jobs can run in parallel as calibration, but they shouldn't get `gh_write` yet.

3. **Setting `CAP_GH_WRITE` true** for a harness whose sandbox allows writes outside scratch means the permission profile carries all the weight. Require stricter launch flags for dispatched jobs (Open Question 3: yes, do both).

4. **F4 (`pr_review_cycles` is 0.0 everywhere)** blocks C4. File that issue before P4 starts, not after.

**Answers.** OQ1: needs your numbers, and P3 is blocked on it. OQ4: the Codex/Grok split with Claude as reviewer is acceptable, but note that `cross_harness_review_required` means Claude can't review a Claude-implemented change.

**Recommendation:** Approve P1 immediately. Gate P2 on P0's result. Do P3 with review-only eligibility. Run the ladder only after F4 is filed and the isolation and identity probes pass.

### codex
[model=default; version=codex-cli 0.174.0]

The spec identifies two distinct prerequisites for Muse activation: correct harness identity and protection of the host GitHub login. It also draws the right distinction between **equal eligibility** and **equal measured performance**. The existing Muse samples do not support assuming parity in review quality or cost.

The isolation design needs a stronger proof before it can carry the security claim. Setting `GH_CONFIG_DIR` may prevent the default `gh` configuration from being read, but the acceptance test should also cover inherited `GH_TOKEN` and `GITHUB_TOKEN`, credential helpers and keyring behavior, and invocation of the real `gh` by absolute path. The implementation should explicitly define how the existing host-auth opt-in interacts with those controls. A permission profile should not be treated as a security boundary until enforcement against the observed permissive Muse sandbox is demonstrated.

The proposed shared `AGENTS.md` is a practical fallback, but identity selection depends on model compliance. Test both interactive and dispatched launches, including absent or incorrect `SYNLYNK_HARNESS_NAME`, and verify the resulting branch and commit attribution as well as the model’s answer. Investigating a native rules-file override first is sensible.

I would also resolve two calibration ambiguities before activation. Ten proposed jobs under a $15 ladder cap and $3 per-job cap may not all fit; define whether the ladder stops at the cap and what evidence suffices if it does. Specify how review-only or staged eligibility is enforced in routing, rather than relying on a documented intention after broad capability flags are enabled. The missing review-cycle metric also limits comparisons.

**My position: conditionally support the direction, but do not approve the spec for implementation yet.** Strengthen the isolation and routing acceptance criteria, resolve Muse billing and pricing, and begin with identity, isolation, and a bounded review-only calibration. Expand duties after independently verified results and enforceable controls justify it.

## Synthesis
**Where the panel agrees**
- Separate par in eligibility, identity and instrumentation, which is deliverable now, from par in measured quality, which isn't. Muse has n=14 and q=4.57, and per gh:#2590 it spends far more tokens per task than Grok.
- Isolation (P1) comes first. It is the security item, and it follows the standing rule that the personal GitHub token is off-limits to every agent.
- Approach A for identity (a shared `AGENTS.md` table) depends on the model complying, and F1 showed Muse already ignores `MUSE.md`. A native rules-file override (P0) must be tried first. If it fails, use a dispatch-time overlay injected into the job prompt and never written to a tracked path. The `SYNLYNK_HARNESS_NAME` header ships either way.
- Stage 1 shouldn't open implement, test, review and gh_write together. Review comes first and in a limited form. A Muse APPROVE shouldn't count toward the merge gate until the ladder passes. Muse shouldn't get `gh_write` yet.
- The missing `pr_review_cycles` metric (F4) must be filed before P4.

**Where they differ**
Claude would approve P1 immediately. Codex wouldn't approve the spec for implementation until the acceptance criteria are stronger. These are compatible. The gap is in the P1 acceptance tests, so the spec needs an amendment and then P1 can go ahead.

**Amendments the spec needs**
1. P1 acceptance must cover inherited `GH_TOKEN` and `GITHUB_TOKEN`, credential helpers and keyring, and calling the real `gh` by absolute path. It must also define how the `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` opt-in interacts with these controls. The permission profile only counts as a boundary once it is shown to hold against Muse's observed permissive sandbox.
2. P2 is gated on P0's result. Identity tests must cover both interactive and dispatched launches, a missing or wrong `SYNLYNK_HARNESS_NAME`, and the resulting branch names and commit trailers. A commit-msg hook can check the trailer against the harness env.
3. Staged eligibility must be enforced in routing code, for example a per-task-type allowlist for Muse. A documented intention isn't enough.
4. The ladder must say what happens when the $15 cap is hit before 10 jobs at $3 each. It should stop at the cap and define what evidence is enough to decide.
5. Open Question 1 (Muse billing and pricing) needs your numbers, and P3 is blocked until you provide them. Open Question 3: dispatched Muse jobs get stricter launch flags and the isolation profile. Open Question 4: the Codex/Grok implementer and Claude reviewer split is fine, but under `cross_harness_review_required` Claude can't review a Claude-implemented change.
6. File the F4 issue now.

Decision: Approve the direction and approve P1 (host-token isolation) for implementation as soon as the spec is amended with the stronger acceptance tests above. Hold P2 until P0 shows whether a native rules-file override exists, and fall back to a prompt-injected overlay rather than a shared tracked `AGENTS.md`. Open Muse eligibility for review only, enforced in routing and with its APPROVE not counting toward the merge gate, and keep `gh_write` off. Don't open implement or test duties beyond calibration jobs. Run the ladder only after P1 and the identity probes pass, F4 is filed, and you've supplied the Muse billing numbers, and have it stop at the $15 cap.

## Decision
Decision: Approve the direction and approve P1 (host-token isolation) for implementation as soon as the spec is amended with the stronger acceptance tests above. Hold P2 until P0 shows whether a native rules-file override exists, and fall back to a prompt-injected overlay rather than a shared tracked `AGENTS.md`. Open Muse eligibility for review only, enforced in routing and with its APPROVE not counting toward the merge gate, and keep `gh_write` off. Don't open implement or test duties beyond calibration jobs. Run the ladder only after P1 and the identity probes pass, F4 is filed, and you've supplied the Muse billing numbers, and have it stop at the $15 cap.

> Signatures: see 2026-12-10-muse-activation-at-par-interactive-harne.json
