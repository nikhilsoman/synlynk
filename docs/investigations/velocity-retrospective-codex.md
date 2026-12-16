# Synlynk velocity retrospective

Snapshot taken 2026-12-16 from `af882f18`, the canonical workspace database, and GitHub under the dev App identity.

PRs took materially longer to land after November 25. The pooled median rose from **18 minutes to 5 hours** (16.4×), and the 90th percentile rose from **4.9 hours to 11.9 days**. Merges averaged **82.3/week after November 25 versus 65/week before**. Older PRs clearing the queue can raise time-to-merge alongside throughput. These figures omit still-open PRs and measure elapsed time from PR creation, including draft time.

## Eight complete UTC weeks

| Week starting | Merged PRs | Median open-to-merge, hours |
|---|---:|---:|
| 2026-10-21 | 74 | 0.43 |
| 2026-10-28 | 54 | 0.27 |
| 2026-11-04 | 41 | 0.30 |
| 2026-11-11 | 83 | 0.20 |
| 2026-11-18 | 73 | 0.35 |
| 2026-11-25 | 85 | 1.39 |
| 2026-12-02 | 91 | 5.98 |
| 2026-12-09 | 71 | 4.82 |

GitHub query used `pr list --state merged --limit 1000 --search 'merged:2026-10-21..2026-12-15' --json number,title,createdAt,mergedAt`. All 572 rows were grouped by UTC merge date in seven-day bins, with medians over `mergedAt - createdAt`. The normal `synlynk gh --role dev --` invocation hit a sandbox refusal when trying to chmod its config directory ([#5847](https://github.com/nikhilsoman/synlynk/issues/5847)). The same role resolver and CLI wrapper succeeded with a private temporary config directory and host-auth fallback disabled. The same identity was used for issue, PR, tag, and release reads.

## Where dispatch time went

The canonical `daemon_jobs` cohort has 1,658 rows enqueued November 25 through December 15 UTC. All have a start timestamp, and none have a populated `blocked_reason`. 843 (50.8%) ended in a failure-like, timeout, scope-review, circuit-breaker, or unpushed status. This operational indicator includes retry jobs and recoverable branches. It measures terminal labels, which can disagree with the process and delivery evidence, and gives no denominator for attempts rejected before recording. An additional 196 (11.8%) completed without changes, which can be an expected result for read-only work.

| Class | Measured evidence | Interpretation |
|---|---|---|
| Worktree cap | 31 sentinel occurrences across four worktree-count messages, with counts of 150–177. Five `would_prune` events on Dec 15. | Share of attempts unavailable. Sentinel aggregates and flow-control events may overlap. The 111/1,658 terminal `circuit_breaker_tripped` labels (6.7%) are a separate watchdog signal and cannot be attributed to this cap. |
| GOVERNS dispatch placement/linkage | Sentinel retains 35,397 generic phase-missing and 153 generic linkage-missing occurrences, plus explicit rejection messages recorded at both ERROR and CRITICAL, three occurrences each. | Share unavailable. Repeated scheduler checks and duplicate severity records prevent deduplication. |
| GOVERNS PR gates | Since Nov 25, authority recorded 435 enforce passes across 204 PRs and seven observe passes. Cross-harness recorded 363 observe checks (75 warnings, 20.7%) and two enforced `insufficient_data` checks on one PR. Roadmap drift recorded 8 enforce warnings out of 38 checks (21.1%), across six PRs with warnings. | Per-check measurements, including repeats. PR gate events cannot be divided by a dispatch denominator. |
| Review delivery | Of 607 jobs tagged `purpose='review'` or `task_type='review'`, 45 (7.4%, or 2.7% of all 1,658) ended `succeeded_gh_write_failed`. | A measurable delivery-status proxy. The 58 rows in `review_attempts` are all marked running, so that table does not provide a reliable terminal rate. The approximately 50% figure in #5876 describes a local sample. |
| Agy early exits | One isolated invalid-model incident in #5918 on Dec 16, outside the cohort. #5695 documents an earlier stale-ID problem. | Cohort share unknown. Assembly of an incident rate would require raw, structured model stop reasons for all launches. |
| Misleading job status | 81/1,658 (4.9%) carried the missing-write label across all purposes, including the 45 review rows. The Dec 16 investigations show statuses disagreeing across ledgers. | The share that was actually mislabeled is unknown. This overlaps review delivery and early exits. |
| CI flakes and CI wait | Three explicit open flake tickets (#5716, #5814, #5819), plus PR #5915's observed red Python 3.10 leg and #5608's 357s versus 144s pytest timing for one run. | Share unavailable. Red CI, reproducible failures, a slow test leg, and a rerun-confirmed flake are different signals. A run-attempt history joined to PR head and review job would establish the flake share. |

Reproduce the job denominator with `WHERE date(enqueued_at) BETWEEN '2026-11-25' AND '2026-12-15'` on `daemon_jobs`, then group by `status` and filter the review subset by either field above. Gate evidence comes from `policy_gate_events` grouped by `gate, mode, verdict` and `flow_control_events` by `item, kind`, with timestamps on or after November 25. Sentinel aggregates and case evidence include the partial day of December 16.

## Hypothesis verdicts

1. **Hardened GOVERNS slowed execution — partly confirmed.** #5316 introduced universal hard-fail preflight on November 16, before the step-up in latency. #5653 subsequently split placement from linkage. The branch policy enforces linkage, and `dispatch.py` checks placement independently. #5586 and #5856 document two reviews blocked by largely unrelated roadmap drift, including 21 unrelated findings for #5843. #5860 scoped drift to touched decisions. Cross-harness telemetry is overwhelmingly observe-mode and cannot explain a broad increase on its own. For #5917, branch investigations `78af8398` and `af3e6700` found two jobs that never attempted a review: one reported red CI in prose and one stopped after its receipt. Distinct reviewer identity, required checks, and verified review delivery remain necessary. The timing and available telemetry establish specific delays, with the fraction of overall latency attributable to governance unresolved. [#5586](https://github.com/nikhilsoman/synlynk/issues/5586), [#5856](https://github.com/nikhilsoman/synlynk/issues/5856), [#5876](https://github.com/nikhilsoman/synlynk/issues/5876), [#5917](https://github.com/nikhilsoman/synlynk/issues/5917)
2. **First public Core + Personal release stalled — confirmed.** v0.41.0 collateral landed via #5894 on December 15. The tag endpoint returned HTTP 404 and `gh release view v0.41.0` returned release not found. There are zero release-approval audit rows. #5895 closed automatically before the series finished. #5904 wired the Python path, and #5906 remained open with both current main workflows still containing `publication-hold`. The release design defaults to off. Once the workflow PR lands, use enforce mode and request owner approval bound to the exact reachable candidate version, commit, and manifest digest. Publish via the claim-and-complete path and check the tag, release, and edition artifacts independently. [#5894](https://github.com/nikhilsoman/synlynk/pull/5894), [#5895](https://github.com/nikhilsoman/synlynk/issues/5895), [#5906](https://github.com/nikhilsoman/synlynk/pull/5906)
3. **Four reports are untriaged — partly confirmed.** The December 14 cluster below is open and has four `tpm_drafted` backlog rows with zero linked stories. That proves intake and drafting happened, with promotion outstanding. Reporter provenance is unverified. The implementation in `report_cmd.py` emits a `[report]` title and `bug` and `early-adopter` labels. The candidate tickets lack those markers, and searches of GitHub and the local backlog did not find four matching records. #5891 is a separate PM wake fault with a merged migration fix.
4. **TPM and Maintainer stalled because of worktrees and unpublished merges — partly confirmed.** Worktree saturation blocked launches, with 139 unmerged worktrees archived in #5915. There are 11 registered worktrees now. TPM drafted all four December 14 tickets. Maintainer created #5799 and #5914 and closed #5895 via its burndown sweep. Its proposal file was updated on December 16 and supplies 14 proposals. These are direct signs of sweep activity. Missing publication prevents the release branch of TPM's work from finishing. Repo history contains 196 first-parent commits since v0.40.0, including release collateral and the gate changes. Neither wake cycle requires that every merged PR be released before intake or triage.
5. **Roadmap Studio practically non-functional — partly confirmed.** Its state loader returns data, but its broadened Maintainer view drops all 14 proposals and its release approval wording conflates distinct actions. The measured defects and viable paths are below.

## Four backlog tickets to triage

| Open issue | Recommended triage |
|---|---|
| [#5887](https://github.com/nikhilsoman/synlynk/issues/5887), schema 42 masks missing objects | P1 state integrity. Validate migrations against a version-42 fixture missing required schema objects and make doctor identify the repair path. |
| [#5888](https://github.com/nikhilsoman/synlynk/issues/5888), doctor follow-up | Split the umbrella into config correctness, capture reliability, and optional harness readiness. Route config failures first. |
| [#5889](https://github.com/nikhilsoman/synlynk/issues/5889), nested Graphify output | P2 scan integration. Reproduce from a fresh brownfield repo and verify the writer and artifact reader agree on the output directory. |
| [#5890](https://github.com/nikhilsoman/synlynk/issues/5890), nested repository inherits parent workspace | P1 onboarding if sibling discovery crosses a product boundary. Preserve explicit workspace membership and reproduce with sibling repositories. |

## What unblocks each sweep

- **TPM intake and dispatch.** The running daemon revision marker was `3e0f9c72`, older than #5910 (reason logging), #5911 (attributable intake), and #5909 (the `backlog_items.priority` migration for the documented PM wake failure). Move the daemon onto the current tested revision and verify the migrated canonical DB. Verify a TPM wake result with intake counts, an explicit sweep status, and a launch or skip reason. Advisory mode needs an approved ready story for dispatch. Resolve exact story-to-goal and phase placement defects for approved items. The worktree limit is 150, with observe mode keeping the built-in limit and leaving prune candidates in place. At the measured 11 worktrees the count limiter has headroom. Continue retiring only archived worktrees whose stories are verified done or superseded, and keep disk reserve in place.
- **TPM publication.** The six local release-proposal tickets are all held, with five constituent stories each. Treat the v0.41.0 proposal for constituent work and the exact-candidate publication approval as separate records. Clear #5906, verify the candidate, obtain the owner's publication approval and complete the guarded release. Only after artifacts are published should release state be reconciled.
- **Maintainer.** Scheduler bookkeeping calls Maintainer independently of auto-dispatch mode, but its wrapper swallows exceptions. Its registry can also yield dry-run proposals by design. Verify a structured result per enabled action on the updated daemon, including staged, promoted, or error, and review staged evidence before any scoped promotion. #5914 is already waiting on PM priority; give it a disposition. Worktree saturation affects follow-on launch capacity. Require the relevant release artifact only for findings whose closure criterion actually includes publication. #5895's premature closure shows how a commit-only match can misrepresent completion of a multi-task issue. [#5724](https://github.com/nikhilsoman/synlynk/issues/5724), [#5914](https://github.com/nikhilsoman/synlynk/issues/5914)

## Roadmap Studio findings

The [design](../superpowers/specs/2026-11-15-roadmap-studio-visual-proposal-ui-design.md) and its [approval record](../../project-docs/decisions/2026-11-15-approve-roadmap-studio-design-pr-5286-do.md) describe review and editing of provisional TPM release proposals. #5568 generalized the contract to Proposal Studio. The legacy route remains an alias.

- Running `studio_data()` with a canonical SQLite `mode=ro` connection and the primary worktree root returned six held tickets (30 resolved story entries), 428 backlog cards, and 14 Maintainer proposals (13 sentinel, one burndown). The generated HTML never consumes `maintainer_proposals`. Its attention lane scans TPM ticket stories exclusively. The multi-source data is lost at rendering.
- The loader emitted repeated warnings for numeric-string issue IDs such as `'2873'` and fell back to null, so those cards lose their GitHub links. The shell uses an empty repo fallback when its repo variable is unset.
- The banner says Approve ships a release, while the button invokes `approve_ticket` to promote constituent stories. It supplies neither a human GitHub approval comment nor a receipt tied to the exact candidate. The UI should show separate proposal and publication states.
- The loader and existing fixture routes worked. Browser clicks and write endpoints against live state were outside the read-only audit. The focused suite covered Studio data and routes, TPM sweep, and the priority migration (77 passed).

## Ranked changes

| Rank | Change | Effort | Risk | Governance effect |
|---:|---|---|---|---|
| 1 | Update the daemon, verify TPM and Maintainer action outcomes, and make safe worktree reclamation routine from #5915's manifest and story evidence. Alert before 150. | Half to one day operationally | Medium, cleanup needs proven disposition | Preserves capacity, isolation, and ownership |
| 2 | Finish #5906 and run the exact-candidate approval and publication sequence for v0.41.0. Reopen or reconcile #5895 through the actual artifact receipts. | One to two days plus owner gate | Medium, first public artifacts | Preserves human release authority and single-use approval |
| 3 | Fix isolated role-App config and make red-CI reviewers publish a formal COMMENT, with approval gated on green and distinct identity. Verify publication on the intended head and retain the two-cycle limit. | One to two days | Medium, auth and review semantics | Preserves role identity and independent review |
| 4 | Repair Agy model selection and record process result, harness stop reason, and GitHub effect independently. Add attempt IDs for preflight rejects, gate durations, and CI reruns, then report rates by cohort. | Two to four days | Medium, compatibility projections | Preserves evidence and cost visibility |
| 5 | Promote the four drafted findings through the appropriate owners, and require parent-series closure evidence for every constituent exit criterion. | Half to one day | Low | Preserves attributable intake and closure evidence |
| 6 | Repair Proposal Studio's Maintainer lane, issue-ID normalization, and separate proposal/publication indicators. Exercise loading and actions against a canonical-shaped fixture. | Two to three days | Medium, release UX and permissions | Preserves scope, role authorization, and publication gate |
| 7 | Verify #5860 against the two unrelated-drift incidents and repair remaining goal placements. For CI, start with the named flakes and measure time-to-green by head while retaining required coverage. | Two to four days | Medium, false passes or continued queue delay | Preserves lifecycle gates and required CI |

The investigation used the decisions for #5286, #5526, #5843 and #5896, the archive manifest at `330e8b62:docs/archive/worktree-triage-2026-12/manifest.json`, and the three branch investigations at `78af8398`, `af3e6700`, and `e7894999`. The latter isolates Agy's invalid explicit model with a successful model-omitted control and documents the status projection mismatch. No state or GitHub records were changed by the audit.
