# PM sweep and shared work coordination

December 13, 2026. Draft for owner approval.

Claude and Muse recommended amendments before owner sign-off. This draft remains the version they reviewed. [Panel synthesis](../../strategy/2026-12-13-pm-sweep-claude-muse-panel.md)

## Intent and code baseline

Allow concurrent interactive planning and work initiation with one authority for tracked execution. Extend the current PM and TPM flows through a shared coordinator, preserving release approval boundaries. [Strategy](../../strategy/2026-12-13-pm-sweep-and-multi-harness-work.md)

`pm sweep` currently handles research and proposals. `pm wake` handles backlog priority and reports items awaiting Architect input. TPM dispatches ready stories under role policy. Extend these entry points and the Maintainer action registry. The earlier review reproduced two same-story claims using the current read-then-insert lease implementation. Dispatch and interactive claim paths also disagree on whether the dead PID of a one-shot claim process invalidates its lease. A checkout-local active-session pointer can be overwritten by another session. These are pilot blockers for unattended pickup. [PM](../../../synlynk/pm_agent.py) · [TPM](../../../synlynk/tpm_sweep.py) · [Claims](../../../synlynk/jobs.py) · [Session markers](../../../synlynk/session.py)

## Planning and release handoff

| Stage | Authority and recorded result |
|---|---|
| Intake | PM or an interactive operator submits intent. PM resolves existing objective, goal and epic links, deduplicates requests and records a rationale for priority. |
| Design | PM commissions an Architect task through headless dispatch with an exclusive planning claim for the item. The Architect proposes dependencies, policy implications, expected write scopes and verification. The spec is committed for owner sign-off under the current repo gate. |
| Plan | Architect prepares the implementation plan after spec approval. PM maintains its canonical reference. TPM links ready stories to the approved plan, and the plan is committed before implementation dispatch. |
| Execute | TPM, authorized operators and other role-based callers submit to the same admission path. Execution work uses headless dispatch and isolated worktrees. Independent QA uses the distinct review assignment under existing merge policy. |
| Release | TPM assembles candidate scope and evidence. Maintainer handles authorized operational actions. QA qualifies the exact candidate. Human work authorization and exact-candidate publication approval follow their existing separate gates. |

Use a stable release proposal ID and approved revision to bind the dependency graph, budget, permitted actions, and candidate lineage. Existing approved work continues while PM reprioritizes unstarted work. Amendments that change the approved execution envelope require its approval path. Record release inclusion and publication separately from the goal criterion and completion evidence. [December 12 operating sequence](../../strategy/2026-12-12-autonomy-release-operating-proposal.md) · [Release track authority](2026-12-04-release-tracks-candidate-selection-design.md)

## Coordinator contract

- **Session visibility.** Register session ID, harness, host, workspace, branch/worktree, role, heartbeat and optional pane reference. Show freshness and owned work in CLI and Vizor. External sessions without registration appear only when independently discovered and are marked unverified. A session can observe multiple items and own only explicitly acquired claims. Use session identity across checkouts and dispatches. Tie renewals to the actual session lifecycle.
- **Canonical identity.** Resolve product/repository and local and GitHub aliases to a canonical work item before claiming. Keep goal and epic ownership distinct from child story delegation. A ticket and corresponding story resolve to the same execution item. Ambiguous mapping blocks autonomous admission. Independent review claims carry separate role and head revision.
- **Atomic admission.** Use the canonical workspace ledger as the sole writer authority for a workspace, including across hosts if supported through a single coordinator endpoint. Acquire or enqueue under a write transaction and enforce one active owner per item and purpose. Bind attempts to a monotonic fencing token. Verify it on renew, dispatch, completion, handoff and protected publication. Use a stable request key for retries and reconcile a persisted launch receipt before relaunching. If the ledger is unavailable, tracked admission waits. Lease expiry uses one policy across callers, and takeover revokes the old token before a replacement starts. Keep the previous branch recoverable.
- **Ordered writes.** Reserve normalized repository-relative paths or bounded directory scopes for admitted work, and target keys for external actions such as release publication. Assign sequence in the ledger at reservation acceptance. Earlier overlapping reservations take precedence. Non-overlapping work can proceed concurrently. Compare staged and actual PR paths against reservations before publish and merge. When new paths overlap, keep the branch and place the scope expansion in order, then refresh the base and rerun checks before merging. If expansion creates a cycle, park the later conflicting attempt and let the earlier one finish under a recorded handoff. A reservation ends at verified disposition or an authorized yield, rather than on worker exit alone.
- **Enforcement surfaces.** Put the gate in the shared headless dispatch entry point used by interactive launch, TPM and Maintainer. Put the final path/head check on the protected PR merge path. Unmanaged or privileged Git operations remain auditable gaps wherever repository protection does not enforce the gate. Keep the existing pipeline worktree lifecycle, WIP, stale-PR and independent-review rules. [Pipeline flow control](2026-12-11-pipeline-flow-control-design.md)

## Pilot and acceptance

Use existing canonical story and GitHub references as inputs to ledger-backed identity resolution. PM and TPM reconcile conflicts before admission. During pilot cutover, drain legacy work for the selected epic before protecting its queue. Legacy session markers are visibility hints. For build admission, require the TPM readiness record tied to the approved plan revision and role/budget grants, including when the requester is interactive. Scope QA evidence to the PR head and publication approval to the candidate digest.

Record launch intent before spawn and require worker-start compare-and-set against the request key and fencing token before work. Uncertain external effects remain pending reconciliation while their reservation is held. Serialize protected merge through the authorized reviewer path, hold the reservation through confirmation, and match the expected PR head. GitHub operations outside this path remain outside the enforcement guarantee.

An authorized takeover of the same work item inherits its existing scope order after prior protected effects are reconciled. Scope expansion gets a new sequence for added paths only. Parking preserves the branch. An explicit yield frees the named reservation after the prior token is fenced and in-flight effects are reconciled. Verified merge or verified withdrawal also releases the reservation.

1. **Visibility.** Inventory sessions and ownership with recorded-versus-live labels. Exercise two interactive harnesses and one sweep across distinct worktrees on the same ledger.
2. **Ownership.** Exercise competing claims against the same story and its ticket alias, repeated sweep wakes, registration heartbeat loss, restart between admission and launch, and a stale worker attempting completion after takeover. Verify that only one owner can publish tracked effects. Allow two unrelated child stories to proceed concurrently.
3. **Planning.** Run PM in proposal mode on one existing epic. Have it commission Architect work, consume the approved revision, and hand off ready stories to TPM. Confirm that an interactive request for the same planning item attaches to the existing claim.
4. **Ordering and release.** Observe scope conflicts first. Enforce for the pilot after testing ordinary overlap, late-discovered expansion, explicit yield, and a later worktree updating to the first merge. Reprioritize an unstarted story during an approved release and verify the release revision and candidate approval gates are preserved.

The proposed defaults are PM autonomy to reorder unstarted work within an approved goal, explicit authorization to revise committed scope, budget or milestone, and one canonical ledger for the pilot. Pilot epic, heartbeat and expiry thresholds, cross-host expansion, and rollout gates remain open for design approval. Implementation and rollout planning follow approval.
