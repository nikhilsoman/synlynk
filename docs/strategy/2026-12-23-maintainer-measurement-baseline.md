# MAINTAINER measurement baseline (frozen 2026-12-23)

Source: canonical `~/.synlynk/workspaces/synlynk/state.db` (not the #1831 shards), opened read-only. Snapshot cutoff: newest `capability_ratings.ts` = `2026-12-23 04:19:29`; `cost_entries` held 6,793 rows. Decision: gh:#6117 D1=A, D2=A (parent #6104). Frozen snapshot; no new schema. Both queries carry an explicit cutoff predicate (`capability_ratings.ts`, `cost_entries.recorded_at`), so a later re-run selects the same population.

## 1. Quality proxy: `pr_review_cycles` (capability_ratings)

SQL: `select agent, pr_review_cycles from capability_ratings where pr_review_cycles is not null and ts <= '2026-12-23 04:19:29'` (1,049 rows). Exclusions: none. The column defaults to 0, so a zero can mean "no review cycle recorded". Only 84 of the 1,049 rows have a `pr_number`.

| Harness | n | Median cycles | Share of rating rows with cycles > 0 |
|---|---|---|---|
| agy | 159 | 0 | 0.0% |
| claude | 295 | 0 | 0.7% |
| codex | 357 | 0 | 0.0% |
| grok | 205 | 0 | 0.0% |
| muse | 24 | 0 | 0.0% |
| unknown | 6 | 0 | 0.0% |
| local | 2 | 0 | 0.0% |
| gemini | 1 | 0 | 0.0% |

**Finding:** the median is 0 for every harness, so it cannot rank them. The share is a share of rating rows, not of PRs: a per-PR share needs a PR-linked, deduplicated denominator, and only 84 rows are PR-linked. The MAINTAINER spec should pick a metric with a real denominator (for example `dispatch_rework` or PR-linked cycles).

## 2. Token economics: median `total_cost_usd` per cost row

SQL, no other filter:

```sql
select coalesce(harness, agent), coalesce(nullif(agent_role, ''), '(none)'), total_cost_usd
from cost_entries
where job_id is not null and job_id != '' and total_cost_usd is not null
  and recorded_at <= '2026-12-23 04:19:29';  -- 5,493 rows; cost_entries had 6,793 rows at this cutoff
```

Groups below are those with n >= 5. Zero-cost rows are included (an earlier draft excluded them and overstated the medians). Rows with no role are shown as `(none)`; they are not attributable to a task type.

| Harness | Role | n | Median USD |
|---|---|---|---|
| agy | (none) | 189 | 0.667 |
| agy | architect | 24 | 0.204 |
| agy | dev | 307 | 0.345 |
| agy | pm | 15 | 0.052 |
| agy | qa | 252 | 0.480 |
| claude | (none) | 104 | 0.166 |
| claude | architect | 53 | 0.448 |
| claude | dev | 863 | 0.045 |
| claude | pm | 37 | 0.045 |
| claude | qa | 340 | 0.265 |
| codex | (none) | 590 | 1.442 |
| codex | architect | 68 | 0.191 |
| codex | dev | 1514 | 0.363 |
| codex | pm | 88 | 0.268 |
| codex | qa | 393 | 0.238 |
| grok | (none) | 153 | 0.191 |
| grok | architect | 14 | 0.412 |
| grok | dev | 250 | 0.508 |
| grok | pm | 19 | 0.693 |
| grok | qa | 140 | 0.377 |
| local | (none) | 14 | 0.000 |
| local | dev | 6 | 0.000 |
| muse | dev | 45 | 1.436 |

Caveats: claude dev is low because many Claude rows carry zero or near-zero cost (native sessions and cost-capture gaps), so it is not directly comparable to the other harnesses. Muse history was mispriced (see #5848). Role is not task type. `synlynk capability report` gives harness by task-type counts (implement n: codex 537, claude 158, grok 126, agy 99, muse 8; review n: claude 8, agy 4, codex 3). No review cell other than claude clears the 5-sample floor, so the report proposes no routing change.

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
