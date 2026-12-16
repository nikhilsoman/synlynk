# Proposed release sequence: v0.41.1 to GA

Status: proposal, not approved. Every release below is a working title and every ordering is open to reorder or drop. Version numbers are placeholders until release governance assigns them. Companion to [the v0.41.0 retro](2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md).

Sizing = open stories linked directly to the goal in `state.db` on 2026-12-16 (not rolled up from child goals). Many goals have no stories yet; those need grooming before they can be sized.

## Ordering principle

Each release makes the next one cheaper or safer: first releases that finish by themselves, then roles that run unattended, then the tools that speed up work (Native Skill, Domain Packs), then repos beyond synlynk, then hosted and public.

## Sequence

| # | Release (working title) | Type | Theme | Constituents (goal, open stories) |
|---|---|---|---|---|
| 1 | **v0.41.1** Releases finish themselves | patch | Fix the release path so one approval ends in a fully published release | goal-12917323 gate (11), goal-042996da auto-publish (3), goal-9b2faa03 release framework (10), drift gate goals 4c20a25c and 5bc9889f; #5948, #5947, roadmap CLI bugs |
| 2 | **v0.41.2** Quota and estimate truth | patch (hygiene) | Know remaining quota and per-task cost before dispatch, so harnesses stop running dry | Quota-aware dispatch repair, per-task estimator rebuilt from history, burn-rate weights cleanup (see hygiene evidence). New goal; goals c889903b and 411273e7 overlap |
| 3 | **v0.41.3** Harness reliability and recalibration | patch (hygiene) | Explain and fix Codex and Agy dispatch failures; critical per-harness capability assessment; recalibrate on every harness update and catalog change | New goal; goals aa48c456 and 4c096741 overlap; 68 Codex circuit-breaker trips and 134 Codex unpushed-branch outcomes in 14 days |
| 4 | **v0.41.4** CI and test hygiene | patch (hygiene) | Fast, quiet CI: slow and flaky tests quarantined or fixed | New goal; goals 85eb189e and 13762e51 overlap; 24-minute CI outlier, macOS 3.12 near-timeout, flaky 3.10 test |
| 5 | **v0.41.5** Trustworthy graph and role identity | patch | Never show a stale graph; role Apps can push | goal-f9979a60 (15), goal-2e22de40 (17). Currently anchored v0.41.2 (arc-26); moves here |
| 6 | **v0.42.0** Advisory L1 operations | minor | PM, TPM, MAINTAINER run unattended; owner touches only proposals | Ownership registry (new goal), PM sweep goal phase-goal-7F671A29 (12), flow control goals 80b2f1fa, 4151c48d, 4347534d, ce5c218a (8), 4c096741 (6), f195fb62 (7), miner-defect fix, human-touch and half-state metrics |
| 7 | **v0.42.1** Measured routing and cost truth | patch | Routing and spend decided by measured data; Muse eligible | goal-d407aadc Muse (21), c889903b catalog (4), aa48c456 capability metric (7), 411273e7 PM-session cost (6), cost-ledger repair phase-goal-C380081E |
| 8 | **v0.43.0** Synlynk Native Skill | minor | Procedure layer for every harness | goal-483f99a3 (29), goal-75aba14e skill-tree delivery (2), goal-90e73dfd GOVERNS checkpoint directives (27), goal-a222b393 Charter v3 (12). Spec chain already merged (surface design, CLI coverage, modular providers) |
| 9 | **v0.44.0** Domain Pack Creator and Updater | minor | Packs built and kept current by a role, activated only after review | goal-pack-taxonomy, one reference pack, deterministic composition and upgrade fixtures. Needs a new goal and spec; today it exists only as a module line in the 12-12 proposal. Framework itself shipped in v0.40.0 (goal-4459c851) |
| 10 | **v0.45.0** Autonomous delivery on other repos | minor | Same L1 model on rxcc, then vdowrx, then hitchcock | arc-24 phase goals 75CE74B9 (rxcc), 721333D7 (vdowrx), 5D639C7A (hitchcock), 693618FF cross-repo dispatch, goal-cb4e9769 autonomy models (11), goal-06758149 per-project roles. rxcc first, decided by the owner 2026-12-16; vdowrx and hitchcock follow only after rxcc meets the L2 evidence bar |
| 11 | **v0.46.0** Hosted: accounts, MAPs, hosted Domain Pack Creator | minor | synlynk.com runs what v0.44.0 does locally | goal-256d17d6 MAPs (18), goal-56bfbfa1 accounts (2), goal-d8cb407d sync (2), goal-ef42902a messaging (2), goal-9897a44d billing (2); hosted pack creator as a new goal on top of release 9 |
| 12 | **v0.47.0** Core + Personal public preview | minor | Install, onboard, support loop for strangers | arc-20 phases (task receipt, clean-VM onboarding, zero-friction Personal, support loop), goal-528ecd19 zero-risk distribution (8), goal-8d34c416 local harness (5), goal-791b2c8a baseline (8) |
| 13 | **v1.0.0** General availability | major | Public release | Gate: 5 consecutive clean releases, two other repos at L1, public-preview matrix passed. Includes arc-22 Fly burst execution, goal-20bb3987 capability index |

