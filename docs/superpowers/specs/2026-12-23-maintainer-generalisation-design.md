# MAINTAINER generalisation across client workspaces (design stub)

Status: **Proposal, not approved.** Owner: nikhilsoman. Decisions D1-D4 ticked A on gh:#6119 (2026-12-23). Related: gh:#6117, #6104, #5912, #5960, PR #6118, `2026-12-07-maintainer-charter-node-health-design.md`, `2026-11-24-maintainer-full-autonomy-design.md`.

## Intent
Make MAINTAINER the default maintenance and measurement role in every Synlynk-controlled workspace (rxcc, vdowrx, hitchcock, future clients) without delaying Native Skill and Domain Packs.

## Decisions taken (gh:#6119)
1. **Charter:** one core MAINTAINER charter plus a per-workspace profile.
2. **Standardisation:** a shared `task_type` taxonomy, backfilled for old client jobs in observe mode, then required at dispatch.
3. **Proposals:** workspace-local charter proposals surface as Proposal Studio entries assigned to the workspace owner.
4. **Scope:** stub now. Build only the synlynk-workspace slice; client rollout is a later milestone gated on Native Skill and Domain Packs.

## Evidence (2026-12-23, canonical workspace state.db files)
- synlynk: 6,922 jobs, ~98% with `task_type`. rxcc 445, vdowrx 146, hitchcock 14 jobs: **0 with `task_type`**, most with no `role`.
- Keyword mix of client tasks: rxcc doc 185, test 167, fix 165, review 140; vdowrx doc 102, test 44, fix 35, review 33, migrate 14; hitchcock test 8.
- Recurring maintenance categories: docs upkeep, test health, fix triage, review hygiene, CI and dependency upkeep, migrations.

## Core charter (generic)
Triage inbound defects and debt, keep verification and docs healthy, run measurement and evals, and draft proposals. It acts only inside the workspace's autonomy level (L1 proposes, L2 acts after the human gate). No domain vocabulary.

## Workspace profile (schema stub)
File: `.synlynk/maintainer-profile.json` (workspace-local, owner-approved).

```json
{
  "schema_version": 1,
  "categories": ["docs", "tests", "fixes", "review", "ci", "dependencies", "migrations"],
  "cadence": {"sweep": "weekly", "measurement": "monthly"},
  "caps_usd": {"per_job": 3, "per_day": 60, "per_week": 300},
  "domain_pack": null
}
```

- `categories` start from the observed set and may be extended per domain (Domain Pack, later).
- Caps and cadence may be changed only by the control-plane owner (default for open question 2; clients propose, the owner approves).
- Profile is validated at load; an invalid profile leaves MAINTAINER disabled, never partially active.

## Shared `task_type` taxonomy
Start from the synlynk set (implement, review, test, pm, refactor, content, plus the categories above). Steps:
1. Classifier derives a type from task text for existing client jobs, written to a report only (observe).
2. Owner reviews a sample from rxcc, vdowrx and hitchcock and confirms the taxonomy (default for open question 1: yes, these three are the design inputs).
3. Dispatch requires a `task_type` once the observe pass is clean for each workspace.

## Proposal surface
MAINTAINER drafts "charter proposal" entries in Proposal Studio with the standard verbs (`/approve`, `/revise`, `/hold`, `/drop`, `/prioritize`). Approval writes or updates the workspace profile. No new command or queue.

## Slices
- **Slice 1 (synlynk workspace, now-ish):** profile schema and loader, taxonomy v1, per-workspace baseline report built from the #6118 queries.
- **Slice 2 (later):** classifier and backfill for client workspaces, observe mode.
- **Slice 3 (later, after Native Skill and Domain Packs):** dispatch-time enforcement and client rollout.

## Open questions
1. Taxonomy design inputs: assumed rxcc, vdowrx, hitchcock. Confirm.
2. Override rights: assumed control-plane owner only. Confirm.
3. Where the profile lives for clients that share one control plane.

## Out of scope
Registry (#5912) implementation, Goals v2, hosted infrastructure.
