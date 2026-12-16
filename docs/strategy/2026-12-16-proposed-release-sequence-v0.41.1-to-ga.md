# Proposed release sequence: v0.41.1 to GA

Status: proposal, not approved. Every release below is a working title and every ordering is open to reorder or drop. Version numbers are placeholders until release governance assigns them. Companion to [the v0.41.0 retro](2026-12-16-v0.41.0-release-retro-and-autonomy-recovery.md).

Sizing = open stories linked directly to the goal in `state.db` on 2026-12-16 (not rolled up from child goals). Many goals have no stories yet; those need grooming before they can be sized.

## Ordering principle

Each release makes the next one cheaper or safer: first releases that finish by themselves, then roles that run unattended, then the tools that speed up work (Native Skill, Domain Packs), then repos beyond synlynk, then hosted and public.

## Sequence

| # | Release (working title) | Type | Theme | Constituents (goal, open stories) |
|---|---|---|---|---|
| 1 | **v0.41.1** Releases finish themselves | patch | Fix the release path so one approval ends in a fully published release | goal-12917323 gate (11), goal-042996da auto-publish (3), goal-9b2faa03 release framework (10), drift gate goals 4c20a25c and 5bc9889f; #5948, #5947, roadmap CLI bugs |
| 2 | **v0.41.2** Trustworthy graph and role identity | patch | Never show a stale graph; role Apps can push | goal-f9979a60 (15), goal-2e22de40 (17). Already anchored at v0.41.2 (arc-26) |
| 3 | **v0.42.0** Advisory L1 operations | minor | PM, TPM, MAINTAINER run unattended; owner touches only proposals | Ownership registry (new goal), PM sweep goal phase-goal-7F671A29 (12), flow control goals 80b2f1fa, 4151c48d, 4347534d, ce5c218a (8), 4c096741 (6), f195fb62 (7), miner-defect fix, human-touch and half-state metrics |
| 4 | **v0.42.1** Measured routing and cost truth | patch | Routing and spend decided by measured data; Muse eligible | goal-d407aadc Muse (21), c889903b catalog (4), aa48c456 capability metric (7), 411273e7 PM-session cost (6), cost-ledger repair phase-goal-C380081E |
| 5 | **v0.43.0** Synlynk Native Skill | minor | Procedure layer for every harness | goal-483f99a3 (29), goal-75aba14e skill-tree delivery (2), goal-90e73dfd GOVERNS checkpoint directives (27), goal-a222b393 Charter v3 (12). Spec chain already merged (surface design, CLI coverage, modular providers) |
| 6 | **v0.44.0** Domain Pack Creator and Updater | minor | Packs built and kept current by a role, activated only after review | goal-pack-taxonomy, one reference pack, deterministic composition and upgrade fixtures. Needs a new goal and spec; today it exists only as a module line in the 12-12 proposal. Framework itself shipped in v0.40.0 (goal-4459c851) |
| 7 | **v0.45.0** Autonomous delivery on other repos | minor | Same L1 model on rxcc, then vdowrx, then hitchcock | arc-24 phase goals 75CE74B9 (rxcc), 721333D7 (vdowrx), 5D639C7A (hitchcock), 693618FF cross-repo dispatch, goal-cb4e9769 autonomy models (11), goal-06758149 per-project roles. Order per project is the owner's call; rxcc proposed first |
| 8 | **v0.46.0** Hosted: accounts, MAPs, hosted Domain Pack Creator | minor | synlynk.com runs what v0.44.0 does locally | goal-256d17d6 MAPs (18), goal-56bfbfa1 accounts (2), goal-d8cb407d sync (2), goal-ef42902a messaging (2), goal-9897a44d billing (2); hosted pack creator as a new goal on top of release 6 |
| 9 | **v0.47.0** Core + Personal public preview | minor | Install, onboard, support loop for strangers | arc-20 phases (task receipt, clean-VM onboarding, zero-friction Personal, support loop), goal-528ecd19 zero-risk distribution (8), goal-8d34c416 local harness (5), goal-791b2c8a baseline (8) |
| 10 | **v1.0.0** General availability | major | Public release | Gate: 5 consecutive clean releases, two other repos at L1, public-preview matrix passed. Includes arc-22 Fly burst execution, goal-20bb3987 capability index |

## Parked, not scheduled

Agent Studio (goal-658aa384, 11), DevEx v2.0 (goal-e79062e8, 4), speculative rebase (goal-bf5af39f), sandboxing (goal-abecd18c), DeepSeek plugin (goal-c7113f58), SuperAgents (goal-11ee99c9), book readership (goal-0c4e96ff). They carry no dependency for releases 1 to 10; TPM may slot them into the nearest minor with spare capacity.

## Things the owner should know

- **Domain Pack Creator and the hosted service have no goal yet.** Releases 6 and 8 are placeholders until PM raises goals and an Architect specs them.
- **Existing held proposals are stale.** Studio holds `release_proposal` tickets numbered v0.40.0 to v0.44.0 from 2026-11-17 whose numbers collide with what has since shipped. They should be superseded rather than reused.
- **Several stories sit under goals with many open stories and few done** (Native Skill 29 open, 9 done; GOVERNS checkpoints 27 open, 71 done). Release 5 may be too large for one minor; TPM sizing should decide whether to split.
- **Release 7's first repo is a decision for the owner.** The earlier "yes to all four" did not name one.

## How this reaches Roadmap Studio

Studio renders `release_proposal` approval tickets staged by TPM, and owner reorder, hold and drop actions write through the existing proposal protocol. This document is the input to that staging, not a substitute. Staging is a TPM job and must not be hand-written into `state.db`.
