<!-- generated - source of truth is state.db -->
---
decision_id: dec-25107a78
topic: "Place goal-e262d406 (job-status truth: single-writer consolidation after eval baseline) on arc v0.41.3; owner decided 2026-12-25 in interactive session (gh:#6171, gh:#5886)"
date: 2026-12-25
panel: [codex, claude]
status: approved
---

## Topic
Place goal-e262d406 (job-status truth: single-writer consolidation after eval baseline) on arc v0.41.3; owner decided 2026-12-25 in interactive session (gh:#6171, gh:#5886)

## Panel Inputs

### codex
[model=default; version=codex-cli 0.179.0]

Placing `goal-e262d406` on v0.41.3 fits the release’s aim of making TPM and MAINTAINER sweeps operational and measurable. A sweep can record every run and still mislead operators if different job-status writers can disagree about whether work completed, failed, or needs attention. Consolidating those writes gives the sweeps a dependable job outcome to act on. The December 25 sweep design documents missing run records, swallowed errors, and erroneous issue closures. Those failures establish the need for stronger evidence, though the design does not establish that competing job-status writers caused them. [Sweeps Operational design](/private/tmp/claude-501/wt-dec/docs/superpowers/specs/2026-12-25-sweeps-operational-design.md)

Capture and retain the eval baseline before changing the write path. Then replay the same cases after consolidation and check that the durable job state, CLI output, and sweep decisions agree. Include successful completion, failure, cancellation, and retries, with a regression case where a late update from an earlier attempt could overwrite the current outcome. Keep the implementation focused on ownership and enforcement of job-status transitions. Use the baseline comparison to decide whether the consolidation is ready to ship.

The topic records the owner’s December 25, 2026 placement decision. I could verify the local sweep design, but repository access prevented me from independently reading the GitHub issue comments. [Job-status tracking issue #6171](https://github.com/nikhilsoman/synlynk/issues/6171) · [Sweep parent issue #5886](https://github.com/nikhilsoman/synlynk/issues/5886)

**My position is to affirm the owner’s decision and place `goal-e262d406` on v0.41.3.** Preserve the eval baseline as the prerequisite for consolidation and require a passing comparison before treating the goal as complete.

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: Place goal-e262d406 on arc v0.41.3, sequenced after the eval baseline.**

I haven't checked the goal's contents against the repo. I'm relying on the topic statement and on what my memory says about related work.

**Why placement fits**
- The owner decided this on 2026-12-25 in an interactive session. The roadmap-drop memory says arcs are a view and that the event log is the audit trail. That makes the decision authoritative and not something this panel should re-litigate. (Memory also says to read ticket decisions before running a panel.)
- Job-status truth is a recurring defect class. It includes #202, #1377, #1429, #1825 (false-positive completion) and #6168, where three fixes just shipped as #6170, #6173 and #6175. Single-writer consolidation attacks the root cause: several writers set job status, so they disagree. The v0.41.3 sweeps depend on trustworthy status. Their measured exit bar, and the "close-own-tickets-only" rule from the brainstorm, both read job state.

**Why the "after eval baseline" ordering matters**
Consolidating writers changes behaviour, and the old status labels were unreliable. Without a baseline, we couldn't tell whether the consolidation improved truth or only moved the failure modes. The memory's own lesson is that a green job status is not sufficient evidence. Measure first, then change the writers.

**Risks to manage**
1. **Scope creep.** The arc is already carrying the sweeps work. Mark this goal explicitly as blocked-by the eval baseline story, and don't let it pull other work forward.
2. **Dispatch-time gates.** Memory flags a GOVERNS-linkage gap when goals are placed outside the gates. So the placement should be recorded with `synlynk roadmap add/update` (arc, then phase) and linked to a decision. `decide --record` leaves `goal_id` NULL (gh:#5792), so I'd verify the link after recording. Otherwise the Roadmap Drift Gate can flag it.
3. **Single-writer migration risk.** There's a prior nested-writer deadlock (LIVE-17) and an uncommitted-transaction CI cascade. The plan should include lock and commit tests and a CI wall-clock check.
4. **Capacity.** Consolidation touches the state.db layer, which has the known shard and consolidation dependency (#1926). Confirm that this dependency doesn't push the work past the arc's close.

**Recommendation**
Place goal-e262d406 on arc v0.41.3, in a phase that follows the eval baseline and is gated by it. Record the owner decision with a link to gh:#6171 and gh:#5886. After placing it, run `synlynk roadmap check` to confirm there is no drift. If the baseline slips, leave the goal on the arc and defer its dispatch. Don't move it off the arc, because that would repeat the earlier lost-fix pattern.

## Synthesis
Trustworthy job outcomes support v0.41.3’s goal of making TPM and MAINTAINER sweeps operational and measurable. The sweep design documents missing run records, swallowed errors, and erroneous issue closures. It establishes the need for reliable outcome evidence, while the contribution of competing job-status writers remains unverified. [Sweeps Operational design](/private/tmp/claude-501/wt-dec/docs/superpowers/specs/2026-12-25-sweeps-operational-design.md)

Capture and retain the eval baseline before dispatching consolidation. Replay the same cases afterward and require agreement among durable job state, CLI output, and sweep decisions. Cover completion, failure, cancellation, retries, and a stale update from an earlier attempt. Verify locking and transaction commits as part of the migration. Record the owner’s December 25, 2026 decision against the goal, link both tracking issues, and confirm the placement with `synlynk roadmap check`. [Job-status issue #6171](https://github.com/nikhilsoman/synlynk/issues/6171) · [Sweeps parent issue #5886](https://github.com/nikhilsoman/synlynk/issues/5886)

Decision: Place `goal-e262d406` on arc v0.41.3, with the eval baseline as a prerequisite for dispatch and a passing post-change comparison required for completion. If the baseline slips, retain the arc placement and defer dispatch.

## Decision
Decision: Place `goal-e262d406` on arc v0.41.3, with the eval baseline as a prerequisite for dispatch and a passing post-change comparison required for completion. If the baseline slips, retain the arc placement and defer dispatch.

> Signatures: see 2026-12-25-place-goal-e262d406-job-status-truth-sin.json
