<!-- generated - source of truth is state.db -->
---
decision_id: dec-257295f2
topic: "Approve pipeline flow control spec docs/superpowers/specs/2026-12-11-pipeline-flow-control-design.md: worktree prune fix, WIP limit, staleness rule, review fallback"
date: 2026-12-11
panel: [claude, codex, grok]
status: approved
---

## Topic
Approve pipeline flow control spec docs/superpowers/specs/2026-12-11-pipeline-flow-control-design.md: worktree prune fix, WIP limit, staleness rule, review fallback

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Recommendation: approve with amendments. Ship 3.1 first, then 3.4, and hold 3.2 and 3.3 until their gaps are closed.**

**3.1 Worktree lifecycle: approve.** This is the strongest section. It rests on a verified defect: the no-op test compares `HEAD` to `origin/main`, so review jobs based on a PR branch never match. Your check found 0 of 63 clean worktrees would be pruned. Pruning before blocking is the right fix. Removal rules are conservative: terminal job, clean tree, never delete a branch. One gap: "reachable from a remote ref" should be checked after a fresh `git fetch`. Otherwise a stale local view could keep worktrees that are safe to remove. The wrong direction (removing unpushed work) is already guarded.

**3.4 Review fallback: approve.** Checking that a review exists at the dispatch-time head OID is the right test, and it catches exit-0 jobs that post nothing. Capping retries at three, excluding harnesses that already failed, and not counting quota exhaustion as an attempt all hold up. Two amendments:
- Specify what happens if the PR head moves mid-retry. The attempt count should reset, and the review should be for the new head.
- Define the 7-day sweep exclusion so a human comment or push clears it early.

**3.2 WIP limit: approve in observe mode only.** The idea is sound, but the thresholds are guesses (15 and 30). Counting only role-App PRs also lets human-opened or Claude-session PRs bypass the limit. Failing open on a gh outage is correct, since a gh outage shouldn't halt all work. Because the audit event records every override, the escape hatch is acceptable. Soft deferral at 15 should not be enforced before the observe week produces data.

**3.3 Staleness: approve with a fix.** The phrase "no placed roadmap phase OR conflicts with main" is too loose. A PR whose goal has no roadmap placement may be waiting on a roadmap decision, not abandoned. Require inactivity plus conflict or supersession, and treat missing roadmap placement as a flag for review rather than a close trigger. The exemptions (approved head, `policy.json`, release, `parked`) and the 7-day notice are good. I'd keep this with MAINTAINER, as written. It's sweep hygiene, not planning.

**Open questions:**
1. Thresholds: start at 15 and 30 but log only. Tune after a week.
2. Staleness: 14 plus 7 days is fine. Shorten only if the backlog persists.
3. Fail-open on gh outage: yes.
4. MAINTAINER owns it.
5. `--override-wip` with an audit event: yes.

**Position:** Approve the spec, with the changes above (fetch before reachability check, head-move handling in 3.4, and tighter staleness criteria in 3.3). Implement in the order 3.1, 3.4, 3.2, 3.3, with every item starting in observe mode as section 5 already says.

### codex
[model=default; version=codex-cli 0.174.0]

The spec addresses a credible pipeline bottleneck, and its separation of worktree cleanup, WIP, staleness, and review fallback makes incremental delivery sensible. The worktree diagnosis is supported by the current `_cleanup_noop_worktree` comparison against `origin/main`. The proposed observe-first rollout and preservation of merge authority are also sound.

Two implementation claims need correction before approval. First, [`reap_merged_worktree`](/Users/nikhilsoman/dev/synlynk/worktrees/docs-pipeline-flow-control/synlynk/worktree_prune.py:176) currently deletes local and remote branches as well as worktrees. Reusing it as written contradicts the spec’s explicit promise never to delete branches. The design should specify a branch-preserving removal path, immutable recorded base SHAs, and a fresh safety check immediately before removal, including protection against a job becoming active or a tree becoming dirty.

Second, [`_review_job_for_pr`](/Users/nikhilsoman/dev/synlynk/worktrees/docs-pipeline-flow-control/synlynk/db.py:263) matches review author and timing; it does not check the review’s commit OID. The fallback must verify both attribution to the attempt and the dispatched head, distinguish an unavailable GitHub API from a confirmed missing review, and recheck the current head before retrying or escalating. Otherwise an unrelated review could satisfy the check, or an outage could trigger duplicate reviews.

