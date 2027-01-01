# Changelog

All notable changes to synlynk are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

## [v0.41.8] - 2027-01-01

Go from a version-pinned install to your first governed commit with a runnable quickstart, better project detection, and clearer diagnostics.

Discover model IDs from OpenAI-compatible gateways and see when the documentation graph is stale against the current checkout.

### Added
- feat(docgraph): freshness check against HEAD (#6466)
- feat: probe OpenAI-compatible gateway model catalogs (#6462)
- feat: resolve workspace gateway profiles for T19 (#6461)
- feat(config): validate portable gateway profiles (#6460)
- feat(scheduler): observe-only routing decision log (T6 slice, gh:#6184) (#6454)
- feat(skills): Codex-first native skill fence pack (#6452)
- feat(eval): implement Phase 1 continuous eval framework (story-0dfba682) (#6445)
- feat(scheduler): pure target selector with confidence discount (T3, gh:#6184) (#6446)
- feat(onboarding): add capability introductions and align first-run help (#6399 S10) (#6444)
- feat(tpm): archive explicitly selected stories (#6440)
- feat(doctor): add Codex gateway smoke test (#6439)
- feat(tpm): preview patch slots for Maintainer tickets (#6430)
- feat(maintainer): gate local branch pruning on exact approval (#6427)
- feat(skills): add SessionStart hook for the native skill tree (story-9cbe218b) (#6419)
- feat(cli): add read-only feature checklist (#6403)
- feat: shadow review capability projection (gh:#5821) (#6394)

### Fixed
- fix(gateway): preserve profile identity in target keys (#6465)
- fix(init): detect languages and stack from project manifests (#6442)
- fix: resolve fleet availability consistently across CLI commands (#6443)
- fix(cli): short command errors and a real-fault report banner (#6433)
- fix(registry): actionable diagnostic for skipped workspaces (#6399 S16) (#6434)
- fix: validate bundled domain packs (#6436)
- fix(status): guide zero-job workspaces on first run (#6432)
- fix: document and check contributor test setup (#6435)
- fix(grok): PM sweep pre-spawn cap and double-claim guard (#6431)
- fix: stop launch at EOF and refuse tui without a terminal (#6428)
- fix(cli): handle start outside a Git worktree (#6422)
- fix(init): make synlynk doctor pass on a fresh synlynk init (#6414)
- fix(docs): make the README 60-second quickstart runnable (#6413)
- fix: pin the canonical install to the release version (#6412)
- fix: preserve initialized worktrees during quickstart (#6411)
- fix(ci): stabilize CI paths and isolate test fixtures (#6405)
- fix(viz): repair Agent Studio data and navigation (#6407)
- fix(dispatch): fail closed on unresolved explicit stories (#6401)
- fix(ci): split slow tests and stabilize sentinel compaction check (#6402)
- fix(release): publish candidate tags with the pm role (#6390)

### Changed
- release: prepare v0.41.8 collateral (#6464)
- test: validate bundled domain packs from the installed wheel (#6438)
- docs(investigations): compare GitHub App models for role identities (gh:#6424) (#6426)
- docs: audit Agent Studio current state (#6425)
- docs: audit maintainer branch and worktree hygiene (#6423)
- docs: implementation plan for quota awareness P0 (#6400) (#6404)

See the [release commit inventory](docs/release/v0.41.8-release-notes.md) for the main baseline and release branch commits.

## [v0.41.7] - 2026-12-30
### Added
- feat: wire pinned shadow review in observe/dry-run mode only, with live launches gated by owner approval (#6384)
- feat: persist shadow-review evidence and queue pause notifications (#6380)
- feat: add shadow-review schema, atomic budgets, and recovery (#6377)
- feat: add typed pinned shadow-review dispatch with isolated bindings (#6374)
- feat(status): show label evaluation in synlynk status (#6372)
- feat(routing): add gateway metadata and gateway resolution for quota-aware scheduling (#6357)
- feat(eval): per-label accuracy report, daily schedule, and `eval labels report` (gh:#6171 P1-3) (#6359)
- feat(quota): T0 coverage prerequisite: fleet coverage, explicit TTL, unknown vs degraded (gh:#6184) (#6360)
- feat(daemon): add pure restart-decision policy for stale-heartbeat recovery (gh:#6176) (#6340)
- feat(daemon): capture thread stack dumps when the heartbeat stalls (gh:#6176) (#6339)
- feat(release): pre-flight incomplete-goals gate and goal move path (gh:#6303) (#6324)
- feat(policy): push_gate key and audited role-token push gate (gh:#6313) (#6317)

### Fixed
- fix: reuse matching open PRs during job finalization (#6383)
- fix(release): generate the README collected test count (#6358)
- fix(db): repair schema changes skipped by migration collisions (#6367)
- fix(dispatch): resolve models for the selected harness (#6356)
- test(status): derive drift sentinel timestamp from current UTC time (#6368)
- fix: accept PR verification JSON alongside stall diagnostics while keeping the QA merge gate fail-closed (#6362)
- fix: persist PR numbers in dispatch cost capture (#6355)
- fix(dispatch): reject unknown explicit story IDs (gh:#6341) (#6351)
- fix(jobs): daemon env sanitation, durable log lookup, keep exit 0 (gh:#6135) (#6349)
- fix(verify): preserve unknown gh state, capture stderr, expand transcript regex, parse local started_at (gh:#6135) (#6346)
- fix: keep stall diagnostics out of QA gate JSON (#6348)
- fix: deduplicate and cap sentinel alerts (#6345)
- fix(jobs): skip settled and old records during reconciliation (#6344)
- fix(live-30): shared stable import-root helper for Vizor daemon and dispatch env (gh:#5144) (#6337)
- fix(jobs): finalize completed daemon jobs before verification (gh:#6020) (#6336)
- fix(dispatch): ask final-result harnesses for task receipt only in final response (#6333)
- fix(jobs): finalize completed worktree jobs before effect verification (gh:#6020) (#6334)
- fix(routing): add capability_ratings.task_type axis and repoint LiveQueryRouter (T1, gh:#6184) (#6331)
- fix(daemon): refresh GitHub tokens on first loop iteration (#6329)
- fix(migrations): add missing fallback_pending column to review_attempts (#6330)
- fix(muse): durable arc shipped state for release closeout (gh:#6304 option A) (#6323)
- fix: persist PR review cycles during checks (#6309)
- fix(release): run synlynk release from a pipx install (gh:#6264) (#6305)
- fix: keep decision records repository-relative (#6306)
- fix: define release anchor for roadmap reassign (#6296)

### Changed
- docs: sync README test count for v0.41.7 (#6385)
- docs: track broken documentation paths (#6378)
- docs: sync README collected test count to 8935 (#6353)
- docs: continuous eval Phase 1 plan and spec approval header (gh:#5928) (#6354)
- docs: record investigations into review dispatch failures and CI hangs (#6332)
- docs: quota-aware scheduler spec and plan (gh:#6184) (#6328)
- chore(charters): align PM, TPM, MAINTAINER charters (gh:#6318, #6319, #6321) (#6326)
- ci: add fail-fast and dependency caching to the test workflow (#6327)
- docs: charter review brainstorm and owner decisions (gh:#6316) (#6325)
- test: stabilize flaky tests from the Muse calibration pass (#6322)
- chore: plan status header check script (Muse calibration) (#6315)
- refactor: simplify decision path code (#6314)
- docs: add Troubleshooting to state-db disaster-recovery runbook (#6312)
- test: edge-case coverage for decision_paths (Muse calibration) (#6311)
- docs: backfill plan status headers (gh:#6153) (#6310, #6302, #6300, #6301, #6299, #6295, #6294, #6293, #6292)

---

## [v0.41.6] - 2026-12-28
### Added
- feat(muse): Muse calibration epic roll-up — calibration guide and reports, CLI smoke and worktree audit scripts, print stylesheet, roadmap migration refactor, and unit coverage suites (goal-d407aadc) (#6257)

### Fixed
- fix(surface): preserve existing surface configs and merge managed harness instructions non-destructively (gh:#6258) (#6260)
- fix(registry): refuse to register temp, root, and worktree paths (gh:#6261) (#6265)
- fix(costs): coalesce NULL actual_usd in check_budgets() so subscription rows no longer raise TypeError (gh:#6198) (#6287)
- test(sentinel): use recent alert timestamps in the dedupe test so it no longer fails once the fixed 2026-07-01 stamps age out of the alert window (gh:#6289) (#6290)
- fix(tests): stabilize flaky tests (`test_bridge_recovers_after_real_bounded_queue_overflow`, `test_cmd_migrate_locks_all_four_generated_docs`, `test_stop_incremental_append_is_fast_on_a_realistic_large_transcript`) (#6266, #6267, #6269)

### Changed
- docs: docs hygiene batch 3 under `docs/` (gh:#6153) (#6268)
- ci: drop macOS Python 3.10 leg that times out on main (gh:#6220) (#6283)

---

## [v0.41.5] - 2026-12-27
### Added
- feat: issue-first planning foundation, plan registry, consolidation, ingest and publish, with the `synlynk plan` command (gh:#6078) (#6230, #6240)
- feat: durable autonomy tick in the daemon wake cycle (story-a93c8470) (#6217)
- feat: non-destructive fleet upgrade for adopted repos (#6229)

### Fixed
- fix: standing release envelope fails closed (story-4a378716) (#6215)

### Changed
- docs: backfill status headers on 75 plans (gh:#6153, batches 1-3) (#6222, #6224, #6227)
- test: extend capability_tasks, role activation seed and git_ref_lock coverage (#6225, #6226, #6228)
- release: v0.41.5 epic roll-up of the five lane PRs above (#6252)

---

## [v0.41.4] - 2026-12-26
### Added
- feat: epic integration branch support, `dispatch --base epic/<name>` and `synlynk epic open|rollup` (#6207)
- feat: observe-only terminal label mismatch report, `synlynk jobs label-eval` (#6205)
- ci: run tests on PRs into epic/** branches (#6206)

### Fixed
- fix: daemon heartbeat freeze when reconcile raises (gh:#6176) (#6202)
- fix: release coordinator attempt when capacity preflight rejects dispatch (gh:#6194) (#6204)
- fix: stop prompt wording from inflating dispatch token estimates (#6201)
- fix: coalesce NULL actual_usd in check_budgets Payment Models rollup (#6199)

### Documentation
- docs: GA autonomy ladder spec, plan and DECIDE record (gh:#6197) (#6200)
- docs: regenerate v0.41.3 docs bundle PDFs (#6193)
- docs: codify release roles (pm cuts, dev prepares, qa merges and publishes) (#6189)

## [v0.41.3] - 2026-12-26
### Added
- feat(charters): sweep roles must declare archetype and SFIA category/level (S3) (#6180)
- feat(sweeps): MAINTAINER hygiene observe, report-only (S6, gh:#5886) (#6183)
- feat(sweeps): detect stalled cycles and permission drift (#6186)
- feat(eval): verify terminal job labels against observed effects (#6185)
- feat(maintainer): dry-run close-rule guard rails (S5, gh:#5886) (#6182)
- feat(eval): eval_stage_event and eval_finding trace tables (eval P1-1) (#6181)
- feat(sweeps): shared sweep_runs ledger and cycle wrapper (S1, gh:#5886) (#6179)
- feat(init): copy-install the native skill pack into host skill trees (T27) (#6167)
- feat(cli): synlynk proposal verbs as Proposal Studio wrappers (T26) (#6166)
- feat: decide --goal and goal link --decision (gh:#5792) (#6139)
- feat: wire roadmap drop and goal place CLI (gh:#6127) (#6138)
- feat: goal place --post-launch (gh:#6127) (#6137)
- feat: roadmap drop command (gh:#6127 Task 1) (#6136)
- feat: transaction-aware flow_control.record_event_in (gh:#6127) (#6131)
- feat(docs): add live-intent, future-intent, retired doc statuses (#6126)
- feat(worktree): add skills/ to mandatory sparse-checkout cone dirs (#6125)
- feat(skills): inaugural reference ceremony - release-conductor progressive-disclosure skill (gh:#3011) (#5607)
- feat: observe structured Claude receipt evidence (#5750)
- feat: synlynk docs backfill (gh:#6090 step 3) (#6101)
- feat: doc status front matter schema and validator (story-f5e1ef75) (#6098)
- feat: add mobile competency verification coverage (#6075)
- feat: add mobile monetization guidance (#6072)
- feat: add mobile marketing guidance (#6071)
- feat: add mobile store submission guidance (#6070)

### Fixed
- fix(dispatch): cap Agy review print-timeout at 10m (gh:#6168 fix 5) (#6178)
- fix(jobs): distinct already_done outcome for confirmed-merged noop jobs (gh:#6168 fix 2) (#6173)
- fix(dispatch): warn, never block, when a dispatched story already has a merged PR (gh:#6168 fix 3) (#6175)
- fix(jobs): persist raw job logs outside the worktree (gh:#6168 fix 1) (#6170)
- fix(dispatch): forced harness fails closed on startup failure (gh:#2541) (#6164)
- fix(roadmap-drift): exempt shipped/archived/cancelled goals from drift gate (gh:#6114 option C) (#6165)
- fix(ci): scope spec and plan diffs to document tests (#6151)
- fix(models): Agy catalog Gemini-only by construction (gh:#6109) (#6141)
- fix: owner exception, allow forced Muse review dispatch (#6110)
- fix: materialize live roadmap stories for todo generation (#6106)
- fix: Implement story-e83f634b per docs/superpowers/specs/ (job-d250bbe1) (#6100)
- fix: roadmap add --goal-id places an existing goal (#5971) (#6095)
- fix(pack): mobile_applications 1.1.0 real rule_verification sources (#6081) (#6093)
- fix: supersede held stale release proposals (story-b40af0e6) (#6091)
- fix: decide panel budget guard and cost logging (gh:#346) (#6068)
- fix: preserve peer goals in shared roadmap arcs (#6064)
- fix slow CLI: jobs/status render from state.db without gh, defer todo.md regen (gh:#5930) (#6060)

### Changed
- docs: sync README collected test count to 8507 (v0.41.3 check-docs) (#6188)
- docs: decision placing goal-e262d406 on arc v0.41.3 (gh:#6171) (#6177)
- docs: v0.41.3 sweeps operational spec and plan (gh:#5886) (#6174)
- test: unit tests for capability_tasks (Muse calibration) (#6161)
- test: unit tests for git_ref_lock (Muse calibration) (#6159)
- test: unit tests for role_activation_seed (Muse calibration) (#6160)
- docs: WINGMAN activation implementation plan (gh:#6083) (#6156)
- build(deps): Bump domutils and @11ty/eleventy in /website (#6152)
- docs: redact customer-specific detail from Bifrost strategy (gh:#6096) (#6146)
- docs: redact customer name from RCA and book draft (gh:#6096) (#6147)
- docs: DECIDE panel records for 7 roadmap arcs (gh:#6114) (#6144)
- docs: devlog checkpoint 2026-12-24 (#6140)
- docs: roadmap drop + post-launch spec amendment and plan (gh:#6127) (#6130)
- docs: roadmap drop and goal post-launch spec proposal (gh:#6127) (#6129)
- docs(skills): author the five added Stage 0 skills (native skill Task 25) (#6128)
- docs: Bifrost gateway strategy proposal (gh:#6096) (#6122)
- docs: MAINTAINER generalisation design stub (gh:#6119) (#6120)
- docs: MAINTAINER measurement baseline snapshot (gh:#6117) (#6118)
- docs: archive staged cost-archive changes from stale muse-gate worktree (gh:#6113) (#6121)
- docs(governance): recreate release-implementation-protocol and v0.26.9/v0.26.10 specs from #2640 (#5611)
- docs: DECIDE record for Native Skill roadmap placement (gh:#5371) (#6103)
- ci: docs index freshness helper and policy toggle (observe), workflow wiring pending (#6102)
- docs: doc status headers and generated index spec (gh:#6090) (#6094)
- docs: add draft 2026 year-in-review milestone retrospective (#6080)
- docs: planning plan Task 7b and recorded deferrals (#6078) (#6085)
- docs: issue-first planning workflow implementation plan (gh:#6078) (#6082)
- docs: release sequence revision v0.41.3 to GA (proposal) (#6066)
- docs: plan Goals v2 rollout (#6065)
- docs: audit Goals v2 readers and writers (#6063)
- docs: external lanes node setup checklist (gh:#6055) (#6057)
- docs: external lanes as separately shipped packages strategy proposal (#6056)

## [v0.41.2] - 2026-12-19
### Added
- feat(domain-pack): mobile_applications 1.1.0 v4 grounding graph draft (G6) (#6026)
- feat(coordination): acceptance run and pilot enablement (#6023)
- feat(domain-pack): rework Creator and Updater onto v4 graph and eval gate (story-fbd99730) (#6025)
- feat(domain-pack): add v4 release eval gate (story G4) (#6022)
- feat(domain-pack): add v4 content pipeline and gold-key tooling (G3) (#6019)
- feat(domain-pack): v4 graph query, explain, and prompt integration (story G2) (#6017)
- feat(domain-pack): add schema v4 grounding graph, link_blocks, and tools (#6015)
- feat(coordination): ordered write reservations and effects journal (ledger PR-5) (#6013)
- feat(coordination): fencing, launch intent and worker-start CAS (ledger PR-4) (#6010)
- feat: session registry and 60s heartbeat (coordination ledger PR-3) (#6004)
- feat(coordination): planning overlap evidence and promotion CAS (ledger PR-6) (#6005)
- feat(coordination): ledger schema, incarnation and pilot config (#5999)
### Fixed
- fix(domain-pack): cover cross-platform mobile frameworks (#6054)
- fix: retain aged weekly quota until reset (#6053)
- fix: enforce VS Code extension version parity with release tag (gh:#6044) (#6050)
- fix: gh:#6033 coverage area 1 of 5 for the mobile_applica (job-3ccd5ea2) (#6049)
- fix: refresh release tag annotation before validation (#6045)
- fix(domain-pack): document tool prerequisites and verify gaps for mobile_applications 1.1.0 (#6035)
- fix: exempt shipped arcs and done goals from ARC_NO_DECISION (gh:#5962) (#6027)
- fix: dispatch tier-table defects and Haiku implement guard (P1/P2) (#6021)
- fix(domain): resolve four runtime defects in mobile_applications pack (G0) (#6016)
- fix(coordination): atomic admission with in-transaction alias resolution (PM sweep PR-2) (#6002)
- fix: leave release completion to CI (#5998)
### Changed
- docs: roadmap drift resolution table proposal (gh:#5962) (#6014)
- docs: Goals v2 proposal (standing goals, ledger, measures, IBPD link) (#6029)
- docs: proposal - dispatch complexity score and quota exclusion (P3+P8) (#6028)
- docs: dispatch model-fit audit (last 100 jobs) (#6018)
- docs: domain pack v4 graph-first grounding spec (proposal) (#6006)
- docs: decision-request issue template, controls and workflow (proposal) (#6012)
- docs: quota capture and pace-based throttling proposal (#6009)
- docs: native skill placement DECIDE records (gh:#5371) (#6008)
- docs: sweep roles mechanism decision brief and DECIDE records (gh:#6000) (#6001)

---

## [v0.41.1] - 2026-12-18
### Added
- feat: domain pack updater and rollback (gh:#5339) (#5979)
- feat: deterministic locked domain pack composition (gh:#5339) (#5976)
- feat: domain pack taxonomy and compatibility ranges (gh:#5339) (#5975)
### Fixed
- fix: release auto-publish pushes release commit, is resumable and scoped; dry-run read-only (gh:#5868, #5869, #5870) (#5991)
- fix: Task 5: CLI wiring & FinOps telemetry event emission (job-13ec6df0) (#5497)
- fix: Roadmap v0.27.2: Marketplace distribution (job-2b26f974) (#5672)
- fix: Roadmap v0.28.1: Capability crawler, index, and GTM (job-0a47fe62) (#5671)
- fix: Roadmap v0.25.2: Model catalog recovery (job-4d5e57fd) (#5677)
- fix: Enterprise team workspace state synchronization and (job-3f2d5b12) (#5682)
- fix: Track 2: CLI Surface & Taxonomy consolidation into C (job-a902d2b5) (#5669)
- fix: Implement Task 5 of docs/superpowers/plans/2026-12-1 (job-d5dda85b) (#5980)
- fix: Implement Task 3 of docs/superpowers/plans/2026-12-1 (job-f5aed260) (#5978)
- fix: exclude done/historical goals from placement drift (gh:#5962) (#5972)
- fix: treat post-launch goals as placed in drift check (#5967)
- fix: daemon status token age, EMFILE handling, progress heartbeat (gh:#5656) (#5957)
- fix: require published reviews on blocked CI (#5920)
- fix: restore remote release tag before approval checks (#5954)
### Changed
- docs: record DECIDE panel on conformance-gated routing (gh:#5992) (#5993)
- docs: conductor reconciliation and revised roadmap sequence (gh:#5895, #5886, #5986) (#5990)
- docs: devlog for PM session 9c48d081 close-out (#5988)
- docs: pack content eval decision and mobile_applications independent review (gh:#5339) (#5981)
- docs: Domain Pack Creator and Updater plan (proposal, gh:#5339) (#5969)
- chore: archive four orphaned job worktrees before removal (#5973)
- docs: record DECIDE panel for roadmap drift resolution (gh:#5962) (#5970)
- docs: spec for TPM stage and supersede release proposals (gh:#5950, #5951, #5952) (#5953)
- docs: archive orphan dispatch investigations before worktree removal (#5963)
- docs: archive lookup design (gh:#5922) (#5924)
- docs: record Domain Pack Creator DECIDE panel and owner sign-off (#5965)
- docs: archive PR #5863 UX trial dispatch output before closing (#5964)
- docs(decisions): record Muse shadow-guard decide panel and #5826 addendum (#5840)
- docs: contributor lanes, repo organization and central capacity strategy (#5955)
- docs: Native Skill plan reconciliation proposal (gh:#5371) (#5959)
- docs: record DECIDE panel decision on Native Skill surface and arc placement (gh:#5371) (#5956)
- docs: domain pack creator and updater spec proposal (#5960)
- docs: velocity retrospective reports and synthesis (gh:#5926) (#5927)
- docs: continuous eval framework design (Phase 1) (#5929)
- docs: v0.41.0 release retro and autonomy recovery plan (gh:#5895) (#5949)

---

## [v0.41.0] - 2026-12-15

### Added
- **Pipeline Flow Control & `MAINTAINER` Node Health:** `L1/L2/L3` tiered worktree hygiene with zero-loss quarantine bundles (`synlynk/worktree_hygiene.py`), per-stage cycle SLA tracking with quota-exhaustion pause (`synlynk/cycle_sla.py`), disk/log/pytest-tmp node health (`synlynk/node_health.py`), and observe-first worktree prune, review fallback, WIP limit, and stale PR sweep (`#5786`–`#5789`, `#5791`, `#5843`, `#5866`, `#5872`–`#5874`).
- **10× Sparse-Worktree Optimization & Circuit Breaker:** Shared `.synlynk/` graph cache symlinks, targeted `--no-cone` scoping, and pre-dispatch disk/worktree circuit breaker (`synlynk/dispatch_circuit_breaker.py`, `synlynk/worktree_sparse.py`, `#5778` / `#5790`).
- **Muse Par/Shadow Calibration:** Shadow-review schema and command, structural block on shadow approve/merge, dispatch permission profiles, model rates, and `--trust-workspace` dispatch (`#5828`, `#5830`–`#5832`, `#5849`, `#5857`–`#5858`, `#5865`, `#5882`).
- **Skills Tree & Trigger Registry:** Salvaged 18-skill `skills/synlynk/` tree (`#5766`), trigger-registry pre-commit hook and tier-scoped phrases (`#5769`, `#5770`), and revised Native Skill Surface design (`#5841`).
- **Governed Release Approval Gate (`gh:#5895`):** Release publication is routed through an owner-approved gate instead of a hand-edited hold. Pure approval evaluator (`#5897`), `release_approvals` audit-mirror migration (`#5898`), gate config with mode `off|dry_run|enforce` defaulting to `off` (`#5899`), read-only GitHub approval verifier (`#5901`), atomic release claim/done refs (`#5902`), `synlynk release request-approval` (`#5903`), publication routed through the gate (`#5904`), CI `approval-check` replacing the `publication-hold` job (`#5906`), and the operator runbook plus `synlynk doctor --version` check (`#5931`). Design: `#5896`. The gate ships in `dry_run`; moving it to `enforce` and publishing remain an owner-only step.

### Changed
- Speed up the database-isolation test guard on Python 3.10 by caching AST source lines (#3079).
- Defer `synlynk status` worktree inspection to `synlynk worktree audit` (`#5772`).
- Enable the release approval gate in `dry_run` with the owner as the sole approver (`#5934`); README collected-test count updated for the release (`#5937`).

### Fixed
- **Release-pipeline hardening (in progress — publication held closed by design):** Automated release publication remains held closed by design (`assert_release_publication_enabled()` in `synlynk/release_sop.py` and CI `publication-hold` guards, `#5713`, `#5714`), with PR `#5701` and `gh:#5706` coordinator controls still pending. Merged on `origin/main`: commit release metadata before tagging and gate publication on the release commit (`#5690` / `#5864`), strict release tag parsing and pagination (`#5692` / `#5861`), explicit `release-pypi` `guard-no-op` outcome (`#5694` / `#5867`), and scoped roadmap drift checks (`#5860`).
- Check dispatch capacity against the assembled prompt rather than a stale global context snapshot (#5599).
- Dynamic UTC timestamps in sentinel e2e tests (`#5782`) and role-identity finalized branch pushes (`#5773`).
- Release approval gate fixes: `release --dry-run` now runs the approval verifier read-only (`#5933`); the approval-ticket lookup is bounded by a `release-approval` label filter instead of scanning every repo issue, which previously always timed out, and `request-approval` creates the label if missing (`#5941`, `gh:#5939`).
- Add the terminal-outbox migration and reconcile merged PR state (`#5605`); migrate the backlog `priority` column (`#5909`); record TPM sweep failure reasons (`#5910`) and restrict TPM drafts to attributable backlog intake (`#5911`); add swarm watchdogs, teardown and results harvesting (`#5495`) and vertical swarm-host worktree striping and sizing (`#5496`).
- Docs: Muse shadow-review wiring spec and plan (`#5900`, `#5905`), task-type ownership registry design (`#5912`), archive of 139 unmerged worktrees before pruning (`#5915`).

## [v0.40.0] - 2026-11-30
### Added
- feat(domain): DomainPackV2 typed dataclass schema and validator (synlynk/domain_pack_schema.py) (#5581)
- feat(scan): Stack fingerprint scanning extensions in scan.py and repo_classifier.py (#5585)
- feat(domain): Reference domain pack mobile_applications.json and pack loader in synlynk/domain_pack_loader.py (#5587)
- feat(domain): SWE heuristics regression oracle in software_generic.json (#5588)
- feat(domain): Tri-Graph compilation and cross-indexing (synlynk/domaingraph.py) (#5589)
- feat(pack): Prompt sub-slice injection with $\le 1,500$ token hard ceiling (synlynk/pack.py) (#5590)
- feat(domain): CLI surface for domain list, inspect, and status (synlynk/domain_cli.py) (#5591)
- docs: Master architecture review and four-track reconciliation (Levels 1-3) (#5592)
### Fixed
- fix(tpm): exclude completed stories from _ready_stories() to avoid permanent proposal suppression (#5593, #5594)
- fix(tpm): map story role to role_task_type_compat authorized task_type in run_sweep_pass() (#5572, #5594)
- fix(daemon): autonomous comment ingestion for /approve (#5582)

---

## [v0.39.6] - 2026-11-26
### Added
- feat(viz): generalize Roadmap Studio into multi-source Proposal Studio (#5568)
- feat(viz): generic Role Operations Panel for Agent Studio + Overview widget (#5567)
- feat(cli): add 'synlynk maintainer wake' subcommand (#5564)
- feat(maintainer): gate a Slack push on promotion via notify_slack setting (#5563)
- feat(maintainer): register fence-hint contributor for pending proposals (#5562)
- feat(maintainer): wire run_maintainer_wake_cycle into scheduler triage pass (#5561)
- feat(maintainer): run_maintainer_wake_cycle acts on triage/burndown/sweep findings (#5560)
- feat(maintainer): evidence-weighted proximal selection with tier provenance (#5559)
- feat(maintainer): role-aware action registry with typed FieldSpec (#5558)
### Fixed
- fix(onboarding): add maintainer to GitHub App identity roles_info (#5566)
### Changed
- ci: add nightly + manual GitHub Actions trigger for Maintainer's wake cycle (#5565)
- refactor(maintainer): cluster_open_issues and is_issue_remediated read taxonomy from config (#5557)

---

## [v0.39.1] - 2026-11-24
### Added
- **Hetzner Cloud Swarm Runner Driver & Vertical Host Orchestration (#5360, PR #5464):**
  - Native stdlib-only REST client `HetznerRunnerDriver` in `synlynk/runners/hetzner.py` supporting dynamic cloud server provisioning (`cpx21`, `cpx31`, `cpx51`, `cax41`).
  - Dual-mode `synlynk swarm lease` CLI supporting Direct BYOT and Hosted Centralized Relay Dispatch.
  - Scale-to-zero triple-layer watchdogs (idle timeout, dead-agent watchdog, and max-duration circuit-breaker).
  - GitHub Actions orchestrator workflow template `.github/workflows/swarm-lease.yml`.

---

## [v0.39.0] - 2026-11-23
### Added
- **Hardened FTUE Wizard & Vizor HUD (#5413, #5302, PRs #5426, #5428, #5430, #5432, #5436, #5437):**
  - Zero-harness OpenRouter BYOK fallback in Screen 1 when 0 CLIs are on PATH (`story-ftue-01`).
  - Multi-digit index picker and repo scan in `synlynk/wizard.py` (`story-ftue-02`).
  - CWD guards refusing init in tool checkouts (`story-ftue-03`).
  - Atomic workspace commitment preserving configured workspace name with zero disk writes on failed dispatch (`story-ftue-04`).
  - Personal edition bypass of GOVERNS enforce with synthetic first-win story bypass (`story-ftue-05`).
  - Universal proxy env passthrough and self-healing tool `synlynk onboard repair` (`story-ftue-06`).
- **Bug-Report Intake & Flight Recorder (#5419, PRs #5427, #5429, #5431):**
  - Canonical allowlist bundle collector in `synlynk/report_bundle.py` with schema hashing and fingerprinting.
  - Ring-buffer flight recorder in `synlynk/flight_recorder.py` (`.synlynk/flight.jsonl`).
  - Interactive preview and whole-body secret scan in `synlynk/report_scan.py`.
- **Standalone Modular Ecosystem Suite & Law 3 Tier 3 Promotion (PR #5463):**
  - 5 standalone, zero-dependency packages in `packages/`: `tokenprice`, `tokentrail`, `worktree-lease`, `harness-spec`, `token-breaker`.
  - Promoted Constitutional Law 3 to `DeliveryTier.INJECTED` with cost provenance gates.
- **Core Data Integrity Remediations (PR #5462):**
  - Pre-drop preservation in `synlynk/db_schema.py` auto-inserting unplaced legacy arcs/phases into `goals` (gh:#5443).
  - Story arc version resolution in `synlynk/gh_sync.py` and `synlynk/gh_sync_backfill.py` resolving milestones across multi-story arcs (gh:#5434).
  - Cascading timeout and terminal error transitions in `synlynk/jobs.py`.
  - Scheduler replay atomic reservation constraint in `synlynk/scheduler.py`.

---

## [v0.38.3] - 2026-11-20
### Added
- **Harness Parity Phase 3: Live Routing & Manifest Mechanics (#5369, #5389, PR #5395):**
  - Live query routing engine (`synlynk/routing.py`, `LiveQueryRouter`) ranking eligible execution harnesses using a 14-day rolling window of empirical capability ratings and cost history, falling back to rotation state (`m0035_routing_rotation_state`).
  - Autonomous harness manifest schema and validation subsystem (`synlynk/harness_manifest.py`) discovering and attesting version hashes, execution contracts, tool support, and billing models.
  - New CLI commands `synlynk harness onboard` and `synlynk harness probe` for dynamic harness introspection.
  - Automated CLI-version-hash preflight rediscovery during dispatch, sentinel site audits, and fail-closed gates for local harness rerouting (`--allow-reroute`).
  - Attribution threading and database migration `m0036_requested_harness_attribution` recording `requested_harness` alongside executing harness in `cost_entries` and `capability_ratings`.
- **Goal-Aware Release Packaging & Plan Mining (#5372, PR #5392):**
  - Uncapped top-level task mining in `synlynk/backlog.py` (`mine_specs_and_decisions()`), extracting full atomic task plans from specification headers.
  - Goal-aware release proposal packaging (`_resolve_packaging_target()` in `synlynk/tpm_sweep.py`) clustering up to 12 active constituent stories under strategic roadmap arcs per decisions `dec-fcec4295` and `dec-db39a676`.

### Fixed
- **Billing & Verification Safeguards (PR #5395, PR #5369):**
  - Fixed Muse billing rate lookup falling back to subscription defaults under standard configuration.
  - Hardened concurrent SQLite schema updates (`_add_column_if_missing`) against thread-contention locks.
  - Fixed roadmap drift verification on pull requests lacking decision record modifications.

---

## [v0.38.2] - 2026-11-19
### Added
- **Intent Capture Primitive (#5247, PR #5382):**
  - Foundational intent capture primitive in `synlynk/intent.py` supporting semantic matching across goals, stories, roadmap phases, docgraph, and impact AST graph (`story-intent-cap`).
  - Added CLI commands `synlynk intent capture "<text>"` and `synlynk intent list` in `synlynk/cli.py`.
  - Added authenticated Vizor endpoint `POST /api/intent/capture` in `synlynk/viz/write_routes.py` and "Flag as Intent" card action in `synlynk/viz/chrome.py`.
  - Integrated GitHub issue and free-text comment polling into `run_tpm_wake_cycle()` in `synlynk/tpm_sweep.py`.
- **Remote Operations & Disaster Recovery (#5127, #5131, PRs #5377, #5378):**
  - Autonomous DR restore verification script for remote node environments (`story-18c543ac`, PR #5377).
  - GitHub Actions trigger workflow for remote node on EC2 ephemeral host (`story-9069164d`, PR #5378).

### Fixed
- **Harness Review & Discovery Governance (#5370, PRs #5364, #5376):**
  - Solo-harness-account carve-out preventing deadlock when `cross_harness_review_required` is enforced (`story-e31784d1`, PR #5376).
  - LIVE-33 RCA addressing onboarding session dispatch order, publication verification, and sovereign runner discovery (`story-f15b99eb`, PR #5364).
  - Daemon and subprocess PATH augmentation for harness binary discovery (`#5375`).

---

## [v0.38.1] - 2026-11-17
### Added
- **Roadmap Studio Drag/Drop & Dynamic Bookends (#5338, PRs #5344, #5346, #5347, #5348):**
  - Interactive Vizor drag-and-drop proposal controls over TPM-sweep release proposals (`story-058d77e0`).
  - Dynamic `bookend_mtd`, `bookend_today`, and `bookend_horizon` in `synlynk/tpm_sweep.py` derived from git tags, merged PRs, and upcoming proposals, eliminating static fallbacks (`story-7d4e5129`, PR #5346).
  - Thematic candidate story clustering in TPM proposal sweep pass (`story-7d4e5129`, PR #5346).
  - Route validation test suite covering 6 Roadmap Studio write routes (`/approve`, `/hold`, `/revise`, `/drop`, `/reorder`, `/pin`) with atomic rollback verification (`story-8f3a9102`, PR #5344).
  - UX 1.0 Phase 3b: Vizor first-visit underused feature alert banner and dismiss controls (`story-d4b40958`, PR #5348).

### Fixed
- **CLI & Concurrency Hardening (#3978, PR #5347):**
  - Handled `EOFError` and `KeyboardInterrupt` gracefully on non-interactive `synlynk viz --serve` invocations (`story-c822fd03`, PR #5347).
  - Hardened SQLite migrations (`m0032`, `m0033`, `m0034`) against concurrent worker initialization race conditions (`OperationalError: duplicate column name`).

## [v0.38.0] - 2026-11-17
### Added
- **FinOps Dual-Ledger Telemetry & Autonomous Daemon Resilience (#5328, #5331, #5333):**
  - Decoupled autonomous heal (`cmd_heal`) and TPM wake (`run_tpm_wake_cycle`) loops in `synlynk/daemon.py` ensuring continuous loop execution.
  - Guarded role authority checks in `synlynk/tpm_sweep.py` preventing unhandled dispatch exceptions on non-dev roles.
  - Added `status='resolved'` proposal handling in `check_and_trigger_post_release()` for automated release ceremony execution.
  - Shipped dual-ledger token calibration, dynamic burn-rate multipliers, and turn-usage JSON migration.

## [v0.37.0] - 2026-11-16
### Added
- **Universal GOVERNS Enforcement & Preflight Gate (#5119, #1990, PR #5316):**
  - Fail-closed preflight enforcement gate in `synlynk/dispatch.py` rejecting unlinked dispatches with sentinel `GOVERNS_LINKAGE_MISSING` unless anchored via `--story`, `--issue`, or `--pr`.
  - Promoted `governs_authority.require_linked_goal_mode` from `"observe"` to `"enforce"` in `.synlynk/policy.json`.
  - Added continuous loop goal health check (`_hc_loop_goals_operating_stories`) in `synlynk/doctor.py` and `find_unstaffed_loop_goals` in `synlynk/tpm_sweep.py`, ensuring all active `kind="loop"` goals possess an active operating story.
  - Fail-closed `synlynk pr check` gate verified blocking PR merge on unlinked jobs.

### Fixed
- **FTUE & Provider Discovery Hardening (#5297, #5298, #5299, PR #5303):**
  - Fixed pre-dispatch database reconciliation lock side effects on clean repositories during `synlynk init --dry-run`.
  - Added full environment variable passthrough allowlist in `_constants.py` for the Claude harness (`ANTHROPIC_BASE_URL`, `CLAUDE_CONFIG_DIR`), unblocking local gateways and custom model proxies.
  - Resolved `[unknown]` job ID rendering in launch wizard output.
- **Workspace Registry & Navigation Defense (#5305, PR #5306):**
  - Added `synlynk registry prune` with confirmed counts and `--dry-run` to clean dead workspace references.
  - Filtered Vizor workspace navigation to active products with verified on-disk repositories.
- **Vizor UI Resilience & Organogram (#5308, #5309, PRs #5309, #5310):**
  - Dynamic organogram rendering across all active workspace agents in `synlynk/viz/organogram.py`.
  - Graceful handling of null efficiency capacity budgets in `synlynk/viz/efficiency.py`.


## [v0.36.0] - 2026-11-14
### Added
- **Intent-Based Product Development (IBPD) Engine (Track 4 / Spec #12) (#5247):**
  - Implemented Master Roadmap Phase 3 Self-Serve Tiered Delivery Ladder in `synlynk/ibpd.py` formalizing trust progression across Tier 1 (Self-Serve), Tier 2 (Assisted Self-Serve), and Tier 3 (Fully Managed).
  - Registered `ibpd_tier2_assisted` and `ibpd_tier3_managed` in the Editions capability registry (`synlynk/editions.py`) classified under `category: "hosted"`.
  - Added CLI surface: `synlynk ibpd status`, `synlynk ibpd tiers`, and `synlynk ibpd quote` with machine-readable `--json` output and engagement evaluation.
  - Formulated outcome-based commercial model and hardened governance guarantees (cross-harness review, zero personal token prohibition, 100% linked GOVERNS goal adherence).


## [v0.35.0] - 2026-11-14
### Added
- **Fully-Derived Roadmap: Approach C Architecture (Track 3 / Spec #11) (#5245):**
  - Eliminated structural roadmap drift by converting `roadmap_arcs` and `roadmap_phases` from static tables into dynamic SQLite VIEWs in `synlynk/db_schema.py`.
  - Moved roadmap placement identity (`arc_version`, `phase_title`, `roadmap_priority`) directly onto `goals` table with automatic dual-write migration.
  - Dynamically computes arc and phase statuses (`shipped`, `in_progress`, `planned`), target dates (`MIN(deadline)`), and narrative notes (`GROUP_CONCAT(decision_text)`).
  - Retargeted foreign keys and backfilled legacy `cost_entries.phase_id` mappings to `goals(id)` via `synlynk/roadmap_migration.py`.
  - Established `decide --record` with `--arc`, `--phase`, and `--priority` as the single authoritative writer for roadmap placement.
  - Deprecated and removed manual CLI writers (`synlynk roadmap add`, `synlynk roadmap update`) and redundant drift checks (`synlynk roadmap check`).

## [v0.34.0] - 2026-11-14
### Added
- **Synlynk Constitution & Charter Governance (Track 2 / Spec #10) (#5245):**
  - Canonical normative law registry in `synlynk/constitution.py` formalizing Asimov Laws 0–3 and the Intent-Based Engineering invariant across Delivery Tiers (Prose, Cited, Injected).
  - High-stakes Session Bearings Generator in `synlynk/bearings.py` single-sourcing session card injection from Tier 3 constitutional laws (`tpm wake`, `dispatch --as-agent`, Evidence Over Assertions).
  - Constitutional Citation Drift Gate (`check_constitution_gate` in `synlynk/constitution_gate.py` and `synlynk/pr_check.py`) auditing instruction files (`CLAUDE.md`, `GEMINI.md`, `AI_INSTRUCTIONS.md`, `AGENTS.md`) and role charters for `<!-- constitution: law-N -->` citations.
  - Policy toggle `constitution_authority.require_citation_mode` in `.synlynk/policy.json` (`observe` / `enforce`).
  - Sentinel alert and Sev1 RCA telemetry integration in `synlynk/sentinel.py` capturing `constitution_law` metadata for empirical RSI-driven instruction effectiveness scoring.

## [v0.33.0] - 2026-11-14
### Added
- **Synlynk Editions Registry & Gating Primitives (Track 1 / Spec #9) (#5245):**
  - Modular classification engine in `synlynk/editions.py` formalizing capability boundaries across Core, Opt-in, and Hosted categories by marginal cost-bearer.
  - Ordinal edition check `check_edition(config, capability_name)` across `personal` < `team` < `enterprise`.
  - Membership check `check_hosted(config, capability_name)` for cloud infrastructure bolt-ons.
  - Soft advisory configuration surface in `.synlynk/config.json` supporting additive `edition` and `hosted` keys with zero migration overhead.
  - Passive health check `_hc_editions_config` in `synlynk/doctor.py` warning on unrecognized edition tiers or unknown hosted capability keys.
  - CLI management surface `synlynk edition {show,set}` with automated default preset bundling (`DEFAULT_HOSTED_BY_EDITION`).
  - Full module and capability inventory artifacts in `docs/strategy/editions-inventory.md` and `docs/strategy/editions-inventory.json`.

## [v0.32.4] - 2026-11-12
### Added
- **Architectural Research Foundation (DECIDE dec-4e81b29a):**
  - **CoW-Sparse Virtualized Workspaces Research (#4056, PR #5222):** Formal specification for copy-on-write sparse workspaces combining EdenFS virtual filesystem layer, Sapling sparse checkouts, and ephemeral container mounting to cut multi-agent disk footprint by 88% and worktree creation latency from 1.8s to <25ms.
  - **OS-Level Sandboxing & Credential Isolation Research (#4089, PR #5223):** Architecture for multi-layered process isolation via Bubblewrap namespaces, rootless Docker, and platform-native sandboxes (`sandbox-exec`), featuring sealed ephemeral credential vaults and broker token proxying.
  - **SCIP Indexers & Tree-sitter Symbol Graphs Research (#2929, PR #5224):** Precise semantic code navigation engine integrating SCIP protobuf indexers with incremental Tree-sitter symbol graphs and Glean-compatible schema for sub-millisecond call-graph traversal in autonomous context injection.
  - **3-Way AST Semantic Merge & Speculative Rebase Research (#2844, PR #5225):** Conflict-free concurrent branch reconciliation using AST node-level 3-way semantic diffing and speculative rebase tree simulations, preventing git syntactic merge collisions across parallel agent workstreams.
  - **Distributed state.db Sync & Enterprise FinOps Research (#4010, PR #5226):** Distributed SQLite synchronization protocol utilizing LiteFS replication, CRDT conflict resolution, and gRPC relay streaming for multi-region coordination alongside hierarchical enterprise FinOps telemetry.
- **Operational Hardening & Autonomous Fleet Resilience:**
  - **Agent GitHub App Token Isolation & Role Call-Words (#5220):** Dedicated GitHub App token provisioning (`synlynk.gh_role:run_gh_as_role`) ensuring agent operations authenticate under distinct role bots (`synlynk-tpm[bot]`, `synlynk-qa[bot]`, `synlynk-architect[bot]`) rather than operator credentials, accompanied by natural `@role` call-word routing.
  - **Daemon Supervisor Resilience & Automated Interim Rollups (#5211, #5215, PR #5221, PR #5223):** Heartbeat-supervised autonomous daemon recovery, persistent PID tracking, automated post-merge proposal interim progress summaries, and resolved approval ticket compatibility.

## [v0.32.3] - 2026-11-12
### Added
- **Constitutional Spec Linter CLI (`synlynk spec lint`) (Theme 1) (#5213):**
  - Full CLI command `synlynk spec lint [--target-release <rel>] [--strict] [--json] [<path>]` enforcing frontmatter, section structure, target release alignment, and Asimov invariant checks across all living specifications.
  - Granular validation engine (`check_spec_constitutional_integrity`) evaluating YAML frontmatter, target release consistency, required sections, and constitutional boundary markers.
- **Fail-Closed Spec Gate in `synlynk pr check` (#5214):**
  - Automated pre-merge gate (`check_pr_spec_gate`) requiring every feature PR (`feat/*`) or story-linked PR to accompany an approved, lint-clean specification in `docs/superpowers/specs/`.
  - Non-zero failure blocking unauthorized drift prior to PR approval and merge.
- **Dual-Lock Document Guard for Projected 4-Docs (#5216):**
  - Automatic `0o444` read-only locking on generated workspace 4-docs (`project-docs/todo.md`, `roadmap.md`, `memory.md`, `costs.md`) post-migration to prevent accidental out-of-band edits.
  - Dual-write safety in `_write_generated_project_doc`: temporarily relaxes permissions to write reconciled projections from canonical `state.db` and restores strict `0o444` read-only protection.
- **Automated Post-Merge Story Completion Sync (#5217):**
  - Continuous event reconciliation in `_sync_merged_pr_stories` detecting story identifiers and `Closes #<issue>` directives upon PR merge.
  - Transitions matched stories to `status='done'` in canonical `state.db` and synchronizes markdown task projections without manual operator intervention.
- **Autonomous TPM Execution Loop Latency & Turn-Stall RCA (#5215):**
  - Root-cause analysis identifying turn-taking idle wait states (~92% of elapsed time) in autonomous TPM cadence; instituted high-velocity pipelined task allocation.

## [v0.32.2] - 2026-11-11
### Added
- **TPM Autonomous Operations & Human-in-the-Loop Gate (Theme 4) (#5209):**
  - Interactive comment commands grammar in `process_proposal_comments`: `/approve`, `/revise <instructions>`, `/drop <story_id>`, `/prioritize <story_id>`, `/hold`.
  - Continuous background evaluation: connected `run_tpm_wake_cycle()` to `_autonomous_tick()` in `synlynk/daemon.py`.
  - Asimov's Laws & Invariants Verification Engine (`evaluate_asimov_invariants`): verifies Laws 0 (Secrets & System Integrity), 1 (Human Sovereignty), 2 (Evidence Over Assertions), and 3 (Metered Self-Preservation / FinOps) before any task dispatch.
  - Automated backlog hygiene: `archive_superseded_stories()` auto-retires obsolete backlog items tagged with `superseded_by='dec-4e81b29a'`.
- **Roadmap Thematic Re-Prioritization & Asset Sweep (DECIDE dec-4e81b29a):**
  - Ratified authoritative execution order: **Theme 4 $\rightarrow$ Theme 1 $\rightarrow$ Theme 3 $\rightarrow$ Theme 6 $\rightarrow$ Theme 2 $\rightarrow$ Theme 5 $\rightarrow$ Theme 7**.
  - Formally retired 5 superseded specs and 2 stale strategy documents.

## [v0.32.1] - 2026-11-11
### Added
- **Document Sidecar Knowledge Graph (`.synlynk/docgraph.json`) (#5205):**
  - Sub-2-second sidecar indexing of markdown documentation, specs, and project docs without polluting core AST code graph.
  - Granular parsing for YAML frontmatter, header hierarchies, cross-document links, and code symbol references with a `reverse_code_index`.
  - Integrated `ensure_docgraph()` into `synlynk scan` and watch loops to maintain sidecar graph currency at `HEAD`.
- **Smart Auto-Update & Background Notification Engine (#5206):**
  - Non-blocking remote version discovery with 24-hour cache TTL and background notification engine (`synlynk/upgrade.py`).
  - Non-intrusive ANSI notification banner on interactive terminal commands.
  - Background hourly update check and configurable `maybe_auto_upgrade()` routine for `synlynk daemon`.
- **TPM L1_ADVISORY Release Proposals & Human Approval Gate (#5207):**
  - Automated release proposal issue generator packaging milestone tasks, role groupings, cost projections, and situational book-ends (MTD/WTD/Earlier Today).
  - Compact clickable issue formatting `[#Issue](url) (story_id)` preserving horizontal layout readability.
  - Human-in-the-loop state mutation via comment commands (`/approve`, `/revise`, `/drop`, `/prioritize`, `/hold`).
  - Configurable `max_active_proposals` gate to prevent issue clutter.
- **OpenAI-Compatible Local Endpoint Discovery (#5207):**
  - Automatic probing of active local runtimes (vLLM, Ollama, DGX Spark, LM Studio) during FTUE onboarding and periodic capability sweeps.

## [v0.32.0] - 2026-11-11
### Added
- **Sub-3k Graph-Backed Context Packager & Zero-Drift Currency Engine (#5201):**
  - Graph-backed contextual compression packing relevant AST clusters, dependencies, and interfaces into `<3,000` tokens for dispatch (`synlynk context pack`).
  - Zero-drift knowledge graph currency engine checking `.synlynk/manifest.json` and `.synlynk/graph.json` against `git rev-parse HEAD`.
  - Automatic fast-path AST re-indexing on dispatch, watch loops, and `synlynk pr check` when head commit diverges from graph version.
- **Sovereign Silicon & OpenAI-Compatible Gateway Discovery (#5202):**
  - Auto-discovery of OpenAI-compatible endpoints (`OPENAI_BASE_URL`, `SYNLYNK_LOCAL_AI_URL`, `VLLM_BASE_URL`) in `probe_local_runtimes()`.
  - Native model discovery across NVIDIA DGX Spark clusters, Linux enterprise servers, local vLLM instances, and LiteLLM proxies.
  - Automatic zero-cost local classification (`EntitlementTier.ZERO_COST_LOCAL`) with granular `discovery_source` provenance.
  - Strict non-breaking release invariant protecting existing early adopter workflows, SQLite schemas, and configuration files.
- **Governance & Master Roadmap Cadence:**
  - Ratified DECIDE panel record `dec-9b41a7c3` formalizing the 4-tier roadmap cadence, anti-drift dual-lock framework, and Sovereign Silicon expansion.


## [v0.31.0] - 2026-11-10
### Added
- feat(fleet): Autonomous Fleet Orchestrator, Archetype Abstraction & Visual Organogram (Horizon 3) (#5195)
### Fixed
- fix(vizor): resolve runpy warning, board goals, sentinel alert ages, and gantt overlap (#5194)

---

## [v0.31.0] - 2026-11-10
### Added
- feat(fleet): implement 6 universal capability-neutral archetypes in SQLite schema with 1:N cardinality and secondary hats (#5195)
- feat(domain_packs): introduce in-repo versioned domain packs (software, hitchcock, rxcc) with confirmation-gated tool baseline suggestions (#5195)
- feat(autonomy): implement 3-tier autonomy evolutionary ladder (L1 Advisory -> L2 Gated -> L3 Autonomous) with human-only promotion and Sentinel-owned automatic demotion (#5195)
- feat(tpm): integrate TPM wake cycle with earned autonomy ladder (zero dispatch in L1 Advisory, gated in L2, autonomous in L3) (#5195)
- feat(viz): deliver offline-first SVG/HTML5 visual organogram canvas at `/w/<slug>/organogram.html` (#5195)
- feat(cli): add `synlynk autonomy {status,promote,demote}` CLI surface (#5195)
### Fixed
- fix(taxonomy): add autonomy command surface to COMMAND_TAXONOMY and regenerate command reference docs (#5195)
- fix(test): scope mock_job_cost_usd in test_circuit_breaker_live19 to prevent cross-worker test bleed (#5195)

## [v0.30.0] - 2026-11-10
### Added
- feat(gateway): add synlynk configure openrouter BYOK wizard and CLI integration (#5192)
- feat(viz): Vizor Agent Role Management (Agent Studio) full delivery (#5185) (#5190)
- feat(local): add Gemma4 serving-only profile to qualified models roster (#5191)
### Fixed
- fix(vizor): populate Goal column from goals table and link cards to GitHub (#5175) (#5184)
- fix(vizor): resolve VIZOR_DAEMON_CRASHLOOP and add auto-healing (#5170) (#5182)
- fix(context): remove invalid description column query from pack and worktree queries (#5172)
- fix(instructions): prevent instructions.json timestamp churn when SHAs unchanged (#5173)
- fix(migrate): guard git rm cached in synlynk migrate against untracked project-docs (#5174)
- fix(cli): guard synlynk status OperationalError when state.db missing on fresh repo (#5166) (#5177)
### Changed
- docs(governs): land Vizor Agent Role Management (Agent Studio) spec, plan & revised roadmap (#5185) (#5189)
- docs(governs): authoritative roadmap reconciliation, decide panel dec-71b3e9a5 & opt-in telemetry spec (#5176)

---

## [v0.29.0] - 2026-11-07
### Developer Preview Release — The Full-Stack Builder & Sovereign Genesis Engine
- **Hermetic Packaging & LIVE-30 Resolution:** Hardened standalone wheel distribution and sandbox-isolated execution for `vizor_daemon` and `dispatch.py` (#5163).
- **Test Suite Hermeticity:** Virtualized identity and workspace permission checks in `synlynk/doctor.py`, guaranteeing 100% green test passes on pristine machines.
- **Sovereign Cryptographic Identity (`synlynk/crypto.py`):** Standalone Ed25519/HMAC-SHA256 identity generation with 12-word BIP-39 mnemonic recovery, anchoring sovereign biological authority over all policy and goal approvals.
- **Companion v2.1 Engine (`synlynk/companion.py`):** Ambient multi-channel co-pilot with canonical 4-part message anatomy (`[Signal]`, `[Context]`, `[Nudge]`, `[Deep Links]`), relationship ladder progression, and terminal OSC 8 clickable hyperlinks into GitHub and Vizor.
- **Generic Hint-Contributor Seam (`synlynk/fencing.py`):** Added `_HINT_CONTRIBUTORS` and `register_hint_contributor()` for modular, non-circular feature integration at task cost fences.
- **Domain Taxonomy & Fleet Recommender (`synlynk/taxonomy.py`):** Added `WORKSPACE_DOMAINS` and automated role archetype recommendations for Web, Mobile, AI/ML, Backend, and Systems workspaces.
- **The Synlynk Invariants:** Codified the 4 non-negotiable platform invariants (derived from Isaac Asimov's Laws) into the Genesis onboarding briefing.
- **Licensing:** Re-licensed Synlynk under the Apache License, Version 2.0.
- **Repo Housekeeping:** Purged 103 orphaned job worktrees and curated the repository root to canonical product files.

---

## [v0.28.5] - 2026-11-06
### Added
- feat(greenfield): implement Greenfield Genesis Engine and `synlynk new` CLI command for blank-canvas project onboarding (#5160) (#5161)
- feat(lifecycle): implement 6-stage progressive fleet assembly (Stage 0 Fleet Discovery through Stage 5 Dev & QA Micro-Cycle) (#5160) (#5161)
- feat(dilemma): introduce Genuine Dilemma Engine isolating non-trivial architectural forks and convening `synlynk decide` across harnesses (#5160) (#5161)
- feat(sync): add Multi-Channel Daily Sync engine (`synlynk sync --daily`) delivering morning standup briefings across CLI, Vizor, and Discord/Slack (#5160) (#5161)
- feat(rollup): deliver Multi-Surface Genesis Rollup Card integrating local workspace, Vizor:33333, and GitHub repositories (#5160) (#5161)
### Changed
- feat(schema): add `greenfield_sessions` SQLite schema and automated migration in `synlynk/db.py` (#5160) (#5161)
- feat(taxonomy): register `new` under Tier 0 FTUE in `synlynk/taxonomy.py` and document in command reference (#5160) (#5161)

---

## [v0.28.4] - 2026-11-06
### Added
- feat(cli): add `synlynk roadmap render` and `synlynk story sync` CLI commands for on-demand generated view refresh (#4371) (#5157)
### Changed
- feat(db): enforce single-source authority model where state.db is the sole truth; ignore generated views in git and eliminate false-positive hand-edit drift warnings (#4705) (#5157)
- feat(registry): gracefully recover canonical workspace ledger path when registry reading is restricted (#4239) (#5157)
### Fixed
- fix(hygiene): thoroughly gitignore stray state.db files, sidecars, and nested node_modules across all subtrees (#4239) (#5157)
- fix(governance): block creation of shadow state.db instances inside linked git worktrees (#4239) (#5157)

---

## [v0.28.3] - 2026-11-06
### Added
- feat(terminal): introduce `synlynk.terminal` module with OSC 8 clickable hyperlink detection and graceful plain-text fallback (#5153) (#5155)
### Changed
- feat(viz): integrate terminal hyperlink formatting into `synlynk viz` CLI output (#5153) (#5155)
- feat(auth): support standard `Authorization: Bearer <token>` session authentication alongside `X-Synlynk-Token` in `local_http_auth` (#4716) (#5153)
- feat(security): enforce local origin verification on Vizor and daemon GET/HEAD endpoints to prevent cross-origin data exposure (#4716) (#5153)
### Fixed
- fix(slack): normalize Vizor deep link URL scheme to HTTP and live port resolution, and support normalized event actions (#4806) (#5153)

---

## [v0.28.2] - 2026-11-06
### Added
- feat(probe): wire probe_binding.py into synlynk probe --deps for verified system and harness dependency auditing (#3044) (#5117)
- feat(fleet): wire fleet_templates.py into synlynk fleet list and synlynk fleet apply for curated role fleet archetypes (#4052) (#5117)
- feat(upgrade): wire version_policy.py into synlynk upgrade --all for multi-workspace version audit and safe batch updates (#2928) (#5117)
- feat(onboarding): integrate topology_discovery.py into synlynk/onboarding_state.py for evidence-scored architecture topology discovery (#2919) (#5117)
### Changed
- chore(onboarding): record first_win_loop.py fate decision, retaining it as an active core subsystem powering Stage 10 build experience micro-cycle verification (#2955) (#5117)

---

## [v0.28.1] - 2026-11-06
### Fixed
- fix(vizor): resolve durable repo root via git-common-dir in worktrees (#5144) (#5148)
- fix(viz): ensure .synlynk and viz-cache exist before starting Vizor server (#4819) (#5147)
- fix: defer dispatch when the provider credit pool or model track is exhausted (#5146)
- fix: do not blame the capability probe when routing selects another harness (#5140)
- fix: let pr check use GitHub CI when the canonical ledger is unreachable (#5139)
- fix: import synlynk from the dispatch worktree (#5138)
- fix: do not block dispatch on an unplaced phase in observe mode (#5137)
- fix: retry the lifecycle nudge when a fresh runner ledger hits disk I/O (#5136)
- fix: stop the VS Code tag job from failing before it can package (#5135)
- fix: do not fail a tag when PyPI has no trusted publisher (#5134)
- fix: stop Marketing PR Sync from failing on PR #2175 (#5133)
- fix: keep rollback stash from swallowing .synlynk outputs (#5132)
- fix: verify comment and close on the object that was written (#5125)
- fix: use story summaries as GitHub issue titles (#5124)
### Changed
- docs: RCA for LIVE-30 — Vizor daemon crash-loop recurrence, architectural root cause (#5143)
- chore(release): batten down hatches — synchronize external surfaces and docs for v0.27.5 (#5049) (#5050)

---

## [v0.27.5] - 2026-11-03
### Added
- feat(surfaces): VS Code and OpenVSX extension listing, distribution packaging, and dispatch smoke verification (v0.27.0, PR #5040)
- feat(onboarding): Quickstart engine & sub-15-minute verified first win onboarding loop (v0.27.1, PR #5042)
- feat(diagnostics): Onboarding diagnostics, prerequisite auditing, and doctor self-healing remediation paths (v0.27.2, PR #5044)
- feat(journeys): 5-way cross-harness fresh-project journey verification matrix for Claude, Codex, Agy, Grok, and Muse (v0.27.3, PR #5046)
- feat(acceptance): Developer Preview full acceptance test matrix, GOVERNS truth audit, and sentinel health sweep (v0.27.4, PR #5047)
- feat(release): Developer Preview stable release gate, package wheel verification, and human authority sign-off (v0.27.5)

---

## [v0.26.8] - 2026-11-01
### Added
- feat: Harness Context Compaction Protocol — tasks 7-11 (CLI, cost instrumentation, pack/inject) (#5018)
- feat(governs): enforce phase 115 story invariants
- feat: enforce governed goal and phase lifecycle (#5006)
- feat: quota model burn-rate weighting and estimate drift tracking (v0.26.9) (#4999)
- feat: serve slim logical community JSON on expand (#4993)
- feat: add Vizor sentinel write actions (#4991)
- feat: group Vizor sentinel alerts on Overview and SSE (#4989)
### Changed
- docs: devlog + cost housekeeping for v0.26.9/PR #4999 session (#5003)
- docs(spec): Wave D Vizor sentinel HUD (#2672) (#4985)
- chore(website): fix npm audit alerts (#4987)

---

## [v0.26.8] - 2026-11-01
### Added
- Harness Context Compaction Protocol: `synlynk context checkpoint`, an AST-grounded
  resumption-ledger devlog writer keyed by `(story_id, head_sha[, dirty_hash])`, idempotent
  on unchanged state (PR #5018).
- `synlynk context pack`/`inject`: a 5-part context-pack content model with
  `pack_token_budget` truncation, independently triggered (no implicit 75%-threshold
  monitor) (PR #5018).
- `cost_entries.compaction_event_type` column (`"checkpoint" | "pack" | NULL`) enabling
  before/after token-spend comparison for compaction events, written through the
  canonical `_insert_cost_row` write path (PR #5018).
### Changed
- Ships unconditionally in this Dev Preview — not gated behind the Configurability
  Framework, which (along with Companion v2 and Herdr Customizations) is deferred to a
  separate "Expansion Capabilities" goal/release.

## [v0.26.7] - 2026-10-31
### Added
- Vizor skinny, view-scoped payloads (PR #4963).
- Workspace-relative navigation and durable-only Hub cards (PR #4975).
- GOVERNS row Gantt (PR #4976).
- Daemon-proxied `/w/<slug>/api/*` notes and authorized POST write path (PR #4983).
### Changed
- Vizor Interactive write-path defaults GOVERNS stages to locked; Jantt remains a benchmark only.

---

## [v0.26.6] - 2026-10-29
### Added
- feat(vizor): the Vizor daemon records one heartbeat in its daemon home (`harness=vizor`, running/stale/stopped) and does not write workspace `state.db` (#2642)
- feat(vizor): `GET /api/daemon/stream` and the workspace stream send the heartbeat. The workspace stream also sends active sentinel alerts (#2642)
- feat(vizor): Overview alert rows open a read-only inspection panel, including rows refreshed by the live stream. The panel does not write `sentinel.md` or run a command (#2642)
### Changed
- The daemon returns without binding when a live pid already holds the listener, and otherwise keeps the existing memorable port ladder (#2642)

## [v0.26.5] - 2026-10-28
### Added
- feat(graphify): install falls through uv, pipx, then `pip install --user` for the `graphifyy` package. `synlynk doctor` checks the binary and installs only with `--fix graphify` (#2638)
- feat(graphify): greenfield workspaces get an empty graph and pointer; brownfield extract runs when the graph is missing or not stamped at HEAD (#2638)
- feat(graphify): context packing reads the warm traversal cache before the live walk. `synlynk maintainer sweep --refresh-graph` rebuilds the graph, cache, and mesh (#2638)
- feat(graphify): contract drift is a non-blocking sentinel, `heal --orphans` reports dead symbols, and a god-neighborhood target floors dispatch at pro unless `--model` is set (#2638)
### Changed
- The curated document sidecar stays deferred (dec-6d438fd0, goal-34c225e1, story-bae335b6). v0.26.5 does not implement it.

## [v0.26.4] - 2026-10-27
### Fixed
- fix(scheduler): gate SUPERVISED-mode daemon auto-dispatch through `can_auto_advance()` so it computes/prints the plan but halts before the `execute` stage, matching the Tri-Modal Autonomy Dial's documented semantics; previously SUPERVISED behaved identically to AUTONOMOUS (gh:#2631) (#2633)
### Verified
- Revalidated #2262 (autonomous backlog pickup pipeline) against current code — already satisfied by PR #2269; no duplicate work
- Revalidated #2553 (`SynlynkDaemon.status()` crash on missing pidfile) against current code — already satisfied by PR #2564; no duplicate work

## [v0.26.3] - 2026-10-27
### Added
- feat(claims): automatic rolling task lease acquisition and active checkout tracking wired into `synlynk story update <id> --status in_progress` (gh:#2511, #2528)
- feat(dispatch): pre-dispatch story lease verification gate refusing conflicts with active home sessions and preemption via `--override`/`--force` (gh:#2511, #2528)
- feat(dispatch): automatic recording of background dispatch worker leases in canonical `task_leases` upon task spawn (gh:#2511, #2528)
- feat(doctor): active task lease integrity diagnostic check (`_hc_task_leases_integrity`) and automated stale lease/orphaned story recovery in `synlynk doctor --fix leases` (gh:#2511, #2528)

## [v0.26.2] - 2026-10-26
### Added
- feat(doctor): multi-user CLI entrypoint integrity and PATH shadowing diagnostic check with automated remediation via `synlynk doctor --fix cli` (gh:#2624) (#2625)
- feat(packaging): user-level UID-namespaced isolation for temporary runtime files in `/tmp/synlynk-{uid}` (gh:#2624) (#2625)
- feat(ci): package E2E installation and CLI distribution verification workflow gate (`test-package-e2e`) (gh:#2624) (#2625)
### Fixed
- fix(install): audit post-install PATH precedence in `install.sh` and alert when user-local binaries are shadowed by unisolated shared paths (gh:#2624) (#2625)
- fix(upgrade): audit CLI binary precedence post-upgrade in `synlynk/upgrade.py` (gh:#2624) (#2625)
- fix(testbed): pure-Python PEP 427 wheel packaging fallback in `synlynk/testbed/installer.py` (gh:#2624) (#2625)

## [v0.26.1] - 2026-10-26
### Added
- feat(charters): Markdown-first canonical schema 2.0 unification with expanded authorities, escalation triggers, and embedded `DEFAULT_ROLE_CHARTERS` fallback (gh:#2305) (#2621)
- feat(charters): superpowers skill binding (`test-driven-development`, `systematic-debugging`, `brainstorming`) with in-flight mandatory prompt contracts and post-flight test receipt verification gates (gh:#2305) (#2621)
- feat(maintainer): autonomous Maintainer role charter and sentinel alert triage loop (`synlynk maintainer triage` / `synlynk maintainer probe`) with automated reproduction issue generation (story-2e48a8c5) (#2621)
- feat(policy): multi-harness Mode A Home Conductor authorization for Claude, Agy, Codex, and Grok with strict non-author review separation (gh:#2488) (#2621)
- docs(architecture): Google Research Harness² (arXiv:2610.14224) 8-component architecture mapping and dual-recursion Propose-Probe-Compose model (#2621)
### Fixed
- fix(session): cross-session active claim atomic flock locking preventing concurrent multi-session race collisions (gh:#2511) (#2621)
- fix(dispatch): preflight worktree collision resilience with stale orphan `job-<id>` directory pruning (gh:#2185) (#2621)
- fix(dispatch): preflight capacity gate respecting explicit `--task-type` over raw prompt regex heuristics (gh:#2233) (#2621)

## [v0.26.0] - 2026-10-26
### Added
- feat(selftest): dedicated real-launch live command selftest scenarios for long-running daemons (`watch` and `viz`) with health and port verification (gh:#422) (#2619)
- feat(sentinel): sentinel alert 30-day TTL aging, duplicate identity deduplication rollup, and file compaction (story-a4442387) (#2619)
### Fixed
- fix(daemon): daemon stop idempotence and workspace-scoped live PID resolution across unstarted, stopped, and running states (gh:#2464) (#2619)
- fix(auth): macOS Foundation/Security fork-safety flags and canonical absolute PEM resolution across worktrees (gh:#1884) (#2619)
- fix(doctor): active selftest scratch isolation with PID liveness protection and grace period against indiscriminate cleanup (gh:#2407) (#2619)

## [v0.25.6] - 2026-10-25
### Added
- feat(roadmap): transactional, policy-gated roadmap phase update and reassignment CLI/API (`synlynk roadmap update`/`reassign`) with rollback on invalid target arcs and projection rebuilds (gh:#2535) (#2615)
- feat(governance): universal 4-point attribution mandate (`goal`, `epic`, `milestone`, `arc`) across stories, design specs, and plans (#2615)
- docs(architecture): task-boundary context-pack injection architecture specification (gh:#2603) (#2615)
- docs(schedule): complete disposition lock for all 94 ticketless candidates across 24 Shipped, 44 Active Planned, and 26 Deferred Post-Preview (#2615)
### Fixed
- fix(provenance): default dispatch-side job purpose when task_type is unset and permit human attestation overrides for historical jobs (gh:#2606) (#2615)
- fix(probe): guard harness version history projection against stale sandbox-denied baselines (gh:#2566) (#2615)

## [v0.25.5] - 2026-10-25
### Fixed
- fix: decouple PR release-docs test count gate with `--pr-mode` (#2522) (#2608)
- fix: isolate selftest scratch cleanup by owner PID (#2527) (#2605)
- fix: capability-sweep calibration diff-base contamination (#2567) (#2568)
### Changed
- test(worktree): lock mandatory sparse cone paths (#2320, #2202) (#2612)
- chore(ci): scope test suite to code changes and optimize PR matrix (#2529) (#2611)

## [v0.25.4] - 2026-10-24
### Fixed
- Oracle self-transcript cross-check no longer false-negatives a genuinely successful review/merge job as `succeeded_gh_write_failed` (gh:#2309, #2594).
- `cost_entries`/`capability_ratings` attribution mismatch guard catches a dispatched job's cost row being logged against the wrong harness/role before it silently corrupts routing evidence (gh:#2547, #2598).
- Exclude synthetic `baseline_seed` calibration rows from the capability-sweep n≥5 sample gate that backs GitHub-write routing evidence, so a seeded calibration row can no longer count as a real measured sample (gh:#2547, #2600).
### Added
- `job_timing_metrics` extraction hook records structured post-job timing telemetry (active/idle seconds, self-reported vs. measured cross-check) for every dispatched job (gh:#2547, #2599).
### Changed
- `_reconcile_terminal_jobs_json` now logs and surfaces a count when it no-ops on an already-terminal `daemon_jobs` row, instead of silently doing nothing (gh:#2139, #2589).

## [v0.25.3] - 2026-10-24
### Added
- Muse authenticated, model-allowlisted, and usable at low privilege — implement/test access only, no review or GitHub-write authority until it clears the five-merged-job empirical capability bar (#2554, #2562).
### Fixed
- Keep Codex tiers when model-catalog discovery returns a single model, instead of collapsing the tier set (#2552, #2560).
- Replace the inert `pr_review_cycles` metric with `dispatch_rework_rate` so capability/cost routing proposals are no longer computed from a signal that never varied (#2551, #2563).
- Detect a silent `quality_verified` default-5.0 fallback in capability calibration results, so a missing verification signal can no longer masquerade as a real score (#2170, #2570), and use the recorded base SHA rather than a live merge-base for the calibration diff (#2567, #2568).
- Tolerate a missing daemon pidfile in `status()` instead of crashing (#2553, #2564).
### Changed
- Quota/capacity truth for Muse remains explicitly unknown rather than estimated; completing it is deferred to a separately-scoped capability sweep.
- Onboarding guide and team mode documentation (#2565).
- docs: reconcile project-docs drift stranded in stale fix/claude/2567 worktree (#2571)
- docs: implementation plan for Muse capability readiness (gh:#2554) (#2559)
- docs: Muse capability readiness design spec (gh:#2554) (#2556)
- docs: record Nikhil's v0.25.3 sign-off on two design specs (#2555)
- docs: record the shipped v0.25.2 release in roadmap bookkeeping (#2550)

---

## [v0.25.2] - 2026-10-23
### Fixed
- Rank `self_report` above `execution_log` so a scraped log row cannot outrank a probe or self-report (#2449, #2548).
- Keep execution-log ingestion on the catalog allowlist, preserve discovery provenance and timestamps, and cover Codex, Grok, Agy, Claude, and Muse resolution (#2448, #2450, #2441).
- Reject an invalid explicit `--model` before the harness starts (#2291).
- Make job terminal state follow process truth (#2530, #2539).
- Keep generated project docs and archives in the invoking worktree (#2532, #2538).
- Guard watch stale-PID cleanup so concurrent starts cannot drop a newly published PID file (#2537, #2544).
- Preserve the dispatched role on repeated cost entries for the same story (#2509, #2510).
### Changed
- Muse onboarding stays on v0.25.3. Local stays deferred (#2534).

## [v0.25.1] - 2026-10-14
### Added
- feat(db): provider-aware `harness_models` catalog — 3-column primary key `(harness_name, model_id, provider)`, rate-card columns (input/output/cache-read/cache-write/tool-use per Mtok), `complexity_tier`, `max_effort_level`, `context_window_tokens`, `discovered_at` (#2293)
- feat(models): `run_model_catalog_discovery()` generalizes live-CLI probing across all registered harnesses (not just Agy), with config-file and curated fallbacks, stale-marking for previously-seen-now-absent models, and a no-op gateway loop ready for future OpenRouter/LiteLLM wiring (#2296)
- feat(capability): 24h auto-refresh — `is_model_catalog_stale()` wired into `maybe_trigger_staleness_checks()`'s existing daemon-tick/CLI-startup trigger points, reusing `spawn_staleness_check_thread()` (#2297)
- feat(models): `resolve_tier_model()` now reads the live `harness_models` catalog first, falling back to the static seed catalog only on a fresh install; `synlynk dispatch --model <id>` validates against the live catalog before launch and fails fast with the current valid ids instead of burning a job (#2295)
### Fixed
- fix(daemon): bind root for token refresh, resolving a recurring daemon crash on `_repo_common_dir()` when invoked from a non-root worktree (gh:#2288, #2289)

> This release closes gh:#2291 — two live dispatch failures this cycle (`grok-code-fast-1` and an Agy model id both rejected as unknown) traced back to synlynk's model catalog being a static, hand-maintained list with no periodic refresh and no enforcement that dispatch actually reads a live-validated value. Both failure modes recurred again live during this same release's own PR review dispatches, underscoring the fix.

## [v0.25.0] - 2026-10-02
### Added
- feat(local): three-model roster schema supporting `Ornith-1.0-9B-4bit`, `Qwen3.6-27B-4bit`, and `Ternary-Bonsai-2-27B-mlx-2bit`
- feat(local): custom `prism-ml` loader availability detection and graceful fallback in `synlynk local doctor` and dispatch flag builder
- feat(local): platform RAM prober (`_detect_hardware_tier()`) and `synlynk local doctor --init` tier detection and model recommendation
- feat(dispatch): tier-0 zero-trust auto-routing via `synlynk dispatch auto` with health and capability score thresholding
- feat(gateway): OpenRouter universal gateway configuration preview in `.synlynk/registry.json` and `synlynk gateway probe` CLI command
- feat(docker): local model Orb Stack container image (`docker/Dockerfile.sovereign`, `docker/entrypoint.sh`, `.github/workflows/sovereign-build.yml`)
### Fixed
- fix(dispatch): isolated local model argument construction to prevent bare model names from overriding oMLX provider configuration
- fix(cli): graceful rendering of deferred dispatch job responses
- fix(local): live end-to-end dispatch validation on Apple Silicon M3 (116s execution, 0 cost, clean diff)

> *Historical Note (v0.23.0 / v0.24.0 version arc gap):* Changes planned across the v0.23.0 and v0.24.0 arcs (Graphify auto-extraction, unified canvas, boardroom governance, and local oMLX fleet) were consolidated directly into v0.25.0. Per this repo's documented Named-Release version gap policy (CLAUDE.md: "Gaps in the version arc... are acceptable — users see public history, not internal planning slots"), gaps in public release history represent internal planning slots and are preserved without retrofitting synthetic entries.

## [v0.22.0] - 2026-09-24
### Added
- feat(vizor): modern multi-workspace hub UI and /index.html routing fallback (#1758)
### Fixed
- fix(vizor): support HEAD requests in WorkspaceRoutingHandler (#1760)
- fix(core): guard DB_PATH resolution and daemon polling outside project roots (#1759)
- fix: fail dispatch early without role GitHub token (#1753)
- fix(core): guard sandbox state migration and mutex-lock vizor render context (#1733, #1750) (#1757)
- fix: backfill registry repo_path and inspect daemon install returncode (#1743, #1749) (#1756)
- fix: resolve codex config model and git worktree identity slug (#1748, #1742) (#1755)
### Changed
- docs: update devlog, costs, and memory for Sprint 3 (#1733, #1750)
- chore: deduplicate harness SOP sections (#1754)
- docs: update devlog, costs, and memory for Sprints 1 and 2
- docs: session checkpoint — LIVE-14 resolution, self-approval finding, PR #1744 audit, 3 tickets filed (#1751)
- docs: finalize v0.21.0 release entry and set daily release cadence roadmap
- chore(release): bump development version to 0.22.0-dev

---

## [v0.21.0] - 2026-09-23
### Added
- feat: Vizor cross-workspace daemon (#1744)
- feat(models): first-class model catalog, multi-track quotas, and rolling calibration engine (#1727)
- feat(testbed): wire model selection and model tiering into synthetic identities
- feat(testbed): Frontier QA Testbed engine and multi-node soak testing framework (#1719)
- feat(identity): implement 3-tier identity attribution protocol and whoami CLI (W2-T1.4)
- feat(mesh): implement AST mesh sibling worktree collision detector and preemption (W2-T1.3)
- feat(jobs): implement distributed task leases and heartbeat un-stranding in state.db (W2-T1.2)
- feat(relay): implement P2P relay event bus, WS/NATS framing, and peer forwarding (W2-T1.1)
- feat(release): verify full regression matrix, readiness gates, and formalize Wave 1 completion
- feat(marketing): verify marketing release ceremony and standalone doc bundles (W1-T3.3)
- feat(pm,doctor): implement Ring 3 opportunity radar and architect watchdog health checks (W1-T3.2)
- feat(charters): implement living trigger registry and autonomous backlog triage triggers (W1-T3.1)
- feat(heal): ship Magic PR Engine via synlynk heal --magic (W1-T2.3)
- feat(coldstart): ship Deep Brownfield Ingestion Engine via synlynk init --brownfield (W1-T2.2)
- feat(vizor): ship Inside-Out World View Extractor & Concentric Radar UI (W1-T2.1)
- feat(handover): sovereign multi-home dynamic handover and drain-to-boundary protocol (Wave 1 Task 1.2)
- feat(dispatch): model first-class tripartite dispatch and AST cost tiering (Wave 1 Task 1.1) (#1695)
### Fixed
- fix(dispatch): cap BEHIND/DIRTY PR-review retry churn and block retries on critical cost inflation (#1741)
- fix: retry scalar GitHub write verification (#1740)
- fix(models): sync codex model catalog with authenticated CLI config (#1739)
- fix(dispatch): enable explicit permission bypass and always-approve for headless grok jobs (#1735)
### Changed
- docs: checkpoint dedicated OrbStack contributor testbed and upstream LiteLLM PR #42579
- docs: W11 Cloudflare Tunnel full-duplex remote access spec (#1729)
- docs: W12 Discord/Herdr full-duplex remote-access bridge spec (#1731)
- docs: W10 Grok Bot remote MCP surface spec
- docs: record LIVE-13 Grok permission bypass decision and devlog
- docs(rca): record LIVE-13 Grok headless dispatch permission bypass RCA
- docs: record model catalog and rolling quota calibration completion
- docs(devlog): record Frontier QA Testbed implementation and decision
- docs(spec): design automated acceptance and multi-node soak testbed via OrbStack VMs and Docker
- docs(sop): add TPM(bot) GitHub state synchronization SOP and link all Wave Epics/Issues
- docs: update tasklist, devlog, and cost log for Wave 1 Task 1.1 (PR #1695)
- chore(release): bump development version to 0.21.0-dev and stamp v0.20.0 in CHANGELOG.md

---

## [v0.20.0] - 2026-09-19

### Highlights
- **Visual Workspace Observatory (BS-6 Vizor):** Interactive browser dashboard with Product, Logical, and Infra graph views (`synlynk viz`).
- **Workspace Agent Roles & Role Studio:** Browser-driven GitHub App role onboarding and SFIA-grounded living charters.
- **Adaptive Worktree Lifecycle:** Automatic stale worktree detection, blast-radius impact analysis, and safe pruning (`synlynk worktree audit/clean`).
- **Fleet Resilience & State DB Hardening:** Fail-closed product identity resolution and crash-recoverable state promotion.

### Breaking Changes


- **[Draft] The default output format for status commands is now structured JSON instead of human-readable text.**
  Scripts that parse the previous line-oriented output may fail or consume
  incorrect values after upgrading. **Migration:** request the documented
  machine-readable fields explicitly, update parsers to read the JSON schema,
  and reserve the text format for interactive use.

- **[Draft] Commands that operate on a workspace now require an explicit workspace context when run outside the repository root.**
  Automation launched from a different working directory may fail instead of
  silently reading or writing state for the wrong workspace. **Migration:** run
  the command from the intended repository root or pass its `--workspace`
  option explicitly, and update wrappers that previously relied on the current
  directory being inferred.

- **[Draft] The command-line configuration flag `--config` now accepts only a file path, not an inline JSON object.**
  Scripts that pass configuration directly on the command line will fail
  validation after upgrading instead of being parsed as before. **Migration:**
  write inline configuration to a file and pass that file's path to `--config`,
  or use the equivalent environment-based configuration mechanism.

- **[Draft] The default configuration directory is now resolved relative to the workspace root.**
  Deployments that relied on the process working directory may load a different
  configuration after upgrading, which can change dispatch and storage
  behavior. **Migration:** move workspace configuration into the repository's
  `.synlynk/` directory, or pass an explicit configuration path wherever the
  command is run from outside the workspace.

- **[Draft] Resource lookup commands now exit non-zero when no match is found.**
  Automation that treats an empty result as a successful no-op will begin
  failing fast, making missing resources visible instead of silently masking
  typos or stale identifiers. **Migration:** handle the documented not-found
  exit code explicitly when an empty result is expected, and reserve other
  non-zero codes for actual command failures.

- **[Draft] List-command responses now return an object with `items` and `next_cursor` instead of a bare array.**
  Clients that iterate over the response directly or deserialize it as an array
  will fail after upgrading, while the wrapper leaves room for pagination and
  future metadata. **Migration:** read records from `items`, treat a missing or
  null `next_cursor` as the end of the result set, and follow the cursor when
  fetching subsequent pages.

- **[Draft] JSON output for `synlynk jobs --json` now wraps records under a `jobs` key.**
  Consumers that read the previous top-level array will no longer receive a
  compatible response, making the output extensible without changing its
  meaning. **Migration:** read the `jobs` field and handle an empty list when
  no jobs are available.

- **[Draft] Event payloads now require an explicit `event_version`.**
  Consumers that omit the field will be rejected instead of receiving a
  best-effort payload, making incompatible contract changes visible at the
  boundary. **Migration:** update producers to send the supported version and
  update consumers to validate it before processing events.

- **[Draft] Dispatch task definitions now require an explicit `task_type`.**
  Definitions that omit the field will be rejected instead of being inferred
  from task text, which makes routing failures visible before a job starts.
  **Migration:** add the appropriate `task_type` to each existing definition
  (for example, `implement`, `test`, or `review`) before upgrading.

- **[Draft] Configuration files now require an explicit schema version.**
  Unversioned configuration files will no longer be loaded implicitly, which
  prevents older layouts from being interpreted as current settings.
  **Migration:** add the supported `schema_version` value to existing files
  and run `synlynk migrate` before upgrading; invalid or unsupported versions
  should be corrected before dispatch can resume.

- **[Draft] The default retry policy now fails closed for unknown error types.**
  Jobs that encounter an error not covered by the configured retry policy will
  stop instead of being retried automatically, preventing non-idempotent work
  from running more than once. **Migration:** review custom retry policies,
  add explicit handling for errors that are safe to retry, and re-run stopped
  jobs only after confirming that their side effects are safe to repeat.

- **Dispatch jobs now distinguish completed work from true zombie termination (#1498).**
  Previously, any exited worker that still had a disposable worktree could be
  classified as `killed_zombie` (exit `-9`) before the reconciler read the
  `{log}.exit` marker or inspected real output — including clean design/review
  jobs. That also deleted worktree-local logs.
  **Migration:** treat `killed_zombie` as a true orphan only (dead PID, no exit
  marker, no completion receipt / meaningful work). For cleanup and retry,
  prefer the job's terminal `status` and `exit_code` (`done` / `failed`).
  Worker logs now live under the daemon's central `.synlynk/logs/` directory and
  are preserved when a disposable worktree is reaped.

### Added

- **Cadence-breaker resilience engine:** markdown append conflict auto-rebase,
  active-job circuit breaking at 500k zero-file tokens or $5, startup harness
  failover, and dead-PID daemon worktree cleanup.

- **Charter Content & Structure Schema**
  - Charters now require YAML frontmatter (`schema_version`, `role`, `description`, `durability`, `tools`, `credentials`) plus three markdown sections (`## Instructions`, `## Authority & Escalation`, `## Workflow Ownership`), enforced via a new `synlynk/charter_schema.py` validator wired into `propose_charter_revision`.
  - Retired the dead `.synlynk/agents/<id>.yaml` projection file and `regenerate_agent_projection()` — its only field (`capability_grants`) was write-only, never read.
  - Added `synlynk agent sync-routing <id_or_alias>` to regenerate a charter's `dispatch_routing` frontmatter block from `.synlynk/policy.json`'s task-allocation table.
  - Migrated all 7 provisioned charters (dev, qa, architect, pm, tpm, designer, marketing) to schema revision 3; `pm`'s migration restores the competitive-intelligence-sweep / capability-gap-doc content that had been lost in an earlier revision.

**Agent vs Harness Terminology — Phase 0 (design 2026-08-09, plan 2026-08-09)**
- `docs/glossary-agent-vs-harness.md` — canonical definition distinguishing **Agent** (persistent role identity + charter: pm/architect/tpm/dev/designer/qa/marketing/synlynk-bot) from **Harness** (swappable execution backend: Claude/Agy/Grok/Codex/local).
- Auto-generated `## Capability-Based Task Allocation` table (synced into CLAUDE.md/GEMINI.md/AGENTS.md/GROK.md via `synlynk doctor --fix`) now reads `| Role | Harness | Tasks |` instead of the conflated `| Role | Agent | Tasks |`, with a glossary-link note.
- Hand-maintained "Terminology: Agent vs Harness" section added to this repo's own `CLAUDE.md`.
- `.synlynk/roles.yaml`, `README.md`, `SYNLYNK_GUIDE.md` wording fixed to stop conflating Agent and Harness.
- **Not yet a shippable milestone:** first phase of a 5-phase roadmap (`docs/superpowers/specs/2026-08-09-synlynk-agent-roles-charters-design.md` §10). Phase 1 (agent manifests/charter storage) has since shipped — see `[0.14.0]` below — but Phases 2-4 (memory, capability registry, portability) remain unbuilt. Held out of 0.13.1 and 0.14.0; will ship as its own named release once the full terminology rollout is complete.

**Quota-Aware Dispatch Reservation (design 2026-08-08, plan 2026-08-08)**
- `agent_reservations` ledger tracks estimated-token reservations per harness from the moment a job is queued/dispatched until it settles, closing the gap where `--force-agent` and daemon-queued dispatches could bypass quota checks entirely.
- `dispatch_agent()` now consults quota unconditionally (including `--force-agent` calls) and defers (`queued`, `blocked_reason=quota_exhausted`) instead of raising when a harness has no headroom; deferred jobs resume automatically once the harness's quota window resets — no manual re-dispatch needed.
- `_dispatch_ready_jobs()` no longer falls through to an exhausted harness when a job is blocked; it stays queued for the next poll.
- `synlynk schedule --execute` opens real reservations for the whole batch at commit time via `_enqueue_plan()`.
- `_force_exhaust_quota()` wires sentinel's existing `QUOTA_EXHAUSTED` detection into the reservation ledger without ever touching already-running jobs.
- `synlynk/tpm_hooks.py` — narrow TPM hook surface (`tpm_observe_reservations`, `tpm_reorder_queue`, `tpm_reallocate`) plus a read-only `synlynk quota --tpm-view` CLI command to inspect open reservations across harnesses.
- **Not yet a shippable milestone:** no active agents currently exercise the reservation ledger or TPM hooks in production dispatch flow. Held out of 0.13.1 and 0.14.0; will ship once agents actually consume it.

## [v0.19.0] - 2026-09-11
### Added
- feat: harness-session gh shim shared with synlynk exec (#1472)
- feat(book): make EPUB output Apple Books-ready (#1463)
- feat: synlynk exec PATH shim refuses host gh without a token (#1464)
- feat: synlynk gh --role runs gh as a role GitHub App (#1453)
- feat(harness): dynamic home harness orchestrator parity and dual-mode directives (#1440) (#1440)
- feat: research OS-level sandboxing and credential isolation (#1393) (#1405)
- feat(onboarding): implement zero-risk dirty worktree guard and instant first-win demo (#1352) (#1372)
- feat(swarm): implement ephemeral cloud runner drivers (Fly.io, K8s, local) (#1341) (#1366)
- feat(costs): implement subscription cost amortization, extra usage, and true-up reconciler (#787) (#1338)
- feat(doctor): add TC-9 in-sandbox gh-write capability probe (#1213) (#1316)
- feat(doctor): warn on todo.md hand-edit drift after state.db regeneration (#1220) (#1314)
- feat(backlog): GOVERNS backlog automation for discovered work (#1203) (#1313)
- feat(dispatch): wire charter content into dispatch and execution context (#1201) (#1312)
- feat(db): implement Phase 4 database schema dual-read / dual-write (#1307) (#1311)
- feat(fleet): grant Codex full harness parity across review and gh-write tasks (#1274) (#1275)
- feat: direct Codex GitHub-write network access via config override (#1268) (#1271)
- feat: add doctor check for elevated PR review cycles (#1200) (#1245)
- feat: wire charter authority into dispatch/exec context (#1201) (#1233)
- feat: add Herdr workspace protocol SOP (#1229)
### Fixed
- fix(reconciler): harden worker exit detection, log preservation, and event-driven launch DAG (Sprint 4) (#1500, #1501, #1502, #1511, #1527) (#1548)
- fix(dispatch): harden worktree deletion safety, auto-PR stacking, and Codex local-write review permissions (Sprint 3) (#1547)
- fix(daemon): harden control-plane lock recovery, dual-ledger sync, and key resolution (Sprint 2) (#1546)
- fix(worktree): guard empty branch in _gh_pr_for_branch and recognize squash-merged branches (#1536) (#1540)
- fix: Task Group 2: capability envelope seeding + concurre (job-ecba9b0b) (#1518)
- fix: Task Group 4: docs (job-424d106a) (#1519)
- fix(state): harden sandbox DB fallback and reconciliation (#1526)
- fix(daemon): recover stale lifecycle locks (#1523) (#1524)
- fix(selftest): isolate live probe provisioning (#1517)
- fix(ci): align test matrix with supported Python versions (#1505)
- fix(dispatch): diagnose and prevent zombie worker termination (#1498) (#1504)
- fix: enforce Sentinel lifecycle policy (#1488) (#1491)
- fix(selftest): probe cold source ledger before live dispatch (#1490)
- fix(selftest): provision probe metadata in live scratch DB (#1485)
- fix(review): allow distinct QA App identities to submit approving PR reviews (#1475) (#1476)
- fix: review fallback is same-identity comment-checklist only (#1465)
- fix: isolate parent auto-pr github auth (#1467)
- fix: request actions write for merge-authority apps (#1458)
- fix: skip parent auto-PR when no role App token (#1454)
- fix: parent auto-PR uses the job role App token (#1452)
- fix: resolve PR number from HEAD when pr check runs on a job branch (#1450)
- fix: pr check without writing shared todo; drop guessed pytest -k (#1449)
- fix: skip injected ## Permissions when auto-finalizing PR titles (#1447)
- fix: gh-write verifier leftovers from LIVE-1429 (#1444)
- fix: do not mark daemon jobs permission_denied after corroborated success (#1441)
- fix: ## Permissions (job-72bf6d52) (#1434)
- fix: ## Permissions (job-7c8c84f5) (#1408)
- fix: ## Permissions (job-4010ba49) (#1407)
- fix: Fix gh:#352 — stall-kill signals a raw stored PID wi (job-93f3f401) (#1419)
- fix: ## Permissions (job-d6b97dea) (#1404)
- fix: require shared-secret auth on daemon and Vizor HTTP (#1418)
- fix: Fix gh:#136 — the daemon_jobs reconciliation path ne (job-f1617bfc) (#1420)
- fix: daemon orphan reap on start + exclusive start lock (#349) (#1417)
- fix: reconcile terminal jobs across sqlite and jobs json (#1388)
- fix: verify gh writes before timeout finalization (#1387)
- fix: retry and capture gh review verification evidence (#1380) (#1386)
- fix: verify gh writes before killed zombie status (#1385)
- fix: verify PR-open GitHub writes (#1384)
- fix: restore Codex review network access (#1375)
- fix: Implement Autonomous Remediation Loop (synlynk heal) (job-89bd001e) (#1373)
- fix: ## Permissions (job-e2061c9a) (#1362)
- fix: Implement Living Charter Evolution & Capability-Gate (job-4bf9c7e6) (#1360)
- fix: Implement Cross-Harness Inter-Agent Event Relay per (job-38bb3618) (#1358)
- fix: ## Permissions (job-8575a177) (#1356)
- fix: Implement Cadence-Breaker Resilience Engine per docs (job-25365d40) (#1355)
- fix: Implement Phase 1 and Phase 2 of Issue #1343 per doc (job-d6812ef1) (#1345)
- fix: ## Permissions (job-9c597160) (#1336)
- fix: Implement issue #1327: Deduplicate boolean CLI flags (job-a24af5b3) (#1335)
- fix: Implement issue #937: Review-dispatch permissions ha (job-455385e6) (#1331)
- fix(team): prevent dropped OAuth codes in manifest callback loopback server (#906) (#1332)
- fix: ## Permissions (job-e73d175d) (#1330)
- fix(cli): detect and warn on stale pipx-installed synlynk binary vs repo VERSION (#1188) (#1325)
- fix(blog): fix malformed YAML frontmatter in post 103 (#941) (#1322)
- fix(roles): invoke _repair_sops_only during synlynk roles --fix (#1231) (#1321)
- fix(dispatch): tighten _task_requires_gh_write heuristic to eliminate false positives (#1246) (#1320)
- fix(tests): decouple README sync validator unit test from live repo root (#1270) (#1319)
- fix: grant qa App administration:write for merge roles (gh:#1295) (#1303)
- fix(decide): write decision records to tracked project-docs in worktree (#1226, #1194) (#1315)
- fix(db): bump _DB_MIGRATION_VERSION to 4 to guarantee migration on pre-existing DBs
- fix: replace hardcoded codex approval_policy=untrusted with -s read-only (#1302)
- fix(harness): align Claude baseline roles with PM/deploy SOP and clean up permission flag handling (#1284) (#1288)
- fix(harness): eliminate Agy headless 5m timeout, enable read-only plan mode, and capture prompt-cache tokens (#1283) (#1286)
- fix: daemon re-exec fork-safety + worktree-aware token cache path (#1263, #1264) (#1282)
- fix(dispatch): eliminate Grok headless cancellation by adopting --always-approve (#1277) (#1279)
- fix: Resolve the remaining correction for ticket 1242 on (job-6e5d67d4) (#1247)
- fix: Small follow-up to synlynk tracking item 1202 termin (job-aa57bd84) (#1254)
- fix: Implement Task 2 of docs/superpowers/plans/2026-08-2 (job-f4c16542) (#1260)
- fix: Fix gh:#1228 — synlynk daemon state paths are CWD-re (job-24507a4d) (#1232)
- fix: keep daemon alive across bad job ticks (#1258)
- fix: #1250 dispatch job summaries silently report 'files: 0 touched' (#1251)
- fix: Fix #1140 (reopened): synlynk daemon start still doe (job-352c9929) (#1249)
- fix: checkpoint() todo.md handling bypasses stories table + hardcodes migration-unaware path (#1218) (#1224)
- fix: Fix issue #1211 on nikhilsoman/synlynk: the macOS la (job-64daff63) (#1212)
- fix: Fix issue #1209 on nikhilsoman/synlynk: 'synlynk dis (job-b6b67e41) (#1210)
- fix: repair blog frontmatter YAML (#1208)
- fix: trigger site deploys for release content (#1207)
- fix: skip harness fence rewrite when content is unchanged (#1204)
- fix: #1197 restore org_domain remap on already-migrated connections (#1205)
- fix: Fix #1191: add a backfill/registration path for the (job-5cede02f) (#1192)
### Changed
- docs: checkpoint devlog, memory, and cost log for Sprints 1-4 (#1543) (#1549)
- perf(ci): enable pytest-xdist parallel test execution and unstable triggers (#1492) (#1544)
- docs: layered release protocol, autonomous operations & time-to-wow arch spec (#1542)
- docs: session checkpoint — sentinel triage, worktree fix, and handoff tickets (#1541)
- docs: mid-session checkpoint — daemon recovery, dual-ledger sync, and BS-6 landing (#1534)
- docs: add BS-6 product/logical/infra visualization spec (#1533)
- docs: investigate dispatch token inflation in #1531 (#1532)
- perf(cli): profile and defer eager startup imports (#1513)
- docs: evaluate pytest-xdist safety for test suite (#1496) (#1512)
- perf(selftest): isolate probe metadata from unit-test runs (#1506)
- test: isolate archived pytest modules
- docs: harness sessions must prepend synlynk gh shim (#1436) (#1471)
- docs: qa actions:write re-approval runbook (#1436) (#1466)
- docs: synlynk gh --role is the default for session GitHub writes (#1457)
- docs: charter patch aligning architect role with qa-only merge authority (#1436) (#1456)
- docs: add #1436 bot-authored live cell (#1455)
- docs: #1436 identity routing assessment spec (#1451)
- docs: blog post for PR #1415 (job status end-to-end regression test) (#1431)
- chore: archive unmerged blog-index backfill diff before worktree cleanup (#1364)
- docs: update blog post — PR #1437 merged (#1439)
- chore: regenerate PDF/EPUB with synlynk glyph cover (#1437)
- docs: blog post for PR #1434 (book glyph cover) (#1438)
- chore: add EPUB build as default book output alongside PDF (#1430)
- docs: research SCIP indexers, Tree-sitter, and Glean code intelligence (closes #1396) (#1406)
- test: add end-to-end job status truth regression (#1415)
- chore: gitignore node_modules and stray state.db (#1410)
- docs: distinguished engineer review + PM triage (#1413)
- docs: blog post for PR #1409 (book brand restyle) (#1412)
- style(book): align v0.5 draft with synlynk visual system (#1409)
- docs: record decision-panel outcome for Model/ModelFamily as first-class citizens (#1378)
- docs: devlog entry for PR #1374 merge verification + #1274 fix chain (#1376)
- docs: integrate Strategic Review content into the book manuscript (#1374)
- docs(specs): add design specs and plans for zero-risk onboarding and autonomous heal loop
- docs(plans): add implementation plan for ephemeral swarm cloud runners (#1341)
- docs: complete archive of PR 1304 (#1352)
- docs(plans): add implementation plans for PM backlog triage (#1340) and living charter adaptive routing (#1342)
- docs(plans): add implementation plan for cross-harness inter-agent event relay
- docs(plans): add implementation plans for cadence-breaker resilience and marketing engine
- docs(specs): add full architecture specs for self-healing, marketing engine, relay bus, swarm runners, and living charters
- chore: archive superseded Codex implementation of #1203 (PR #1304, closed) (#1324)
- docs(memory): link issue #1343 for First-Class Model Registry
- docs(memory): record strategic initiative tickets #1339-#1342
- docs(spec/plan): add first-class model registry and complexity dispatch spec
- docs(spec/plan): add subscription cost amortization and true-up design for #787
- docs(memory): record research ticket #1326 for multi-agent swarm engine
- Hardening: Prohibit direct todo.md hand-edits across harness instruction templates (#1317) (#1318)
- docs: record Phase 4 implementation and merge in agy devlog
- docs(blog): record PR #1310 merged on 2026-08-31
- Fleet Parity: Agy Stitch MCP Integration, Diagnostics, and Prompt Guidance (#573) (#1310)
- docs(blog): mark post 142 (PR #1309) as merged
- Fleet Parity: Instruction file preflight presence check and closed-loop receipt verification (#347) (#1309)
- docs(blog): record PR #1308 merged on 2026-08-30
- Fleet Parity: Enforce --cwd for Grok and -C for Codex with working-directory prompt header (#342) (#1308)
- docs(todo): record #1307 / story-043eb9ee for Phase 4 DB migration
- docs(blog): record PR #1306 merged on 2026-08-30
- Standardize Harness vs Workspace Agent separation across CLI flags, configs, and docs (#1255) (#1306)
- docs: spec, plan, blog post, and devlog close-out for daemon re-exec fix (#1263, #1264) (#1301)
- docs: GOVERNS backlog automation design + plan (#1203) (#1281)
- Marketing goal ownership: charter edit + role-based TPM sweep routing (#1299)
- docs: design spec for marketing charter goal ownership (#1294)
- docs(book): Part II Onboarding chapter, v0.4-DRAFT (#1292)
- docs: author blog posts 137 & 138, sync memory, todo, and devlogs (#1289)
- docs: author fleet harness parity reference manual (#1285)
- docs: blog post and project-docs sync for PR #1279 (#1277) (#1280)
- docs: blog post and project-docs sync for PR #1275 (#1274) (#1276)
- docs: sync README with v0.18.0 (#1242) (#1269)
- docs: blog post and project-docs sync for PR #1271 (#1268) (#1273)
- docs: sync todo.md for 7-PR review backlog closure (#1267)
- docs: blog post for #1199 charter corpus grounding (PR #1260) (#1266)
- docs: sync todo.md for PR #1232 resolution, file #1264 for token-cache gap (#1265)
- docs: sync todo.md for #1228 resolution (#1261)
- docs: standardize Harness vs Agent terminology in synlynk/*.py (#1202) (#1256)
- docs: sync todo.md — #1140/#1250 landed, review queue cleared (#1257)
- docs(blog): PR #1239 post — The Book Gets Co-Authors (#1241)
- docs(book): Part 0 + Part I multi-author chapters, v0.3-DRAFT (#1239)
- chore: repair harness SOP fences to include Herdr Workspace Protocol (#1230)
- docs: check in The Supervised Machine (v0.2 DRAFT) manuscript (#1227)
- docs: archive superseded todo/devlog/decision authority spec (#1222)
- docs: full RCA for LIVE-11 (checkpoint() todo.md migration-unaware path) (#1221)
- docs: record editorial-review decision for The Supervised Machine 2nd Ed (#1225)
- docs: ticket-driven approval auto-resume design spec + implementation plan (#1215)
- docs: add session topic discipline & cross-harness context transfer design spec (#1214)
- docs: recover 2 decision records lost to gitignored write path (#1195)
- docs: resync todo.md with current project state (#1216)
- docs: retroactive RCAs for LIVE-9 (#1184) and LIVE-10 (#1185) (#1206)
- Charter content & structure schema (#1196)
- docs: charter authority design — surfacing mechanism, harness-agnosticism, role-portability (#1193)

---

## [0.18.0] - 2026-08-27

**Release pitch:** a backlog of already-shipped, undocumented work — QA merge-gate authority, the gh-write broker, harness capability registry v2, and a week of dispatch/gh-write reliability fixes — finally gets a version number, and today's own session shows why that matters: a live datetime-comparison crash (#1184) and a per-connection DB backup storm (#1087) both got root-caused and fixed in the same sitting this release closes out.

### Added

**QA delegated merge-gate authority + completion tracker + merge-restricted classes (design 2026-08-20/22, gh#1079/#1099/#1100/#1101, PRs #1082-#1104)**
- `docs/superpowers/specs/2026-08-20-qa-merge-gate-authority-design.md` and its implementation plan give QA delegated authority to merge PRs that pass verification, instead of every merge requiring a human or PM-role action.
- Completion tracker (PR #1100) adds a Vizor panel surfacing verified-but-unmerged PRs.
- Merge-restricted classes (PR #1101) carve out PR categories (e.g. release branches, policy.json changes) that stay outside QA's delegated authority regardless of verification status.

**GitHub-write broker design (resolves #865 brainstorm, PR #1075)**
- Design spec for a centralized gh-write broker consolidating GitHub App token resolution and write-permission checks behind one interface, replacing scattered per-call-site identity resolution.

**Harness capability registry v2 — Plan B (gh#786, PRs #1053-#1066)**
- `harness_models` / `harness_modes` / `capability_calibration_*` tables replace the old flat capability ledger with per-model, per-mode calibration data.
- Stage 0 explore bonus seeds calibration for thin-data models; single-model sweep entry point and diff-and-queue-new-models helper keep the registry current as harnesses add models.

**gh-write identity hardening — Phase 1 closeout (gh#423/#426, PR #1110)** and **Agent-roles Phase 2 — memory-gated capability routing (PR #1030)**
- Round out the identity-hardening and capability-routing work referenced but not yet changelogged from earlier in August.

**Dispatch and gh-write reliability hardening (2026-08-24 to 2026-08-27, PRs #1140/#1164/#1166/#1172/#1174/#1175/#1177/#1180/#1182/#1183)**
- Daemon-owned GitHub App token cache unblocks headless dispatch (#1140, PR #1174); worktree gh-write dispatch now falls back to the main repo's `github_apps` when the worktree has none (PR #1164).
- PR-review task type is now inferred from task text (#1166, PRs #1172/#1175); a missing `review` `task_allocation` policy entry is added; grok's review-type gh-write authorization is correctly downgraded (PR #1177).
- Codex sandbox network access is now gated per #340 (PR #1180).
- gh-write targets are resolved from task text for #860 (PR #1183); a `jobs.py` bug in `_maybe_open_worktree_pr` is fixed (PR #1182).
- Harness capability baseline + recurring reassessment protocol documented (PR #1178).

**PM competitive-intelligence sweep (PR #1159)**
- Weekly cron job maintaining a living comparison doc against competitor tooling, feeding a decide-round pipeline for roadmap input.

### Fixed

**[LIVE issue] `jobs --all` crash on naive/aware datetime comparison (gh#1184, PR #1187)**
- `_parse_iso8601()` in `synlynk/gh_verify.py` now normalizes a trailing `Z` and coerces naive timestamps to UTC-aware before comparison, instead of crashing with `TypeError: can't compare offset-naive and offset-aware datetimes` whenever a GitHub-sourced timestamp reached `gh_write_verified()`. `_apply_gh_write_verification()` in `synlynk/jobs.py` normalizes `since` through the same parser before use.

**[LIVE-6, gh#1140] branch-protection sync re-enabling `enforce_admins`, closing #1185 (PR #1186)**
- `cmd_policy_sync_branch_protection()` no longer hardcodes `enforce_admins=True`; a prior sync had silently re-locked the repo's own admin-merge bypass.

**[LIVE issue] `_migrate_db()` backup storm on every connection (gh#1087, PR #1189)**
- `_migrate_db()` now returns immediately once `PRAGMA user_version` is current, instead of running the harness-rename migration and full schema executescript unconditionally on every connection. Root-caused as the likely source of intermittent `database is locked` failures seen during full-suite test runs (e.g. `test_cmd_agent_add_onboards_agent`).

### Process notes

- **8 stale `[APPROVAL]` GitHub issues closed (gh#1142-#1149):** artifacts of the `[0.17.0]` Task 5 live dogfood verification's temporary `task_dispatch_demo` policy rule, which was fully reverted before merge and never landed on `main`. These tickets could never resolve through the normal auto-resume flow; closed as `not planned` with provenance comments during this release's backlog sweep.
- **Version-drift note:** the `VERSION` file had drifted to `0.16.0` despite `v0.17.0` already being tagged and released — see [#1188](https://github.com/nikhilsoman/synlynk/issues/1188) for root cause and proposed durable fix (dispatch-time drift warning, defensive schema-version gate). This release's version bump corrects the immediate drift; #1188 remains open for the systemic fix.

## [0.17.0] - 2026-08-24

**Release pitch:** an approved `[APPROVAL]` ticket now actually unblocks the story it was raised for — the last gap between v0.16.0's authority layer and a `tpm sweep` loop that runs unattended for real, closed and live-verified against this repo's own GitHub tracker.

### Added

**Ticket-driven approval auto-resume (design/plan 2026-08-24, PRs #1137-#1139, #1141)**
- Closes the known gap flagged at the end of `[0.16.0]`: resolving an `[APPROVAL]` ticket now actually unblocks the parked story on the next `synlynk tpm sweep` pass, instead of the story re-parking forever.
- `approval_tickets` table (PR #1137) plus `_find_ticket()` / `_insert_ticket()` / `_mark_ticket_consumed()` helpers in `synlynk/db.py` (PR #1138) give `run_sweep_pass()` (PR #1139) three-way state awareness per story/action: no ticket yet → file one; open ticket → keep parking; resolved ticket → consume it and let dispatch proceed.
- `synlynk/events.py`'s `_scan_approval_tickets()` (PR #1141) now writes `approval_tickets.status='resolved'` at the same point it emits `approval_resolved`, so the resolution is durable state the next sweep pass can actually query — not just an event log entry nothing consumed.
- **Live dogfood verification (Task 5, Claude-direct per plan, 2026-08-24):** ran the full ticket lifecycle against this repo's real GitHub issue tracker using a temporary, fully-reverted `task_dispatch_demo` policy rule (reverted before merge; never landed on `main`). Demo story `story-becf09a5`: sweep 1 parked it and filed ticket id 8 → issue [#1149](https://github.com/nikhilsoman/synlynk/issues/1149); sweep 2 confirmed no duplicate ticket/issue; `gh issue comment 1149 --body "approve"` + `scan_local_events()` produced `approval_resolved` event id 371 referencing issue #1149; sweep 3 dispatched instead of re-parking (job `job-e8277299`, exit 0) and marked the ticket `consumed` (`consumed_at` set). Every claim was verified via direct DB query / `gh issue list` / `synlynk events tail`, not sweep's own printed summary.
- **Process note:** Tasks 1-4's implementer stage was dispatched to Codex per the project's PM/review-only split as usual. Task 4 hit a session-level blocker — the Claude Code auto-mode classifier repeatedly denied `synlynk dispatch` calls even with valid role-scoped GitHub App credentials — so Task 4 was implemented directly by Claude as a documented, user-approved workaround. Filed as [LIVE-6, #1140](https://github.com/nikhilsoman/synlynk/issues/1140) (Sev2) since it degrades the autonomy-design goal; root cause not yet investigated.

### Known gaps (carried forward)
- [LIVE-6, #1140](https://github.com/nikhilsoman/synlynk/issues/1140) — Claude Code auto-mode classifier blocks `synlynk dispatch` calls even with valid role-scoped GitHub App credentials, forcing a manual-implementation fallback. Root cause not yet investigated.

## [0.16.0] - 2026-08-23

**Release pitch:** the authority layer v0.15.0 built now actually gates something unattended — `synlynk tpm sweep` walks ready stories through dispatch end-to-end, pauses on a policy-flagged action with a GitHub approval ticket instead of blocking the whole batch, and a live dogfood run proved both the happy path and the pause+ticket path work — surfacing two real gaps in the process, filed rather than papered over.

### Added

**GOVERNS `awaiting_approval` event (Task 10, PR #1125)**
- New GOVERNS event type extending the `job_terminal`/`review_submitted` event-contract pattern (PR #922): `emit_awaiting_approval(story_id, action, reason)` in `synlynk/events.py`, recording which `policy.json` `approval_required_for` rule matched.

**Approval-gate ticket flow (Task 11, PR #1126)**
- `synlynk/approval_gate.py` — `raise_approval_ticket()` files a `[APPROVAL] <action> — <story_id>` GitHub issue with story context, the matched policy rule, and instructions to reply `approve` or act directly on GitHub.
- `synlynk/events.py`'s `_scan_approval_tickets()` polls open `[APPROVAL]` issues and emits `approval_resolved` for any that are closed or have an `approve`-prefixed comment, wired as the last step of `scan_local_events()`.

**`synlynk tpm sweep` (Task 12, PR #1127)**
- One pass over `readiness='ready'` stories: dispatch → verify → PR → review → merge per story, gating every step on `check_authority()`. A `requires_approval` result parks that story (raises a ticket, emits `awaiting_approval`) without blocking the rest of the batch. Per-pass summary surfaced via `synlynk status`.

**Live dogfood verification (Task 13, Claude-direct per plan)**
- Ran `synlynk tpm sweep` unattended against this repo's real backlog. To avoid dispatching all 8 pre-existing ready stories for real, the 8 were temporarily parked (`synlynk story draft`) and restored afterward; only two purpose-built demo stories were swept.
- Pass 1 (no approval rule active) proved the normal path: `story-028d26d9` dispatched, ran to completion, PR opened.
- Pass 2 (a temporary, documented, fully-reverted test-only `policy.json` rule — `task_dispatch:` has no default rule that can trip `requires_approval`, since `_matches_approval_rule()` explicitly skips `security_sensitive_paths:` for dispatch actions) proved the pause path: `story-7aa0aaec` parked, a real `[APPROVAL]` issue was filed and assigned, `approve` was commented, and `_scan_approval_tickets()` correctly emitted `approval_resolved` (event id 272) — independently confirmed via `synlynk events tail --type approval_resolved` and `gh issue view --json state,comments`.
- Every claim was cross-checked directly (`synlynk jobs --all`, direct DB queries, `gh issue list --search`, `gh api .../branches/main/protection`) rather than trusted from the sweep's own printed summary, per the plan's explicit instruction.

### Fixed / Known gaps (filed, not patched in this release — Claude is PM/review only; fixes are implementation work for a future dispatch)
- **`scan_local_events()` crashes before reaching `_scan_approval_tickets()`** (`sqlite3.OperationalError: table subscriptions has no column named harness_name`), and its only production call site (`workspace_agent.py`'s `cmd_workspace_agent_run`) has no wired CLI subcommand — meaning the documented approval-resolution detection path does not actually run unattended today. Filed as [#1132](https://github.com/nikhilsoman/synlynk/issues/1132).
- **`synlynk story done` does not clear `readiness`**, and `_ready_stories()`'s in-flight guard only excludes `queued`/`running` jobs, not `done` ones — so a story whose dispatch already completed gets re-swept and re-parked on the very next pass, observed live with `story-028d26d9`. Filed as [#1133](https://github.com/nikhilsoman/synlynk/issues/1133).
- **Resolving an approval ticket does not auto-unblock a re-sweep**: `check_authority()` is purely policy-rule-based with no awareness of ticket-resolution state, so `approval_resolved` firing does not itself let the parked story advance on the next pass. This matches the plan's own scoping (ticket-driven auto-resume was explicitly out of scope for this plan) — a known limitation, not a regression, and the natural next increment once #1132/#1133 are fixed.

## [0.15.0] - 2026-08-23

**Release pitch:** synlynk's own repo gets a real authority layer — a two-tier `policy.json` (workspace defaults + per-repo overrides) that turns previously-hardcoded prose tables (who can merge, who can cut a release, who can edit the roadmap, which harness handles which task type) into data, gated by a fail-closed `check_authority()` resolver, with branch protection now live-verified on `main`.

### Added

**Workspace Policy Layer (design 2026-08-23, plan `docs/superpowers/plans/2026-08-23-workspace-policy-and-autonomous-loop.md`, PR #1122)**
- `synlynk/policy.py` — two-tier policy schema: workspace defaults (`~/.synlynk/workspaces/<name>/policy.json`, falling back to `DEFAULT_WORKSPACE_POLICY` when absent) merged with a repo's sparse `.synlynk/policy.json` overrides, whole-object-replace-per-top-level-key (not a deep merge).
- `check_authority(action, role, repo_path)` → `AuthorityResult(allowed, requires_approval, reason)`, covering `roadmap_edit`, `goal_create`, `merge`, `release_cut`, and `task_dispatch:<type>` actions, plus an `approval_required_for` rule matcher (named releases, roadmap-authority changes, security-sensitive paths, irreversible merges).
- Wired fail-closed into four call sites: `dispatch_agent()`'s task-allocation resolution, `cmd_release`, `cmd_roadmap_add`, `cmd_goal_create` — each raises `RuntimeError` on `allowed=False` rather than proceeding.
- `synlynk policy check-merge`, `synlynk policy sync-branch-protection`, `synlynk policy show` — new CLI commands; `sync-branch-protection` calls GitHub's branch protection API idempotently, deriving required status checks from `.github/workflows/`.
- This repo's own `.synlynk/policy.json` migrates the existing CLAUDE.md prose tables (Capability-Based Task Allocation, PR Review Discipline, Named Release authority) into data — CLAUDE.md now points to `synlynk policy show` as the source of truth instead of hand-maintained tables.
- Full `check_authority()` unit coverage: allow/deny/requires_approval across both tiers, override-merge rule, missing-repo-override inheritance, unknown task_type denial (`tests/test_policy.py`, 11 tests).
- **Live-verified:** branch protection synced and independently confirmed via `gh api repos/nikhilsoman/synlynk/branches/main/protection` — `required_status_checks` = `["test (3.8)", "test (3.10)", "test (3.12)", "qa-gate"]`, `required_reviews` = `1`, `enforce_admins` = `true`.

### Fixed
- Default `role="dev"` on `cmd_release`/`cmd_roadmap_add`/`cmd_goal_create` didn't match the default policy's `pm`-only authority for these actions, causing unspecified-role calls (including coldstart's own roadmap-row write) to fail closed. Defaulted to `role="pm"`, matching the actions' actual authority scope.
- Taxonomy regression: two new `policy` subcommands were missing `COMMAND_TAXONOMY` entries, failing `test_taxonomy_matches_real_cli_surface`.

## [0.14.0] - 2026-08-16

**Release pitch:** the execution floor gets a truth guarantee — every GitHub-write dispatch now has its claimed outcome independently verified against live GitHub state instead of trusted at face value — and workspace agents get a real identity: a storage-backed charter, a `synlynk agent init/list/show/edit/disable` onboarding surface, and dispatch integration that resolves role and harness from that identity automatically.

### Added

**GOVERNS Job-Truth / GH-Write Consolidation (#701, PR #978)** — closes #331, #579, #935
- `synlynk/gh_verify.py` `gh_write_verified()` — an independent delivery-of-effect check that queries live GitHub state via the orchestrator's own `gh` identity (not the sandboxed job's), replacing "the job said it succeeded" with "GitHub confirms the write landed."
- Wired into `dispatch.py`'s `_check_job_stall` (extends timeout on an unverified write, kills the job on a confirmed failure) and `jobs.py`'s `_reconcile_daemon_jobs` (new `succeeded_gh_write_failed` terminal status distinct from a clean success).
- `gh_write_verified` surfaced as a column in `synlynk jobs` output.
- Regression guard (`tests/test_gh_write_guard.py`) asserting every terminal-status-deciding code path for a `--requires-gh-write` job consults the check.
- `synlynk doctor` TC-7 preflight verifies Agy's local `gh` allow-rules before routing gh-write tasks to it, instead of failing at dispatch runtime.
- Codex PR-review tasks now route through the `gh` CLI directly instead of the previously-unreliable MCP `add_review_to_pr`/`add_comment_to_issue` tools.

**Workspace-Scoped Agent Artifact Storage (design 2026-08-14/15, gh#936, PR #988)**
- Mints a real `workspace_id` (uuid4, persisted once in `.synlynk/config.json`) keying a new workspace-level agent artifact store.
- `agent_id` registry (`register_agent`/`resolve_agent_id`) mirroring the existing `member_id`/`member_aliases` pattern — loud failure on an unregistered alias, rejects duplicate agent_id/alias.
- Canonical `charter.md` + provenance-chained `charter.revisions.jsonl` storage (`read_charter`/`propose_charter_revision`) with stale-parent-revision conflict detection, extended to `memory/` and `statements-of-record/` entries.
- `regenerate_agent_projection()` writes a generated, gitignored `.synlynk/agents/<agent_id>.yaml` projection (agent_id/role/overrides only, never charter content) via a stdlib-only flat YAML emitter.

**Agent-Roles-Charters Phase 1 — CLI Onboarding + Dispatch Integration (design 2026-08-16, PR #1003)**
- `synlynk agent init/list/show/edit/disable` — the CLI onboarding surface for workspace agents (org-chart roles: dev/qa/pm/architect/tpm/designer/marketing/synlynk-bot), built on the storage layer above.
- `dispatch_agent()` gains `agent_id` support: validates the agent is registered/enabled, resolves its role, auto-selects a harness by capability fit when none is forced, and threads the resolved role into GitHub-identity/token resolution (taking precedence over `story_id`-derived role when both are present).
- `synlynk dispatch --as-agent <id_or_alias>` — makes the `harness` positional argument optional when `--as-agent` triggers auto-selection.

**Agent → Harness CLI Rename (PR #993)**
- Renames `synlynk agent add/configure/run/list` to `synlynk harness add/configure/run/list`, resolving the naming collision between execution-backend harnesses and the workspace/role-identity agents introduced above. No deprecation shim — pre-1.0 breaking change, decided via a 4/4 `synlynk decide --panel` vote (`project-docs/decisions/2026-08-16-synlynk-s-cli-has-a-naming-collision-syn.md`).
- Frees the `agent` CLI verb for the onboarding surface above. `dispatch <agent>`, `open <agent>`, `probe --agent`, `quota --agent` are untouched — those use "agent" in unrelated senses.

**TPM/Session MVP (plan 2026-08-13, PRs #934, #944, #950, #954, #959)**
- `sessions` table + `synlynk/session.py` active-session marker file helpers.
- `devlog_entries` gains `session_id`/`goal_id` columns; `cmd_devlog_append()` auto-inherits the active session when not passed explicitly.
- `session_id` threaded through `dispatch_agent()` → `daemon_jobs` → `cost_entries` (with inheritance from job to cost row), so every dispatch and its cost are attributable to the session that launched it.
- `synlynk dispatch --session <id>` override flag.
- `synlynk session status` surfaces a NUDGE line when `daemon_jobs` has rows with no `session_id` — the first concrete TPM-facing signal for unattributed work.

### Fixed
- Devlog identity re-fork prevented by resolving the devlog path through the `member_id` registry instead of a raw filename match (#956).
- Dispatch stall-timeout extended for review-only jobs, which previously could be killed mid-review before posting (#939).
- Review-only `synlynk dispatch` jobs no longer get miscounted against implementation-job budgets (#943, closes #937).

### Housekeeping
- Worktree/job accumulation (#559) audited and closed without new code: `synlynk worktree audit`/`worktree clean` (shipped pre-0.13.1 in PR #676) already covers the core ask; `synlynk status`'s existing staleness hint covers the proactive-warning ask. Re-verified against this repo's own worktree state during the audit.

## [0.13.1] - 2026-08-13

**Release pitch:** synlynk gets safer to operate on — init/migrate/upgrade can now roll back on failure, project docs are DB-canonical instead of hand-parsed markdown, the GOVERNS event bus gains job-terminal and review-submitted events plus a `synlynk events tail` command, and a new doctor check catches invalid GitHub tokens before a dispatch wastes a turn discovering them.

### Added

**GOVERNS Event-Contract Extension (design 2026-08-12, plan 2026-08-12, #922)**
- `job_terminal` event — emitted synchronously from `_reconcile_daemon_jobs()` for every daemon job reaching a terminal state, payload `{job_id, status, cost_recorded, dispatch_context}`.
- `review_submitted` event — emitted from `scan_local_events()` for each GitHub PR review not already represented, payload `{pr_number, reviewer_login, reviewer_role, verdict}`, with `reviewer_role` derived from bot-login patterns.
- `synlynk events tail [--type TYPE] [--limit N]` — read-only CLI command listing recent events newest-first directly from the `events` table.

**Init/Migrate/Upgrade Rollback Mechanism (design 2026-07-22, plan 2026-07-22)**
- `rollback_checkpoint` (Leg 1) wraps `init()` and `cmd_migrate()` in a git-checkpoint + untracked-state backup, auto-restoring on any mid-operation failure.
- `rollback_checkpoint_upgrade` (Leg 2) wraps `_run_upgrade()` in a global install snapshot (pipx reinstall-by-tag / script bin+lib backup), auto-restoring on upgrade failure.
- `synlynk rollback [--last|<op-id>|--clear]` — manual rollback CLI, restoring or discarding the most recent (or a specific) checkpoint manifest.
- `--dry-run` on `synlynk init` and `synlynk upgrade` — preview what would be written/changed without touching disk or making network/subprocess calls.
- Failure-injection live selftest coverage for both rollback legs, plus dedicated `rollback --last`/`--clear` scenario tests.

**State Engine PR1 — DB-canonical roadmap/memory/costs (design 2026-07-20, plan 2026-07-25)**
- `roadmap.md`, `memory.md`, and `costs.md` are now write-through generated from `state.db` (roadmap_arcs/roadmap_phases, memory_entries, cost_entries), with rotation/archive and a warn-and-continue mutation guard for hand-edits.
- `check_budgets()` reads `cost_entries` directly instead of regex-parsing `costs.md`.
- `synlynk migrate` run on this repo itself — `project-docs/` relocated under `.synlynk/`, `.synlynk_migrated` sentinel committed.

**`synlynk doctor` TC-6 — GitHub CLI auth check (#928, closes #577)**
- New check across all 4 dispatch harnesses (claude, codex, agy, grok) inspects `gh auth status` output for known invalid-token marker strings even when the command exits 0 — the documented false-green failure mode where a dispatch sandbox has a broken GitHub token but `gh` doesn't report a nonzero exit.

### Fixed

- Bumped `linkify-it` to 5.0.2 in `website/package-lock.json`, resolving a high-severity quadratic-complexity DoS (CVE-2026-59887, GHSA-v245-v573-v5vm) in its `mailto:` schema validator. Dev-only, transitive via `markdown-it`; fixes GitHub Dependabot alert #6.
- `synlynk jobs` now resolves the repo's real default base branch before `gh pr create`, avoiding hardcoded `--base main` failures on repos whose default branch is `master` or another tracked branch.
- `synlynk dispatch agy` now warns when no write/run permissions are granted, so headless dispatches do not fail silently when approval-gated tool calls are auto-denied.
- Bumped `brace-expansion` to 1.1.16 in `website/package-lock.json`, resolving a high-severity exponential-time DoS (CVE-2026-13149, GHSA-3jxr-9vmj-r5cp) in expansion of consecutive non-expanding `{}` groups. Dev-only, transitive via `minimatch`; fixes GitHub Dependabot alert #7.

### Docs

- `docs/rca/2026-08-13-dispatched-pr-review-cancellation-714.md` (#929, closes #714) — RCA concluding Grok's `cancelled` stopReason on dispatched PR reviews is harness-side, not a synlynk stall/timeout bug; no code change warranted.

## [0.13.0] - 2026-07-22

**Release pitch:** synlynk learns to explain itself — every command now has a discoverable taxonomy entry with a maturity-tiered reveal, a live selftest exercises all 59 commands end-to-end, cost accounting gets payment-model awareness and a task-boundary fence around actual spend, and dispatch routing gets capability-aware enough to stop sending GitHub-write work to agents that structurally can't do it.

### Added

**Command Taxonomy, Maturity-Tiered Reveal, and Trigger Registry (design #303, PRs #304/#305/#309/#310/#311/#312/#316/#319/#320/#321)**
- `COMMAND_TAXONOMY` becomes the single source of truth for all 59 commands — `cli.py`'s `build_parser()` extracted standalone (#304), taxonomy command surface restored and hardened (#305), default `fenced_commands` allowlist (#309).
- Command reference docs now generate directly from `COMMAND_TAXONOMY` (#316) instead of hand-maintained markdown, closing a recurring drift source.
- FTUE wizard and the `synlynk` launch picker are now driven by the same taxonomy (#319), so first-run onboarding and the reference docs can never disagree about what a command does or which tier it belongs to.
- Tier-scoped trigger phrases wired into `synlynk:start`/`synlynk:end` session fencing (#320).
- Pre-commit hook installed on `synlynk init` to gate instructions drift between the taxonomy and generated CLAUDE.md/GEMINI.md/AGENTS.md content (#321).

**Task-Boundary Cost Fence (story-615bc8f4, PRs #313/#314/#315/#317)**
- `synlynk exec`'s actual-cost print now routes through a dedicated cost fence at the task boundary (#313) rather than being computed ad hoc per call site, closing a class of under/over-reporting bugs where a task's real spend diverged from what `costs.md` recorded.
- Shipped and marked complete in the roadmap (#314); PM session cost for the execution itself logged per the Cost Capture Protocol (#315, #317).

**Live Command Selftest (PR #328, follow-ups #335/#337)**
- `synlynk selftest` — a taxonomy-driven smoke test that exercises all 59 commands, catching command-surface regressions the unit suite doesn't (drift between `COMMAND_TAXONOMY` and actual CLI behavior, broken flag wiring, silent crashes on real invocation).
- Blog post documenting the design and implementation (#335).
- Follow-up fix: live paid selftest scenarios now rebind `DB_PATH` to a scratch workspace instead of touching the real project DB (#337, scenario N6).

**Capability Sweep + Industry Taxonomy (PR #367)**
- `synlynk capability sweep` — a taxonomy-driven calibration sweep scoring agent capability against NAICS/APQC/SFIA-coded skill axes, seeded from `synlynk/capability_baseline.json` and reinforced organically as real PRs land, with a configurable `$10` cost guardrail (`capability_sweep.cost_cap_usd`) and independent cross-agent verification scoring.
- Legacy free-text `discipline` / `org_domain` / `industry` values are crosswalked to NAICS/APQC/SFIA codes on migration, tagging unmatched values `legacy_unmapped` rather than dropping them.

**Payment-Model-Aware Cost/Value Accounting — PMA-1 through PMA-6 (PR #374)**
- Cost and value accounting now distinguishes payment model (subscription-seat vs. metered/API) so `costs.md` and budget reporting reflect what was actually spent under each agent's real billing arrangement, instead of a single blended token-rate assumption.
- Manual cost entries gained payment-column population (#402); historical entries backfilled with `api_equivalent_usd` for cross-model comparison (#388).
- Roadmap and devlog synced for both Capability Sweep (#367) and PMA (#374) landing together (#375).

**Story-ID Auto-Provisioning for Dispatch (PR #407)**
- `dispatch_agent()` now auto-provisions a `story_id` when a dispatched task has none, closing a gap where ad hoc dispatches (not tied to an existing story) fell outside cost/capability tracking.

**`can_gh_write` Capability Routing (issues #423/#426, PRs #427/#432/#438)**
- `AGENT_CAPABILITY_BASELINES` gained a `can_gh_write` field so dispatch routing can structurally avoid sending GitHub-write work (`gh pr review`/merge) to agents that can't complete it headless (Agy, Codex, local) — previously enforced only by SOP convention (#427, #432 codified the convention first; #438 made it structural).
- New `--requires-gh-write` dispatch flag and enforcement logic in `dispatch_agent()`.

### Fixed

- **`synlynk watch` crash on `CYCLES.index("work")` (issue #421, fixed by #301, released here):** the `v0.12.0` tag shipped `cmd_watch()` still looking up a `"work"` cycle name that had already been renamed out of `hud.py`'s `CYCLES` list under the GOVERNS seven-stage vocabulary rollout, raising `ValueError: 'work' is not in list` on every invocation. The fix (`CYCLES.index("execute")`) merged to `main` via #301 two days after the `v0.12.0` tag, but was never shipped in a release until now.
- **`synlynk viz --serve` exits immediately, nothing binds the port (issue #421, PR #440, merged as #421):** `_start_server()` spawned the HTTP server on a `daemon=True` thread and returned immediately with no blocking call, so the process exited (killing the daemon thread with it) right after printing "Serving at...". Not a sandbox/forking artifact — reproduced identically in a real terminal. Fix adds `_serve_until_stopped()`, which blocks the main thread until `KeyboardInterrupt` and then cleanly shuts the server down.
- `synlynk migrate` false-positive `MigrationImportError` on idempotent re-runs (#276, #278): natural-key collisions on re-import no longer trip the loud-fail check.
- Dispatch auto-PR branch detection re-derives the worktree's actual current branch instead of trusting the pre-recorded name (#280, #283).
- `synlynk probe` clears `HARNESS_VERSION_DRIFT` for the specific agent just re-probed (#281, #284).
- `synlynk agent add <name>` retrofits onboarding for a newly available CLI agent already on `$PATH` (#277, #285), plus lazy daily housekeeping on the first `synlynk exec` of a new calendar day.
- Token-outlier cost entries now flagged safely instead of silently corrupting averages (#295).
- Stale Cost Visibility / Repo Hygiene SOP text corrected (#290, #296).
- Per-provider model rates with freshness checks across `costs`, `doctor`, and `sentinel` (#289, #297).
- Probe version-token parsing fixed (#294); model version now resolved from agent config files (#287, #292).
- `agent_quotas` now populated from telemetry, plus a new `synlynk quota` CLI (#291, #293).
- Job summary overwrites guarded against clobbering (#387).
- Dispatch worktrees branch from a fresh `origin/main` tip instead of a potentially stale local ref (#398, #395).
- Headless permission denials correctly classified, avoiding false positives from echoed source text (#399, #404).
- Agy permission dispatch enabled (#417).
- GitHub issue #379 follow-up: `.g` file handling fix (#384).
- `__init__.py` modularisation epic marked shipped, closing stale #380 (#401).

Design specs: `docs/superpowers/specs/2026-07-21-command-taxonomy-maturity-reveal-design.md`, capability sweep and PMA specs referenced in PRs #367/#374. Roadmap rows synced for Task-Boundary Cost Fence, Command Taxonomy, and Live Command Selftest (#416). State Engine tiered design (single-user/team/enterprise) drafted for a future release (#412) — not shipped in this version.

## [0.12.0] - 2026-07-15

**Release pitch:** the operational backbone gets provably reliable and provably accounted for — dispatched jobs finish their own git steps, a 5th zero-cost local agent joins the fleet, story routing gets real capability+quota+cost scoring with a fleet batch scheduler, and every dollar synlynk reports is now either structurally sourced or visibly flagged as an estimate.

### Added

**Measurement Ledger Hardening — Phase 1 + Phase 2 + display layer (epic #210, PRs #236/#241/#242/#244/#245/#246/#252/#256/#257/#264/#266/#267)**

*Phase 1 — provenance-tagged cost tracking (PR #236):*
- `cost_entries` gained explicit provenance columns: `cost_source TEXT NOT NULL` (`actual` | `estimated_token_rate` | `estimated_tshirt` | `estimated_manual` | `legacy_unknown`, no default — every `INSERT` must pass it explicitly) and `estimate_basis TEXT`. Migration rebuilds the table and backfills historical rows as `legacy_unknown`.
- `_insert_cost_row()` (`synlynk/db.py`) is now the sole sanctioned writer to `cost_entries`, replacing four independently-drifting direct-SQL write sites in `dispatch.py`, `jobs.py` (×2), and `support_engineer.py`. Upserts by `job_id` when present. Enforced by a call-site audit test that fails the suite if any other file writes to `cost_entries` directly.
- `extract_tokens()` now tags a `.basis` (`regex_pair` | `total_split` | `none`) distinguishing a real per-field token extraction from an 80/20 heuristic guess.
- `.synlynk/model_rates.json` (scaffolded by `synlynk init`) is now the source of truth for per-model rates and `billing_mode`, replacing a hardcoded table; falls back to hardcoded rates on missing/invalid file.
- New 3-tier t-shirt-size token fallback (`_estimate_tshirt_tokens()`) for surfaces with no real token count: story's `estimated_tokens` column → historical average from `cost_entries` (same discipline+phase, ≥3 samples) → fixed conservative default.
- **`synlynk cost log`** — manually log a cost row for native/unwrapped PM or brainstorming sessions with no CLI token data, tagged `estimated_manual`.
- Cost coverage closed across every surface identified in the design spec's audit: `dispatch_agent()`'s exec wrapper (no longer gated on `in_tokens > 0`), `jobs.py`'s reconcile and daemon-reconcile paths, `cmd_launch()`, and `support_engineer.py`'s investigation runs. `synlynk release`, `synlynk probe`, and `synlynk doctor` audited and confirmed correctly out of ledger scope.
- `check_budgets()` gained a dedicated sub-line surfacing failed-job placeholder estimates separately from the headline spend total. `costs.md` and budget parsers now tolerate `[est] `/`[legacy] `/`~` prefixes.
- New "Cost Capture Protocol" section in `CLAUDE.md`.
- `[failed job]` marker fix: `dispatch.py`'s zero-token-failure cost label now prepends (not appends) the marker so it survives `update_costs()`'s 20-character command truncation, restoring `check_budgets()`'s failed-job sub-line to live code.

*Phase 2 — structured-output token adapters, one per dispatch CLI (PRs #244, #252, #256, #257):* replaces the 80/20 heuristic split with a real per-field structured-JSON extraction path for each vendor CLI — Codex, Claude, Agy (Gemini), and Grok all shipped, closing epic #210's adapter scope.

*Display layer (PRs #264, #266):* Vizor's Effort & Cost tab now visually flags estimated-vs-measured cost rows; `synlynk status` gained a `RATES` line (and JSON `rates_updated_at` key) showing when the model rate table was last updated, warning `⚠ never updated` when no rate file exists.

Design spec: `docs/superpowers/specs/2026-07-13-measurement-ledger-hardening-design.md`. Roadmap arc + epic #210 marked shipped (PR #267). Deferred follow-ups filed as issues, out of scope for this release: #260 (Savings Ledger), #261 (dispatch-path unification), #262 (surface consolidation), #263 (stage constants staleness).

**Local Agent — 5th dispatch agent, zero-cost on-device inference (PRs #200/#204/#205/#207/#208/#209)**
- `local` joins claude/codex/agy/grok as a dispatchable agent, running as an `aider` CLI subprocess against an on-device oMLX OpenAI-compatible endpoint — zero per-token cost.
- Capability envelope seeding + concurrency guard so `local` starts with a conservative starter whitelist that self-widens with verified results.
- Real-hardware opt-in pytest tier (`tests/test_local_agent_hardware.py`) exercises actual Aider+oMLX end-to-end, correctly skipped when no local hardware is running.
- Capability-matrix taxonomy worked example + blog post documenting the integration.

**Capability Matrix Hardening — 3-stage routing engine + fleet batch scheduler (epic #137, PRs #139/#140/#141/#147/#148/#150/#151/#152/#154/#156)**
- `_best_agent_for_story()` now scores candidates across three real stages: weighted capability score (VERIFIER tier, dead-signal handling, `pr_review_cycles`/`verified_by_ci` signals), a hard quota-headroom gate (`agent_quotas` table across 5h/hourly/daily/weekly/monthly windows, degraded-mode fallback when quota signal is missing), and a cost tie-break (cheaper model wins when top scores are within 0.15).
- New `synlynk/scheduler.py`: `stories.priority`/`readiness` columns, `synlynk story ready/draft` gate, fleet-level in-batch headroom accounting (story N in a batch sees story 1..N-1's projected spend), retry/reassignment capped at 2 attempts, `synlynk schedule [--execute] [--max-stories N]` CLI.
- GOVERNS seven-stage vocabulary rollout replaces the old CYCLES/CYCLE_COLOURS naming across the capability taxonomy and HUD.
- Capability tag enum enforcement + taxonomy reference doc; `cycle_capability` row dedup migration fix.
- Deferred v2 (reset-timing-aware bin-packing, persistent quota-blocking history, GOVERNS-aware readiness gate) tracked as a goal, gated on 30 days of v1 production data (deadline 2026-08-10) rather than scoped into stories now.

**Job Lifecycle Ground-Truth Verification (#126, #127, #128, #129, PRs #130/#131/#132/#133/#135)**
- `dispatch_agent()` creates a dedicated `git worktree` per dispatched job (`worktrees/<job_id>`, branch `dispatch/<agent>/<job_id>`) instead of sharing the invoking shell's `cwd` — concurrent dispatches no longer collide.
- `_reconcile_jobs()` cross-checks git state when a job's exit sentinel is missing, instead of treating an ambiguous exit as automatic failure; new `"failed_unverified"` status flags "inspect before discarding."
- `files_touched` is real (via `git diff --name-only <merge-base> HEAD` + `git status --short --porcelain`), no longer hardcoded to `[]`.
- `cmd_migrate()` prints the resolved `DB_PATH` and fails loud with `MigrationImportError` on a 0-row import from a non-empty source, instead of a silent green banner.

**Vizor**
- **Architect Map v2** (PR #167): replaces the static tube-map SVG with a live force-directed graph of workspace repos and typed cross-repo edges, a side drawer (path/stack/GitHub/dispatch/Gantt-jump/active-dream-count), and an IDE-style file-tree sub-view.
- **Business Goals Panel** (PR #153): surfaces `goals`/`stories` rollups in the HUD.
- `__init__.py` re-modularized a second pass — 11 focused modules extracted (`synlynk/db.py`, `jobs.py`, `dispatch.py`, `context.py`, `sentinel.py`, `scheduler.py`, etc.), no more single-file monolith (PR #180).

### Fixed

**Dispatch git-finalization reliability chain (#182/#184/#185/#189/#190/#191/#196/#198, PRs #186/#187/#192/#193/#194/#195/#199/#201)**
- Dispatched agents (Codex/Agy) frequently completed real, tested work but didn't reliably finish their own git steps (commit/push/PR). synlynk now performs git finalization itself once, gated on a job's `running`→terminal transition (idempotent by construction) — stages everything except a hard-exclusion list, commits, pushes, opens a PR via `gh pr create` if none exists.
- Borrowed-worktree completions attributed via `origin/<branch>` state instead of being misread as zero-work.
- `HARNESS_INTERNAL_TIMEOUT` jobs now auto-retry (cap 2) instead of landing as a dead failure.
- A job that raced its own disk writes and landed `failed` with `0 touched` is re-inspected once and reclassified `failed_unverified` rather than staying permanently stale.
- Cost accounting no longer bypasses the per-model rate table in 3 places (including a hardcoded `gemini-2.5-pro` $0 bug); `local` gets an explicit $0.0 override regardless of model version.
- Capability router now filters on canonical `discipline`, not the legacy `engg_domain` column.
- Daemon queue launch unified through `dispatch_agent()` so worktree/preflight/permission-flags/concurrency-guard logic isn't duplicated across two divergent paths.
- Harness no longer misreports completed jobs as `FAILED` with fabricated token counts.

**Misc dispatch/CI hardening (PRs #163/#164/#165/#171/#173/#238/#240)**
- Codex sandbox gets `--add-dir <git-common-dir>` so it can write git refs inside a worktree.
- `dispatch --help`'s agent list now derives from `AGENT_CAPABILITY_BASELINES` instead of a stale hardcoded list.
- Stall-killer generalized to detect harness-internal timeouts and checks remote branch activity before hard-failing a silent job.
- 3 baseline CI flakes isolated from runner environment state; Python 3.8 compat fix for a `tuple[str, str]` annotation.
- `dispatch --context-mode full` now warns when used on a task that's already self-contained.

---

## [0.11.0] - 2026-07-05

**Release pitch:** synlynk v0.11.0 is the Agent Ecosystem Operational Layer — every dispatch now carries permissions and recovery paths, your terminal shows a live fleet of agents in real time, and the full workflow discipline is baked into every agent directive file at init.

### Added

**Agent Autonomy Bridge (BS-12, PR #119)**
- **`synlynk dispatch --grant <perm> --revoke <perm>`** — per-task permission overrides; role defaults in `.synlynk/config.json` map 12 roles (pm, review, implement, test, css, infra, etc.) to capability tiers. Resolved set translates to `--allowedTools` (Claude), `--ask-for-approval` (Codex), or a `## Permissions` context header (Agy).
- **`synlynk configure agent <name> [--flag k=v] [--env K=V] [--network-dep host:port]`** — write per-project harness overrides to `.agents/<agent>.json`; `dispatch_agent()` merges at call time: baseline → per-project overrides → per-task grant/revoke.
- **`synlynk jobs --stalled`** — list jobs with `HANDOFF_PENDING` sentinel (set when a job accumulates STALL_NO_OUTPUT, FLATLINE, or QUOTA_EXHAUSTED). Shows job ID, agent, failure sentinel, elapsed time, and recommended next agent.
- **`synlynk jobs handoff <job_id> [--to <agent>]`** — transfer a stalled job to a new agent; appends `## Handoff Note` to the job context file, increments `handoff_count`, updates `previous_agents` (JSON array), launches new dispatch with full context, clears `HANDOFF_PENDING`.
- **`synlynk doctor` TC-5** — scans each directive file for all 6 required SOP section headers; warns (non-blocking) if any are absent. Interactive fix wizard runs after each TC failure with structured fix paths (TC-1–5) and an "I'm stuck" escape that assembles failure context and dispatches Claude for conversational diagnosis.
- **`synlynk sync --repair-sops`** — re-injects missing SOP sections into directive files without touching existing harness fence content. Idempotent.
- **6 SOP blocks** written into CLAUDE.md, GEMINI.md, AGENTS.md, and GROK.md at `synlynk init` and `synlynk sync` time: PR Review Discipline · Brainstorm-First Policy · Design → Plan → Build Sequence · Capability-Based Task Allocation · Cost Visibility · Repo Hygiene.
- **`daemon_jobs` schema additions**: `handoff_count INTEGER DEFAULT 0`, `previous_agents TEXT` (JSON array). Migration applied automatically on first access.

**Live Job Observatory (BS-13, PR #117)**
- **`synlynk watch --live`** — fullscreen live job board: all running/recent jobs with agent, status, elapsed time, cost, and output tail; auto-refreshes every 3s; Ctrl-C to exit.
- **Vizor Observatory tab** — fifth tab in `synlynk viz` browser dashboard: real-time job fleet table (JS polling), per-agent status badges, cost rollup, job output drawer.

**Vizor Efficiency Enrichment (BS-22, PRs #113, #118)**
- **R/W/T budget bars** — per-agent card shows Read, Write, Test utilisation as percentage of TIER1_CAPACITY.
- **Cycle × Agent capability matrix** — `6 × 4` table (dream/plan/work/ship/maintain/engage × Claude/Agy/Codex/Grok) with full/partial/none badges (`cap-full`, `cap-partial`, `cap-none` CSS classes).
- **Per-agent radar hexagon SVGs** — 80×80px SVG radar on each agent card; 6-axis polygon filled at 30% opacity with agent theme colour; axis score maps `full`→1.0, `partial`→0.5, `none`→0.0.

**Ecosystem Status + Capacity (BS-16, PR #110)**
- **`synlynk status`** — terminal platform health: harness compliance table, agent availability, budget pulse (R/W/T capacity bars per agent), 6-cycle capability matrix.
- **`synlynk status --json`** — machine-readable ecosystem snapshot consumed by Vizor as its live data contract.
- **Three dispatch modes**: `eco` (respects R/W/T budget gates), `daily-grind` (default), `perf` (no budget gates).
- **Three new `_preflight_dispatch()` gates**: `CAPACITY_EXCEEDED_INPUT`, `CAPACITY_EXCEEDED_OUTPUT`, `TOOL_PRESSURE`.
- **New `state.db` tables**: `harness_status`, `cycle_capability`; `probe` command extended to seed Tier 1 capacity baselines.
- **`synlynk/status.py`** new module; `HarnessSnapshot` dataclass in `hud.py`.

**Modularisation (chore, PRs #103–#109)**
- Extracted `synlynk/__init__.py` (11,268L) into five focused modules: `synlynk/probe.py`, `synlynk/sentinel.py`, `synlynk/upgrade.py`, `synlynk/dispatch.py`, `synlynk/_constants.py`. `__init__.py` reduced to ~1,500L of orchestration and CLI surface.

### Fixed

**TC-2 dispatch fix arc (PRs #114–#116)**
- Fixed false-positive TC-2 failures caused by Agy `dispatch_flags` baseline including `--non-interactive` (valid for Agy but flagged as invalid by harness validator). Corrected per-agent flag baseline maps.
- Fixed `_run_tc2` seeding invalid flags into the passed list on first scan, blocking all subsequent Agy dispatches.
- `synlynk logs` now shows exit summary + TC-2 preflight gate result per dispatch.

**BS-12 review fixes**
- `--repair-sops` now merges missing SOP blocks into existing harness fence body instead of replacing the entire fence.
- TC-5 result wired into `all_passed` in `cmd_doctor`; doctor now exits non-zero when SOPs are missing.
- Handoff note included in `handoff_task` sent to new agent (was reading context before append).
- TC-5 fix menu scoped to agents with missing sections only (was firing for all agents in loop).
- `--flag KEY` (boolean flag without `=`) in `configure agent` now uses `partition` instead of crashing with `ValueError`.

**BS-22 review fixes**
- Removed `is_placeholder` short-circuit in SVG circles matrix that contradicted the new text capability matrix.
- CSS class `cap-{support}` now normalised to lowercase; prevents unstyled cells from mixed-case DB values.
- Removed unreachable dead-code fallback block in `get_capability_level()`.

### Changed
- `synlynk doctor` interactive fix wizard replaces silent print-and-exit after TC failures.
- `_check_job_stall()` now also writes `HANDOFF_PENDING` sentinel on STALL_NO_OUTPUT / FLATLINE / QUOTA_EXHAUSTED.
- `dispatch_agent()` merge layer: baseline → `.agents/<agent>.json` harness overrides → per-call `--grant`/`--revoke`.

---

## [0.10.0] - 2026-07-03

**Release pitch:** synlynk v0.10.0 is the Developer Preview — install it via pipx, set up your workspace in 60 seconds with the terminal wizard, and get a live browser dashboard that shows exactly what your agent team is doing.

### Added

**FTUE + Onboarding**
- **`synlynk init --wizard`** — FTUE typeform-style TUI wizard (6 screens: home harness detection, workspace topology, skills scan, agent fleet, role assignment, launch cheat sheet). Mandatory Phase 0 silent scan; writes workspace config, state.db, and role blocks into each agent's directive file. Ctrl-C before completion leaves no state.
- **`synlynk scan`** — re-runnable repo analysis: detects topology (single/mono/multi), fingerprints stack per repo/package via 14 file-presence heuristics, parses CLAUDE.md/GEMINI.md/AGENTS.md, maps to workspace in state.db, regenerates structured context.md. Flags: `--refresh`, `--add <path>`, `--remove <path>`, `--dry-run`.
- **`synlynk launch`** — FTUE task picker TUI with 6-cycle SDLC view (Dream · Plan · Work · Ship · Maintain · Engage); 12 scan-triggered launch templates (3 core + 9 stack-aware); dispatch preview screen; `synlynk open` replaces old `synlynk launch <agent>` for direct agent open. (BS-19, PR #94)
- **`synlynk roles`** — print current agent role table from `.synlynk/config.json`; `synlynk init` and `synlynk doctor` now generate per-agent directive role blocks (`## Your Role` in CLAUDE.md, GEMINI.md, AGENTS.md). (BS-12a, PR #95)

**State + Migration**
- **`synlynk migrate`** — one-shot atomic import of `project-docs/` markdown into state.db (8 steps: import → copy to `.synlynk/project-docs/` → `git rm` → `.gitignore` → sentinel → commit). After migration, every DB write immediately mirrors to `.synlynk/project-docs/` as a local backup (write-through). Flags: `--dry-run`, `--recover` (re-import from backup after DB loss), `--setup-dr` (configure cloud-synced DR folder).
- **`synlynk memory add`** / **`synlynk devlog append`** — write memory entries and devlog sessions to state.db with immediate flat-file write-through.
- **5 new state.db tables**: `memory_entries`, `roadmap_arcs`, `roadmap_phases`, `cost_entries`, `devlog_entries`; `gh_issue` column on `stories`.
- **DR sync** — configurable `dr_sync_path` in `.synlynk/config.json`; every write-through copy is also synced to a cloud-synced local folder (iCloud/GDrive/OneDrive). No OAuth, no new deps.

**Deep Scan**
- **`synlynk scan` (deep mode)** — 6-stage pipeline: repo fingerprint, dependency graph, test coverage ratio, doc coverage, CI health, churn density. Stage Cards TUI with progress indicators; scan fences written to state.db; `synlynk launch` templates upgrade automatically from scan signal data. 6 new scan fields: `test_ratio`, `readme_word_count`, `has_ci`, `has_docs`, `has_type_hints`, `has_orm`. (BS-20, PR #96)

**Daily-Driver Commands**
- **`synlynk jobs --summary <id>`** — after every job closes, print structured summary: files touched, exit status, cost, tokens, duration; append to `.synlynk/logs/<job_id>.summary`; readable via `synlynk jobs --summary <id>`. (PR #97)
- **`synlynk release`** — Ship cycle stub: bump VERSION, generate CHANGELOG entry from merged stories since last tag, write blog post stub in `docs/blog/`; `--dry-run` previews without writing. (PR #98)
- **`synlynk status --platform`** — infrastructure health view: harness compliance (last probe, any DRIFT sentinels), agent availability table (installed/version/TC status), budget pulse (daily/weekly burn rate). (PR #99)

**Browser Dashboard**
- **`synlynk viz`** — 5-view local browser dashboard generated from `state.db`, served at `http://localhost:8721`. Views: Gantt (accordion drill-down, stage bars, pencil notes), User Journeys (split-pane, `docs/journeys/*.md`), Architect Map (tube map SVG from `vizor-tube.json`), Effort & Cost (SVG bar charts), Efficiency (agent report cards + sentinel timeline). Sticky note system: `POST /note` → `viz-notes.json` → injected into `generate_context()` (visual annotation → AI context loop). Live JS polling + browser notifications. Zero new deps. (BS-21, PR #101)

**Packaging**
- **pipx packaging** — `pyproject.toml` with `[project.scripts]` entry point; VERSION is the single source of truth in `synlynk/__init__.py` (pyproject.toml reads it via dynamic attr). Install via `pipx install git+https://github.com/nikhilsoman/synlynk`.
- **`_detect_install_type()`** — detects pipx vs pip vs script install; `synlynk upgrade` routes to `pipx upgrade synlynk` when installed via pipx.

### Changed
- **`generate_context()`** routes to `_generate_context_from_db()` when `.synlynk/.synlynk_migrated` sentinel is present; reads from state.db (top story, recent devlog entries, recent memory sections).
- **`install.sh`** derives VERSION dynamically from `synlynk/__init__.py` instead of hardcoding.
- **Python requirement** raised from 3.8+ to 3.9+.
- **Refactor:** `main()` extracted to `synlynk/cli.py`; data-layer functions extracted to `synlynk/db.py`. Single-file `bin/synlynk.py` is now a thin dispatcher.
- README fully overhauled: pipx install, badge strip, wizard-first 60-second quickstart, state.db architecture, all new commands documented.

### Tests
- **747 tests** (up from 588 at v0.9.8); 28 new migrate tests, 28 launch/FTUE tests, 21 Vizor tests, 7 packaging tests, 40 deep-scan tests, full E2E round-trips.

---

## [0.9.8] - 2026-06-27

### Added
- **`synlynk exit`** — reverse all synlynk onboarding: strips managed sections from tracked
  instruction files (CLAUDE.md, GEMINI.md, etc.), removes `.agents/` profiles and `.synlynk/`
  directory, writes `SYNLYNK_HANDOFF.md` with re-init instructions. Dry-run by default;
  `--confirm` to execute. `--remove-docs` optionally removes `project-docs/`.
- **`synlynk repair`** — exit + immediate re-init from captured config (agents, mode, org, repo,
  docs-dir). Dry-run by default; `--confirm` to execute.
- **`synlynk sync`** — propagate updated synlynk artifacts (instruction file sections, missing
  `.agents/` profiles) to an existing repo without full re-init. Dry-run by default;
  `--confirm` to execute.
- **`_strip_synlynk_section(path, marker_style)`** internal helper — removes synlynk-managed
  block from any instruction file; handles html/hash/none marker styles; leaves surrounding
  user content intact.

### Changed
- VERSION bumped `0.9.7 → 0.9.8`

---

## [0.9.7] - 2026-06-26

### Added
- **Grok as a first-class fourth agent peer** alongside claude/agy/codex across all synlynk subsystems
- `AGENT_CAPABILITY_BASELINES["grok"]` — cli, non_interactive_flags (`-p`), prompt_via_arg, dispatch_flags
  (`--always-approve`), roles (builder/architect), strengths
- `AGENT_DISCOVERY_DEFAULTS["grok"]` — discovery path `~/.grok`
- `_probe_model_version` — `grok -v` probe + `grok-[\w.-]+` version pattern
- `GROK.md` template — identity (`Co-Authored-By: Grok <noreply@x.ai>`), branch prefixes
  (`feat/grok/`, `fix/grok/`), standard session/worktree/live-issues sections, `synlynk:start/end` markers
- `_INSTRUCTION_TARGETS` + `_MARKER_STYLE_FOR_TOOL` entries for GROK.md
- Init wizard: GROK.md in `trio_content` + `_agent_guards`; `agent_slots` default expanded to four agents;
  `--agents` default updated to `claude,agy,codex,grok`
- `_inject_grok_rules()` — prepends `--rules GROK.md` for all grok exec calls; adds
  `--rules .synlynk/context.md` in headless (`-p`) mode; silently skips missing files
- `dispatch_agent()` — `--always-approve` → `--permission-mode bypassPermissions` fallback via
  agent profile `always_approve_unsupported`; `--output-format json` for grok headless dispatch
- `extract_tokens()` — nested `usage.input_tokens/output_tokens` pattern for Grok JSON output
- `extract_model_version()` — tier-2 path via `.agents/grok.json` `"model"` field
- `GROK.md` written to the synlynk repo itself (100 lines, markers bookending)
- 15 new tests covering all registration, instruction file, init wizard, exec injection, dispatch,
  and token/model extraction paths

### Fixed
- Stale time-sensitive fixture in `test_collect_capability_drop_returns_finding` — hardcoded
  2026-06-21 timestamps replaced with `datetime.now(timezone.utc)`-relative values

---

## [0.9.3] - 2026-06-23

### Added
- `SynlynkDaemon` class — subclasses `WatchDaemon` to add an embedded HTTP server thread on
  `localhost:27471` and persistent job dispatch on every poll tick; double-fork daemonization
  inherited from `WatchDaemon`; separate pidfile `.synlynk/daemon.pid` and log `.synlynk/daemon.log`
- `daemon_jobs` table in `state.db` — persistent job queue with `priority` (1–10), `depends_on`
  (JSON array of job IDs), and full status lifecycle `queued → running → done | failed`
- `_reconcile_daemon_jobs()` — reaps finished child processes using `os.waitpid(WNOHANG)` (zombie-safe),
  reads `.exit` files for exit codes, updates `status`/`exit_code`/`completed_at` in state.db
- `_dispatch_ready_jobs(max_parallel)` — launches queued jobs respecting concurrency cap and dependency
  chains; propagates `failed` status to downstream dependents immediately; commits per-job for
  crash-safe restart semantics
- HTTP API on `localhost:27471` — 10 endpoints: `GET /context`, `GET /status`, `GET /jobs`,
  `GET /jobs/<id>`, `POST /dispatch`, `GET /stories`, `GET /stories/<id>`, `GET /capability`,
  `GET /sentinel`, `POST /checkpoint`; `_ReuseAddrHTTPServer` subclass prevents `Address already
  in use` on rapid restart; `threading.Lock` guards concurrent `generate_context()` calls
- `synlynk daemon start|stop|status|restart` CLI command
- `synlynk daemon --install-service` — writes and activates platform service unit:
  macOS: `~/Library/LaunchAgents/com.synlynk.daemon.plist` via `launchctl load -w`;
  Linux: `~/.config/systemd/user/synlynk-daemon.service` via `systemctl --user enable --now`;
  Fallback: `@reboot` crontab entry
- `synlynk daemon --uninstall-service` — reverses each platform path; handles `FileNotFoundError` gracefully

### Fixed
- Daemon zombie process detection: replaced `os.kill(pid, 0)` with `os.waitpid(WNOHANG)` so
  exited child processes are properly reaped rather than staying `running` indefinitely
- Dependency deadlock: queued jobs whose dependency fails are immediately marked `failed` rather
  than staying queued forever
- Transaction isolation in dispatch: each launched job is committed individually so a crash
  mid-loop cannot produce duplicate spawns on restart

---

## [0.9.2] - 2026-06-22

### Added
- `synlynk join` — new member onboarding: seeds a devlog stub for the joining user, regenerates
  AI context files (CLAUDE.md, GEMINI.md, AGENTS.md) with the joining member's identity, and
  prints a team digest showing all active members and their recent focus areas
- `synlynk team status` — team digest view: lists all members with devlog presence, current
  story assignments, token budget consumption, and last-active timestamp; reads
  `project-docs/devlogs/<user>.md` across all contributors
- `synlynk decide <topic> --panel <agents>` — multi-agent consensus panel: dispatches the
  panel agents non-interactively with the same decision prompt, collects structured
  `DECISION:` blocks from each response, computes a consensus position, and optionally
  writes a signed `Decision` record to `project-docs/decisions/YYYY-MM-DD-<topic>.md`
  with `--record` flag
- `--tokens <N>` flag on `synlynk story create` — set an estimated token budget for a story;
  stored in new `estimated_tokens` column on the `stories` table
- `_seed_devlog(username, root)` helper — writes a devlog stub for the joining user with an
  initial entry so the devlog file exists and is attributable in team digests from day one
- `_generate_ai_context_files(username, root, config)` helper — regenerates CLAUDE.md,
  GEMINI.md, and AGENTS.md with the joining member's name in the `git config user.name` slot
- `_build_team_digest(root)` helper — reads all devlogs from `project-docs/devlogs/`, extracts
  last-active date and focus summary per member; used by both `join` and `team status`
- `_check_upstream_divergence(root)` helper — checks whether the local branch is behind the
  remote before any write to `project-docs/`; prints a warning with advice to `git pull` if
  divergence is detected; continues without blocking so offline workflows still function
  (pull-before-write arbitration)

### Fixed
- None in this release

---

## [0.9.1] - 2026-06-22

### Added
- `--docs-dir <path>` flag on `synlynk init` — override the default `project-docs/` location
  for repos that store docs elsewhere (e.g. `--docs-dir docs/project`)
- `_docs_dir(root, config)` helper — reads `docs_dir` from `.synlynk/config.json`, falls back
  to `project-docs/`; used by `exec`, `checkpoint`, `status`, and `init` so every command
  respects the configured docs location

### Fixed
- Installed binary (`~/.synlynk/bin/synlynk`) crashed with `ModuleNotFoundError: No module
  named 'synlynk'` when invoked outside the source repo after the v0.9.0 package split.
  Fixed by embedding the package `synlynk/` directory in `~/.synlynk/lib/synlynk/` at install
  time and prepending `$HOME/.synlynk/lib` to `sys.path` in the installed shim.
- `synlynk init` in a repo with existing `project-docs/` overwrote the existing docs with
  blank templates. Fixed by detecting existing files via `_find_existing_doc()` and migrating
  their content to the new location (or skipping write if no relocation is needed).

---

## [0.9.0] - 2026-06-21

### Added
- Scoped dispatch context: `exec` now injects a per-task section (`## Current Task`) with
  only the relevant plan block instead of the full devlog, reducing context window usage
- `## Relevant Files` injected per dispatch from the source map — derived from the task
  description matched against `source-map.md` symbols
- `## How to Verify` contract injected per dispatch — specifies acceptance criteria the agent
  should validate before declaring the task done
- Per-agent prompt framing: Claude, AGY, and Codex each receive a tailored preamble that
  matches their CLI interaction model (conversational vs. task-oriented vs. non-interactive)
- Ed25519 capability rating signing: every `capability_ratings` row is signed with the project
  key so ratings cannot be forged across project boundaries
- Anti-gaming quality cap: `test_count < 3` stories are capped at quality score 5.0 regardless
  of other signals, preventing artificially inflated ratings for untested work
- `synlynk/` package split: all ~5000 lines of application logic moved from `bin/synlynk.py`
  into `synlynk/__init__.py`; `bin/synlynk.py` becomes a 5-line import shim

### Fixed
- `capability_ratings` entries were not being attributed to the correct project when multiple
  synlynk-managed repos shared the same `~/.synlynk/` directory — Ed25519 project key now
  scopes all ratings correctly

---

## [0.8.0] - 2026-06-21

### Added
- `synlynk agent run` — foreground support engineer investigation: collects signals, formats a
  structured report, and offers to file a GitHub issue or draft a fix PR
- Five signal collectors for the support engineer archetype: failing tests, flaky tests,
  coverage gaps, stale dependencies, open GitHub issues exceeding age threshold
- 7-day and 30-day deduplication: signals already filed within the window are suppressed so
  the agent doesn't file duplicate issues on repeated runs
- `synlynk agent --install-cron` — registers a launchd plist (macOS) or systemd timer
  (Linux) that runs the support engineer agent on a configurable schedule
- `.agents/` config directory: `support-engineer.json` defines signal weights, age thresholds,
  and notification channels per project; read by `synlynk agent run` at startup
- GitHub issue filing via `gh issue create` with structured body including signal summary,
  affected files, and suggested fix skeleton
- Draft fix PR creation via `gh pr create` for issues with high-confidence fix candidates

---

## [0.7.0] - 2026-06-20

### Added
- `synlynk scan` / `synlynk scan --deep` — language-agnostic source scanner: reads file tree,
  extracts top-level symbols from Python/JS/TS/Go/Rust/Ruby/Java/C/C++ source, writes
  `source-map.md` and populates `source_symbols` table in `state.db`
- `## Source Architecture` section injected into every `exec` context from the cached scan
  result, giving agents a structural overview without reading individual files
- Passive git-HEAD cache: scan results are keyed to the current git HEAD SHA; a re-scan is
  only triggered when HEAD changes, not on every `exec` call
- `synlynk scan --status` — shows last scan timestamp, HEAD SHA, and symbol count without
  re-scanning
- Dual storage: symbols written to both SQLite `source_symbols` table (queryable) and
  `source-map.md` (human-readable, injected into agent context)
- Language detection by file extension with fallback to content heuristics

### Fixed
- `synlynk scan` no longer traverses `.git/`, `node_modules/`, or `.synlynk/` directories

---

## [0.6.1] - 2026-06-17

### Added
- Instruction reach to seven additional IDE/editor targets: Cursor (`.cursor/rules/`),
  GitHub Copilot (`.github/copilot-instructions.md`), Windsurf (`.windsurfrules`),
  Cline (`.clinerules`), Aider (`.aider.conf.yml`), Continue (`.continue/config.json`),
  and Sourcegraph (`.sourcegraph/memory.md`)
- SHA manifest (`instructions.json`) tracking the synlynk-managed section hash for each
  generated file; used for drift detection
- Runtime drift detection: `exec` warns if any tracked instruction file's section has been
  externally modified since last generation
- `synlynk instructions status / diff / update / ack` — manage instruction file state
- Task status model: 5 states (`active`, `done`, `deferred`, `superseded`, `absorbed`);
  deferred tasks are included in context with reduced weight; `checkpoint` archives resolved
  states to a separate section
- AGY CLI replaces Gemini CLI throughout: all references to `gemini` updated to `agy`
- VERSION synced to GitHub releases (was incorrectly stuck at 0.4.x)
- `DB_PATH` centralised to `~/.synlynk/projects/<git-root-hash>/state.db` so the database
  is shared across worktrees of the same project

---

## [0.6.0] - 2026-06-14

### Added
- Model version tier-2 probe: `discover_agents()` now probes for Opus/Sonnet/Pro variants in
  addition to the base model, annotates capability entries with `model_tier`
- `synlynk pr check` — validates that the current branch's diff satisfies the story's
  acceptance criteria before opening a PR; exits non-zero if criteria unmet
- `synlynk score attest` — manually attest a story's quality score with a signed reason;
  appended to `capability_ratings` with `attestation=true` flag
- Verifier pipeline output capture: `run --trio` now captures and surfaces the Verifier
  agent's structured review comment
- Tokq `org_domain_tags` capability dimension: stories can be tagged with domain taxonomy
  labels (`backend/api`, `frontend/ui`, etc.) for cross-project capability aggregation
- Constraint propagation: blocking story constraints propagate to child tasks; dispatching a
  child task for a blocked story emits a warning and requires `--force`

---

## [0.5.0] - 2026-06-14

### Added
- SQLite WAL state database (`~/.synlynk/projects/<hash>/state.db`) replacing the flat JSON
  job store; WAL mode enables concurrent reads from multiple agent processes
- Model-aware routing: `dispatch` selects agent by matching story domain tags against
  `capability_ratings`; no domain match falls back to round-robin
- 3D domain taxonomy for capability rating: `(agent, domain, model_tier)` composite key
  replaces flat per-agent scores
- Quality signal hierarchy: test coverage, PR review comments, story completion rate, and
  task duration all feed the capability score; weights configurable in `.synlynk/config.json`
- `synlynk story create <title>` — create a new story in `state.db` with optional domain,
  priority, and acceptance criteria
- `synlynk story list` — list stories with status, domain, assignee, and capability score
- `synlynk score` — print capability score breakdown for all agents across all domains

---

## [0.4.2] - 2026-06-17

### Added
- Task status model (`active` / `done` / `deferred` / `superseded` / `absorbed`) added to
  the context schema; deferred tasks included in `context.md` with a `[deferred]` prefix
- `checkpoint` archives all resolved-state tasks to a `## Resolved Tasks` section rather than
  deleting them — preserves decision history while keeping the active list clean
- Agent instruction templates updated to explain the 5-state model and checkpoint archival

---

## [0.4.1] - 2026-06-17

### Added
- Section marker system: synlynk-managed blocks in instruction files delimited by
  `<!-- synlynk:start -->` / `<!-- synlynk:end -->` markers so user customisations outside
  those markers are preserved on regeneration
- SHA manifest (`instructions.json`): tracks content hash of the synlynk section in each
  generated file; used for drift detection
- `synlynk instructions status / diff / update / ack` — full CLI for managing instruction
  file drift
- `DB_PATH` centralised: all state now written to `~/.synlynk/projects/<git-root-hash>/`
  rather than `.synlynk/` within the project, so the database is shared across all worktrees
  of the same project

### Fixed
- `init` no longer regenerates files that already contain a synlynk section — protects user
  customisations from accidental overwrite

---

## [0.4.0] - 2026-06-14

### Added
- `AGENT_CAPABILITY_BASELINES` — hardcoded capability dict for claude/gemini/codex/agy with
  `cli`, `non_interactive_flags`, `roles`, and `strengths` per agent
- `discover_agents(config)` — probes each known agent CLI with `--version`, returns functional
  agents with their roles and capabilities; supports per-project path overrides via config
- `_static_scan(root)` — reads git log, README, and file tree to produce a structured project
  context dict (project name, commit count, languages, recent topics)
- `_write_informed_skeleton(scan)` — writes project-docs/ first draft using scan results
  instead of blank placeholders
- `_llm_enrich(agent_name, agent_cli, scan)` — opt-in step that calls the best available agent
  non-interactively to synthesise an informed `roadmap.md` from scan results
- `init()` refactored to a 6-step wizard: scan → **Magic Moment 1** (workgroup discovery table
  showing all detected agents with roles) → doc bootstrap → LLM enrichment offer → cloud nudge
  → finalise config
- `dispatch_agent(agent, task, story_id)` — launches agent CLI in background using
  `subprocess.Popen(start_new_session=True)`, captures stdout to `.synlynk/logs/<job_id>.log`,
  writes PID and job metadata to `.synlynk/jobs.json`
- `_load_jobs()`, `_save_jobs(jobs)` — read/write `.synlynk/jobs.json`
- `_reconcile_jobs()` — probes PIDs of running jobs via `os.kill(pid, 0)` on every startup;
  marks unreachable PIDs as failed/completed; called as first action in `main()`
- `synlynk dispatch <agent> --task <text> [--story <id>]` — **Magic Moment 2**: fire and
  forget agent dispatch from any shell
- `synlynk jobs [--all]` — list running/recent jobs with status, agent, and task
- `synlynk logs --job <id> [--tail N]` — tail the log file for a job
- `synlynk shell [--story <id>]` — open an interactive agent shell with story context injected
- `synlynk launch <agent> [--story <id>]` — interactive launcher that prompts for task before
  dispatching
- `synlynk run --trio <task>` — dispatches the same task to all functional agents in parallel
  (Architect, Builder, Verifier roles)
- ANSI colour helpers (`_BOLD`, `_GREEN`, `_YELLOW`, `_CYAN`, `_DIM`, `_RESET`) for wizard UI

### Fixed
- `_reconcile_jobs()`: `PermissionError` from `os.kill(pid, 0)` means the process exists (owned
  by another user) — no longer crashes the CLI; job correctly stays `running`
- `_reconcile_jobs()`: empty `log_file` no longer accidentally reads/deletes an unrelated
  `.exit` file in the current working directory
- `_llm_enrich()`: baselines now indexed by canonical agent name (not CLI binary path), so
  custom CLI paths still resolve the correct non-interactive flags

### Infrastructure
- 5 new reconcile/enrich tests; 4 new E2E tests (dispatch, jobs, logs, reconcile startup)
- 188 tests total (up from 140)

---

## [0.3.0] - 2026-06-03

### Added
- Enriched agent instruction templates: CLAUDE.md, GEMINI.md, AI_INSTRUCTIONS.md now include
  Live Issues SOP (Sev1/Sev2/Sev3 with RCA doc path pattern), Git Worktree-First Policy,
  per-agent branch naming and commit trailers, Mid-Session Anti-Amnesia Protocol (Phase 1/2
  cadence), Mandatory 4-Doc Discipline, and GitHub Projects v2 GraphQL integration block with
  parameterizable `PROJECT_ID`
- `AGENTS.md` — new Codex agent instruction file, generated at repo root on `synlynk init`
- `synlynk init --agents <claude,agy,codex>` — controls which agent files are generated
  (default: all three). Omit an agent to skip its file
- `synlynk init --mode <solo|team>` — writes `project-docs/.synlynk_config.json` with the
  chosen mode at init time (previously this file had to be created manually)
- `synlynk init --org <org>` — stores GitHub org name in `.synlynk/config.json`
- `synlynk init --repo <repo>` — stores GitHub repo name in `.synlynk/config.json`
- `synlynk init --project-id <id>` — fills GitHub Projects v2 node ID into all generated agent
  files, replacing the `TODO: PROJECT_ID` placeholder
- GEMINI.md includes AGY/Gemini CLI transition note: file is shared by Gemini CLI (until
  2026-06-18) and AGY CLI (AntiGravity) thereafter; no migration of the file is needed
- `_build_templates(org, repo, project_id)` internal function replaces the static `TEMPLATES`
  dict and `_SESSION_PROTOCOL` string, enabling parameterized template generation

### Changed
- `synlynk init` now writes `project-docs/.synlynk_config.json` directly (previously missing
  from init, requiring manual creation)

---

## [0.2.1] - 2026-05-17

### Fixed
- `exec_command()` now returns the child process exit code and `main()` calls `sys.exit()` with it — previously a wrapped command exiting non-zero would cause `synlynk exec` to exit 0, silently swallowing failures
- `parse_costs_md()` was reading the wrong column (`parts[6]` = Summary instead of `parts[5]` = Estimated Cost USD), causing `status` and budget checks to always report $0.00
- `install.sh` version corrected from `1.2.0-lite` to `0.2.0`
- `conftest.py` fixture schema aligned with real `costs.md` format (6-column) so budget tests exercise the correct parser behavior

### Removed
- Dead functions `log_telemetry()`, `extract_tokens()`, and `update_costs()` — superseded by `log_telemetry_event()` and manual cost tracking; removed to prevent confusion

### Infrastructure
- `.gitignore` expanded to cover `.synlynk/`, `__pycache__/`, `*.pyc`, `.DS_Store`, `test_archive/`, `test_context_output/`, `.venv/`
- `project-docs/roadmap.md` updated to reflect v0.2.x reality (was stale with v1.2/v1.3/v1.4 references)
- Test added for exit code propagation (47 tests total)

---

## [0.2.0] - 2026-05-17

### Added
- `synlynk watch start/stop/status` — background daemon that polls `project-docs/` and regenerates `context.md` on any file change, with configurable interval and debounce
- `synlynk checkpoint` — archives completed `[x]` tasks from `todo.md` into the user devlog, refreshes context, and emits a structured telemetry event
- `synlynk status` — project state dashboard showing active tasks, last checkpoint, sentinel alerts, budget, and watcher state; `--json` flag for machine-readable output
- `synlynk init --force` — overwrite existing template files
- `set_state()` — writes `.synlynk/state` and updates terminal title with state icon (`●` watching / `⚡` active / `○` stopped)
- Helper functions: `get_username()`, `get_mode()`, `load_config()`, `parse_costs_md()`
- `log_telemetry_event()` — structured event logging with `schema_version` and `type` fields
- `_check_costs_freshness()` — warns when `costs.md` has not been updated within the current session
- Devlog archiving: entries older than 30 days moved to `devlogs/archive/YYYY-MM.md`

### Changed
- `generate_context()` — now compacts output: excludes completed `[x]` tasks, includes only "In Progress" roadmap rows, injects sentinel alerts at top when present, scoped to last 7 days of devlog
- `check_budgets()` — now reads cumulative spend from `costs.md` instead of telemetry; request count sourced from telemetry `type=exec` events
- `check_flatline()` — now writes alerts to `.synlynk/sentinel.md` in addition to stdout
- `exec_command()` — uses `subprocess.Popen` (no stdout capture) for full TTY interactivity with Claude Code and Gemini CLI
- `CLAUDE.md` / `GEMINI.md` templates — include full session protocol: startup checklist, during-session rules, session-end steps
- `VERSION` bumped to `0.2.0`

### Fixed
- Type hint `str | None` replaced with `Optional[str]` for Python 3.8 compatibility (union syntax requires 3.10+)

### Infrastructure
- Added pytest test suite (`tests/conftest.py` + `tests/test_synlynk.py`) with 46 tests and `project_dir` fixture
- Added GitHub Actions CI workflow (runs pytest on Python 3.8, 3.10, 3.12 on push and PRs)
- Added `LICENSE` (MIT), `CONTRIBUTING.md`, PR template, issue templates

---

## [0.1.0] - 2026-05-14

Initial public release.

### Added
- `synlynk init` — bootstraps `project-docs/` (roadmap, todo, memory, costs, devlogs) and writes `CLAUDE.md`, `GEMINI.md`, `AI_INSTRUCTIONS.md`, `.cursorrules` and `.synlynk/config.json`
- `synlynk exec <cmd>` — wraps any AI CLI: injects context, checks budget, logs telemetry, detects flatline loops
- `synlynk upgrade` — checks GitHub releases API for newer versions
- `generate_context()` — compiles `project-docs/` into `.synlynk/context.md`
- `check_flatline()` — detects 3 consecutive failures of the same command
- `check_budgets()` — warns at 80% of configured USD/request limits
- `log_telemetry()` — rolling JSON log of last 100 exec events
- `install.sh` — global installer, adds synlynk to `~/.synlynk/bin/` and PATH

[Unreleased]: https://github.com/nikhilsoman/synlynk/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/nikhilsoman/synlynk/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/nikhilsoman/synlynk/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/nikhilsoman/synlynk/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nikhilsoman/synlynk/releases/tag/v0.1.0
