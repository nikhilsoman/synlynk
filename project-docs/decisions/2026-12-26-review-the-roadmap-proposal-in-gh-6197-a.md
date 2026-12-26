<!-- generated - source of truth is state.db -->
---
decision_id: dec-64196f12
topic: "Review the roadmap proposal in gh:#6197 (autonomy-gated ladder to GA by 3 Jan 2027 for a pilot on 4 Jan). Judge: (1) feasibility of the 8-day, 5-rung plan with the revised pre-GA scope (WINGMAN L1, Native Skill minimal subset, mobile domain pack with replay/calibration), (2) ordering and what to cut or pull forward, (3) scorecard metrics and promotion gates, (4) standing release envelope risks, (5) GA go/no-go criteria. Full proposal text: ## Summary
Draft roadmap to GA by 3 Jan 2027 as a stable daily driver for the first external pilot (starts the next day), reached through 8 daily releases (27 Dec to 3 Jan). Each release adds measured autonomy, speed, capability or devex. The owner role shrinks to a standing release envelope (decided in the interactive session). Public announcement is out of scope for the GA date; a pilot-grade public surface ships by GA and the full rebuild follows. This supersedes the cadence table in #6196 (that issue stays open for the owner to close).

**Decision needed:** the scope cut in Decision 1 was revised after the owner's comment (see below) and confirmed in the interactive session. The plan now goes to a DECIDE panel. Left open for the owner to close.

## Intent
Get synlynk onto autopilot as early as it is safe, by treating autonomy as a measured ladder, and use the pilot as the forcing function for what "GA" must contain.

