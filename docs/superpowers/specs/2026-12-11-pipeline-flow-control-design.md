# Pipeline Flow Control: Worktree Lifecycle, WIP Limit, Staleness, Review Fallback

**Date:** 2026-12-11
**Status:** Amended after the DECIDE panel (`dec` record in `project-docs/decisions/2026-12-11-approve-pipeline-flow-control-spec-docs.md`; claude and grok approve with amendments, codex requested revision). Approved by Nikhil on 2026-12-11 as written, with the instruction to keep every threshold adjustable as the situation evolves.
**Scope:** Four changes that keep the dispatch-to-merge pipeline from clogging. Merge authority, the cross-harness review rule and `policy.json` are not touched.

## 1. Problem

Between 2026-12-06 and 2026-12-11 a PR sweep merged 35 and closed 28 PRs from a backlog of 84 that had built up over weeks. Four failure modes, each seen directly in that sweep, kept the work slow:

| # | Observed | Evidence |
|---|---|---|
| 1 | Dispatch hard-stops at 150 worktrees and nothing removes finished ones | Blocked on 2026-12-09 and again on 2026-12-11. 59 clean worktrees removed by hand each time |
| 2 | PRs are opened faster than they are reviewed | 84 open on 2026-12-06. Many generated against a legacy roadmap label (v0.25.x, v0.28.x) and stale before anyone looked |
| 3 | PRs sit open with no owner and no decision | 14 of 84 were archive-only on triage. 5 more were found already superseded on main |
| 4 | A review job exits 0 and posts no review | #5677 and #5679: Claude `FAILED_NOOP_DENIED`, Grok `PENDING_VERIFICATION`, twice each. #5818: Codex exit 0, nothing posted |

### 1.1 Root cause of failure 1 (verified)

`_cleanup_noop_worktree` in `synlynk/jobs.py` removes a clean worktree only if `git diff --quiet origin/main HEAD` shows no difference. Review and fix jobs are based on the PR's own branch, not on main. Their `HEAD` equals the PR head, which differs from main, so the cleanup never fires for them.

Checked on 2026-12-11 against `worktrees/job-8fdb0829`: `HEAD` and the PR head are both `987e22ce`, the tree is clean, and the diff against main exits 1. Across all 63 clean job worktrees at that time, the existing cleanup would have removed 0. The pile-up is a defect in that comparison, not an absence of cleanup.

## 2. Goals and non-goals

**Goals**
- Worktree count stays below the limit with no manual intervention.
- Open dispatch-generated PRs stay at a level review can clear within about two days.
- A PR with no owner and no activity gets a decision instead of aging.
- A review that did not post is retried on another eligible harness, and the failure is recorded.

**Non-goals**
- No change to `merge_authority`, `check-merge`, `pr check`, or the cross-harness+model rule.
- No automatic deletion of branches. Branch removal stays under the Worktree Hygiene Protocol.
- No dollar caps (superseded decision, 2026-12-06). Only the existing per-job circuit breaker applies.
- No change to `.synlynk/policy.json`. New settings live in `.synlynk/workspace.json` (decided 2026-12-13; see the amendment note at the end of this spec).

## 3. Design

### 3.1 Worktree lifecycle

**Fix the comparison.** A job's worktree is a no-op when it is clean and `HEAD` equals the job's recorded base commit (the `base` shown at dispatch, for example `origin/dispatch/codex/job-4d5e57fd @ 987e22ce`). Comparing to `origin/main` stays as a second accepted condition for main-based jobs. A job with no recorded base keeps its worktree. The base SHA is recorded at dispatch and treated as immutable.

**Removal rules, by terminal job outcome.** A worktree is removed only if the job is terminal and the tree is clean.

