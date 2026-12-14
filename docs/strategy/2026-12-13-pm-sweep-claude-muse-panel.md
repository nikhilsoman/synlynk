# Synthesis: PM sweep and shared work coordination (d86be84c)

Both reviewers (claude and muse) independently reached **amend**. Neither recommended reject, and neither recommended approve as written. Both agree the architecture is sound: one admission ledger, headless dispatch for tracked work, and release gates left intact. They also agree the draft is not buildable yet, because authority, ownership and stale-writer handling are under-specified. I synthesized from the supplied texts and did not check them against the code.

## Ranked must-fix issues

**Before approval**

1. **Atomic ownership.**
   - Identity and alias resolution (ticket, story, GitHub issue) must run inside the claim transaction. Resolving first leaves a race between aliases.
   - The pilot must be explicitly single-ledger and single-host, so the cross-host "open" item can't contradict the "sole writer" claim.
   - Admission, launch and worker-start need an exactly-once chain. That means a stable request key, a persisted launch receipt, and a worker-start compare-and-set on the fencing token.
   - Fencing tokens must stay monotonic across a ledger restore. Claude raised this and muse did not.

2. **Stale workers and external writes.**
   - Fencing is currently verified on renew, dispatch, completion, handoff and protected publication. Branch pushes, issue comments, labels and similar writes sit outside that path.
   - The design needs one stated rule: every external write goes through a fenced writer, or it is explicitly outside the guarantee and recorded as compensable.
   - It needs a defined "uncertain effect, pending reconciliation" state, with a named resolver and a time bound.
   - It needs a single expiry policy across callers, and takeover that revokes the old token before the replacement starts.

3. **Authority matrix.**
   - The draft describes PM, Architect, TPM and Maintainer in prose only. It needs an explicit table covering:
     - who may reorder versus revise scope, budget or milestone;
     - who grants a yield or a takeover;
     - whether PM reprioritization can touch work already listed in an approved release revision.
   - The "proposed defaults" paragraph should become binding policy rather than a proposal.

**Pilot-entry conditions**

4. **Overlap ordering.**
   - Add a bounded wait or TTL for parked attempts, so late expansion and cycles can't deadlock or starve.
   - Say plainly that only an explicit handoff can displace a held reservation, and that a priority change cannot.
   - Acknowledge that path reservations miss semantic overlap such as shared schemas or generated files.

5. **Release gates.**
   - Name the execution-envelope fields (dependency graph, budget, permitted actions, candidate lineage) and test that reprioritization leaves them unchanged.
   - Replace the vague "authorized change updates the current envelope" with a concrete path.

6. **Pilot tests and thresholds.**
   - Keep the four stages in the draft and add these tests:
     - a crash between admission and spawn;
     - two sweeps waking at the same time;
     - a fencing-token rollback after a ledger restore;
     - a negative test showing that an unmanaged git path is detected.
   - Set numeric pass/fail criteria, and fix the heartbeat and expiry values before the pilot starts.

## Preserved disagreements

- **Cross-host scope.**
  - Claude would accept a single-host pilot with auditing, as long as the acceptance criteria state that limit.
  - Claude also noted a stricter reviewer might reject until cross-host and unmanaged-git enforcement are specified.
  - Muse reported one view wanting a single cross-host endpoint from the start.
  - These aren't reconciled. The single-host pilot is the working resolution, and the owner should confirm it.
- **PM reordering.** One view treats PM reorder of unstarted work within a goal as low risk. Another wants a TPM check. This stays open and feeds into the authority matrix.

## Decision:

**Amend; do not approve and do not reject.** Revise the design before owner sign-off to fix items 1 to 3. That means in-transaction alias resolution, a single-host single-ledger pilot scope stated in the acceptance criteria, an exactly-once admission-to-launch chain with monotonic fencing, a fenced-writer rule for external writes with a defined reconciliation state, and a binding authority matrix. Treat items 4 to 6 as conditions to enter the pilot: ordering bounds, named envelope fields, the extra pilot tests, and numeric thresholds. Record the two disagreements as open owner questions. This panel is advisory, so implementation stays blocked until the owner approves the amended spec.

Panel convened on December 13, 2026. This is the advisory output from `synlynk decide --panel claude,muse` for the original design at `d86be84c`.
