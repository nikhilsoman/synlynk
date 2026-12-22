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

## 2026-12-13 — Muse instruction delivery settled (Claude)

Canary tests on Muse Code settled the open item in the native-skill addendum: Muse loads `AGENTS.md`, never `MUSE.md`; scans `.agents/skills`, `.claude/skills` and `.codex/skills`; and loads project rules and skills only in a trusted workspace (verified: untrusted answered "unknown", trusted returned the rule). Dispatch passes `--workspace` but not `--trust-workspace`, so dispatched Muse jobs likely ignore project instructions today. Decision: per-harness section scheme in the generated `AGENTS.md`, retire `MUSE.md`, add the trust flag. Spec amended (addendum Amendment 2, section 6.0.1); the surface design's claim that Muse gets no skill directory is corrected. Code follow-up is a dispatched story. Muse trimmed out of the Herdr PR #5880.
