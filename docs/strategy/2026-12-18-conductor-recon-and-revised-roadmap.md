# Conductor reconciliation and revised roadmap sequence

**2026-12-18 · Proposal for owner review, not approved · Conductor session 941b8f53**

Companions: [autonomy progress and roadmap reconciliation (12-12)](2026-12-12-autonomy-progress-and-roadmap-reconciliation.md), [proposed release sequence v0.41.1 to GA (12-16)](2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md), [v0.41.0 retro (12-16)](2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md), [contributor lanes strategy (12-17)](2026-12-17-contributor-lanes-and-central-lanes-strategy.md). Tracking: #5895 (release), #5886 (PM Sweep), #5986 (owner queue).

Snapshot time: 2026-12-18 ~05:00 UTC; later changes: #5987 closed unmerged, #5886 re-closed by the sweep at 05:12 UTC and reopened again (#5989). Everything marked **verified** was read from GitHub, `state.db` or the repository on 2026-12-18. Everything marked **unverified** was carried from a handoff and not re-checked.

## 1. Quota and dispatch balance

`synlynk quota federated`, captured 04:41 UTC (6 minutes before it was read):

| Harness | Weekly used | 5h used | 7-day spend (`cost_entries`, since 12-11) |
|---|---|---|---|
| Claude | 62% | **100%** | $345.74 (290 rows) |
| Agy | 58% | 6% | $44.27 (44 rows) |
| Codex | 17% | 11% | $88.60 (158 rows) |
| Grok | unknown | unknown | $18.06 (39 rows) |
| Muse | unknown | unknown | $94.31 (27 rows) |

Findings:

1. **The mix is inverted.** Claude carries 58% of spend while holding the least weekly headroom among harnesses with data (38%). Codex has the most headroom (83%) and 15% of spend.
2. **Grok and Muse have no poller data.** Their routing weight is blind, and the 7-day spend figure is the only signal.
3. **Dispatch preflight can block cheap reviews.** `_estimate_target_diff_size` reads "N files" anywhere in the task text as the diff size. A brief that said "8 files" produced a 210K read allowance and was refused for Codex (budget 110K) and Grok (115K). Rewording fixed it. Defect to file against the estimator; it is part of the v0.41.2 estimate-truth work.

Proposed balancing rule (for the router, observe mode first):

