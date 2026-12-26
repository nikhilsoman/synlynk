# GA autonomy ladder: design

> Source of truth during drafting was gh:#6197 (closed by the owner 2026-12-26). Decision record: dec-64196f12 (DECIDE panel, `project-docs/decisions/2026-12-26-review-the-roadmap-proposal-in-gh-6197-a.md`). Status: approved by the owner by closing #6197 after the panel's modifications were folded in.

## Summary
Draft roadmap to GA by 3 Jan 2027 as a stable daily driver for the first external pilot (starts the next day), reached through 8 daily releases (27 Dec to 3 Jan). Each release adds measured autonomy, speed, capability or devex. The owner role shrinks to a standing release envelope (decided in the interactive session). Public announcement is out of scope for the GA date; a pilot-grade public surface ships by GA and the full rebuild follows. This supersedes the cadence table in #6196 (that issue stays open for the owner to close).

**Decision needed:** the scope cut in Decision 1 was revised after the owner's comment (see below) and confirmed in the interactive session. The DECIDE panel ran (dec-64196f12) and its modifications are folded in below. Left open for the owner to decide and close.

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
| GA | Core + Personal + one gateway environment (or the declared Codex-direct fallback) | last 3 releases clean including the RC, rungs 0-3 promoted, go/no-go on 2 Jan (see go/no-go section) |
Scorecard metrics: label mismatch rate, orphan/stalled lane count, red-main minutes, owner interventions per release, lanes merged per day, cost per accepted change, review latency, dispatch success rate per harness. Added by the panel: reverts per release, pilot-path success (install to first merged lane in a clean environment), gateway error/fallback rate, upgrade rollback success. **Thresholds (set by the owner 2026-12-26 in the interactive session, frozen when act mode starts):** label mismatch under 2% for 3 consecutive releases (N=3); zero orphan-lease stalls over 48h; zero red-main minutes in the promotion window; at least 4 merged lanes/day; at most 1 owner intervention per release; dispatch success at least 80% per harness. Not yet set, to be fixed from the first measured baseline before act mode: review-latency bound, cost-per-accepted-change cap, and the four added metrics' thresholds; denominators, windows and minimum sample counts are defined in the scorecard spec. Rung 0 cannot be proven before about 12-30 because N counts days.

Reorder rule: at each rung boundary the tick posts the scorecard. A failing metric inserts a hardening release before the next rung. A metric far ahead pulls the next rung's top item forward. Reordering inside an approved envelope needs no owner action; changing the envelope does.

## Day-by-day (draft)
Each release has a theme, five lanes, a prep slice for the next release, and a public-track lane. Sizes need TPM sizing before dispatch.