## Parked, not scheduled

Agent Studio (goal-658aa384, 11), DevEx v2.0 (goal-e79062e8, 4), speculative rebase (goal-bf5af39f), sandboxing (goal-abecd18c), DeepSeek plugin (goal-c7113f58), SuperAgents (goal-11ee99c9), book readership (goal-0c4e96ff). They carry no dependency for releases 1 to 10; TPM may slot them into the nearest minor with spare capacity.

## Hygiene evidence (14 days to 2026-12-16, from `state.db`)

- **Estimates are wrong by roughly a factor of two on cost, and far worse on output.** Mean absolute error of estimated vs actual cost is 92 to 107% across harnesses. Estimated output tokens are 0.07x actual for Agy, 0.09x Grok, 0.25x Claude, 0.54x Codex. Estimating "a good number for each task" is the core quota problem, and history is large enough to fix it (766 Codex and 482 Claude samples in 30 days).
- **Quota snapshots go stale.** Poller staleness reached about 65 hours; Grok's weekly window was at 100% when last read. The legacy `harness_quotas` and `agent_quotas` tables are empty, so any code path still reading them sees no quota at all.
- **Burn-rate weights are keyed on dead or malformed models.** Weights exist for `claude-sonnet-4-6` (1,317 samples) and `o4-mini` while recent jobs resolve to other models, and keys such as `_pkg(...)` and `claude-opus-4-8\n47` show a model-name parsing bug. Agy's heaviest weight is under model `unknown`.
- **Failures are unexplained.** Claude: 301 failed jobs in 14 days, 296 with no recorded reason. 490 Claude and 331 Codex terminal decisions are `unknown_contract`. Codex: 68 circuit-breaker kills and 134 `unpushed_branch`. Agy: 23 failed, 16 `unpushed_branch`, 16 `succeeded_gh_write_failed`. Only 5 jobs never started, so "refused to start" is mostly "started and died without a recorded cause", which is itself the defect.
- **`capability_incidents` has zero rows**, so no harness incident has ever been recorded there, and the **last capability calibration ran 2026-09-07**, over 100 days ago, despite many harness and model changes since.
- **Worktree cap hit:** five Claude dispatches were refused at 150 active worktrees.
- **CI:** runs normally 4 to 7 minutes, with a 24-minute outlier; macOS 3.12 near-timeout and a flaky 3.10 test recorded earlier today.

Candidate further hygiene items for MAINTAINER to file and TPM to slot: `unknown_contract` terminal state, missing failure reasons, malformed model-name parsing, stale burn-rate keys, empty legacy quota tables, stale calibration, worktree cap, duplicate tags v0.39.7 and v0.40.0, `pr check` sentinel-health failure in PR worktrees, no `synlynk cancel`.

## Things the owner should know

- **Domain Pack Creator and the hosted service have no goal yet.** Releases 9 and 11 are placeholders until PM raises goals and an Architect specs them.
- **Existing held proposals are stale.** Studio holds `release_proposal` tickets numbered v0.40.0 to v0.44.0 from 2026-11-17 whose numbers collide with what has since shipped. They should be superseded rather than reused.
- **Several stories sit under goals with many open stories and few done** (Native Skill 29 open, 9 done; GOVERNS checkpoints 27 open, 71 done). Release 8 may be too large for one minor; TPM sizing should decide whether to split.
- **rxcc is the first repo** (owner decision, 2026-12-16).

## How this reaches Roadmap Studio

Studio renders `release_proposal` approval tickets staged by TPM, and owner reorder, hold and drop actions write through the existing proposal protocol. This document is the input to that staging, not a substitute. Staging is a TPM job and must not be hand-written into `state.db`.
