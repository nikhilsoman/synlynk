---
status: implemented
---

# Sweeps Operational (v0.41.3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Date:** 2026-12-25
**Status:** approved by owner in interactive session 2026-12-25.

Spec: `docs/superpowers/specs/2026-12-25-sweeps-operational-design.md`. Tracking: gh:#5886.

## Plan: v0.41.3 observe + guard (approved 2026-12-25)
**Goal:** make sweep health measurable and visible without changing what any sweep closes or edits.
**Architecture:** one shared `sweep_runs` table (role, archetype, SFIA code, cycle id, started, finished, outcome, effect_count, error) written by a thin wrapper around each sweep entry point; readers in `status`/`doctor`. Domain vocabulary stays in `.synlynk/maintainer-profile.json`.

1. **S1 `sweep_runs` table and wrapper** in `cycle_sla.py` (extend, do not replace): record every PM, TPM and MAINTAINER cycle; a failing cycle writes a run row with the error, raises a sentinel alert, then re-raises or logs; never swallowed. *Verify:* a test forcing an exception asserts the run row, the sentinel alert and no silent pass.
2. **S2 Stall and drift detection:** (a) no run record inside the cycle SLA is `STALLED`; (b) a cycle with eligible work that produced no change is flagged `NO_CHANGE`, and repeated `completed_without_changes` escalates; (c) a role whose level permits an effect the global mode blocks is flagged `MODE_DRIFT`. `status` and `doctor` show last run, outcome and each flag per sweep. *Verify:* one test per flag (a, b, c) plus a doctor-output test.
3. **S3 Charter archetype contract:** loader rejects a sweep-role charter missing archetype and SFIA category/level (`charter_schema.py`).
4. **S4 Backlog miner defect (story-dd63bf60, in progress):** stop mining plan-step lines into `tpm_drafted`; quarantine the 4,480 existing items behind a report, no deletion.
5. **S5 MAINTAINER guard rails (dry-run, no GitHub writes):** record a proposed `verified-fixed` label and evidence comment as a dry-run finding when a merged code or test PR (not docs-only) references the ticket; never propose against `needs-user-review`, decision or epic issues; the 2026-12-18 false-close rule (#6158) gets a regression test; real label/comment writes move to v0.41.4.
6. **S6 Hygiene observe (#6157 wave 2, report-only):** fetch, stale branch and main-alignment findings written to the run record; no pruning.
7. **S7 Task-type ownership registry spec (story-44e48097, in progress)** lands as the foundation reference.

**Deferred to v0.41.4:** MAINTAINER auto-close of own triage tickets, TPM staging verb (#5950) and goal creation (#5952), pruning, the 5-cycle soak (five consecutive scheduled cycles, one verified effect in each, no minimum duration), and real `verified-fixed` writes.
**Risks:** wrapper must not alter sweep timing; existing `maintainer_runs` concept from #6157 must be generalised, not duplicated.
**Next:** GOVERNS-linked stories S1-S6 are created after this PR merges; dispatch is gated by the milestone review.
