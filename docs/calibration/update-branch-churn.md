# Update-Branch Churn: Small Sequential PRs to Main

Problem: N small independent PRs merging to main in sequence each invalidate
the next branch tip, forcing `update-branch` + full CI + re-review each time.
Cost grows ~O(N^2) in CI minutes and reviewer attention.

## Options

1. **GitHub merge queue (recommended default).** Queue batches compatible PRs,
   rebases/speculatively builds them against the projected tip, merges green
   groups. No manual `update-branch` cycles; CI runs once per grouped tip.
   Cost: requires branch protection + required checks tuned for queue; queue
   stalls if one PR is flaky.
2. **Epic roll-up PRs.** Batch related small PRs into one train/roll-up branch
   merged as a unit (or stacked then squash-merged together). One CI signal,
   one review for the batch. Cost: loses per-PR bisectability unless roll-up
   preserves individual commits; needs a batching owner/cadence.
3. **Tolerant behind-policy + auto-update.** Allow `BEHIND` merges when the diff
   with main is trivial (docs-only, disjoint paths), with auto `update-branch`
   only on conflict or on touching shared files. Fewer forced updates.
   Cost: weakens the "tested tip" guarantee; needs path-based guardrails.
4. **Smaller CI / layered checks.** Fast path checks (lint, unit) gate queue
   entry; slow e2e runs only on the queued tip or nightly. Reduces per-update
   cost even when updates still happen. Cost: slower signal for deep breakage.
5. **Off-peak batch windows.** Land small PRs in scheduled windows with an
   on-call merger doing one update pass per PR in order. Simple, no config.
   Cost: serializes throughput; timezone/latency sensitive.

## Recommendation

Enable merge queue for main as the primary mechanism (option 1), with epic
roll-ups (option 2) as the social convention for clusters of related small
PRs, and layered CI (option 4) to keep queue cycle time low. Keep the
existing max-2 `update-branch` retry cap as the fallback for PRs that cannot
enter the queue, and record queue-stall causes so flaky checks get fixed
rather than bypassed.

## Risks

- Queue head-of-line blocking: one red/flaky PR stalls the batch; mitigate
  with min-batch sizes, auto-dequeue, and flaky-test quarantine.
- False confidence from grouped tips: a green batch can hide which PR broke
  main; mitigate by keeping batches small and preserving per-PR commit
  identity for bisection.
- Roll-up review fatigue: large batches get rubber-stamped; mitigate with
  size caps and per-change checklists.
- Policy drift: tolerant behind-rules (option 3) erode reproducibility if
  expanded beyond disjoint/docs-only paths; keep it narrow or skip it.