The staleness rule needs an explicit activity clock that excludes the bot’s own notice, plus a conservative definition of supersession and handling for unknown roadmap or conflict state. For WIP, I support 15/30 as observe-mode starting points, fail-open with a visible warning, and an audited override; those choices should be revisited with measured throughput. The rollout also needs an accountable owner and objective evidence for promoting each control to enforcement.

**Position: request revision before approval.** I support the direction, 14 days plus seven days as initial observation thresholds, and MAINTAINER ownership of staleness, but the branch-deletion contradiction and review-verification gap are material safety issues. Nikhil’s sign-off remains required for the spec under the repository’s approval rule.

### grok
[model=default; version=grok 1.0.92 (b06756fd6256) [stable]]

I'll read the pipeline flow-control spec and the surrounding decision context, then give a clear recommendation.

I recommend approving this spec. The four controls match four observed failure modes, and the risky one, worktree removal, is tight enough to ship behind observe mode.

Section 3.1 is the strongest part. The defect is a wrong comparison: review and fix worktrees sit on the PR head, so `git diff --quiet origin/main HEAD` never treats them as no-ops. On 2026-12-11 that left 63 clean worktrees ineligible and dispatch hard-stopped at 150. Comparing `HEAD` to the recorded dispatch base, keeping `origin/main` as a second match, and removing a worktree only when the job is terminal and the tree is clean, fixes that without taking on branch deletion. Dirty trees, running jobs, protected worktrees, and unpushed fix commits stay. Prune-then-recount, plus a named `PREFLIGHT_BLOCKED` that does not consume a review attempt, is the right circuit-breaker shape.

Three constraints should be written in before implementation. If a job has no recorded base, keep the worktree. "Reachable from a remote ref" should mean the job's own push ref, or a merged or closed PR, so an unrelated remote cannot justify removal. Supersession (already on main) should run for any PR idle 14 days, including one that still has a roadmap phase and still merges cleanly. Otherwise the superseded PRs from this sweep can miss the rule. The roadmap-gap and conflict clauses can stay as additional stale triggers.

The WIP numbers fit the evidence. The sweep cleared about eight to twelve PRs a day, so soft 15 is about two days of review, and hard 30 blocks only new implement work. Review, fix, merge, and docs stay available, which is what lets section 3.4 retries run while the queue is hot. Fail-open on a GitHub outage is acceptable if a cached count younger than about 30 minutes is reused first. The worktree cap remains the hard backstop. Closing at 14 days plus 7 of grace is slow enough, and the exemption list (release, parked, held, keep-open, security, `policy.json`, version files, CI, and an approving review on the current head) is the right bias. Add an explicit `flow_control.*.mode` of `observe` or `enforce` so the rollout table is config, not prose.

I vote to approve. Ship 3.1, then 3.4, then 3.2 and 3.3. Fold the three safety constraints into the approved text. The open questions on exact thresholds can stay with Nikhil and do not block the design.

## Synthesis
Synthesis of the panel (claude, codex, grok):

**Where they agree**
- The direction is right, and all three would order the work 3.1 (worktree prune), then 3.4 (review fallback), then 3.2 (WIP limit), then 3.3 (staleness).
- Everything starts in observe mode. Thresholds of 15 soft and 30 hard are starting guesses to tune after a week of data.
- The WIP check fails open on a gh outage, with a visible warning. `--override-wip` is allowed and writes an audit event.
- MAINTAINER owns staleness. The 14 days plus 7 days of notice is acceptable as a starting point.

**Where they differ**
- **Codex wants revision before approval.** Claude and Grok approve with amendments. Codex's two points are verifiable defects in the spec's claims, not matters of taste:
  1. `reap_merged_worktree` (`synlynk/worktree_prune.py:176`) also deletes local and remote branches. Reusing it as written breaks the spec's promise never to delete branches. The spec needs a branch-preserving removal path.
  2. `_review_job_for_pr` (`synlynk/db.py:263`) matches review author and timing. It doesn't check the review's commit OID. The 3.4 check has to verify the dispatched head itself.
