# Task-type ownership registry

2026-12-16 · Proposed for owner approval · Part of gh:#5886

## Intent

Give PM, TPM and MAINTAINER autonomous sweeps a shared admission contract. A
supported task type can move to another eligible owner through reviewed settings
and charter changes. Harness eligibility, human approvals, worker assignment
and publication authority continue to follow their respective policies.

## Verified baseline

References below are from `origin/main` at
`0737740c3298355e8ab79b595ed193bfc3f668f7`.

| Surface | Current behavior and source |
| --- | --- |
| Workspace settings | The migration splits workspace, billing and policy settings in `synlynk/__init__.py:1470-1475,1503-1508`. Workspace-first reads with a legacy config fallback appear at `synlynk/__init__.py:1691`. |
| Compatibility and dispatch | `.synlynk/policy.json:70-86` defines the role compatibility override. `synlynk/policy.py:275-299,327-336` checks explicit-role compatibility and allocation. `synlynk/dispatch.py:5315-5329` applies the authority check and uses a dev stand-in when role is omitted. |
| Existing PM entry point | `synlynk/pm_agent.py:210-225` attempts a radar save before checking dry-run and launches headless Claude directly. |
| Existing TPM entry points | `synlynk/tpm_sweep.py:185,210,365,417` has compatibility resolution, sweep pass, wake cycle and proposal polling. The poller currently selects the most recent open release proposal in `synlynk/tpm_sweep.py:683-719`. |
| Existing MAINTAINER entry points | `synlynk/maintainer.py:251-275,1024` provides a graph sweep and wake cycle. The checked-in charter includes autonomous release cut at `.synlynk/charters/maintainer.json:4-12`, and the built-in charter repeats it at `synlynk/charters.py:99`. |
| Release authority | `.synlynk/policy.json:273-280` grants cut authority to PM and requires human approval. `synlynk/release_publish.py:268-285` checks role and publication approval. `synlynk/release_sop.py:70-91` requires an exact candidate and an approved verifier result in enforce mode. |
| Shadow review | `docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md:35-47` defines the proposed `task_types.shadow-review` entry, separate budget and shadow modes. |

## Settings and authority

Put `task_types` at the top level of canonical workspace settings
(`.synlynk/workspace.json`). Load one repository-scoped snapshot through the
workspace settings loader. A legacy workspace without a migrated registry
gets disabled sweep defaults. Use the versioned workspace file for settings
and the canonical work ledger for mutable state. A policy-only registry would
mix operating settings with authority and allocation. Per-sweep settings would
duplicate ownership and complicate reassignment.

Each key is a stable registered task type with a known handler and effect
contract. Required fields are `owner_role` and `cap_slice`. Optional `mode`
defaults to `off`. Proposed initial keys and references follow.

| Task type | Owner role | Mode | Cap slice |
| --- | --- | --- | --- |
| `pm-research` | `pm` | `off` | `pm_research` |
| `tpm-slot` | `tpm` | `off` | `tpm` |
| `maintainer-triage` | `maintainer` | `off` | `maintainer` |
| `shadow-review` | `qa` | `off` | `shadow_review` |

Use sibling workspace settings `sweep_caps` for aggregate limits and named
slices. Each task entry references a slice by ID. Several task types may share
a slice and its counter. Keep the shadow specification's Muse-only forced
selection policy and budget settings on or referenced by its entry. Shadow
review keeps its own accounting, manual bounded observe jobs, approved
enforce manifest and shadow-only verdict. Its mode grants zero binding review
or merge authority.

Charters declare which registered task IDs a role may own and the effects
that role may perform. For registered task IDs, resolve the ownership part of
`role_task_type_compat` from the registry joined with the effective charter.
The existing compatibility map remains authoritative for legacy IDs. During
migration, any explicit registered-ID compatibility restriction remains a
deny constraint and a conflict blocks activation. Remove redundant entries
once the resolver is live. Seed reviewed task allocation entries for the new
sweep IDs before live admission. Shadow review uses its dedicated qa/Muse
admission lane and forced selection, with no change to binding review
allocation. Allocation and explicit policy denies still apply.
For a transfer, review the workspace entry and both charter references as
one governed revision, including any human approval required for charter
changes. Already admitted work retains its original attribution and slice.
Pending work must pass admission again against the new revision.