- Score each eligible harness by `weekly headroom x off-peak multiplier`, with a hard skip at 5h used >= 90% or weekly used >= 85%.
- Claude is reserved for conductor, PM and high-risk review work. Implementation goes to Codex first, then Agy (Gemini models only, #2592), then Grok.
- Unknown quota counts as a calibration need, not as zero cost: schedule a probe job per tick until Grok and Muse report.
- Refresh `quota federated` at the start of each autonomous tick and log the snapshot on the tick's record.

## 2. State recon (verified)

- `main` is at `6de6395f`. Latest tag `v0.41.0`. The installed CLI reports 0.41.0.
- **Published baseline:** v0.41.0 exists as a GitHub release but never reached PyPI or the VS Code marketplace (#5948). **Candidate:** v0.41.1, not yet cut.
- 67 PRs merged since 12-14. Six are open: #5987 (decision records, in review), #5672 and #5497 (approved, waiting on CI and branch update), #5750, #5611, #5607 (changes requested, stale).
- Daemon is running (pid 74859, up about 18 hours). 2,458 jobs done, 1,337 failed, 80 permission-denied, 1 queued.
- 166 stories are `in_progress`, only 68 with a linked GitHub issue. 160 are `open`, 266 `ready`. This is the stale-story sweep backlog.
- In flight: Codex job-2c25dd30 (release-flow bugs #5868, #5869, #5870 plus read-only dry-run), Codex review job-c10f6ba1 on #5987. A prior Codex job (job-1bf23101) was killed with exit -9 after 22 minutes and its worktree was lost; it was re-dispatched.

## 3. Reconciliation of the 12-14 Codex checkpoint

| Checkpoint claim | Status on 12-18 | Evidence |
|---|---|---|
| Sequence: supervised Merged Baseline, Governed Autonomy Proof, independent reconstruction, extra repo and operator | Unchanged. Advisory only. | 12-12 reconciliation doc closes with "No canonical arc status or approval changed". |
| No recorded proof approval or completed run | **Unverified as of 2026-12-18.** Approval and run status were not checked in the proof ledger; the narrower observation is that no approval comment or run record appears in the documents reviewed. | Not re-searched in the proof ledger. |
| Daemon down though registered | **Superseded.** Daemon is running. | `synlynk daemon status`. |
| #5877: SUPERVISED mode dispatched implementation from a new issue | **Open, reframed.** Owner comment 12-13: the autonomy loop is intended and stays on; the ticket is now about validating gates, model tier and who started job-43790477. | #5877 comment. Live autonomy mode value: **unverified**, no single CLI field found. |
| #5876: review jobs intermittently finish without posting a review | **Open.** Recurred as #5984 (circuit breaker killed a Codex review after it posted). | #5876, #5984 as reported by session 3. |
| Running build includes fixes | **Unknown.** Release is v0.41.0; main has commits since (#5910, #5920, #5957). Whether the daemon runs from the checkout or the release is unverified. | `git log`, `synlynk --version`. |
| Proof scoped to arc-3, arc-18; arc-20 handover; arc-24 expansion | Unchanged in the roadmap. arc-3 planned, arc-18 and arc-20 in progress, arc-24 planned. | `project-docs/roadmap.md` (rendered). |
| PM Sweep Stage 1: sign-off, merged plan, work tracked in #5886 | **Discrepancy found and corrected.** Spec (#5884) and plan (#5885) merged, but all seven implementation stories (PR-1 to PR-7) are still `open`. #5886 had been closed on 12-16 by the autonomous Maintainer sweep on a docs-only commit. Reopened today; defect filed as #5989. | `state.db` stories on `phase-goal-7F671A29`; #5886 comments. |
| Later decision pulling PM Sweep into proof scope | None found. The 12-16 sequence places the PM sweep goal inside v0.42.0 Advisory L1, not inside the proof. | 12-16 proposed sequence, row 6. |

Reserved for the owner: approving the proof, starting any scheduled wake, and publishing any release.

## 4. Bookkeeping after every merge and release: status

**Not working as a system.** The rule exists as discipline (PR cost-capture protocol, worktree hygiene protocol, devlog and roadmap sync). Evidence that it is not reliably executed:

- 166 stories left `in_progress`, many under merged PRs (the v0.41.1 stale-story sweep).
- Native PM cost for #5955 not logged (open item in #5986); one session had to run `cost capture-session` after the fact.
- Merged worktrees and branches left behind (docs/contributor-lanes-strategy, docs/velocity-retrospective, nested job-d0cd758f); remote branch deletion needs a role token.
- 22 roadmap drift findings open (#5962).
- #5886 closed on a false positive, which shows the one automated closer in the loop lacks a completion check.

Proposal: one idempotent **post-merge bookkeeping step**, run by the qa merge script after a successful merge (so it executes inside the reviewer's dispatch, not a model's memory):

1. `synlynk story done` for stories linked to the PR; leave the parent issue open if any child story is open.
2. Verify a cost row exists for the PR or the implementing job; log a native row if not.
3. Remove the PR's worktree and local branch if merged and clean; delete the remote branch with the role token.
4. Run `roadmap check` for the touched goal only and attach the result to the PR as a comment.
5. For a named release, additionally: roadmap row to shipped, CHANGELOG and VERSION confirmation, release-readiness note on the parent issue.

It is a deterministic code path with a dry-run mode, shipped in observe mode first.

## 5. Planning, design, implementation, CI, merge and release: the finalized approach

**Proposed:** this would adopt the three planes from the 12-17 lanes strategy (decision D2 still awaits the owner) and keep the existing invariants.

| Stage | Owner | Gate | Notes |
|---|---|---|---|
| Plan | PM role, lane owner inside an approved envelope | Proposal assigned to the owner for new lanes or cross-area change | Brainstorm-first; spec and DECIDE panel recorded on the ticket |
| Design | Architect | Committed spec, then committed plan | GOVERNS-linked stories are created at plan commit, dispatch is what is gated |
| Implement | dev via `synlynk dispatch` | Quota-aware router; per-job cap $3, per-day $60 | Claude reserved for PM, review and deploy |
| CI | Path-filtered, serialized | Green on the merged result (merge queue or equivalent) | Quarantine the flaky 3.10 test; investigate the 24-minute outlier |
| Review and merge | qa, in the reviewer's own dispatch | Different harness and model; `check-merge` and `pr check` pass | No `--admin`, no dismissals |
| Release | pm, in CI, not in a human checkout | Owner approval comment bound to digest; freeze before each tag | Rehearse the tag-triggered path once before enforcing |
| Bookkeeping | qa merge script | Section 4 | Observe first |

## 6. Revised roadmap sequence

Changes against the 12-16 proposal are marked.

**Core train (central lane):**

| # | Release | Change vs 12-16 |
|---|---|---|
| 1 | v0.41.1 Releases finish themselves | Unchanged scope. Gate: #5868 to #5870 plus read-only dry-run, #5497, #5672, README hero and regenerated `commands.md`, a rehearsed tag-path run, new approval issue. |
| 2 | v0.41.2 Quota, estimate and bookkeeping truth | **Expanded.** Adds the quota-aware router (section 1), the diff-size estimator fix, and the post-merge bookkeeping step (section 4). Adds #5989 sweep completion check. |
| 3 | v0.41.3 Harness reliability | Unchanged. Adds #5984 and #5876. |
| 4 | v0.41.4 CI hygiene | Unchanged. |
| 5 | v0.41.5 Trustworthy graph and role identity | Unchanged. |
| 6 | v0.42.0 Advisory L1 operations | **Now explicitly contains PM Sweep PR-1 to PR-7** (#5886) and the ownership registry. This is also the proof-run precondition for the autonomy sequence. |
| 7 | v0.42.1 Measured routing and cost truth | Unchanged. |
| 8 | v0.45.0 Autonomous delivery on rxcc | Moved up ahead of the old v0.43/v0.44 slots because those are now independent lanes. |
| 9 | v0.46.0 Hosted | Unchanged. |
| 10 | v0.47.0 Public preview, then v1.0.0 | Unchanged gates. |

**Independent lanes (join a release when exit criteria pass, not by position):** Native Skill (old v0.43.0) and Domain Pack Creator (old v0.44.0). They are removed from the core train ordering. Version slots are reserved, not scheduled.

## 7. ceeborg and j8fuel: standalone epics

Both epics follow the envelope model in the lanes strategy. **Prerequisites first (from #5986), none of which exist yet:** each contributor's Agy quota data, a review turnaround target with a named backup reviewer, a GitHub-visible ready and blocked backlog, and `identity join` (#5883).

| | ceeborg: Domain Pack Creator (local) | j8fuel: Native Skill |
|---|---|---|
| Existing work | Proposal #5974, plan #5969, implementation PRs #5975 to #5981 merged | Initiative #5371, goal-483f99a3 (29 open, 9 done), plan reconciliation merged (#5959) |
| Decision of record | Pack eval gate decision, `project-docs/decisions/2026-12-18-what-eval-should-gate-whether-a-domain-p.md` on main (owner approval of it: unverified). Earlier PR #5987 was closed unmerged | dec-d8475e8f: Stage 0 is runtime plus universal skill pack; keep the goal in post_launch arc-27 as a parallel, non-gating track; no operating-node-health skill |
| Footprint | `synlynk/packs/`, taxonomy, scan, repo_classifier, pack schema and loader | `skills/synlynk/`, plus shared files `instruction_sync`, `fencing`, `worktree_sparse`, `roadmap_studio` (shared files take the core path) |
| Exit criteria | Reference pack passes the eval gate; deterministic composition and upgrade fixtures pass; reviewed before activation | First-run qualification on at least one host; thin MCP qualifies before any net-new surface; skill pack index current |
| Spend ceiling | Owner to set per lane. Suggested starting point: a fixed share of that contributor's own Agy quota, separate from central budgets | Same |
| Blocked on | Hosted creator blocked until the local creator exists and the hosted-services policy is approved | Overlap with core files must be declared in the registry |

Whether these lanes may start before the PM Sweep single-host pilot passes is an owner question (section 8). The owner's 12-13 scoping said stage two starts only after the pilot. The lanes strategy uses GitHub as the contract and does not depend on the sweep, so this document recommends starting them in observe mode.

## 8. Discrepancies, decisions reserved for the owner, next checkpoint

**Unresolved discrepancies**

1. Live autonomy mode and whether the running daemon includes post-v0.41.0 fixes: unverified.
2. Whether any proof wake or run has happened: not found, not exhaustively searched.
3. Other issues closed by the Maintainer sweep since 12-14 may share the #5886 false positive: not audited (#5989).
4. 166 in-progress stories need a sweep before bookkeeping metrics mean anything.
5. The 12-17 lanes strategy decisions D1 to D4 were merged but not adopted.

**Decisions reserved for the owner**

- D1 to D4 from the lanes strategy; whether lanes start before the PM Sweep pilot.
- v0.41.1 tag creation and the approval comment on the new release issue.
- Granting the `workflows` permission to the role app (needed for #5672-style workflow edits).
- The `mobile_applications` sign-off (#5982), gold-key owner, signing keys, offline rehearsal evidence.
- Starting or changing the autonomous proof and the daemon's scheduled mode.

**Next authorized checkpoint:** v0.41.1 candidate readiness. Owner: conductor (pm role) for the work, the owner for the tag and approval. Entry condition: job-2c25dd30 verified and cross-reviewed, #5497 and #5672 merged, README and commands docs PR merged, dry-run clean with `--role pm`.
