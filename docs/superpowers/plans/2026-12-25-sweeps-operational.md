# Sweeps Operational (v0.41.3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Date:** 2026-12-25
**Status:** approved by owner in interactive session 2026-12-25.

Spec: `docs/superpowers/specs/2026-12-25-sweeps-operational-design.md`. Tracking: gh:#5886.

## Plan: v0.41.3 observe + guard (approved 2026-12-25)
**Goal:** make sweep health measurable and visible without changing what any sweep closes or edits.
**Architecture:** one shared `sweep_runs` table (role, archetype, SFIA code, cycle id, started, finished, outcome, effect_count, error) written by a thin wrapper around each sweep entry point; readers in `status`/`doctor`. Domain vocabulary stays in `.synlynk/maintainer-profile.json`.

1. **S1 `sweep_runs` table and wrapper** in `cycle_sla.py` (extend, do not replace): record every PM, TPM and MAINTAINER cycle; exceptions are recorded and re-raised or logged, never swallowed.
2. **S2 Stall and drift detection:** a sweep with no run record inside its cycle SLA is flagged `STALLED`; `status` and `doctor` show last run, outcome and stall flag per sweep.
3. **S3 Charter archetype contract:** loader rejects a sweep-role charter missing archetype and SFIA category/level (`charter_schema.py`).
4. **S4 Backlog miner defect (story-dd63bf60, in progress):** stop mining plan-step lines into `tpm_drafted`; quarantine the 4,480 existing items behind a report, no deletion.
5. **S5 MAINTAINER guard rails (no auto-close):** label `verified-fixed` plus an evidence comment when a merged PR reference exists; never touch `needs-user-review`, decision or epic issues; the 2026-12-18 false-close rule (#6158) gets a regression test.
6. **S6 Hygiene observe (#6157 wave 2, report-only):** fetch, stale branch and main-alignment findings written to the run record; no pruning.
7. **S7 Task-type ownership registry spec (story-44e48097, in progress)** lands as the foundation reference.

**Deferred to v0.41.4:** MAINTAINER auto-close of own triage tickets, TPM staging verb (#5950) and goal creation (#5952), pruning, the 5-cycle soak.
**Risks:** wrapper must not alter sweep timing; existing `maintainer_runs` concept from #6157 must be generalised, not duplicated.
**Next:** GOVERNS-linked stories S1-S6 are created after this PR merges; dispatch is gated by the milestone review.
