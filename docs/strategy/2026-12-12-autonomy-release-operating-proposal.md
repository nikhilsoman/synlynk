# Autonomy release operating proposal

December 12, 2026. Proposed operating sequence following the [four-harness advisory panel](2026-12-12-autonomy-progress-and-roadmap-reconciliation.md). Release names below are working titles. Candidate identity and version are assigned through release governance.

## Merged Baseline

Use Maintainer in staging mode to inventory the scheduler, registered actions, outstanding proposals, stale jobs, worktrees, and release controls. Check that only one scheduler owns each wake cycle and that a restart can resume safely. Use a TPM sweep to reconcile the last published artifact to a fixed candidate on main. Group merged changes by capability, reconcile closed goals and duplicate tags, and record migrations, upgrade impact, gates, docs and artifacts. Give every merged change a disposition and route unfinished work back to its existing goal. Work still gated by configuration gets a release-note entry with its actual availability.

TPM prepares the Merged Baseline proposal and candidate. QA verifies the artifact and independence of credentials. Maintainer reports unresolved operational and evidence findings. The reserved human publication authorization applies to the named candidate. Stable or preview follows qualification evidence and policy.

## Governed Autonomy Proof

Create one release proposal with one outcome and one dependency graph. Reuse the required slices from arcs 3, 18, 20 and 24 and link any supporting checks from arcs 17 and 26. TPM grooms and stages all work under this release, including non-code operations. Reuse already-tracked stories where their acceptance criteria match.

| Workstream | Release scope |
|---|---|
| Design | Select repository, workflow, candidate lineage, owners and authority map. Agree intervention and stale-state thresholds, reviewer time and cost accounting, evidence schema, and explicit stop conditions. |
| Implementation | Close only gaps required to trace intent, dispatch, approval, verification, final Git state, cleanup, and cost. Bind the delivery evidence to the tested candidate. |
| Operations | Restore bounded sweep cadence, run thin clean-install check in parallel, run scheduled quota-pause, publication-failure and restart drills against a controlled publication path, repeat the cycle, and exercise second-machine reconstruction. |
| Qualification | Independent QA verifies evidence and disposition. An independent operator reconstructs the delivery. A second operator runs one additional repository only after those gates. The public-preview matrix applies before a public-preview release. |

Once the proposal and execution envelope are approved, TPM moves ready stories through design, implementation, operations, and validation using dependency order and scoped role permissions. Maintainer stages drift, overdue steps, cleanup findings, and recovery actions. Each wake reconciles live outcomes before dispatching additional work. Use a durable release and story identity for deduplication. On missing evidence, invalid authority, or exhausted capacity, pause affected work and retain the current checkpoint. Continue independent authorized work. Human approval is reserved for scope or authority changes and release publication. A known fallback and escalation owner are part of the proposal. Verify scheduler retry behavior and release approval separation on the candidate before enabling the loop.

## Parallel preparation

- **Native Skill.** Continue the existing goal-483f99a3 using its controlling surface contract. Reconcile plan and implementation, develop on isolated branches, and qualify host behavior offline. Release and adoption as the proof workflow's entry point follow the Governed Autonomy Proof.
- **Domain Packs.** Continue schema and composition work with one real reference pack. Prove versioning, deterministic composition, conflict reporting, and upgrades through fixtures. Keep the proof candidate's pack inputs pinned. Prepare future release scope separately.
- **Multi-account capacity sprint.** Start with one harness and two explicitly authorized profiles. Associate quota, authentication, and cost with a stable profile ID. Pin each running job to that ID and retry only eligible queued work, preserving role authority, budget, data policy and provenance. Exclude credentials from telemetry. Test exhaustion, revocation, mismatched identity, crash recovery and concurrent assignment. Use documented account and quota policies. Keep this off the proof's critical path unless it is the observed blocker.

## Independently operated modules

| Module | Operating contract |
|---|---|
| Domain Pack Creator and Updater | Discover upstream changes, build a versioned candidate pack, verify fixtures and compatibility, and open an approval-ready change. Activate only reviewed versions. |
| Model Catalog Updater | Read allowlisted provider sources, record timestamps and source evidence, normalize model lifecycle and pricing, and publish a reviewed catalog snapshot. Report uncertain fields and preserve the last known good version during failure. |
| Harness and Model Capability and Cost Indexes | Consume consented, versioned telemetry with provenance and sample coverage. Separate verified measurements, configured prices, inferred cost, and missing values. Publish versioned advisory snapshots. Route promotion separately. |

Give each module its own cadence, budget, owner, narrow permissions, health signal and idempotent checkpoint. Supply versioned inputs and outputs so maintainers can run or pause it without stopping the workspace. Reuse the Maintainer action registry and TPM approval patterns before introducing another scheduler.

## Modularization order

1. **Lifecycle and evidence.** Consolidate execution outcomes, Git side effects, and review receipts behind one contract shared by dispatch, daemon, TPM and Vizor.
2. **Harness adapters and account profiles.** Finish moving provider-specific flags, auth, quota and event parsing out of dispatch. Keep account selection in execution and role authorization in policy.
3. **Release control.** Separate candidate selection, qualification, approval, and publisher adapters so the same artifact can be independently verified and promoted.
4. **Canonical state.** Give goal, job, and release records explicit transactional interfaces. Generate roadmap and HUD projections from those interfaces.
5. **Optional surfaces.** Move native skills, pack creation, and visualization toward independently testable clients using versioned contracts. Keep workspace policy, execution, and the ledger available locally.
