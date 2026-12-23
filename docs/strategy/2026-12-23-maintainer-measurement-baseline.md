# MAINTAINER measurement baseline (frozen 2026-12-23)

Source: canonical `~/.synlynk/workspaces/synlynk/state.db` (not the #1831 shards). Decision: gh:#6117 D1=A, D2=A (parent #6104). Frozen snapshot; no new schema.

## 1. Quality proxy: `pr_review_cycles` (capability_ratings, n = rows with a value)

| Harness | Role | n | Median cycles |
|---|---|---|---|
| agy | dev | 156 | 0 |
| claude | dev | 294 | 0 |
| codex | dev | 351 | 0 |
| grok | dev | 204 | 0 |
| muse | dev | 24 | 0 |

**Finding:** the median is 0 for every harness, so it cannot rank harnesses. The metric is not discriminating. Use the mean, the share of PRs with 1 or more cycles, or `dispatch_rework` instead. The MAINTAINER spec should pick one.

## 2. Token economics: median `total_cost_usd` per job (cost_entries, jobs with a job_id, n >= 5)

| Harness | Role | n | Median USD |
|---|---|---|---|
| claude | dev | 556 | 0.21 |
| claude | qa | 315 | 0.28 |
| codex | dev | 1513 | 0.36 |
| codex | qa | 392 | 0.24 |
| agy | dev | 278 | 0.40 |
| agy | qa | 219 | 0.55 |
| grok | dev | 250 | 0.51 |
| grok | qa | 139 | 0.38 |
| muse | dev | 45 | 1.44 |

Caveats: rows with an empty or `?` role (codex `?` 550 at 1.49, agy `?` 148 at 0.91) are unattributed and skew results. Muse cost is mispriced history (see #5848). Cost is not split by task type here; `synlynk capability report` gives harness by task-type counts (implement n: codex 537, claude 158, grok 126, agy 99, muse 8; review n: claude 8, agy 4, codex 3). No review cell clears the 5-sample floor except claude, so the report proposes no routing change.

## 3. Instruction load at session start

| File | Bytes | Approx tokens (bytes/4) |
|---|---|---|
| CLAUDE.md | 37,197 | ~9,300 |
| AI_INSTRUCTIONS.md | 25,250 | ~6,300 |
| GEMINI.md | 11,279 | ~2,800 |
| AGENTS.md | 10,813 | ~2,700 |

A Claude session loads CLAUDE.md plus AI_INSTRUCTIONS.md, about 15,600 tokens before any work. This is the "before" figure for the Native Skill comparison (gh:#5371).

## 4. Candidate flaky or weak instruction checks (D2=A, for owner confirmation)

Existing coverage: `tests/test_instructions.py`, `tests/test_instruction_reach.py`, `tests/test_synlynk_skills.py`. Candidates drawn from recurring failures in memory and tickets:

1. Dispatch worktree is sparse and omits `docs/`, so generated files (INDEX.md, commands.md) come out incomplete (#6100).
2. Dispatch worktree `.claude/settings.json` in a legacy schema blocks all writes for Claude jobs (job-ab105d22).
3. Review brief names a second PR number, so the reviewer harness is excluded wrongly.
4. Brief states the wrong reviewer harness ("you (Grok)") while the job runs on the implementer's harness (PR #2220).
5. Agy auto-selects a non-Gemini model despite the Gemini-only rule (#6109, #2541).

Owner: confirm, drop or reorder. Next step after confirmation: short MAINTAINER spec (proposal), then plan, then dispatch.
