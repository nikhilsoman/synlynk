## 2026-12-13 - Dispatch flow-control configuration location

The `flow_control` settings currently live in `.synlynk/workspace.json`. The
spec names `.synlynk/config.json`. The location is **UNRESOLVED** and awaiting
Nikhil's acknowledgement.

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