Validate registry shape and settings provenance before scheduling. Reject
duplicate keys, unknown task or slice IDs, unknown roles, invalid modes,
invalid or excessive caps, and contradictory charter or policy references.
Malformed shared settings close admission for the workspace. Missing or
invalid entries close admission for the affected type and emit actionable
diagnostics. No fallback to a legacy role, mode, or budget for a migrated
effect. A snapshot change between planning and launch forces revalidation.

## Sweep responsibilities

| Intake signal | Destination |
| --- | --- |
| Bug or tech debt | MAINTAINER |
| Feature idea | PM research input |
| Ambiguous | PM research input, because proposals pass through a human gate and MAINTAINER acts autonomously |
| Ready goal or story with signed readiness | TPM scheduling queue |

TPM does no intake. PM scans open goals and stories and the broader domain,
researches candidates and raises initiatives as GitHub proposals. A verified
human approval allows PM to assign Architect for spec and plan. PM reviews
those artifacts, convenes DECIDE, and signs readiness only when the panel has
approved both exact revisions. An artifact change invalidates readiness.
TPM reviews that evidence, proposes a patch slot (`vX.Y.Z`) and schedules
execution within the approved scope. Slotting neither allocates publication
authority nor substitutes for publication approval.

MAINTAINER reads sentinels and GitHub tickets and groups eligible intake by
repository, normalized module path and failure type. Use canonical repo-relative
paths, retain source links, and send unclassifiable inputs through ambiguous
intake. Raise one combined ticket per active group, assigned to dev. Use a
durable group key and reconcile an existing ticket before retrying creation.
Source issues stay open and the sweep does not dispatch remediation.

Before activating any sweep, remove autonomous `release_cut` from the
MAINTAINER charter and its built-in/default copy through charter governance.
Broader maintenance authorities remain outside this intake contract. Effective
release policy overrides any conflicting charter while migration is in
progress. A release cut follows gh:#5895 through the human-approved exact
candidate publication gate. TPM slots and schedules. MAINTAINER files dev
tickets. An authorized release actor must independently pass the publication
verifier.

## Human proposal gate

Reuse TPM proposal-comment polling infrastructure with a distinct PM
initiative action. Poll each tracked open initiative by repository and issue
ID, preserving the existing release proposal behavior. Bind the decision to
the proposal revision and requested scope, verify the comment author against
configured human authority, and store the accepted comment ID and verdict
with the snapshot. Reject stale, ambiguous, unauthorized or mismatched
decisions. Closed, declined and superseded proposals cannot dispatch. API
failure leaves the proposal pending. Claim the approved transition
transactionally before dispatching Architect so replay and concurrent polls
cannot create duplicate assignments. Release approval uses its own exact
candidate verifier.

## Admission and effects

| Mode | Sweep behavior |
| --- | --- |
| `off` | Skip the governed task. Report the disabled reason on demand. |
| `dry_run` | Read inputs and show ownership, proposed jobs and effects, eligibility, approvals and cap decisions without launch, spend reservation, or durable workflow writes. |
| `observe` | Allow bounded evidence jobs and internal accounting. Record would-be effects for operator review. Suppress GitHub workflow writes, assignment, slot reservation and execution scheduling. |
| `enforce` | Permit bounded work and only the effects authorized for the handler after policy, approval and budget checks. |

Before any process, queue submission or protected effect, shared preflight
resolves trusted workspace, sweep ID, task type, explicit owner identity,
effect and immutable request key from coordinator state. A launcher cannot
omit attribution, select a cheaper slice or use a manually supplied role to
bypass the contract. Keep legacy dispatch semantics for unrelated work.
Jobs handed off to Architect or execution workers retain the sweep admission
record and require their own worker identity and normal dispatch authorization.
Check the current mode, pause and authorization again at protected effect
commit. Restrict live workers to credentials and tools their mode permits.
Only a trusted coordinator uses the role App to apply external effects.
Use the work ledger's admission/fencing and effects journal where available
under gh:#5886, with stable request keys across retries.

## Budget and concurrency