| Day | Release | Theme (rung) | Lanes | Prep for next | Public track |
|---|---|---|---|---|---|
| 12-27 | v0.41.4 | Truth I (0) | job-status verifier in observe (#6171); orphan lease fix (#6194); preflight fixes (#2233, #2218); main-green triage (#2644); daemon heartbeat root cause (#6176) | gateway Phase 0 answers as a blocking check (due end of 12-28); envelope design (spec in issue body); fleet-upgrade dry-run on first workspace (#2154) | pilot onboarding outline; docs inventory vs `COMMAND_TAXONOMY` |
| 12-28 | v0.41.5 | Envelope + lanes (0 to 1) | issue-first planning tasks 1-8 (WINGMAN prerequisite); standing release envelope (approval ticket with scope, caps, expiry); tick moves into daemon wake; epic branch and roll-up flow with CI trigger; non-destructive fleet upgrade; first workspace adopted (rxcc) | MAINTAINER act hygiene; sandbox lane contract | docs generated from taxonomy |
| 12-29 | v0.41.6 | Roles act (1) | Codex CLI gateway smoke test (soft-fail profile); mobile pack verification fix pass (prerequisite) lands first, then mobile pack replay trials start; MAINTAINER act (merged-branch prune, worktree audit, install currency); TPM slotting patches; PM sweep guard; second and third workspaces adopted (vdowrx, hitchcock) | gateway provider profile design | Codex CLI plugin/skill pack draft |
| 12-30 | v0.42.0 | Gateway (2) | issue-first planning tasks 1-8 must be merged by end of day or WINGMAN L1 drops; clean-environment install matrix and gateway `doctor` checks start; provider abstraction and generic Bifrost profile; model discovery with route-level cost; Codex CLI and Claude Code through the gateway; quota-aware scheduler in observe (#6184) | measured routing metric | Cursor, VS Code, Warp setup guides |
| 12-31 | v0.42.1 | Measured (2) | WINGMAN L1 (if prerequisites merged); mobile pack replay results (#6033, #6077); capability and cost metric; continuous-eval first slice; scheduler promotion decision; fourth workspace adopted (ccmyca); first multi-workspace scorecard | onboarding and discovery tests | plugin packaging |
| 1-1 | v0.42.2 | Discovery and control plane (3) | mobile pack calibration and activation in rxcc and ccmyca; Native Skill pilot subset with per-harness adherence check; FTUE and discovery for arbitrary environments; clean-environment install matrix; `doctor` checks for the gateway profile; minimal Vizor pilot view (status, jobs, scorecard) | RC checklist | pilot docs set, FTUE copy |
| 1-2 | v0.42.3 | Pilot RC (3) | fix-only: end-to-end rehearsal in a pilot-like environment; envelope renewal; go/no-go report | GA collateral | pilot kit, quick-start |
| 1-3 | v1.0.0 | GA | Core + Personal + one gateway environment; release notes; pilot kit | post-GA plan | public site refresh scope |

## Decision 1: scope cut for the 3 Jan GA (revised, confirmed in session)
This supersedes #6066 Decision 1 (Goals v2 before Native Skill) for the pre-GA window.
- [x] **A. Revised scope (confirmed).** Pre-GA: WINGMAN at L1, Native Skill minimal pilot subset, mobile_applications 1.1.0 pack with replay and calibration. Defer to post-GA: Goals v2, full Native Skill tree and charter, Domain Pack Creator/Updater and hosted service, DevEx v2 studios, hosted accounts and MAPs, WINGMAN beyond L1, TrajectDB adoption, sbx adoption (spike only), Kody (desk research only). Adds about 12 to 15 tasks; WINGMAN is the first cut if its prerequisites slip.
- [ ] **B. Keep Goals v2 in:** adds about 9 more tasks; likely pushes GA by 2 to 3 days.
- [ ] **C. Other (comment).**

## Panel modifications (dec-64196f12, folded in 2026-12-26)
Panel: Claude, Codex, Agy, Grok. All four support the gated-rung structure and Decision 1A and reject 1B. This is a recommendation; the owner decides.
- **WINGMAN L1:** pre-GA only under an automatic drop trigger: issue-first planning tasks 1-8 merged by end of 12-30. Agy wanted it cut now; the other three kept it as the first cut.
- **Cut order if slipping:** minimal Vizor view (`status --json` suffices); Cursor, VS Code and Warp guides; scheduler promotion and continuous-eval slice; WINGMAN L1; mobile activation (ccmyca, then rxcc) deferred to a post-GA patch if #6033/#6077 are not green by end of 12-31.
- **Pulled forward:** Codex CLI gateway smoke test (12-29/30); clean-environment install matrix and gateway `doctor` checks (12-30/31); mobile replay trials (12-29/30), with activation staying on 1-1. Native Skill adherence check runs Codex CLI first and may fail soft on other harnesses.
- **Standing envelope fails closed:** bound to the rung, named workspaces, permitted operations, cumulative spend (including concurrent reservations) and an expiry. Kill switch and tested automatic rollback. Auto-freeze on red main, orphan-lease recurrence, a stale or unverifiable scorecard, or exhausted budget. Per-day release cap and duplicate-release prevention across restarts. Auditable release record. The $60/day budget reserves QA and roll-up review first; feature lanes drop before verification lanes. Excludes policy, security, merge authority and destructive upgrades on rxcc or vdowrx. Renewal and rung promotion stay owner-only.
- **Cost note:** Claude's 2x window ends at 16:00 PT on 3 Jan, which is GA day.

## GA go/no-go (2 Jan, on v0.42.3)
All required:
- Rungs 0-3 promoted and the last 3 releases clean, including the RC (replaces "5 consecutive clean releases": only 7 releases fit before GA).
- No open P0 stall classes and no unresolved release-blocking defects.
- A non-owner has completed an end-to-end rehearsal in a clean environment.
- Codex CLI and Claude Code run through the pilot gateway, or the declared Codex-direct fallback is in effect.
- Clean install and discovery matrix passes and rollback has been exercised.
- Adherence checks pass for Codex CLI; other harnesses at least documented.
- Mobile replay calibrated in rxcc and ccmyca, or its activation formally deferred.
- At least two other workspaces running at L1.
If any item fails, v1.0.0 is withheld, the 4 Jan pilot is rescheduled and nothing is announced.

## Post-GA public reality (the metamorphosis), phased
- **Pilot-grade by GA:** install path, FTUE, docs for pilot users generated from the command taxonomy, Codex CLI and Claude Code plugins, setup guides for Cursor, VS Code and Warp, a minimal Vizor view.
- **Full rebuild after GA (weekly to daily minors, public announcement when ready):** new website with the seven-eras story from the retrospective, new docs set, new plugin set, new FTUE, Vizor v-next with studios and surfaces, then Goals v2, Native Skill and Domain Packs.
- Explorations continue with decisions, never adoption without a separate decision: TrajectDB (#6148), sbx (#6149), Kody (#6150, relevant to the gateway's tool governance), AI 10X 2027 (#6090).

## Risks
| Risk | Mitigation |
|---|---|
| Gateway Phase 0 answers (version, paths, auth, catalog access) are outstanding and external | blocking check due end of 12-28; if missing, GA ships Core + Personal on Codex CLI direct and the gateway becomes a pilot-week-1 item; generic provider profile that fails soft; go/no-go on 2 Jan |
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
Tick Decision 1, then comment `/approve`, `/modify <text>` or `/reject <reason>`. Stories are generated only after the owner closes this issue.