- I haven't re-read those two code paths myself. I'm relying on Codex's citations, which are specific and consistent with the spec's own premise. They should be confirmed when the amendments are written.

**Amendments to fold into the spec**

*3.1 Worktree lifecycle*
- Remove with a new branch-preserving path. Never call the branch-deleting reaper.
- Compare `HEAD` against the job's recorded base SHA, with `origin/main` as a second match. If a job has no recorded base, keep the worktree.
- Run `git fetch` first. Then check "reachable from a remote ref" against the job's own push ref, or a merged or closed PR, not any remote.
- Do a fresh safety recheck immediately before removal: job still terminal, tree still clean.

*3.4 Review fallback*
- Verify the review's commit OID equals the dispatched head, and that the review is attributable to this attempt.
- Distinguish a gh API outage from a confirmed missing review. An outage must not trigger a retry.
- If the PR head moves mid-retry, reset the attempt count and require a review at the new head.
- Keep the cap of three retries, exclude harnesses that already failed, and don't count quota exhaustion or `PREFLIGHT_BLOCKED` as an attempt.

*3.2 WIP limit*
- Reuse a cached count younger than about 30 minutes before failing open.
- Note that PRs not opened by role Apps bypass the count. Either count them or record this as a known gap.
- Add `flow_control.*.mode` as `observe` or `enforce` in config, so the rollout table is config rather than prose.

*3.3 Staleness*
- Use an explicit activity clock that excludes the bot's own notice. A human comment or push clears the 7-day countdown early.
- Treat a missing roadmap placement as a flag for review, not a close trigger.
- Close only when the PR is inactive and also conflicts or is superseded.
- Run the supersession check (already on main) on any PR idle 14 days, even one with a roadmap phase and a clean merge.
- Handle unknown roadmap or conflict state conservatively: don't close.
- Keep the exemptions: approved head, `policy.json`, release, `parked`, and the others listed.

*Rollout*
- Name an accountable owner, and define objective evidence for promoting each control from observe to enforce.

**Decision:** Approve the pipeline flow control spec conditionally. It is not approved as written. The amendments above must be folded into `docs/superpowers/specs/2026-12-11-pipeline-flow-control-design.md` first, and Codex's two code-level claims should be confirmed against the source while doing so. Once the amended spec is committed, Nikhil's sign-off makes it approved, and no plan or dispatch should start before that. Implementation order is 3.1, 3.4, 3.2, 3.3. Every control ships in observe mode, with MAINTAINER owning staleness, 15 and 30 as the initial WIP thresholds, and 14 plus 7 days as the initial staleness windows. Each control moves to enforce only after a week of observe-mode data supports it.

## Decision
**Decision:** Approve the pipeline flow control spec conditionally. It is not approved as written. The amendments above must be folded into `docs/superpowers/specs/2026-12-11-pipeline-flow-control-design.md` first, and Codex's two code-level claims should be confirmed against the source while doing so. Once the amended spec is committed, Nikhil's sign-off makes it approved, and no plan or dispatch should start before that. Implementation order is 3.1, 3.4, 3.2, 3.3. Every control ships in observe mode, with MAINTAINER owning staleness, 15 and 30 as the initial WIP thresholds, and 14 plus 7 days as the initial staleness windows. Each control moves to enforce only after a week of observe-mode data supports it.

## Addendum
Addendum (2026-12-12, spec review round 3): the 3.1 amendment above that treats reachability as 'the job's own push ref, or a merged or closed PR' is replaced. In the final spec a worktree is removable when its HEAD is reachable from the job's own push ref, or its PR is merged. A closed-but-unmerged PR is not sufficient on its own, so unpushed local commits are kept for archive review. The panel inputs and synthesis above are left unchanged as the historical record.
 Further addendum (2026-12-12, spec review round 4): (1) a merged PR is sufficient for worktree removal only when the exact local HEAD is included in the merged PR's source history; local-only follow-up commits keep the worktree. (2) The review retry cap is 3 attempts in total including the initial dispatch, i.e. at most two retries; the synthesis's 'three retries' wording is superseded.

> Signatures: see 2026-12-11-approve-pipeline-flow-control-spec-docs.json