Proposed accounting windows are UTC days and Monday-start UTC weeks. Enforce
**$3 per job, $60 per day and $300 per week** across the three sweeps in a
workspace, with daily slices of **$15 PM research, $25 TPM and $20
MAINTAINER**. Allow at most **three concurrent jobs per sweep**, across runs
and task types. Charge retries and child jobs to the originating sweep,
checking each actual execution attempt. A reservation uses the full $3 until
settled against verified usage. Attribute it to the admission windows and
count the same outstanding reservation against the current day and week
when they differ from the originating windows. Apply no duplicate charge
within a window. Settlement replaces the originating reservation with
measured spend and drops provisional carryover from admission checks. A job
requires an independently verified execution bound at or below $3. Unknown
rates or unavailable metering close live admission.

Check request identity, pause, active jobs, and aggregate and slice spend
plus outstanding reservations in one canonical ledger transaction before
launch. Replaying the same request returns the existing admission. Track
leases through reconciliation and hold reservations and slots while process
or billing state is uncertain. Release a reservation with evidence of a
no-spend launch failure or settle measured cost for completed and failed jobs.
Normal capacity exhaustion defers work. A measured cap breach, or evidence
that a bound was violated, pauses the affected sweep durably and queues one
deduplicated incident ticket per pause through a trusted App coordinator.
This incident write is a control-plane exception to observe's workflow write
suppression. Failed ticket writes retry through the outbox while the pause
holds. An aggregate breach blocks all three sweeps until reconciliation.
Resume requires an authorized operator and recorded evidence of resolution.

## Migration and rollout

Land small PRs with all new entries off. Before opting into cutover for a
given effect, its existing controller remains the sole writer. Atomically
transfer ownership to the governed adapter using the shared ledger and fence
the old controller before enabling the new one. After cutover, rolling back
to explicit off stops that effect until the governed adapter is enabled again.

1. Add settings schema, validation, compatibility resolution and diagnostics.
   Include the off shadow-review entry and keep its admission profile separate.
2. Add ledger-backed preflight, reconciliation and fenced effect checks.
   Prove launch and protected-write paths share the contract before enablement.
3. Migrate PM competitive sweep and its scheduled workflow. Move radar
   persistence behind the mode check and route direct headless launch through
   admission. Add initiative polling before enabling proposal effects.
4. Migrate TPM CLI, wake, daemon and heal callers. Keep release comment
   polling available for existing release approvals. Require snapshotted
   readiness before enabling patch-slot proposals or execution scheduling.
5. Correct the MAINTAINER charter and fallback, then migrate scheduled and
   manual intake callers to single-group ticket admission. Preserve separate
   substrate housekeeping and disable overlapping legacy ticket effects at cutover.
6. Compare dry-run output against a fixed input set, then approve bounded
   observe and per-type enforce pilots individually. Turning a migrated type
   off stops new admissions and pending effects. Reconcile existing jobs
   without reactivating the old effect path.

## Tests and acceptance

- Settings fixtures cover default-off upgrade, valid shadow shape, malformed
  and duplicate settings, unknown modes/roles/types/slices, charset-normalized
  module keys, owner transfers, charter drift and explicit policy denial.
- Entry-point integration tests cover scheduled, manual, daemon and fallback
  paths. Assert off/dry-run have zero launches and writes, observe has bounded
  jobs and no workflow effects, and enforce checks effect authorization again.
- Ledger tests race requests at the daily, weekly, slice and concurrency
  boundaries. Exercise retries, settlement after rollover, crash recovery,
  unavailable pricing, duplicate admission, pause/outbox replay and operator resume.
- Workflow tests cover ambiguous PM routing, one MAINTAINER ticket per group,
  stale or unauthorized proposal comments, approval replay, changed spec or
  plan revisions, TPM patch-only slotting and exact-candidate gate refusal for
  unauthorized publication.
- Migration tests check prior release polling, unrelated dispatch and rollback
  with in-flight jobs. Shadow tests assert its independent budget and lack of
  binding PR authority in both live modes.

## Open owner questions

- Which workspace and cadence should be approved for the first observe pilot?
  Until approval, all registry entries ship off.
- Which role or human identity owns incident triage and resume for each sweep,
  and where should incidents be routed? Live activation requires that mapping.
- Which approved patch train should TPM use when several releases are open?
  Until a selection rule is approved, report competing candidates and defer
  slot assignment.
- Confirm the proposed UTC accounting boundaries and initial task IDs before
  implementation. Admission stays off while the settings contract is reviewed.