| Job type | Remove when |
|---|---|
| Review | clean and `HEAD` equals base, in every terminal status including failed and no-op |
| Fix / implement | clean, and either (a) `HEAD` is reachable from the job's own push ref (after a `git fetch`), or (b) its PR is merged **and** the exact local `HEAD` is included in the merged PR's source history (local `HEAD` is an ancestor of, or equal to, the PR's final head: `git merge-base --is-ancestor HEAD <pr-final-head>` succeeds; a local descendant of that head fails the check and the worktree is kept). A merged flag alone is not enough: commits made after the last pushed head are not covered and keep the worktree. A closed-but-unmerged PR is not sufficient, and neither is a merged PR with local-only follow-up commits: it still needs (a), so unpushed local commits are kept for archive review. An unrelated remote ref does not count |
| Any | never while the job is running, never if dirty, never a worktree that `_is_protected_entry` in `synlynk/worktree_hygiene.py` protects (protected branch names, the vscode-extension-design path, an active lease) |

Removal never deletes the branch. A fix job whose commits are unpushed keeps its worktree. Immediately before removing, the job is re-read as still terminal and the tree re-checked as clean, so a job that restarted or a tree that became dirty is skipped.

**New branch-preserving removal path.** `worktree_prune.reap_merged_worktree` cannot be reused for this: it runs `git branch -D` and `git push origin --delete` (verified at `synlynk/worktree_prune.py`). 3.1 adds a separate function whose only destructive step is `git worktree remove`. Before removing, it does what `_cleanup_noop_worktree` does today: copy the job log and exit receipt out of the worktree (they can be ignored files inside a clean tree), update the ledger's log path, and keep the worktree if that preservation fails. The reaper keeps its current behaviour for merged branches. The existing `_cleanup_noop_worktree` is reused for its corrected comparison and its log-preservation step: the flow-control path drops its trailing `git branch -d` step, and the result of a branch delete is never the success signal (on an unmerged PR branch `-d` would fail after the worktree is already gone).

**Prune before block.** `check_dispatch_worktree_circuit_breaker` in `synlynk/dispatch_circuit_breaker.py` currently returns `allowed: false` once `worktree_count >= max_worktrees`. Change it to run the safe-set prune above first, recount, and block only if the count is still at or over the limit. The prune uses the corrected no-op test and the new branch-preserving removal path above, never `reap_merged_worktree`. The block message states how many were pruned and why the rest are retained. **Mode rule:** this prune-and-recount applies only when `flow_control.worktrees.mode` is `enforce`. In `observe` mode the breaker behaves exactly as today: it blocks on the actual `worktree_count`, and the would-prune candidates and projected recount are only logged. So at the limit, observe mode blocks and enforce mode may dispatch.

**Named failure.** A preflight block surfaces as `PREFLIGHT_BLOCKED` with its reason in `synlynk jobs`, so a batch caller cannot mistake it for a completed job. It does not count as an attempt in 3.4.

**Settings:** `flow_control.worktrees.max` (default 150, unchanged) and `flow_control.worktrees.prune_on_preflight` (default true after rollout).

### 3.2 WIP limit

**Counted set.** Open, non-draft PRs created by the synlynk role Apps (dispatch output), excluding those labelled `parked`, `held`, `release` or `keep-open`.

**Thresholds (initial, to be tuned).** `soft = 15`, `hard = 30`. The sweep merged and closed about 63 PRs in roughly 5 days, near 10 to 12 per day at peak and about 8 per day on average, so 15 is roughly two days of review capacity.

| Level | Behaviour |
|---|---|
| Below soft | Normal |
| At or over soft | Sweep and wake defer new implement dispatches. Stories stay ready, and the sweep puts review and merge ahead of new work |
| At or over hard | Preflight refuses new implement dispatches with the count and threshold. Review, fix, merge and docs-only dispatches are always allowed |

An operator can override with `--override-wip "<reason>"`. Each use writes an audit event, the same way the host-auth fallback does (gh:#1992).

**Count source.** GitHub, cached for 5 minutes. If GitHub is unreachable the check reuses a cached count younger than 30 minutes, and otherwise fails open with a visible warning, because a gh outage must not stop all work. PRs not opened by a role App are not counted. That is a known gap, recorded rather than fixed here. The worktree limit stays as the hard backstop.

### 3.3 Staleness rule

Owned by the MAINTAINER sweep. **Activity clock.** Last human or non-notice event: a commit, a review, or a comment that is not the bot's own stale notice. A human comment or push during the grace period clears the countdown early.

A PR is **stale** when the clock is 14 days old **and** it conflicts with main or is superseded. A missing roadmap placement flags the PR for review but does not by itself justify closing. If roadmap or conflict state cannot be determined, the PR is not closed.

1. **Supersession check first, on every PR idle 14 days,** including one with a roadmap phase and a clean merge. If the change is already on main under another name, it skips the 7-day notice and is closed as superseded, naming the landing commit (the pattern used this week). Supersession bypasses only the grace period. Every other guard still applies before any close: the item's `flow_control` mode (in `observe` it logs and comments only, never closes), the never-auto-closed list below including a current-head approval, and the unknown-state rule (if supersession or roadmap state cannot be determined, do not close).
2. **First pass:** label `stale` and comment with a 7-day notice stating what would resolve it.
3. **Second pass**, 7 days later with still no activity: close with a comment naming the reason. The branch is kept.

**Never auto-closed:** release PRs, anything labelled `parked`, `held`, `keep-open` or `security`, anything touching `policy.json`, version files or CI, and any PR with an approving review on its current head. Closing uses the `pm` role identity.

**Settings:** `flow_control.stale.days` (14), `flow_control.stale.grace_days` (7).

### 3.4 Review fallback

**Verify the effect.** After a review job reaches a terminal status, check that a review exists on the PR with `commit.oid` equal to the head at dispatch and that the review is attributable to this attempt: reviewer identity matches and `started_at <= submittedAt <= completed_at`. If the job has no `completed_at` (for example it was killed), the upper bound is the start of the next attempt on this PR, or now if there is none. This keeps the upper bound `_review_job_for_pr` already applies, so a later review by the same App is not credited to an earlier failed attempt. `_review_job_for_pr` in `synlynk/db.py` checks author and timing only and does not check `commit.oid`, so 3.4 adds the head check there or beside it. If a review is confirmed missing the job's outcome is `review_not_posted`, whatever its exit code. A gh API error is not a missing review: it is recorded as `review_check_unavailable` and triggers no retry.

**Retry on the next eligible harness.** Eligibility is the existing rule: a different harness and model from the PR's author. Also exclude any harness that already failed on this PR head. A harness with a quota-exhausted signal is skipped without using up an attempt.

- At most 3 attempts per PR head in total, including the initial dispatch (so at most two retries; the panel's "three retries" wording is superseded), in different harnesses. If the head moves mid-retry the count resets and a review is required at the new head. The head is rechecked before each retry and before escalating.
- Each attempt is recorded in `state.db`: job id, harness, terminal status, reason.
- Eligibility is recomputed before every attempt, including after quota skips and head moves. If no eligible harness remains at any point (after attempt 0, 1 or 2), escalate immediately instead of waiting for a third attempt.
- On escalation, whether after 3 attempts or earlier, label `needs-human-review`, comment with the outcomes of the attempts actually made (zero to three) plus the reason no further attempt was possible, and exclude the PR from sweep re-dispatch for 7 days.
- An empty eligible set before the first attempt (the solo-harness case, gh:#5355) goes straight to `needs-human-review` with zero attempts reported.

A preflight block (3.1) is not an attempt.

### 3.5 Tunability

Every number in this spec is a default, not a constant: WIP soft and hard, stale days and grace days, worktree max, retry attempts, cache ages and each item's `observe` or `enforce` mode. All live under `flow_control.*` in `.synlynk/workspace.json`, are read at use time (no restart or code change to adjust), and are shown by `synlynk status` next to the measured value they govern (see the weekly metrics issue). A change to a value is a config edit recorded in the devlog, not a spec amendment.

## 4. Interactions

| Existing mechanism | Relationship |
|---|---|
| `check_dispatch_worktree_circuit_breaker` (`synlynk/dispatch_circuit_breaker.py`) | Extended by 3.1 and 3.2. Its disk check is unchanged |
| `_cleanup_noop_worktree` | Reused and corrected (base-SHA comparison), not replaced |
| `worktree_prune.reap_merged_worktree` | Not used by flow-control cleanup. It deletes branches, so it keeps its current merged-branch behaviour and is left untouched |
| `gh_write_expect=review_posted` | Becomes the trigger for 3.4 |
| `synlynk worktree clean --apply` | Remains the manual path |
| `check-merge`, `pr check`, Roadmap Drift Gate | Untouched |
| Worktree Hygiene Protocol in CLAUDE.md | Updated by the implementation PR for 3.1 to describe automatic pruning, keeping the branch-deletion rules |

## 5. Rollout

Each item has a `flow_control.<item>.mode` setting (`observe` or `enforce`), so this table is configuration, not prose. Each item ships in `observe` mode first, matching the enforcement-maturity approach in `2026-10-07-policy-enforcement-maturity-design.md`: it logs what it would have done and does nothing. It moves to `enforce` only when both conditions hold: at least 7 days in observe mode (the floor set in the signed decision record, tunable via `flow_control.<item>.min_observe_days`) and the clean-pass streak in the table below.

| Item | Observe means | Streak before enforce |
|---|---|---|
| 3.1 | Log the worktrees it would prune and the recount | 20 dispatches with no worktree that was later found needed, and 7 days |
| 3.2 | Log when a dispatch would have been deferred or refused | 7 days |
| 3.3 | Post the notice comment only, no closing | 1 sweep cycle with no false positive, and 7 days |
| 3.4 | Record `review_not_posted` and the harness it would try next, no automatic dispatch | 10 reviews, and 7 days |

Accountable owner for promotion: the TPM role. Promotion needs the streak evidence in the table, read from `state.db` and GitHub, recorded in the promotion PR.

## 6. Tests

- **3.1:** a full workspace (at the limit) with prune candidates is blocked on its actual count in `observe` mode and prunes, recounts and dispatches in `enforce` mode. Pruning preserves the job log and exit receipt and updates the ledger path, and the log is still readable afterwards. A preservation error keeps the worktree. A review worktree with `HEAD` equal to its base is removed. A dirty one is kept. An unpushed fix worktree is kept, including when its PR is closed unmerged. A merged-PR fix worktree whose `HEAD` is the PR's final head is removed even though that head is not an ancestor of main (squash merge). A merged-PR fix worktree with a local-only follow-up commit is kept. Removal leaves the branch in place and never reports failure because a branch delete failed. A running job's worktree is kept. The branch survives every removal. Preflight at the limit prunes, recounts, and dispatches. When pruning frees nothing it blocks with `PREFLIGHT_BLOCKED`.
- **3.2:** below, at and over soft and hard. Review, fix and docs dispatches pass at hard. Override writes the audit event. A gh failure fails open with the warning.
- **3.3:** stale and non-stale fixtures. A superseded PR with a current-head approval is not closed. A superseded PR in observe mode is logged and commented on but not closed. A superseded PR with unknown state is not closed. Each exemption (release, `parked`, approved head, `policy.json`) is never closed. Superseded detection beats the notice. The grace period is honoured.
- **3.4:** review job exits 0 with no review gives `review_not_posted`. An otherwise attributable review at an old `commit.oid` fails verification. A review submitted outside `started_at..completed_at` fails attribution. A gh API error records `review_check_unavailable` and triggers no retry. A head change resets the attempt budget and requires a review at the new head. Retry skips the author's harness and a previously failed one. A quota-exhausted harness uses no attempt. The third failure labels `needs-human-review`. An empty eligible set before the first attempt escalates immediately with zero attempts. No eligible harness after attempt 1, and again after attempt 2, escalates immediately and the comment lists only the attempts that ran.

## 7. Success measures

Read from `state.db` and GitHub, not estimated:
- Worktree count below 100 at steady state with no manual removals for two weeks.
- No `PREFLIGHT_BLOCKED` from worktree count in a week.
- Open dispatch PRs at or under the soft limit, and median PR age at open-to-resolution under 7 days.
- `review_not_posted` events that end in a posted review on a later attempt.

## 8. Decisions confirmed by Nikhil (2026-12-11)

Nikhil approved the spec as written, with every threshold adjustable. These were the open questions, now settled:

1. Thresholds `soft = 15` and `hard = 30`: confirmed as starting values, tunable under `flow_control.wip.*`.
2. Staleness of 14 days plus 7 days grace: confirmed as the starting value, tunable under `flow_control.stale.*`.
3. WIP count on a GitHub outage: reuse a cache under 30 minutes, then fail open with a warning. Confirmed.
4. Staleness is owned by the MAINTAINER sweep and promotion by the TPM role. Confirmed.
5. `--override-wip` as an operator escape hatch with an audit event. Confirmed.

## 9. Implementation split

Four independent PRs, each TDD with a cross-harness review. Order: 3.1 first because it has the verified defect and is the smallest; 3.4 next; 3.2 and 3.3 share the `flow_control` config block, so the first of them adds it. Out of scope here and filed separately: moving the sweep tooling into the repo, and showing throughput, queue age and worktree count in `synlynk status`.

## 10. Evidence

- Sweep results: devlog entry 2026-12-09 (`project-docs/devlogs/claude.md`), cohort of 86 PRs: 33 merged, 25 closed, 28 open on 2026-12-10.
- Worktree test on 2026-12-11: 63 clean job worktrees, 0 matching `diff --quiet origin/main HEAD`.
- Failed review jobs: `job-8fdb0829` and `job-6b8ea366` (`FAILED_NOOP_DENIED`), `job-f0658bbb` and `job-9f8ec939` (`PENDING_VERIFICATION`).

## Amendment 2026-12-13: settings location

This spec originally placed the `flow_control.*` settings in `.synlynk/config.json`. The implementation reads them from `.synlynk/workspace.json` through `flow_control.setting()`, because `load_config()` composes `workspace.json` and treats `config.json` only as a legacy fallback. Nikhil confirmed `workspace.json` on 2026-12-13. PR-A to PR-D (#5866, #5872, #5873, #5874) all follow it.
