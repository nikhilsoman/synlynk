# Autonomy progress and roadmap reconciliation

December 12, 2026. Follow-up to the [commercial diligence review](2026-12-12-shipped-state-and-commercial-diligence.md). Proposed priorities for decision. Source baseline is `aabbe04c`, with newer documentation observed at `eba1362f`. Release baseline is the published 0.40.0 tag. Arc states come from the canonical workspace ledger. Ninety focused source tests passed for the autonomy ladder, TPM, Maintainer node health, SLAs, release candidates, and shadow review.

## Progress since earlier reviews

- **July to August.** The four-POV and Fable reviews centered on context sync, dispatch, and the local-agent opportunity. The August Two Imperatives gave autonomy a repeatable acceptance rule. Widen execution only with trustworthy state, evidence, cleanup, and recovery. This remains the right decision rule.
- **October.** The five-POV review asked for an adapter contract, staged dispatch, effect verification, state consolidation, safe defaults, and fewer product surfaces. Adapter and pipeline boundaries now exist. Job outcomes distinguish delivery failure. Registry-selected workspace state and recovery procedures are concrete progress. Dispatch remains concentrated, evidence coverage varies, and the external first-run experience remains a qualification problem.
- **November.** The authoritative reconciliation described local and Muse work stranded across branches. The system added a goal-cohesive TPM proposal mechanism, a deterministic solo-harness review testbed, native cost capture, and a scheduler-wired Maintainer. This is the shift from automating tasks to automating parts of the operating cadence.
- **December.** Source adds candidate snapshots and publication controls, Maintainer health and SLA actions, and Muse shadow-review isolation. The native skill initiative now has a single goal and a controlling surface specification. Its partial tree on main predates that contract. Use the December 11 initiative authority and revised plan for scope.

## Deduplicated roadmap themes

| Theme | Delivery and remaining proof | Canonical placement |
|---|---|---|
| Intent, priority and staffing | TPM wakes ingest and triage work, escalate ambiguity, poll proposals, and drive approved work. Goal-cohesive packaging and dynamic bookends reduce manual release composition. Prove one goal crosses the full lifecycle without manual reclassification. | Consume shipped arcs 5, 7, 8 and 14. Reconcile legacy links through arc-4 and authority through arc-25 where the scenario requires it. |
| Bounded execution and adaptation | Worktree isolation, role/harness separation, manifest and routing policy, calibrated selection, local-runner work, and Muse eligibility are one execution theme. Muse shadow review adds an observation lane with separate authority. | Reuse arcs 9, 11 and 12. Keep arc-23 and Muse expansion subordinate to workflow evidence. Consolidate burst execution and provider additions under demonstrated capacity demand. |
| Continuous maintenance | 0.40.0 contains Maintainer actions for sentinel triage, burndown, and mesh sweep, with staged versus promoted action settings. Later source adds tiered worktree hygiene, quota-aware SLAs, disk and log care. Verify scheduled operation, recovery, and operator handoffs on a second deployment. | Consume shipped arc-16. Resume durable operations in arc-3. |
| Review, release and traceability | The shipped review testbed makes a single-harness failure reproducible. Later source adds a shadow reviewer and immutable candidate drafts, plus publication holds. Keep work-start approval, independent change acceptance, and final release authorization distinct. | Reuse arcs 13 and 15. Connect arcs 1, 17, 18, 20 and 26 through common acceptance evidence. |
| Adoption and organizational delivery | Personal first-run and receipts, native skills, and multi-repo delivery all expose the same governed lifecycle through different entry points. Tri-Graph and domain packs can scope context. They do not by themselves establish autonomous product operation. | Arc-20, native-skill goal-483f99a3, and arc-24. Consume arc-21; defer broad pack expansion and hosted MAP pending demand. |

Historical placement was reconciled against the August imperative roadmap, October panel/consolidated/preview roadmaps, November authoritative reconciliation and prioritization, December release reconciliation, and December Product OS draft. Keep arc IDs distinct from migrated version anchors. A shipped arc state establishes planning closure. Verify release inclusion and field operation separately.

## Proposed resumption

**Resume arc-3 with arc-18 evidence as the first slice.** Run a scheduled, bounded work cycle from intake through independent review on one established repository. Include quota pause, a failed publication attempt, and a restart. Demonstrate convergence across Git, job state, and the canonical ledger, with a durable owner and cleanup disposition. Measure operator interventions, stale-state duration, reviewer minutes, and cost per accepted change.

**Close a narrow arc-20 milestone on that same workflow.** Provide a clean-install handover and export for the specific candidate. An independent operator reconstructs the approval, work, verification, disposition, and cost on another machine. Fold in arc-17 and arc-26 checks that protect the workflow. Use native skills for a supported entry point when the governing implementation plan is approved.

**Open a bounded arc-24 pilot once both gates pass.** Add one existing repository and a second operator. Reuse policy, receipts, and recovery. Expand execution authority only after both operators reproduce state convergence and independent acceptance. Track scheduled-cycle outcomes separately from founder-interactive outcomes.

The platform direction is sound. The team has repeatedly converted failures into controls and tests. Its effectiveness is established most clearly for internal delivery and individual mechanisms. The next evidence to earn is repeatable, unattended operation inside a bounded policy, with an external operator able to audit and recover it. For a lab, that is an integration qualification workflow. For an investor, it supplies a measurable unit of value. For an enterprise, it is grounds to authorize a second repository.

## Decide panel status

The Claude, Codex and Agy panel exited before synthesis. Claude's auth probe failed and the sandbox prevented the other two CLIs from starting. Automatic approval review rejected the Codex/Agy retry because private repository and roadmap context would be shared without destination-specific authorization. The priorities above are review recommendations. No panel verdict or canonical roadmap change was recorded.

### Completed advisory panel

Grok, Muse, Codex, and Claude all responded in the subsequent Decide run. Grok synthesized. The panel adopted the review's evidence sequence and recommended qualifying a bounded slice of the existing arc charters.

1. Identify one installable candidate by commit, tree, and manifest digest. Verify fail-closed publication. Run a thin first-run probe alongside a scheduled single-repository cycle.
2. Set thresholds for interventions, stale-state duration, reviewer time, and cost per accepted change before running. Exercise quota pause, failed publication, and restart. Require convergence across Git, job status, and the ledger, with cleanup ownership and distinct approvals for work, acceptance, and release. Repeat without manual reclassification.
3. Have an independent operator reconstruct the same cycle and its labeled cost gaps on a second machine from a digest-bound receipt.
4. After those gates, add one repository and a second operator with separate credentials. Cover dispatch authorization paths with contract tests before widening write authority.

The 5×2 matrix remains the public preview gate. Native skill Stage 0 gates a skill-based entry point. The narrow first-run probe and evidence export can proceed independently of Stage 0.

Muse favored holding arc-20 milestones for Stage 0 and the matrix. Codex favored parallel handover and earlier cross-repo work. Grok favored dropping broad arc-3 and arc-18 resumption. Claude favored the original sequence with numeric thresholds, parallel first-run testing, and stronger operator independence. The synthesis kept the activation probe parallel, made reconstruction depend on the completed cycle, and limited early cross-repo activity to read-only observation.

This is an advisory result. No canonical arc status or approval changed.
