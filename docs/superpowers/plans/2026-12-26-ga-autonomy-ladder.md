---
status: in-progress
---

# GA Autonomy Ladder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Implementation tasks route through `synlynk dispatch`; reviewers differ from implementers in harness and model.

**Goal:** Reach GA (v1.0.0, Core + Personal + one gateway environment) by 2027-01-03 through 8 daily releases, each promoting a measured autonomy rung.

**Architecture:** Gated rungs 0-3 with floating dates, a scorecard at each rung boundary, a standing release envelope that fails closed, epic integration branches with one roll-up PR per release, and a parallel public track. Spec: `docs/superpowers/specs/2026-12-26-ga-autonomy-ladder-design.md`. Panel record: dec-64196f12.

**Tech Stack:** synlynk CLI (Python 3 stdlib), SQLite `state.db`, GitHub App role tokens, existing dispatch, review and release machinery.

**Conventions for every task:** TDD where code changes; one story per task, GOVERNS-linked to the release goal; PR to the release's epic branch (to `main` until the epic flow ships in v0.41.5); cross-harness review; sizes are estimates until TPM sizing; the cut order in the spec governs if the schedule slips.

---

## Release v0.41.4 (12-27, rung 0 Truth I)
- [ ] **T1 job-status verifier in observe mode** (#6171). Files: job-status code paths and a new verifier module; test: label mismatch recorded, nothing enforced.
- [ ] **T2 orphan lease fix** (#6194). A rejected dispatch must release its attempts row. Test: rejected dispatch followed by an immediate retry succeeds.
- [ ] **T3 preflight estimator fixes** (#2233, #2218). Test: brief wording no longer inflates the estimate.
- [ ] **T4 main-green triage** (#2644). Output: list of red or flaky tests with an owner each, plus fixes for the cheap ones.
- [ ] **T5 daemon heartbeat root cause** (#6176). Output: cause plus fix or a scoped fix ticket.
- [ ] **T6 gateway Phase 0 blocking check.** Track the outstanding answers on the gateway issue; deadline end of 12-28; record the Codex-direct fallback decision if missing.
- [ ] **Prep:** envelope design in an issue body; fleet-upgrade dry-run on the first workspace (#2154). **Public:** pilot onboarding outline; docs inventory against `COMMAND_TAXONOMY`.

## Release v0.41.5 (12-28, rung 0 to 1 Envelope and lanes)
- [ ] **T7 standing release envelope.** Extend `approval_tickets`: scope, rung, named workspaces, permitted operations, cumulative spend including reservations, expiry. Fails closed. Auto-freeze on red main, orphan-lease recurrence, stale scorecard, exhausted budget. Requires an owner-signed envelope (signature verified before any release is cut; unsigned or expired envelopes fail closed) and automatic rollback on a failed release or freeze trigger, each covered by a test. Kill switch with tested rollback; per-day release cap; duplicate-release prevention across restarts; auditable release record. Excludes policy, security, merge authority and destructive upgrades. Renewal and promotion owner-only.
- [ ] **T8 tick in the daemon wake cycle.** Move the tick out of the session cron into the MAINTAINER/TPM wake cycle.
- [ ] **T9 epic branch and roll-up flow.** `epic/<name>` branches, lane PRs target the epic branch, one roll-up PR to `main`; CI trigger for epic branches (#5821).
- [ ] **T10 non-destructive fleet upgrade** (#2154, #4916): dry-run, rollback, one workspace at a time; adopt rxcc.
- [ ] **T11 issue-first planning tasks 1-8** (WINGMAN prerequisite). Hard deadline end of 12-30, else WINGMAN L1 drops.
- [ ] **Prep:** MAINTAINER act hygiene; sandbox lane contract. **Public:** docs generated from the command taxonomy.

## Release v0.41.6 (12-29, rung 1 Roles act)
- [ ] **T12 MAINTAINER act:** merged-branch prune with archive-before-delete, worktree audit, install currency.
- [ ] **T13 TPM slotting patches** and **T14 PM sweep guard.**
- [ ] **T15 workspace adoption:** vdowrx and hitchcock, non-destructive, one at a time.
- [ ] **T16 Codex CLI gateway smoke test** with a soft-fail generic profile.
- [ ] **T17 mobile pack replay trials start** (#6033, #6077; $15 cap). Depends on the #6077 plan and the verification fix pass: the fix pass (first part of T23) is pulled forward to land before T17 starts; T17 is skipped for the day, not run on an unfixed pack, if it has not landed.
- [ ] **Prep:** gateway provider profile design. **Public:** Codex CLI plugin and skill pack draft.

## Release v0.42.0 (12-30, rung 2 Gateway)
- [x] **T18 provider abstraction and generic gateway profile**; model discovery with route-level cost. Offline release gate verified green (103/103), see docs/superpowers/handoffs/2027-01-01-ga-t18-offline-release-gate-handoff.md.
- [ ] **T19 Codex CLI and Claude Code through the gateway** (or the declared Codex-direct fallback).
- [ ] **T20 quota-aware scheduler in observe mode** (#6184).
- [ ] **T21 clean-environment install matrix and gateway `doctor` checks start.**
- [ ] **Checkpoint:** issue-first planning tasks 1-8 merged by end of day, otherwise drop WINGMAN L1.
- [ ] **Public:** Cursor, VS Code and Warp setup guides.

## Release v0.42.1 (12-31, rung 2 Measured)
- [ ] **T22 WINGMAN L1** (#6083, #6155), only if T11 merged.
- [ ] **T23 mobile pack replay results** (#6033, #6077). The verification fix pass is a prerequisite of T17 and is delivered before it.
- [ ] **T24 capability and cost metric; continuous-eval first slice; scheduler promotion decision.**
- [ ] **T25 adopt ccmyca; first multi-workspace scorecard.**
- [ ] **Public:** plugin packaging.

## Release v0.42.2 (1-1, rung 3 Discovery and control plane)
- [ ] **T26 mobile pack calibration and activation in rxcc and ccmyca** (deferred to a post-GA patch if #6033/#6077 are not green by end of 12-31).
- [ ] **T27 Native Skill pilot subset:** instruction fence plus a Codex-CLI-first adherence pack, per-harness adherence check (fail soft on non-Codex).
- [ ] **T28 FTUE and discovery for arbitrary environments; install matrix passes.**
- [ ] **T29 minimal Vizor pilot view** (status, jobs, scorecard); first cut if slipping.
- [ ] **Public:** pilot docs set, FTUE copy.

## Release v0.42.3 (1-2, rung 3 Pilot RC, fix-only)
- [ ] **T30 end-to-end rehearsal by a non-owner in a clean environment; rollback exercised.**
- [ ] **T31 envelope renewal request; go/no-go report** against the spec's criteria.
- [ ] **Public:** pilot kit, quick-start.

## Release v1.0.0 (1-3, GA)
- [ ] **T32 GA release** if the go/no-go on 1-2 passes: Core + Personal + one gateway environment (or Codex-direct fallback); release notes; pilot kit. Release authority and approval gates unchanged.
- [ ] If any go/no-go item fails: withhold v1.0.0, reschedule the pilot, announce nothing.

## Cross-cutting
- Scorecard posted at each rung boundary; thresholds per the spec; a failing metric inserts a hardening release; a metric clearly ahead pulls the next rung's top item forward.
- Daily spend cap $60 and $3 per job; QA and roll-up review reserved first; feature lanes drop first.
- Cut order if slipping: minimal Vizor view; Cursor, VS Code and Warp guides; scheduler promotion and eval slice; WINGMAN L1; mobile activation.

## Self-review
- Spec coverage: every spec lane maps to a task above; Native Skill, mobile pack and WINGMAN scope revision covered by T11, T17, T22, T23, T26, T27.
- Gaps to resolve at TPM sizing: file-level paths and tests per task, review-latency and cost-per-change thresholds (baseline-driven), owner-set thresholds for the four added metrics.
