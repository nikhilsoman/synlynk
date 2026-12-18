# PM sweep and shared work coordination

December 13, 2026. Approved by the owner on December 13, 2026 with the staged pilot scope and parameters in [Owner sign-off](#owner-sign-off).

Amended following the Claude and Muse panel and subsequent operator direction. The panel reviewed the original revision at `d86be84c`. Its single-host recommendation is addressed through one authoritative workspace ledger and coordinator serving multiple hosts. [Panel synthesis](../../strategy/2026-12-13-pm-sweep-claude-muse-panel.md)

## Intent and code baseline

Allow concurrent interactive planning and work initiation with one authority for tracked execution. Extend the current PM and TPM flows through a shared coordinator, preserving release approval boundaries. [Strategy](../../strategy/2026-12-13-pm-sweep-and-multi-harness-work.md)

`pm sweep` currently handles research and proposals. `pm wake` handles backlog priority and reports items awaiting Architect input. TPM dispatches ready stories under role policy. Extend these entry points and the Maintainer action registry. The earlier review reproduced two same-story claims using the current read-then-insert lease implementation. Dispatch and interactive claim paths also disagree on whether the dead PID of a one-shot claim process invalidates its lease. A checkout-local active-session pointer can be overwritten by another session. These are pilot blockers for unattended pickup. [PM](../../../synlynk/pm_agent.py) · [TPM](../../../synlynk/tpm_sweep.py) · [Claims](../../../synlynk/jobs.py) · [Session markers](../../../synlynk/session.py)

## Planning and release handoff

| Stage | Authority and recorded result |
|---|---|
| Intake | Operators submit concurrent drafts, including alternatives for the same goal or epic. PM links them to existing work, reviews overlaps and records the selected disposition and priority rationale. |
| Design | PM commissions an accountable Architect for the canonical design through headless dispatch. Duplicate requests for the same commission attach to the existing commission. Other operators can continue drafting alternatives. The Architect proposes dependencies, policy implications, expected write scopes and verification. The spec is committed for owner sign-off. |
| Plan | Architect prepares the implementation plan after spec approval. PM maintains its canonical reference. TPM links ready stories to the approved plan, and the plan is committed before implementation dispatch. |
| Execute | Operators and authorized role-based callers submit to TPM's shared admission path. TPM owns readiness, deduplication, node and harness routing, budgets and ordered write reservations. Execution uses headless dispatch and isolated worktrees. Independent QA uses a distinct review assignment under existing merge policy. |
| Release | TPM assembles candidate scope and evidence. Maintainer handles authorized operational actions. QA qualifies the exact candidate. Human work authorization and exact-candidate publication approval follow their existing separate gates. |

Use a stable release proposal ID and approved revision to bind the dependency graph, budget, permitted actions, and candidate lineage. Existing approved work continues while PM reprioritizes unstarted work. Amendments that change the approved execution envelope require its approval path. Record release inclusion and publication separately from the goal criterion and completion evidence. [December 12 operating sequence](../../strategy/2026-12-12-autonomy-release-operating-proposal.md) · [Release track authority](2026-12-04-release-tracks-candidate-selection-design.md)

### Role authority and canonical revisions

Use the workspace PM GitHub App across authorized repositories. Record the authenticated operator or automation principal separately from the App identity and role grant. Keep App credentials in the integration path. Charter prose defines PM stewardship, Architect responsibility and TPM delivery authority. Synlynk verifies scope and authority when persisting a canonical revision or taking a protected action.

| Action | Authority and guard |
|---|---|
| Draft and share a proposal | Any authorized operator or agent. Drafts have independent IDs and revisions. |
| Select a canonical roadmap, spec or plan revision | PM promotes an eligible revision using compare-and-set against the current head. Publish conflicts return the current revision for reconciliation. Architect remains accountable for the commissioned technical content. Reserved sign-offs still apply. |
| Reprioritize | PM may reorder unstarted work within an approved goal. This leaves admitted reservations and approved release envelopes intact. |
| Yield or transfer an execution reservation | The attempt owner may request a yield. TPM records and authorizes the execution transition under policy after fencing the prior attempt and reconciling pending effects. An exception that changes approved scope, budget, milestone or authority goes through the owner gate. |
| Amend an approved release envelope | TPM submits a versioned amendment with the changed scope, budget, authority or dependency evidence. The existing approval process binds authorization to the new revision. QA and publication use the exact candidate identity. |

## Workspace-agent memory graphs

Build a local, rebuildable graph per durable workspace `agent_id`, with permission-filtered views for the agent's roles and a workspace PM view across authorized agents. The agent keeps its identity across harnesses. Use the workspace artifact design as the memory and provenance model. The existing Phase 2 learning contract uses the capability ledger for role-driven routing. The planning graph adds relationships among shared records. [Workspace agent artifact storage](2026-08-15-workspace-agent-artifact-storage-design.md) · [Memory and gated learning](2026-08-17-agent-roles-phase2-memory-gated-learning-design.md)

- **Write boundary.** Record a durable event for each accepted shared proposal, decision, canonical revision, declared scope or supersession. Include workspace, agent and actor IDs, role, source record and revision, operation and canonical work IDs. Use the same transaction as the source mutation where it shares the ledger. Reconcile revisioned artifacts written elsewhere against their source records. Advance each graph from a durable cursor with replay and idempotency. Private drafts, terminal transcripts and keystrokes stay with their originating sessions.
- **Overlap evidence.** Link goals, epics, tickets, proposals, decisions, dependencies and declared scopes. Show the two source revisions and the shared reference. Distinguish explicit links and path intersections from inferred candidates. PM can confirm, dismiss, commission a reconciliation, or select a canonical revision. Superseded drafts leave the active overlap view while retaining provenance.
- **Access and freshness.** Apply source permissions to nodes, edges and citations, including cross-repository queries. Show the projection cursor and mark stale results when replay falls behind. Restrict the pilot to structured links and path intersections. Graph availability does not gate planning, dispatch or merge. TPM uses approved scope inputs and its own reservation records.

## Coordinator contract

- **Session visibility.** Register session ID, harness, host, workspace, branch/worktree, role, heartbeat and optional pane reference. Show freshness and owned work in CLI and Vizor. External sessions without registration appear only when independently discovered and are marked unverified. A session can observe multiple items and own only explicitly acquired claims. Use session identity across checkouts and dispatches. Tie renewals to the actual session lifecycle.
- **Canonical identity.** Resolve product/repository and local and GitHub aliases inside the same write transaction that admits the execution claim. A ticket and corresponding story resolve to the same execution item. Ambiguous mapping blocks autonomous admission. Independent review claims carry separate role and head revision.
- **Atomic admission.** TPM uses one coordinator endpoint to arbitrate against the authoritative workspace `state.db`. Hosts use the endpoint for tracked admission. The endpoint atomically resolves, claims or queues requests and enforces one active owner per item and purpose. Workers on multiple nodes can compete to start the same durable attempt using its request key and fencing token. TPM routes only after admission, subject to authority, budget, profile eligibility and workspace data policy. If the ledger is unreachable, execution admission waits and operators can keep drafting locally.
- **Fencing and recovery.** Use a workspace incarnation and monotonically increasing attempt sequence. On restore, establish a fresh incarnation, invalidate previous tokens and reconcile uncertain effects before reopening admission. Use one expiry policy across callers. Verify the token on worker start, renewal, completion, yield and protected writes. Takeover revokes the old token before a replacement starts and preserves the previous branch.
- **Ordered writes.** Reserve normalized repository-relative paths or bounded directory scopes for admitted work, and target keys for external actions such as release publication. Assign sequence in the ledger at reservation acceptance. Earlier overlapping reservations take precedence. Non-overlapping work can proceed concurrently. Compare staged and actual PR paths against reservations before publish and merge. When new paths overlap, keep the branch and place the scope expansion in order, then refresh the base and rerun checks before merging. If expansion creates a cycle, park the later conflicting attempt and let the earlier one finish under a recorded handoff. A reservation ends at verified disposition or an authorized yield, rather than on worker exit alone.
- **Enforcement surfaces.** Put the gate in the shared headless dispatch entry point used by interactive launch, TPM and Maintainer. Put the final path/head check on the protected PR merge path. Unmanaged or privileged Git operations remain auditable gaps wherever repository protection does not enforce the gate. Keep the existing pipeline worktree lifecycle, WIP, stale-PR and independent-review rules. [Pipeline flow control](2026-12-11-pipeline-flow-control-design.md)

## Pilot and acceptance

Use existing canonical story and GitHub references as inputs to ledger-backed identity resolution. PM and TPM reconcile conflicts before admission. During pilot cutover, drain legacy work for the selected epic before protecting its queue. Legacy session markers are visibility hints. For build admission, require the TPM readiness record tied to the approved plan revision and role/budget grants, including when the requester is interactive. Scope QA evidence to the PR head and publication approval to the candidate digest.

Record launch intent before spawn and require worker-start compare-and-set against the request key and fencing token before work. For managed writes, reserve and journal the effect before sending it, check the current token and expected target revision, and confirm the resulting GitHub state before releasing the reservation. TPM reconciles execution effects and PM reconciles planning effects. An uncertain effect retains its reservation and escalates when the pilot reconciliation deadline expires. Protected merges use the existing authorized reviewer path and expected PR head. Out-of-band writes are detected and reported where visible.

An authorized takeover of the same work item inherits its existing scope order after prior protected effects are reconciled. Scope expansion gets a new sequence for added paths only. Parking preserves the branch. An explicit yield frees the named reservation after the prior token is fenced and in-flight effects are reconciled. Verified merge or verified withdrawal also releases the reservation.

1. **Visibility.** Register two operators on separate hosts and two eligible execution nodes using the same workspace ledger. Verify freshness labels and attribution of human and automated actions under the shared PM App.
2. **Ownership.** Race a sweep and interactive request using story and ticket aliases. Require one admitted execution attempt and one successful worker start. Exercise concurrent wakes, heartbeat loss, crashes before spawn and after spawn, and stale tokens after takeover and ledger restore. Require zero unauthorized protected effects and allow independent work to proceed concurrently.
3. **Planning and memory.** Start two overlapping drafts for one epic. Require PM to see both with source evidence, supersession to clear the active alert, unauthorized links to stay hidden, and a stale canonical promotion to fail visibly. Replay the graph from its cursor and recover the same view. PM commissions Architect work and passes the approved revision to TPM.
4. **Ordering and release.** Observe scope conflicts first. Enforce for the pilot after testing ordinary overlap, late-discovered expansion, explicit yield, and a later worktree updating to the first merge. Reprioritize an unstarted story during an approved release and verify the release revision and candidate approval gates are preserved.

Before enforcement, the pilot owner records the selected epic, heartbeat interval, lease expiry, bounded park and reconciliation deadlines, and alert owner. A parked attempt beyond its deadline is escalated and continues to respect any unresolved reservation. A declared dependency or shared generated artifact can warrant a broader reservation than file matching discovers. The pilot begins in observe mode for overlaps and retains the existing release and policy gates throughout.

## Owner sign-off

Approved by the owner on December 13, 2026, with one change to pilot scope.

- **Staged scope.** The pilot runs single-host first, on the owner's machine, with one ledger and one coordinator. This follows the panel's working resolution. Multi-host operation on the same ledger is the second stage and begins only after the first acceptance run passes. The multi-host design above stays as written and is the target of stage two. Acceptance test 1 (two operators on separate hosts) is a stage two test; in stage one it runs against separate sessions on one host.
- **Pilot epic.** Epic #5821 (Muse activation).
- **Heartbeat and lease.** Heartbeat every 60 seconds. Lease expires after 5 minutes without a heartbeat.
- **Deadlines.** A parked attempt is escalated after 24 hours. Pending effects are reconciled within 4 hours of an authorized takeover.
- **Alert owner.** The owner.
- **Mode.** Overlap detection runs in observe mode first, as the acceptance section requires.

Next steps: an implementation plan, then GOVERNS-linked stories for every task. Approval of the plan gates dispatch, not story creation.
