# Sweeps Operational (v0.41.3) Design

**Date:** 2026-12-25
**Status:** approved by owner in interactive session 2026-12-25 (scope: observe + guard).
**Parent:** gh:#5886

## PM, TPM and MAINTAINER sweeps operational (2026-12-25)

**Summary.** v0.41.3 was placed on 2026-12-18 with the theme "TPM and MAINTAINER sweeps operational". The PM-sweep ledger PRs (#5999 through #6023) merged, but the sweeps still cannot prove they work: none keeps a run record, errors are swallowed, and the MAINTAINER backlog loop closed 14 owner tickets on 2026-12-25 (#6158), including this one. This proposal makes "operational" measurable, builds on existing specs and code, and keeps the roles domain-neutral.

**Decisions already made (interactive, 2026-12-25):**
1. **Exit bar is measured outcomes**, not a story checklist.
2. **MAINTAINER auto-closes only its own `[Maintainer Triage]` tickets**, only with a merged PR reference and no recurrence of the failure signature for N cycles. Everything else gets a `verified-fixed` label and an evidence comment; the owner or PM closes. It never touches `needs-user-review`, decision or epic issues.
3. **Build order: observe, guard, act, then soak.**
4. **Domain-neutral roles:** sweep code depends on the role's archetype and SFIA category and level (read from the charter). Domain vocabulary lives in the per-workspace profile.

### Gaps (verified against origin/main, 2026-12-25)
| Sweep | Gap |
|---|---|
| All | No persisted run record; no stall detection; scheduler swallows exceptions; no drift line in `status`/`doctor`. |
| PM | Ledger PRs merged and the acceptance run landed (#6023); the remaining Stage 1 stories need a status check against the goal. |
| TPM | #5950 (no staging verb) and #5952 (tpm cannot create goals) open; 4,480 `tpm_drafted` items unreconciled. #5951 fixed by #6091. |
| MAINTAINER | No route-verify-close loop (#5634 to #5640, #5914 open); hygiene never fetches, never prunes branches, never aligns main, never checks install currency (#6157); false-close rule (#6158, #5989, #5724). |

### Reuse map (extend, do not replace)
- Charters and archetypes: `charter_schema.py` (`primary_archetype`), SFIA archetype spec (2026-11-15).
- MAINTAINER: `maintainer.py`, `maintainer_registry.py`, `maintainer_taxonomy.py`; full-autonomy spec (2026-11-24), node-health spec (2026-12-07), generalisation stub (2026-12-23, slice 1 only).
- TPM and shared: `tpm_sweep.py`, `cycle_sla.py`, `proposal_schema.py`, task-type ownership registry (2026-12-16), guarded-hybrid decision (#6000).
- The #6157 hygiene design is folded in as a MAINTAINER wave 2 item.
- Only new foundation: a shared `sweep_runs` table (generalises the `maintainer_runs` idea from #6157).

### Domain-neutral contract
- Each sweep role declares archetype (custodian, orchestrator, strategist), SFIA category and level in its charter; the loader rejects a charter missing them.
- `sweep_runs` rows key on role, archetype and SFIA code, so runs compare across domains.
- Categories, cadence, caps and task types come from `.synlynk/maintainer-profile.json` (generalisation stub, slice 1). An invalid profile disables the role; it never half-activates.
- Domain packs fill the profile later. Not in this release.

### Waves
**Wave 1 (v0.41.3): observe and guard (all sweeps dry-run, no new effects)**
1. `sweep_runs` table plus writer (additive migration).
2. Scheduler stops swallowing errors; failures write a run row and a sentinel alert.
3. Stall detection from #6000: level drift, two missed wakes, two no-change wakes with eligible work, repeated `completed_without_changes`.
4. Drift line in `status` and `doctor`, including any role whose level permits an effect the global mode blocks.
5. Close-rule guard for #6158: label exclusions, own-triage-only, dry-run default, audit row per closure.
6. Charter v-next: archetype/SFIA enforcement and the four hygiene SOP steps; profile loader (slice 1).

**Wave 2 (v0.41.4): enable effects, one sweep at a time, behind the narrow `maintainer_hygiene` grant**
- PM: finish the remaining Stage 1 stories; enable coordination pilot per the acceptance run.
- TPM: #5950 staging verb, #5952 authority fix, batch reconciliation of `tpm_drafted` preserving approved and active work, ledger-dependency launch guard.
- MAINTAINER: fetch-first managed checkout, main alignment, branch prune with archive-before-delete, `release_channel` and install currency, triage route-verify-close loop.

**Wave 3 (v0.41.4): soak, then tag** via the Named Release checklist. Wave 1 ships in v0.41.3; Waves 2 and 3 are deferred.

### Permitted effects
- **v0.41.3 (observe + guard):** no GitHub writes by any sweep beyond what exists today. The MAINTAINER `verified-fixed` label and evidence comment are recorded as **dry-run findings** in the run record, not applied. Remediation evidence means a merged PR that changes code or tests relevant to the ticket (not a docs-only PR that merely references the issue) plus the failure signature absent for the guard window.
- **v0.41.4 (act):** the label and comment become real writes under the narrow `maintainer_hygiene` grant; MAINTAINER may auto-close only its own `[Maintainer Triage]` tickets.

### Acceptance criteria by version
**v0.41.3 (observe + guard):**
- Every scheduled cycle of PM, TPM and MAINTAINER writes a `sweep_runs` row.
- A failing cycle writes a run row and raises a sentinel alert; no exception is swallowed.
- Stall detection flags a missing run record, an eligible-work cycle with no change, and role-level versus global-mode drift, each visible in `status` and `doctor`.
- No sweep closes or edits an issue as a result of this release.

**v0.41.4 (act + soak):**
- Five consecutive scheduled cycles per sweep, each with a `sweep_runs` row and at least one verified real effect in that cycle; no minimum duration.
- Zero swallowed errors and zero false closes; drift line clean; role levels consistent with the global mode or explicitly granted.

### Out of scope
Global `autonomy_mode` change (stays supervised, #6000 decision); domain-pack-driven behaviour; client-workspace rollout (slices 2 and 3); automatic editable-install conversion.

## Decided (interactive session, 2026-12-25)
- **v0.41.3 ships observe + guard only.** Act (MAINTAINER auto-close of its own triage tickets) and the 5-cycle soak move to v0.41.4.
- Release cut owner: Agy (same as v0.41.0 and v0.40.1).
- Exit bar for the observe+guard slice: every sweep persists a run record each scheduled cycle, stalls are detected and surfaced in `status` and `doctor`, and no sweep swallows an exception silently.
