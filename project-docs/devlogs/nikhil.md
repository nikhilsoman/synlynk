## 2026-12-13 - Dispatch flow-control configuration location

The `flow_control` settings currently live in `.synlynk/workspace.json`. The
spec names `.synlynk/config.json`. **RESOLVED 2026-12-13:** Nikhil confirmed
`.synlynk/workspace.json`; the spec now carries an amendment note.

## 2026-12-13 - Review fallback (PR-B of #5843)

Nikhil confirmed that the review settings stay in `.synlynk/workspace.json`
and are read through `flow_control.setting()`. Review attempts now capture the
PR head at dispatch and verify the review's author, commit, and submission
window after terminal settlement. Observe mode records the outcome and the
next eligible harness. Enforce mode can retry the current head or escalate
and record a configurable sweep exclusion.

## 2026-12-13 - Review fallback follow-up

Recorded observe-mode attempts at launch, isolated GitHub reads in tests, and
handled missing review authors and database paths without suppressing retries.

## 2026-12-13 - Dispatch PR WIP limit (PR-C of #5843)

Added a paginated role App PR count with a shared state.db cache. Dispatch
preflight records would-refuse events by default and blocks implementation
at the configured hard limit in enforce mode. Operators can bypass the
limit with an audited `--override-wip` reason. Nikhil confirmed settings
stay in `.synlynk/workspace.json`, read through `flow_control.setting()`.
Soft-limit deferral and queue priority are follow-up sweep and wake work.

## 2026-12-13 - Stale PR sweep (PR-D of #5843)

`synlynk pr stale` classifies idle PRs from their commits, reviews, and
comments. Observe mode records the proposed action and can post a notice.
`--dry-run` records the same evidence without GitHub writes. Enforcement
uses the PM App, resets the notice countdown after renewed activity, and
keeps the branch on close. As Nikhil confirmed, stale settings remain in
`.synlynk/workspace.json` and are read through `flow_control.setting()`.
The out-of-repository sweep migration remains follow-up work.