## Decided in interactive session (2026-12-26)
- End state: **standing release envelope.** The owner approves a signed envelope per rung (scope, caps, gates, expiry); the tick cuts releases inside it with no per-release comment. Anything outside the envelope, policy or security changes, and every rung promotion still need the owner. Left open for the owner to confirm in the DECIDE panel.
- Structure: **gated rungs with floating dates, plus a parallel public track.** A scorecard at each rung boundary decides promotion, a hardening release, or pulling work forward.
- GA means the first external users start using synlynk as a stable daily driver. The pilot starts the day after GA, so GA is done by 3 Jan. A public announcement can come later.
- Pilot harnesses: Codex CLI primary; Claude Code, Cursor, VS Code and Warp also used. Inference goes through one Bifrost gateway environment.
- Scope revision (owner comment 2026-12-26, confirmed in session): Native Skill keeps a minimal pilot subset (instruction fence plus a Codex-CLI-first adherence pack, with a per-harness adherence check); the mobile_applications 1.1.0 domain pack ships in the pilot and runs in rxcc and ccmyca after the verification fix pass and replay/calibration trials (#6033, #6077); WINGMAN stays pre-GA at L1, with issue-first planning tasks 1-8 started in v0.41.5, and is the first cut if those prerequisites slip. Only the Domain Pack Creator/Updater and hosted service defer.
- Multi-workspace use must start much earlier: rxcc, vdowrx, hitchcock, ccmyca are the candidates.

## What accelerates autopilot (the levers)
1. **Standing envelope first** (days 1-2): removes the daily owner approval bottleneck.
2. **Durable tick:** move the tick from a 7-day session cron into the daemon's MAINTAINER/TPM wake cycle so autonomy survives the session.
3. **Stall classes fixed first** (day 1-2): orphan lease (#6194), preflight estimator (#2233, #2218), job-status label accuracy (#6171), red main (#2644), daemon heartbeat (#6176). Every lane waits on these.
4. **Measure before promoting:** no rung promotes on opinion; promotion needs the scorecard.
5. **Dogfood on other workspaces from day 2:** failures found there are the real GA test, and multi-workspace is a pilot requirement.
6. **Epic roll-up lanes and quota-aware dispatch:** five parallel lanes a day; unused harness quota gets used (Claude has 2x usage until 3 Jan, 16:00 PT).
7. **Public surface staffed off the critical path:** content lanes (Agy and external lanes) for docs, plugins and site.

## Rungs and scorecard
| Rung | Name | Promotes when |
|---|---|---|
| 0 | Truth | status-label mismatch rate under owner-set threshold for N cycles; zero orphan-lease stalls; main green; daemon heartbeat stable |
| 1 | Roles act | MAINTAINER, TPM and PM sweeps ran in act mode with no owner intervention for N cycles; first release cut by the tick inside an envelope |
| 2 | Velocity | at least 4 lanes/day merged through roll-up; cost per accepted change within cap; review latency under owner-set bound |
| 3 | Pilot-ready | clean-environment install and discovery matrix passes; gateway profile validated with Codex CLI and Claude Code; two other workspaces at L1 |
| GA | Core + Personal + one gateway environment | 5 consecutive clean releases, rungs 0-3 promoted, go/no-go on 2 Jan |
Scorecard metrics: label mismatch rate, orphan/stalled lane count, red-main minutes, owner interventions per release, lanes merged per day, cost per accepted change, review latency, dispatch success rate per harness. Thresholds and N are owner-set at the panel.

Reorder rule: at each rung boundary the tick posts the scorecard. A failing metric inserts a hardening release before the next rung. A metric far ahead pulls the next rung's top item forward. Reordering inside an approved envelope needs no owner action; changing the envelope does.

## Day-by-day (draft)
Each release has a theme, five lanes, a prep slice for the next release, and a public-track lane. Sizes need TPM sizing before dispatch.

| Day | Release | Theme (rung) | Lanes | Prep for next | Public track |
|---|---|---|---|---|---|
| 12-27 | v0.41.4 | Truth I (0) | job-status verifier in observe (#6171); orphan lease fix (#6194); preflight fixes (#2233, #2218); main-green triage (#2644); daemon heartbeat root cause (#6176) | envelope design (spec in issue body); fleet-upgrade dry-run on first workspace (#2154) | pilot onboarding outline; docs inventory vs `COMMAND_TAXONOMY` |
| 12-28 | v0.41.5 | Envelope + lanes (0 to 1) | issue-first planning tasks 1-8 (WINGMAN prerequisite); standing release envelope (approval ticket with scope, caps, expiry); tick moves into daemon wake; epic branch and roll-up flow with CI trigger; non-destructive fleet upgrade; first workspace adopted (rxcc) | MAINTAINER act hygiene; sandbox lane contract | docs generated from taxonomy |
| 12-29 | v0.41.6 | Roles act (1) | MAINTAINER act (merged-branch prune, worktree audit, install currency); TPM slotting patches; PM sweep guard; second and third workspaces adopted (vdowrx, hitchcock) | gateway provider profile design | Codex CLI plugin/skill pack draft |
| 12-30 | v0.42.0 | Gateway (2) | provider abstraction and generic Bifrost profile; model discovery with route-level cost; Codex CLI and Claude Code through the gateway; quota-aware scheduler in observe (#6184) | measured routing metric | Cursor, VS Code, Warp setup guides |
| 12-31 | v0.42.1 | Measured (2) | WINGMAN L1 (if prerequisites merged); mobile pack verification fix pass and replay trials (#6033, #6077); capability and cost metric; continuous-eval first slice; scheduler promotion decision; fourth workspace adopted (ccmyca); first multi-workspace scorecard | onboarding and discovery tests | plugin packaging |
| 1-1 | v0.42.2 | Discovery and control plane (3) | mobile pack calibration and activation in rxcc and ccmyca; Native Skill pilot subset with per-harness adherence check; FTUE and discovery for arbitrary environments; clean-environment install matrix; `doctor` checks for the gateway profile; minimal Vizor pilot view (status, jobs, scorecard) | RC checklist | pilot docs set, FTUE copy |
| 1-2 | v0.42.3 | Pilot RC (3) | fix-only: end-to-end rehearsal in a pilot-like environment; envelope renewal; go/no-go report | GA collateral | pilot kit, quick-start |
| 1-3 | v1.0.0 | GA | Core + Personal + one gateway environment; release notes; pilot kit | post-GA plan | public site refresh scope |

## Decision 1: scope cut for the 3 Jan GA (revised, confirmed in session)
This supersedes #6066 Decision 1 (Goals v2 before Native Skill) for the pre-GA window.
- [x] **A. Revised scope (confirmed).** Pre-GA: WINGMAN at L1, Native Skill minimal pilot subset, mobile_applications 1.1.0 pack with replay and calibration. Defer to post-GA: Goals v2, full Native Skill tree and charter, Domain Pack Creator/Updater and hosted service, DevEx v2 studios, hosted accounts and MAPs, WINGMAN beyond L1, TrajectDB adoption, sbx adoption (spike only), Kody (desk research only). Adds about 12 to 15 tasks; WINGMAN is the first cut if its prerequisites slip.
- [ ] **B. Keep Goals v2 in:** adds about 9 more tasks; likely pushes GA by 2 to 3 days.
- [ ] **C. Other (comment).**

## Post-GA public reality (the metamorphosis), phased
- **Pilot-grade by GA:** install path, FTUE, docs for pilot users generated from the command taxonomy, Codex CLI and Claude Code plugins, setup guides for Cursor, VS Code and Warp, a minimal Vizor view.
- **Full rebuild after GA (weekly to daily minors, public announcement when ready):** new website with the seven-eras story from the retrospective, new docs set, new plugin set, new FTUE, Vizor v-next with studios and surfaces, then Goals v2, Native Skill and Domain Packs.
- Explorations continue with decisions, never adoption without a separate decision: TrajectDB (#6148), sbx (#6149), Kody (#6150, relevant to the gateway's tool governance), AI 10X 2027 (#6090).

## Risks
| Risk | Mitigation |
|---|---|
| Gateway Phase 0 answers (version, paths, auth, catalog access) are outstanding and external | generic provider profile that fails soft; validate Codex CLI and Claude Code against it; date-box; go/no-go on 2 Jan |
| WINGMAN depends on issue-first planning tasks 1-8, the longest chain | start them in v0.41.5; WINGMAN L1 is the first cut |
| 8 days is very short for GA | hard scope cut (Decision 1), fix-only RC day, hardening release inserted when a rung fails |
| Owner approvals still gate the envelope | one envelope approval per rung, prepared as a short summary |
| $60/day cap vs five lanes plus roll-up reviews | tick tracks daily total before each dispatch; drops lanes in reverse priority |
| Workspace adoption surprises on other repos | non-destructive upgrade with dry-run and rollback first; one workspace at a time |
| Stall classes recur and eat lanes | they are day 1-2 work and rung 0's promotion gate |

## Out of scope
Changing autonomy mode without the envelope, granting a new role merge authority, adopting any explored tool, announcing publicly.

## Associated tickets
#6196, #6066, #6171, #6194, #2233, #2218, #2644, #6176, #2154, #4916, #6190, #6184, #6096, #5961, #6148, #6149, #6150, #6090, #6145, #6034, #6083, #6155.

## How to respond
Tick Decision 1, then comment `/approve`, `/modify <text>` or `/reject <reason>`. After the plan is final it goes to a DECIDE panel before any story is created."
date: 2026-12-26
panel: [claude, codex, agy, grok]
status: approved
---

> **Note:** the schedule reproduced below is historical. The mobile verification fix pass was later moved ahead of the replay trials (see the design spec and plan, which govern).

## Topic
Review the roadmap proposal in gh:#6197 (autonomy-gated ladder to GA by 3 Jan 2027 for a pilot on 4 Jan). Judge: (1) feasibility of the 8-day, 5-rung plan with the revised pre-GA scope (WINGMAN L1, Native Skill minimal subset, mobile domain pack with replay/calibration), (2) ordering and what to cut or pull forward, (3) scorecard metrics and promotion gates, (4) standing release envelope risks, (5) GA go/no-go criteria. Full proposal text: ## Summary
Draft roadmap to GA by 3 Jan 2027 as a stable daily driver for the first external pilot (starts the next day), reached through 8 daily releases (27 Dec to 3 Jan). Each release adds measured autonomy, speed, capability or devex. The owner role shrinks to a standing release envelope (decided in the interactive session). Public announcement is out of scope for the GA date; a pilot-grade public surface ships by GA and the full rebuild follows. This supersedes the cadence table in #6196 (that issue stays open for the owner to close).

**Decision needed:** the scope cut in Decision 1 was revised after the owner's comment (see below) and confirmed in the interactive session. The plan now goes to a DECIDE panel. Left open for the owner to close.

## Intent
Get synlynk onto autopilot as early as it is safe, by treating autonomy as a measured ladder, and use the pilot as the forcing function for what "GA" must contain.

## Decided in interactive session (2026-12-26)
- End state: **standing release envelope.** The owner approves a signed envelope per rung (scope, caps, gates, expiry); the tick cuts releases inside it with no per-release comment. Anything outside the envelope, policy or security changes, and every rung promotion still need the owner. Left open for the owner to confirm in the DECIDE panel.
- Structure: **gated rungs with floating dates, plus a parallel public track.** A scorecard at each rung boundary decides promotion, a hardening release, or pulling work forward.
- GA means the first external users start using synlynk as a stable daily driver. The pilot starts the day after GA, so GA is done by 3 Jan. A public announcement can come later.
- Pilot harnesses: Codex CLI primary; Claude Code, Cursor, VS Code and Warp also used. Inference goes through one Bifrost gateway environment.
- Scope revision (owner comment 2026-12-26, confirmed in session): Native Skill keeps a minimal pilot subset (instruction fence plus a Codex-CLI-first adherence pack, with a per-harness adherence check); the mobile_applications 1.1.0 domain pack ships in the pilot and runs in rxcc and ccmyca after the verification fix pass and replay/calibration trials (#6033, #6077); WINGMAN stays pre-GA at L1, with issue-first planning tasks 1-8 started in v0.41.5, and is the first cut if those prerequisites slip. Only the Domain Pack Creator/Updater and hosted service defer.
- Multi-workspace use must start much earlier: rxcc, vdowrx, hitchcock, ccmyca are the candidates.

## What accelerates autopilot (the levers)
1. **Standing envelope first** (days 1-2): removes the daily owner approval bottleneck.
2. **Durable tick:** move the tick from a 7-day session cron into the daemon's MAINTAINER/TPM wake cycle so autonomy survives the session.
3. **Stall classes fixed first** (day 1-2): orphan lease (#6194), preflight estimator (#2233, #2218), job-status label accuracy (#6171), red main (#2644), daemon heartbeat (#6176). Every lane waits on these.
4. **Measure before promoting:** no rung promotes on opinion; promotion needs the scorecard.
5. **Dogfood on other workspaces from day 2:** failures found there are the real GA test, and multi-workspace is a pilot requirement.
6. **Epic roll-up lanes and quota-aware dispatch:** five parallel lanes a day; unused harness quota gets used (Claude has 2x usage until 3 Jan, 16:00 PT).
7. **Public surface staffed off the critical path:** content lanes (Agy and external lanes) for docs, plugins and site.

## Rungs and scorecard
| Rung | Name | Promotes when |
|---|---|---|
| 0 | Truth | status-label mismatch rate under owner-set threshold for N cycles; zero orphan-lease stalls; main green; daemon heartbeat stable |
| 1 | Roles act | MAINTAINER, TPM and PM sweeps ran in act mode with no owner intervention for N cycles; first release cut by the tick inside an envelope |
| 2 | Velocity | at least 4 lanes/day merged through roll-up; cost per accepted change within cap; review latency under owner-set bound |
| 3 | Pilot-ready | clean-environment install and discovery matrix passes; gateway profile validated with Codex CLI and Claude Code; two other workspaces at L1 |
| GA | Core + Personal + one gateway environment | 5 consecutive clean releases, rungs 0-3 promoted, go/no-go on 2 Jan |
Scorecard metrics: label mismatch rate, orphan/stalled lane count, red-main minutes, owner interventions per release, lanes merged per day, cost per accepted change, review latency, dispatch success rate per harness. Thresholds and N are owner-set at the panel.

Reorder rule: at each rung boundary the tick posts the scorecard. A failing metric inserts a hardening release before the next rung. A metric far ahead pulls the next rung's top item forward. Reordering inside an approved envelope needs no owner action; changing the envelope does.

## Day-by-day (draft)
Each release has a theme, five lanes, a prep slice for the next release, and a public-track lane. Sizes need TPM sizing before dispatch.

| Day | Release | Theme (rung) | Lanes | Prep for next | Public track |
|---|---|---|---|---|---|
| 12-27 | v0.41.4 | Truth I (0) | job-status verifier in observe (#6171); orphan lease fix (#6194); preflight fixes (#2233, #2218); main-green triage (#2644); daemon heartbeat root cause (#6176) | envelope design (spec in issue body); fleet-upgrade dry-run on first workspace (#2154) | pilot onboarding outline; docs inventory vs `COMMAND_TAXONOMY` |
| 12-28 | v0.41.5 | Envelope + lanes (0 to 1) | issue-first planning tasks 1-8 (WINGMAN prerequisite); standing release envelope (approval ticket with scope, caps, expiry); tick moves into daemon wake; epic branch and roll-up flow with CI trigger; non-destructive fleet upgrade; first workspace adopted (rxcc) | MAINTAINER act hygiene; sandbox lane contract | docs generated from taxonomy |
| 12-29 | v0.41.6 | Roles act (1) | MAINTAINER act (merged-branch prune, worktree audit, install currency); TPM slotting patches; PM sweep guard; second and third workspaces adopted (vdowrx, hitchcock) | gateway provider profile design | Codex CLI plugin/skill pack draft |
| 12-30 | v0.42.0 | Gateway (2) | provider abstraction and generic Bifrost profile; model discovery with route-level cost; Codex CLI and Claude Code through the gateway; quota-aware scheduler in observe (#6184) | measured routing metric | Cursor, VS Code, Warp setup guides |
| 12-31 | v0.42.1 | Measured (2) | WINGMAN L1 (if prerequisites merged); mobile pack verification fix pass and replay trials (#6033, #6077); capability and cost metric; continuous-eval first slice; scheduler promotion decision; fourth workspace adopted (ccmyca); first multi-workspace scorecard | onboarding and discovery tests | plugin packaging |
| 1-1 | v0.42.2 | Discovery and control plane (3) | mobile pack calibration and activation in rxcc and ccmyca; Native Skill pilot subset with per-harness adherence check; FTUE and discovery for arbitrary environments; clean-environment install matrix; `doctor` checks for the gateway profile; minimal Vizor pilot view (status, jobs, scorecard) | RC checklist | pilot docs set, FTUE copy |
| 1-2 | v0.42.3 | Pilot RC (3) | fix-only: end-to-end rehearsal in a pilot-like environment; envelope renewal; go/no-go report | GA collateral | pilot kit, quick-start |
| 1-3 | v1.0.0 | GA | Core + Personal + one gateway environment; release notes; pilot kit | post-GA plan | public site refresh scope |

## Decision 1: scope cut for the 3 Jan GA (revised, confirmed in session)
This supersedes #6066 Decision 1 (Goals v2 before Native Skill) for the pre-GA window.
- [x] **A. Revised scope (confirmed).** Pre-GA: WINGMAN at L1, Native Skill minimal pilot subset, mobile_applications 1.1.0 pack with replay and calibration. Defer to post-GA: Goals v2, full Native Skill tree and charter, Domain Pack Creator/Updater and hosted service, DevEx v2 studios, hosted accounts and MAPs, WINGMAN beyond L1, TrajectDB adoption, sbx adoption (spike only), Kody (desk research only). Adds about 12 to 15 tasks; WINGMAN is the first cut if its prerequisites slip.
- [ ] **B. Keep Goals v2 in:** adds about 9 more tasks; likely pushes GA by 2 to 3 days.
- [ ] **C. Other (comment).**

## Post-GA public reality (the metamorphosis), phased
- **Pilot-grade by GA:** install path, FTUE, docs for pilot users generated from the command taxonomy, Codex CLI and Claude Code plugins, setup guides for Cursor, VS Code and Warp, a minimal Vizor view.
- **Full rebuild after GA (weekly to daily minors, public announcement when ready):** new website with the seven-eras story from the retrospective, new docs set, new plugin set, new FTUE, Vizor v-next with studios and surfaces, then Goals v2, Native Skill and Domain Packs.
- Explorations continue with decisions, never adoption without a separate decision: TrajectDB (#6148), sbx (#6149), Kody (#6150, relevant to the gateway's tool governance), AI 10X 2027 (#6090).

## Risks
| Risk | Mitigation |
|---|---|
| Gateway Phase 0 answers (version, paths, auth, catalog access) are outstanding and external | generic provider profile that fails soft; validate Codex CLI and Claude Code against it; date-box; go/no-go on 2 Jan |
| WINGMAN depends on issue-first planning tasks 1-8, the longest chain | start them in v0.41.5; WINGMAN L1 is the first cut |
| 8 days is very short for GA | hard scope cut (Decision 1), fix-only RC day, hardening release inserted when a rung fails |
| Owner approvals still gate the envelope | one envelope approval per rung, prepared as a short summary |
| $60/day cap vs five lanes plus roll-up reviews | tick tracks daily total before each dispatch; drops lanes in reverse priority |
| Workspace adoption surprises on other repos | non-destructive upgrade with dry-run and rollback first; one workspace at a time |
| Stall classes recur and eat lanes | they are day 1-2 work and rung 0's promotion gate |

## Out of scope
Changing autonomy mode without the envelope, granting a new role merge authority, adopting any explored tool, announcing publicly.

## Associated tickets
#6196, #6066, #6171, #6194, #2233, #2218, #2644, #6176, #2154, #4916, #6190, #6184, #6096, #5961, #6148, #6149, #6150, #6090, #6145, #6034, #6083, #6155.

## How to respond
Tick Decision 1, then comment `/approve`, `/modify <text>` or `/reject <reason>`. After the plan is final it goes to a DECIDE panel before any story is created.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: conditional approve. Keep Decision 1A, but add hard cuts and a staged GA definition. As written, 3 Jan GA is feasible only if "stable daily driver" is narrowed to Codex CLI plus Claude Code through one gateway.**

**(1) Feasibility.** The plan is tight but not absurd, provided the stall classes (#6194, #2233, #6171, #2644, #6176) actually die on day 1. The biggest risk is that days 1-2 fix and build at the same time. The envelope, the daemon tick, epic roll-up and fleet upgrade all land on v0.41.5, and they all depend on a stable rung 0. I would treat v0.41.5 as the likeliest slip. The mobile pack is also overloaded. Verification fixes, replay trials and calibration run across 12-31 to 1-1 with no float. Calibration needs elapsed time, not just lane capacity.

**(2) Ordering.**
- Pull forward the clean-environment install matrix and the gateway `doctor` checks from 1-1 to 12-30/31. Pilot-ready failures found on 1-1 cannot be fixed in a fix-only RC.
- Move the mobile pack replay trials earlier, to 12-29/30. Activation on 1-1 stays.
- Cut the minimal Vizor view first, then Cursor, VS Code and Warp guides. `status --json` suffices for the pilot.
- WINGMAN L1 stays the first cut, with an explicit trigger: if tasks 1-8 are not merged by end of 12-30, WINGMAN L1 drops. That is a decision made now, not on 12-31.
- Native Skill's per-harness adherence check should run against Codex CLI first and be allowed to fail soft elsewhere.

**(3) Scorecard.** The metrics are right but have no thresholds, which makes the gates opinion. Set numbers now. Two examples: label mismatch under 2% for 3 consecutive releases, and zero orphan stalls across 48 hours. Add two metrics. One is revert/rollback count per release. The other is pilot-path success rate (install to first merged lane in a clean environment). "N cycles" at day-granularity means rung 0 cannot be proven before about 12-30, so say so.

**(4) Envelope risks.**
- Unattended releases at day 2 on an unproven tick is the main exposure.
- Add a kill switch, an automatic rollback, and a rule that any failed gate or red main freezes the envelope.
- Cap releases per day.
- Cost: five lanes plus reviews against $60/day. Claude's 2x window ends at 16:00 PT on 3 Jan, which is GA day itself.
- The envelope must not cover policy, merge authority, or workspace-destructive upgrades on rxcc or vdowrx.

**(5) GA go/no-go.** "5 consecutive clean releases" is arithmetically impossible, because v0.41.4 through v0.42.3 is 7 releases and the early ones are expected to be unclean. Use "the last 3 releases clean plus rungs 0-3 promoted." Add a GA fallback: if gateway Phase 0 answers are still missing on 2 Jan, GA ships as Core + Personal on Codex CLI direct, with the gateway as a pilot-week-1 item. Also require one real end-to-end rehearsal by a non-owner in a clean environment.

### codex
[model=default; version=codex-cli 0.179.0]

**Feasibility.** The five-rung ladder is a sound way to govern promotion, but eight daily releases leave little room for hardening, review delays, or gateway access problems. Treat 3 January as a conditional target. Five consecutive clean releases by the 2 January decision require an unbroken streak beginning by 29 December, before the integrated pilot scope is scheduled to land. Release history and integrated pilot readiness should be separate gates.

**Ordering and cuts.** Pull gateway access and a Codex CLI smoke test, a clean install, and the first mobile replay into 27–29 December. Start the mobile verification pass early enough to leave time for calibration and reruns in rxcc and ccmyca. Put the Native Skill instruction fence and adherence checks into the first harness rehearsals. Keep WINGMAN L1 conditional on its planning prerequisites landing before RC freeze. Defer scheduler promotion, expanded continuous evaluation, and Vizor polish before cutting pilot validation.

**Scorecard and promotion.** Freeze thresholds, denominators, observation windows, and minimum sample counts before act mode. Count failed and retried dispatches, report owner interventions by cause, and set explicit limits for red-main time and review latency. Require zero orphan leases and unauthorized actions, with heartbeat and restart recovery demonstrated. Use four merged lanes per day as a capacity target. Gate velocity promotion on repeatable reviewed throughput within the cost cap.

**Standing envelope.** Bind the signed envelope to the rung, workspaces, permitted operations, cumulative spend including concurrent reservations, and expiry. Require an auditable release record, duplicate-release prevention across restarts, and a tested stop and rollback path. Pause automatically on an unverifiable gate, stale evidence, or exhausted budget. Keep renewal and promotion with the owner.

**`/modify` — Approve Decision 1 with these changes.** On 2 January, require a frozen RC, five consecutive clean releases, a successful integrated rehearsal, clean install and discovery, Codex CLI and Claude Code through the actual pilot gateway, adherence checks for every supported pilot harness, calibrated mobile replay in rxcc and ccmyca, and exercised rollback. Require zero unresolved release-blocking defects. If any gate fails, withhold v1.0.0 and reschedule the 4 January pilot.

### agy
[model=default; version=1.6.4]

**1. Feasibility (8 days, 5 rungs, revised scope):**  
Ambitious but feasible *only* if the revised scope stops growing. Adding 12–15 tasks across 8 days with 5 lanes/day and a $60/day cap leaves almost zero slack for a hardening release. Starting issue-first planning tasks 1–8 on Day 2 (v0.41.5) makes WINGMAN L1 a fragile critical-path dependency, and bundling mobile pack verification, replay/calibration, and Native Skill adherence alongside the Bifrost gateway risks thrashing Days 5–6.

**2. Ordering — Cut or Pull Forward:**  
- **Pull forward:** Bifrost Phase 0 confirmation (version, paths, auth, catalog access) to Day 1 as a blocking check—not a Day 4 design task. Start clean-environment install/discovery smoke checks earlier (Day 3–4) rather than Day 6.  
- **Cut / Defer:** Move **WINGMAN L1** out of pre-GA now rather than waiting for tasks 1–8 to slip; it consumes Day 2 and Day 5 capacity without directly serving the core pilot (Codex CLI + gateway + multi-workspace). Keep **mobile_applications 1.1.0** strictly to replay/calibration readiness—if #6033/#6077 aren't green by end of Day 5, defer activation in `rxcc`/`ccmyca` to a Day 1 post-GA patch.

**3. Scorecard Metrics & Promotion Gates:**  
The metrics are strong and grounded in real stall classes, but **thresholds and `N` must be locked before Day 1**—otherwise promotion gates become negotiable. Add two missing metrics: **gateway error/fallback rate** (crucial for Rung 3) and **rollback success rate** on fleet upgrades. Also clarify whether "5 consecutive clean releases" for GA can still hold if a hardening release is inserted between Rungs 1 and 2 (there are only 7 releases between 12-27 and 1-2).

**4. Standing Release Envelope Risks:**  
The envelope removes the owner-approval bottleneck, which is the right lever—provided it fails *closed*. Key risks: (a) a silent daemon tick cutting releases after a partial failure or stale scorecard, (b) scope creep via "reordering inside an approved envelope" pulling unverified items forward, and (c) the $60/day cap dropping *verification* lanes instead of feature lanes. Require the tick to reserve budget for QA/roll-up review first, and include an automatic envelope pause/kill switch on red main or orphan-lease recurrence.

**5. GA Go/No-Go Criteria:**  
On 2 Jan (v0.42.3), GA should require: zero open P0 stall classes, verified clean-environment install for Codex CLI + Claude Code through Bifrost, at least two external workspaces running smoothly at L1, and an explicit fallback plan (e.g., direct provider bypass) if Bifrost is unstable.

**Position:** **Approve with modifications.** Support the standing release envelope and gated-rung structure, lock scorecard thresholds and `N` before Day 1, pull Bifrost Phase 0 forward to Day 1, and **cut WINGMAN L1 to post-GA now** to protect the 3 Jan pilot date.

### grok
[model=default; version=grok 1.0.112 (87734434fd21)]

I'll review the proposal against current repo context and related tickets so the panel recommendation is grounded.

## Panel analysis: #6197 autonomy ladder to GA

**(1) Feasibility.** The 8-day, 5-rung plan with Decision 1A is aggressive but coherent. Days 1–2 correctly front-load stall classes (orphan lease, preflight, status labels, red main, daemon heartbeat) and the standing envelope—without those, parallel lanes and rung promotion are fiction. The revised pre-GA scope (WINGMAN L1, Native Skill minimal subset, mobile pack with replay/calibration) is the right cut; Goals v2 would break the calendar. Residual risk is chain length on issue-first planning 1–8 and external Bifrost Phase 0 answers, both already named as first-cut / go/no-go items.

**(2) Ordering.** Keep Truth → Envelope → Roles act → Gateway → Measured → Discovery → RC → GA. Pull forward: durable tick into the daemon on day 1–2 (not only envelope design), and multi-workspace dry-run on rxcc as soon as Truth metrics are green. Cut first if slip: WINGMAN L1, then mobile calibration depth, then Vizor minimal view. Do not pull Goals v2 or Domain Pack Creator into the envelope. Soft-fail the gateway profile early so 12-30 is validation, not discovery.

**(3) Scorecard / gates.** Adopt Decision 1A. Owner should set concrete defaults at panel close, e.g.: label mismatch &lt;2% over N=3 cycles; zero orphan-lease stalls; red-main minutes = 0 in the promotion window; ≥4 lanes/day merged; owner interventions ≤1 per release inside envelope; dispatch success ≥80% per harness; review latency bound in hours. Hardening release on any fail; pull-forward only for metrics clearly ahead.

**(4) Envelope risks.** Envelope must not silently weaken governed release approval (#5895-class gates), merge authority, or security policy. Caps ($60/day, five lanes) need tick-enforced drop order. Expiry and rung promotion stay owner-only. Policy/security changes stay outside the envelope.

**(5) GA go/no-go (2 Jan).** Require: rungs 0–3 promoted; 5 consecutive clean releases; clean-environment install + discovery matrix; Codex CLI + Claude Code on one Bifrost env; ≥2 other workspaces at L1; stall classes not recurring; pilot kit ready. Fail any → slip GA, keep pilot-grade surface, do not announce.

**Position:** `/approve` Decision 1A and the gated-rung plan, with owner-set numeric thresholds and N at panel close, WINGMAN as first cut, and a hard go/no-go on 2 Jan. Reject Decision 1B.

## Synthesis
# Panel synthesis for #6197

All four panelists support the gated-rung structure and Decision 1A, and all four reject 1B. They disagree on three points: WINGMAN, the "5 consecutive clean releases" rule, and how much to pull forward. I resolve each below.

## Resolved disagreements

- **WINGMAN L1.** Agy wants it cut now. Claude, Codex and Grok keep it as the first cut. The owner already confirmed it pre-GA in session, so I keep it, but with a hard trigger set now: issue-first planning tasks 1-8 must be merged by end of 12-30, or WINGMAN L1 drops automatically.
- **Clean-release streak.** Between v0.41.4 and v0.42.3 there are 7 releases. A streak of 5 would have to start with v0.41.6 on 12-29, and any inserted hardening release breaks it. I adopt Claude's rule: the last 3 releases clean, including the RC, plus rungs 0-3 promoted.
- **Pull-forward.** The panel agrees that anything that can fail late must be exercised early. A fix-only RC day cannot absorb discovery.

## Changes to the plan

1. **Day 1 (12-27):**
   - Make the Bifrost Phase 0 answers a blocking check, with a deadline of end of day 12-28.
   - If the answers are still missing, the fallback is already decided: GA ships Core + Personal on Codex CLI direct, and the gateway becomes a pilot-week-1 item.
2. **Pulled forward:**
   - The Codex CLI smoke test through the gateway profile moves to 12-29/30.
   - The clean-environment install matrix and the gateway `doctor` checks move to 12-30/31.
   - The mobile pack replay trials move to 12-29/30, because calibration needs elapsed time. Activation stays on 1-1.
   - The Native Skill adherence check runs Codex CLI first and may fail soft on other harnesses.
3. **Cut order if slipping:**
   1. Minimal Vizor view (`status --json` suffices).
   2. Cursor, VS Code and Warp guides.
   3. Scheduler promotion and the continuous-eval slice.
   4. WINGMAN L1.
   5. Mobile activation in ccmyca, then rxcc, deferred to a post-GA patch if #6033/#6077 are not green by end of 12-31.
4. **Scorecard:**
   - Thresholds, N, denominators, observation windows and minimum sample counts are frozen before act mode starts. Suggested defaults: label mismatch under 2% for 3 consecutive releases, zero orphan-lease stalls over 48 hours, and zero red-main minutes in the promotion window. Also use at least 4 merged lanes/day, at most 1 owner intervention per release, and dispatch success of at least 80% per harness.
   - Add four metrics: rollback/revert count per release, pilot-path success (install to first merged lane in a clean environment), gateway error/fallback rate, and rollback success rate for fleet upgrades.
   - State openly that rung 0 cannot be proven before about 12-30, because N is counted in days.
5. **Standing envelope (fails closed):**
   - It is bound to the rung, named workspaces, permitted operations, cumulative spend including concurrent reservations, and an expiry.
   - It has a kill switch and a tested automatic rollback.
   - It freezes automatically on red main, orphan-lease recurrence, a stale or unverifiable scorecard, or exhausted budget.
   - It has a per-day release cap, duplicate-release prevention across restarts, and an auditable release record.
   - The $60/day budget reserves QA and roll-up review first. Feature lanes are dropped before verification lanes, in reverse priority.
   - It excludes policy, security, merge authority, and destructive upgrades on rxcc or vdowrx. Renewal and rung promotion stay with the owner.
   - Reordering inside the envelope may not pull in unverified items.
6. **Cost note:** Claude's 2x window ends at 16:00 PT on 3 Jan, which is GA day.

## GA go/no-go (2 Jan, on v0.42.3)

All of the following are required:

- Rungs 0-3 are promoted and the last 3 releases are clean.
- There are no open P0 stall classes and no unresolved release-blocking defects.
- A non-owner has completed an end-to-end rehearsal in a clean environment.
- Codex CLI and Claude Code run through the actual pilot gateway, or the declared Codex-direct fallback is in effect.
- The clean install and discovery matrix passes, and rollback has been exercised.
- Adherence checks pass for Codex CLI. The other harnesses must be at least documented.
- Mobile replay is calibrated in rxcc and ccmyca, or its activation is formally deferred.
- At least two other workspaces are running at L1.

If any item fails, v1.0.0 is withheld and the 4 Jan pilot is rescheduled. No public announcement is made.

**Decision:** Approve Decision 1A and the gated-rung roadmap with `/modify` changes. Reject 1B, and keep WINGMAN L1 pre-GA only under the automatic drop trigger (tasks 1-8 merged by end of 12-30). Freeze all scorecard thresholds and N before act mode begins. Make the Bifrost Phase 0 answers a day-1 blocking check, with Codex-direct as the declared GA fallback. Pull the Codex smoke test, the install matrix, the gateway `doctor` checks and the mobile replay trials forward to 12-29 through 12-31. Run the standing envelope fail-closed with a kill switch, automatic rollback, a freeze on red main, and a release cap. Exclude policy, merge-authority and destructive-upgrade actions from the envelope, and keep renewal and promotion owner-only. Set GA go/no-go on 2 Jan on the criteria above, using "last 3 releases clean plus rungs 0-3 promoted" in place of "5 consecutive clean releases". Stories are generated from this plan only after the owner closes #6197.

## Decision
**Decision:** Approve Decision 1A and the gated-rung roadmap with `/modify` changes. Reject 1B, and keep WINGMAN L1 pre-GA only under the automatic drop trigger (tasks 1-8 merged by end of 12-30). Freeze all scorecard thresholds and N before act mode begins. Make the Bifrost Phase 0 answers a day-1 blocking check, with Codex-direct as the declared GA fallback. Pull the Codex smoke test, the install matrix, the gateway `doctor` checks and the mobile replay trials forward to 12-29 through 12-31. Run the standing envelope fail-closed with a kill switch, automatic rollback, a freeze on red main, and a release cap. Exclude policy, merge-authority and destructive-upgrade actions from the envelope, and keep renewal and promotion owner-only. Set GA go/no-go on 2 Jan on the criteria above, using "last 3 releases clean plus rungs 0-3 promoted" in place of "5 consecutive clean releases". Stories are generated from this plan only after the owner closes #6197.

> Signatures: see 2026-12-26-review-the-roadmap-proposal-in-gh-6197-a.json
