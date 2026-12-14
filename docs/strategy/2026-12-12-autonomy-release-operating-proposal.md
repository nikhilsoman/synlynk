# Autonomy release operating proposal

December 12, 2026. Proposed operating sequence following the [four-harness advisory panel](2026-12-12-autonomy-progress-and-roadmap-reconciliation.md). Release names below are working titles. Candidate identity and version are assigned through release governance.

## Execution schedule

### 1. Establish the workspace and run supervised wakes

The workspace operator runs the following from the canonical Synlynk workspace.

```bash
synlynk status
synlynk daemon status
synlynk state inventory --all
synlynk maintainer burndown --dry-run
```

Confirm the canonical database and designate one scheduler owner. Set the registered Maintainer actions to `dry_run` and TPM to L1 Advisory for the first wakes. Inspect existing proposal approvals and any pending post-release work. `synlynk tpm wake` is live in Advisory mode and may file a proposal, advance approved stories, or evaluate post-release work. `synlynk maintainer wake` uses the modes of its registered actions.

Run one `synlynk maintainer wake` and resolve findings that would make the release inventory unreliable or prevent safe recovery.

### 2. Prepare and publish Merged Baseline

1. The release owner identifies the last published artifact and pins a candidate commit on `main`. TPM builds the inventory and gives each merged change a disposition.
2. Stage one Merged Baseline proposal. Run `synlynk tpm wake` and compare the proposal it produces or picks up with the intended inventory. The wake command takes no release identifier. Resolve any mismatch before approval.
3. The human release owner comments `/approve` on the matching proposal to authorize the work. A subsequent wake consumes the decision. Independent QA verifies the artifact and publication controls. Obtain separate publication authorization for that exact candidate.
4. Record the published artifact, source revision, and final scope. Use this as the candidate lineage for the proof release.

### 3. Groom and execute Governed Autonomy Proof

Track all six items under one proposal and reuse existing stories with matching acceptance criteria.

| Item | Dependency and completion evidence |
|---|---|
| Define the proof | Select the existing repository, candidate, reviewer, and independent operator. Set thresholds for operator interventions, stale-state duration, reviewer time, and cost per accepted change. |
| Check first run | After definition, run the lightweight install and onboarding check on the named candidate. This runs alongside workflow preparation. |
| Prepare the scheduled workflow | After definition, establish evidence from intent through independent review, Git disposition, cleanup, and cost. Provide a controlled publication-failure path. |
| Run and repeat | After workflow preparation, exercise quota pause, failed publication, and restart. Repeat without manual reclassification. Git, job state, and the canonical ledger agree. |
| Reconstruct on a second machine | After the repeat run, an independent operator reconstructs the same delivery and identifies any missing or estimated costs. |
| Add one repository | After the repeat and reconstruction pass, a second operator using separate credentials repeats the workflow on one additional repository. |

Review the full dependency graph, budget, and authority, then approve the proof proposal with `/approve`. Run one supervised `synlynk tpm wake` and confirm dispatch is limited to eligible stories. Verify the publication gate and scheduler retry behavior before handing off to the existing autonomous daemon. If no daemon is running and this workspace is the designated owner, use `synlynk daemon start --autonomous`.

The first scheduled wake should pick up ready work, a later wake should reconcile the result, and a restart should avoid duplicate dispatch. TPM continues approved work without per-story approval. The 5×2 first-run matrix remains the public-preview gate.

### 4. Start the parallel tracks

Track PM-led planning and multi-harness coordination as a P1 follow-on under arc 24. Use the supervised release wakes and pipeline flow-control work to inform the single-workspace pilot. Keep this work outside the approved Governed Autonomy Proof scope unless its release proposal is amended. The design awaits panel amendments and owner approval. [Strategy and pilot](2026-12-13-pm-sweep-and-multi-harness-work.md)

Reconcile the Native Skill plan under `goal-483f99a3`, select one reference domain pack, and scope the capacity sprint to one harness and two authorized profiles. Track these under separate goals from the proof release. Start independent module operation with a reviewable Model Catalog snapshot. Begin modularization with the lifecycle and delivery evidence contract exercised by the proof.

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
