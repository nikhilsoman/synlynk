# Release sequence revision: v0.41.3 to GA

Status: proposal, not approved. Assigned to nikhilsoman. Version numbers are placeholders until release governance assigns them. Revises [the 2026-12-16 sequence](2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md); the ordering principle there still applies: each release makes the next one cheaper or safer.

Basis: the 12-16 proposal, roadmap goals in `state.db` on 2026-12-19, and decisions since then. Not every spec and review was re-read; sizing is not redone.

## Shipped
v0.41.0, v0.41.1, v0.41.2 (release-approval gate, quota stale-reading fix, VS Code version parity, slow-CLI fix gh:#6060).

## Sequence

| # | Release | Theme | Why here |
| --- | --- | --- | --- |
| 1 | v0.41.3 | TPM and MAINTAINER sweeps operational (gh:#5886); harness reliability and CI hygiene | Sweep plan and roles brainstorm are done, nothing dispatched. Autonomy mode stays supervised (gh:#6000). 12-16 hygiene evidence still open: unexplained job failures, empty `capability_incidents`, calibration last run 2026-09-07. |
| 2 | v0.42.0 | Advisory L1 operations, Muse at par, cost attribution repair | PM, TPM, MAINTAINER run unattended; owner touches only proposals. |
| 3 | v0.42.1 | Measured routing and cost truth | Routing decided by measured data (goal-d407aadc, aa48c456, c889903b). Estimates were about 2x off and quota readings unreliable on 12-16. |
| 4 | v0.43.0 | Goals v2 foundation | Owner approved all four decisions (gh:#6030). Six stories linked to goal-56847b82 (story-3dc96cae, ff963019, 97c80e8b, 7245cec7, dd116e43, a6c7fd30). Foundation for IBPD Phase 3 outcome verification. |
| 5 | v0.44.0 | Native Skill and Domain Pack Creator and Updater | Ship as separate packages run by Agy-only lane handles (gh:#6056, #6057), so this can overlap 3 and 4. Native Skill (29 open stories) probably needs splitting; TPM to size. |
| 6 | v0.45.0 | Autonomous delivery on rxcc, then vdowrx, then hitchcock | Same L1 model; rxcc first (owner decision 2026-12-16). Needs cross-repo dispatch. |
| 7 | v0.46.0 | DevEx v2 studios (gh:#6034) | Parked on 12-16. Studios need measured data from 3 and the ledger from 4. |
| 8 | v0.47.0 | Hosted: accounts, MAPs, sync | Needs the hosted-services policy spec amended first (partial approval: registry and common contract only). |
| 9 | v0.48.0 | Core and Personal public preview | Install, onboarding, support loop for strangers. |
| 10 | v1.0.0 | General availability | Gate from 12-16: 5 consecutive clean releases, two other repos at L1, public-preview matrix passed. |

## Changes from 2026-12-16
- v0.41.1 to v0.41.5 collapse into shipped releases plus v0.41.3. Old v0.41.4 (CI hygiene) and v0.41.5 (graph and role identity) fold into v0.41.3; keep them as separate patches if it grows too large.
- Goals v2 is new and sits before Native Skill and packs.
- Native Skill and Domain Pack move to external lanes.

## Owner decisions

### Decision 1: where does Goals v2 sit?
**Recommendation:** A.
- [ ] **A. v0.43.0, before Native Skill and packs.** Pros: ledger gives them context; unblocks IBPD Phase 3. Cons: delays Native Skill in core.
- [ ] **B. After Native Skill and packs.** Pros: lanes start sooner. Cons: they build without the ledger.
- [ ] **C. Other (comment).**

### Decision 2: split Native Skill into two releases?
**Recommendation:** yes, after TPM sizing.
- [ ] **A. Split (procedure layer, then skill-tree and charter).** Pros: smaller releases. Cons: two cycles.
- [ ] **B. One release.** Pros: one cycle. Cons: 29 open stories.
- [ ] **C. Other (comment).**

### Decision 3: keep CI hygiene and graph/role identity inside v0.41.3?
- [ ] **A. Fold in.** Pros: fewer releases. Cons: larger patch.
- [ ] **B. Separate patches v0.41.4 and v0.41.5.** Pros: smaller blast radius. Cons: more release overhead.
- [ ] **C. Other (comment).**

## After you decide
I place goals on the roadmap with `synlynk roadmap add/update`, supersede the stale Studio `release_proposal` tickets numbered v0.40.0 to v0.44.0, and stage the sequence for TPM sizing.
