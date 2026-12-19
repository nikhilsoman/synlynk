# Dispatch model-fit audit: last 100 jobs (2026-12-18)

Status: Proposed, pending owner review. Source: `daemon_jobs` joined to `cost_entries` in the workspace `state.db`, newest 100 by `enqueued_at`.

> **NOTE — SUPERSEDED (Owner decision, 2026-12-19):** Any recommendation to exclude Grok from dispatch or panels is **SUPERSEDED** by the 2026-12-19 owner decision. Grok and Muse stay eligible; quota exhaustion is handled as a temporary exclusion with automatic reinstatement (see proposal P8 in `docs/strategy/2026-12-18-dispatch-routing-policy-proposal.md`). Grok's measured review record (18 of 19 done, about $0.30 each) stands as evidence.

Complexity (1-10) is a **heuristic assigned by the PM from the task text, task type and footprint**, not a measured value. 1-2 docs/records, 3-4 small or spec work, 5-6 single-module code, 7-8 cross-module or concurrency/state work. 'Done' counts only terminal `done`; `unpushed_branch` for Codex is mostly the sandbox push gap and may hide good work.

## Findings

1. **Haiku 4.5 on implementation is the biggest mismatch.** 22 implement/test jobs, 0 reached `done` (failed, unpushed, or completed without changes). Their briefs are a bare ticket title (60-130 chars) on complexity 5-8 work: release gate, CLI gaps, and ledger PR-2 to PR-7. Cost was small ($5) but the work was all redone.
2. **`claude-opus-4-6-thinking` via Agy is invalid** (4 jobs, 8-10 min each, $0, all failed). Already known (#2592); the default still leaks in when `--model` is omitted.
3. **Grok 4.7 and 4.6 are the best-fit reviewers**: 19 reviews, 18 done, about $0.30 each, 3-8 min. Strong evidence for routing complexity 2-6 reviews there.
4. **Opus 5 reviews are costly relative to value on small PRs**: 7 reviews, $13.44; one cost $4.60 and failed (continuous-eval spec). Keep for complexity 7+ code review, not docs/record review.
5. **Codex terra/luna implement jobs end `unpushed_branch` almost always** (12 of 13 unpushed, 1 failed verification). That is a push-path gap, not model quality; work exists on the branch. Do not read it as failure.
6. **Codex sol review on docs-only PRs (complexity 2)** is over-powered, and 3 of 8 hit the circuit breaker (#5349/#5352 class). Luna or Grok would do.
7. **Agy Gemini hydrogen-medium is a good value implementer for complexity 5-7**: 4 implements, 3 done, about $1-2 each, about 5 min. Agy reviews of spec and ledger PRs also fine (6 of 7 done).

## Recommended routing (to be confirmed by the DECIDE panel / capability report)

| Complexity | Review | Implement |
|---|---|---|
| 1-2 | Grok 4.6 or Codex luna | Haiku only with a full brief; else Agy |
| 3-4 | Grok 4.7, Agy medium | Agy medium |
| 5-6 | Grok 4.7 or Agy; Opus only if risk-flagged | Agy medium, Codex terra (needs push fix) |
| 7-10 | Opus 5 or Codex sol (cross-harness from implementer) | Codex sol, Agy high; never Haiku |

Rule candidates: (a) refuse Haiku for `implement` when brief < 300 chars and linked story is not a docs edit; (b) hard-fail dispatch when resolved model is `claude-opus-4-6-thinking`; (c) fix Codex unpushed-branch integration before judging Codex implement quality.

## Per-model summary

| Model | Jobs | Done | Cost |
|---|---|---|---|
| claude-haiku-4-5-20251001 | 24 | 1 | $5.43 |
| grok-4.7 | 16 | 15 | $4.89 |
| gpt-6.2-sol | 14 | 6 | $7.18 |
| gemini-4-hydrogen-medium | 11 | 9 | $7.07 |
| gpt-6.1-terra | 11 | 0 | $9.45 |
| claude-opus-5 | 9 | 5 | $13.44 |
| gpt-5.6-luna | 5 | 2 | $1.79 |
| claude-opus-4-6-thinking | 4 | 0 | $0.00 |
| grok-4.6 | 3 | 3 | $0.64 |
| gemini-4-hydrogen-high | 2 | 1 | $4.78 |
| claude-sonnet-5 | 1 | 1 | $0.39 |

## Per-job table

| Job | Model | Type | Cx | Status | Min | Cost | Description | Fit |
|---|---|---|---|---|---|---|---|---|
| 195ef260 | gemini-4-hydrogen-medium | implement | 5 | unpushed_branch | 4.9 | $0.49 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| e5d87175 | claude-opus-5 | implement | 6 | running | - | $0.00 | v4 pack story | Appropriate |
| 4a74ce2a | gemini-4-hydrogen-medium | implement | 6 | done | 5.3 | $1.93 | v4 pack story | Appropriate |
| 36f71bf6 | claude-opus-5 | review | 4 | done | 2.6 | $1.80 | spec review | Over-powered |
| 01ab10df | gemini-4-hydrogen-medium | implement | 6 | done | 5.1 | $0.00 | v4 pack story | Appropriate |
| ba8df9f0 | gpt-6.2-sol | implement | 8 | failed_verification | 17.3 | $0.04 | ledger plan PR (schema/fencing/reservations) | Appropriate |
| 421cf440 | gemini-4-hydrogen-medium | implement | 6 | done | 5.0 | $1.18 | v4 pack story | Appropriate |
| 05d01ae9 | gpt-6.2-sol | implement | 6 | failed | 5.2 | $0.04 | v4 pack story | Appropriate |
| 00ba2145 | gemini-4-hydrogen-medium | review | 6 | done | 5.8 | $0.19 | ledger code review | Appropriate |
| 8f3b5fca | gemini-4-hydrogen-medium | review | 4 | done | 6.2 | $0.54 | spec review | Appropriate |
| f0984397 | gemini-4-hydrogen-medium | review | 4 | done | 5.7 | $0.49 | spec review | Appropriate |
| 47f5825f | gemini-4-hydrogen-medium | review | 4 | done | 5.9 | $0.35 | spec review | Appropriate |
| 3e336621 | gemini-4-hydrogen-medium | review | 4 | succeeded_gh_write_failed | 6.1 | $0.49 | spec review | Appropriate |
| 23de18f9 | gemini-4-hydrogen-medium | review | 7 | done | 6.4 | $0.82 | ledger code review | Appropriate |
| 9ba70e27 | claude-opus-4-6-thinking | review | 4 | failed | 8.1 | $0.00 | spec review | Invalid model (credit pool/quota); wasted ~8-10 min each |
| f81d9a64 | claude-opus-4-6-thinking | review | 4 | failed | 9.3 | $0.00 | spec review | Invalid model (credit pool/quota); wasted ~8-10 min each |
| f8897e37 | claude-opus-4-6-thinking | review | 4 | failed | 10.5 | $0.00 | spec review | Invalid model (credit pool/quota); wasted ~8-10 min each |
| 10d1a210 | gpt-6.2-sol | implement | 8 | failed | 48.3 | $0.04 | ledger plan PR (schema/fencing/reservations) | Appropriate |
| 2db2512f | gemini-4-hydrogen-medium | review | 7 | done | 5.6 | $0.59 | ledger code review | Appropriate |
| 0d08ccdd | gpt-6.2-sol | review | 2 | done | 3.8 | $0.29 | docs/record review | Over-powered: top tier on a docs review |
| 92c48447 | gpt-6.2-sol | review | 2 | done | 22.6 | $0.25 | docs/record review | Over-powered: top tier on a docs review |
| c27fde34 | gpt-6.2-sol | implement | 8 | done | 38.8 | $0.00 | ledger plan PR (schema/fencing/reservations) | Appropriate |
| ca5b860b | gpt-6.2-sol | review | 2 | done | 1.0 | $0.00 | docs/record review | Over-powered: top tier on a docs review |
| cb58d12f | gpt-6.2-sol | review | 2 | circuit_breaker_tripped | 9.6 | $0.49 | docs/record review | Over-powered: top tier on a docs review |
| f6132fdb | gemini-4-hydrogen-high | review | 6 | done | 11.1 | $2.73 | ledger code review | Appropriate |
| ea53f9c0 | grok-4.7 | review | 6 | done | 8.3 | $0.29 | ledger code review | Appropriate |
| d2b08989 | gpt-6.1-terra | implement | 5 | unpushed_branch | 9.2 | $0.55 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| c63f8269 | grok-4.7 | review | 7 | done | 3.0 | $0.31 | ledger code review | Appropriate |
| 078869c5 | gpt-6.1-terra | implement | 5 | unpushed_branch | 3.3 | $0.33 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 9b58ffc6 | grok-4.7 | review | 7 | done | 2.5 | $0.22 | ledger code review | Appropriate |
| bffe5cf3 | gpt-6.2-sol | review | 7 | circuit_breaker_tripped | 2.8 | $0.21 | ledger code review | Right tier; breaker killed it (infra, not model) |
| 0f421145 | claude-haiku-4-5-20251001 | review | 6 | done | 6.7 | $0.03 | ledger code review | OK |
| f0f71ee7 | gpt-5.6-luna | review | 2 | done | 4.7 | $0.22 | docs/record review | Appropriate |
| 1b4d049c | gpt-6.1-terra | implement | 5 | unpushed_branch | 34.9 | $4.27 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 257809a3 | gpt-5.6-luna | review | 2 | circuit_breaker_tripped | 10.6 | $0.48 | docs/record review | Right tier; breaker killed it (infra, not model) |
| c74deb20 | claude-opus-5 | review | 7 | done | 17.4 | $2.63 | ledger code review | Appropriate |
| 4a12b405 | gpt-5.6-luna | review | 2 | done | 4.0 | $0.26 | docs/record review | Appropriate |
| 206f4880 | gpt-6.2-sol | implement | 8 | unpushed_branch | 12.8 | $3.14 | ledger plan PR (schema/fencing/reservations) | Right tier; branch unpushed (sandbox push gap, not model quality) |
| ba599cce | claude-opus-5 | review | 7 | done | 15.7 | $2.14 | ledger code review | Appropriate |
| 10b586db | claude-opus-5 | review | 7 | succeeded_gh_write_failed | 2.6 | $0.29 | ledger code review | Appropriate |
| f84d463d | claude-haiku-4-5-20251001 | implement | 8 | completed_without_changes | 5.9 | $0.01 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| d13891e2 | claude-haiku-4-5-20251001 | implement | 8 | unpushed_branch | 19.0 | $0.01 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| 5e921f37 | claude-haiku-4-5-20251001 | implement | 8 | unpushed_branch | 19.2 | $0.81 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| f09dbd8a | claude-haiku-4-5-20251001 | implement | 8 | completed_without_changes | 19.4 | $0.01 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| abe6ab36 | claude-haiku-4-5-20251001 | implement | 8 | unpushed_branch | 19.5 | $0.01 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| b2bb8f81 | claude-haiku-4-5-20251001 | implement | 8 | completed_without_changes | 6.8 | $0.77 | ledger PR from plan title only | Under-powered: title-only brief, tier-1 model on complexity 8 |
| f92eed6b | gpt-6.2-sol | implement | 8 | unpushed_branch | 19.3 | $2.24 | ledger plan PR (schema/fencing/reservations) | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 983a14f2 | claude-sonnet-5 | review | 6 | done | 1.6 | $0.39 | release-path code review | Appropriate |
| 2164e770 | gpt-6.1-terra | implement | 6 | unpushed_branch | 3.5 | $0.42 | release publish bugs | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 46139846 | grok-4.7 | review | 6 | done | 11.7 | $0.37 | release-path code review | Appropriate |
| 4458ee27 | grok-4.7 | review | 2 | timed_out | 8.2 | $1.08 | docs/record review | Appropriate |
| 025ece39 | grok-4.7 | review | 2 | done | 0.9 | $0.00 | docs/record review | Appropriate |
| 101a7f1a | claude-haiku-4-5-20251001 | implement | 5 | completed_without_changes | 18.2 | $0.01 | proposal draft from ticket title | Under-powered: title-only brief, tier-1 model on complexity 5 |
| fda82047 | claude-opus-5 | review | 6 | done | 5.9 | $1.70 | release-path code review | Appropriate |
| b572f134 | grok-4.7 | review | 2 | done | 11.5 | $0.26 | docs/record review | Appropriate |
| ed1eec41 | gpt-6.2-sol | review | 2 | circuit_breaker_tripped | 3.2 | $0.16 | docs/record review | Over-powered: top tier on a docs review |
| 544b9e45 | gpt-6.1-terra | implement | 5 | unpushed_branch | 7.4 | $0.52 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| eadcda32 | claude-opus-4-6-thinking | review | 5 | failed | 4.3 | $0.00 | code review | Invalid model (credit pool/quota); wasted ~8-10 min each |
| c10f6ba1 | gpt-6.2-sol | review | 2 | done | 2.7 | $0.28 | docs/record review | Over-powered: top tier on a docs review |
| 2c25dd30 | gpt-6.1-terra | implement | 6 | unpushed_branch | 4.0 | $0.83 | release publish bugs | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 95602773 | grok-4.7 | review | 5 | done | 5.9 | $0.23 | code re-review | Appropriate |
| 98530180 | claude-haiku-4-5-20251001 | implement | 2 | failed | 7.0 | $0.22 | docs edit from ticket title | OK tier, but still failed/unverified |
| a2dbfbcf | claude-haiku-4-5-20251001 | implement | 6 | failed | 10.1 | $0.17 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| 5d7a70d7 | gpt-6.2-sol | review | 2 | done | 1.8 | $0.00 | docs/record review | Over-powered: top tier on a docs review |
| 033f2518 | claude-haiku-4-5-20251001 | implement | 6 | failed | 9.7 | $0.20 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| 9108eaa3 | claude-haiku-4-5-20251001 | implement | 6 | failed | 13.9 | $0.00 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| 7fe01255 | claude-haiku-4-5-20251001 | - | 5 | timed_out | 11.5 | $0.01 | implementation | Under-powered: title-only brief, tier-1 model on complexity 5 |
| 52d0c58d | claude-haiku-4-5-20251001 | implement | 6 | failed | 12.2 | $0.34 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| 8640a233 | claude-opus-5 | review | 2 | done | 12.4 | $0.28 | docs/record review | Over-powered: top tier on a docs review |
| fbdc4582 | claude-opus-5 | pm | 4 | failed | 0.5 | $0.00 | pm | Appropriate |
| 949a1ccf | claude-haiku-4-5-20251001 | implement | 5 | failed | 12.6 | $0.00 | proposal draft from ticket title | Under-powered: title-only brief, tier-1 model on complexity 5 |
| 3a5b20e8 | claude-haiku-4-5-20251001 | implement | 6 | unpushed_branch | 12.7 | $0.59 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| dc2269f8 | claude-haiku-4-5-20251001 | implement | 6 | completed_without_changes | 12.8 | $0.58 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| efa4cf8f | claude-haiku-4-5-20251001 | implement | 6 | unpushed_branch | 17.8 | $0.00 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| ff72b2b1 | claude-haiku-4-5-20251001 | test | 6 | failed | 15.1 | $0.00 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| b31901ab | claude-haiku-4-5-20251001 | test | 6 | failed | 3.5 | $0.00 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| d51bd2ec | claude-haiku-4-5-20251001 | implement | 6 | failed | 1.3 | $0.00 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| b923116b | claude-haiku-4-5-20251001 | test | 3 | failed | 1.7 | $0.00 | flaky test from ticket title | OK tier, but still failed/unverified |
| ecd7e70f | claude-haiku-4-5-20251001 | implement | 6 | failed | 13.6 | $0.81 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| abb9383c | claude-haiku-4-5-20251001 | implement | 6 | failed | 24.0 | $0.85 | bug/CLI/release-gate fix from ticket title | Under-powered: title-only brief, tier-1 model on complexity 6 |
| ab105d22 | claude-opus-5 | review | 6 | failed | 13.8 | $4.60 | eval framework review | Appropriate |
| a0fab0ab | grok-4.7 | review | 5 | done | 8.3 | $0.39 | code re-review | Appropriate |
| 1bf23101 | gpt-6.1-terra | implement | 6 | failed_verification | 22.9 | $1.08 | release publish bugs | Appropriate |
| 3fff5ff5 | grok-4.7 | review | 5 | done | 7.2 | $0.43 | code re-review | Appropriate |
| 6acc1693 | gpt-5.6-luna | implement | 5 | unpushed_branch | 1.7 | $0.33 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 9f7deec9 | grok-4.6 | review | 5 | done | 1.6 | $0.24 | code review | Appropriate |
| f861877c | grok-4.7 | review | 5 | done | 5.6 | $0.26 | code review | Appropriate |
| 3e334f0c | grok-4.6 | review | 5 | done | 6.1 | $0.21 | code re-review | Appropriate |
| cfec41c1 | grok-4.6 | review | 5 | done | 6.1 | $0.19 | code re-review | Appropriate |
| d553f990 | gpt-6.1-terra | implement | 5 | unpushed_branch | 5.5 | $0.38 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 8cdb9896 | grok-4.7 | review | 5 | done | 3.2 | $0.30 | code review | Appropriate |
| c5667d92 | gpt-6.1-terra | implement | 5 | unpushed_branch | 2.5 | $0.44 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 66860338 | gpt-6.1-terra | implement | 5 | unpushed_branch | 2.8 | $0.30 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| d6a26ea8 | gpt-6.1-terra | implement | 5 | unpushed_branch | 3.3 | $0.33 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| 89d874a7 | grok-4.7 | review | 5 | done | 6.4 | $0.38 | code review | Appropriate |
| 00f24e8f | grok-4.7 | review | 5 | done | 1.6 | $0.00 | code review | Appropriate |
| 8c6c380b | grok-4.7 | review | 5 | done | 1.8 | $0.00 | code review | Appropriate |
| 7a8aeddf | gpt-5.6-luna | implement | 5 | unpushed_branch | 7.0 | $0.50 | fix review findings on PR | Right tier; branch unpushed (sandbox push gap, not model quality) |
| dcb76df5 | grok-4.7 | review | 5 | done | 3.5 | $0.37 | code review | Appropriate |
| d50ac3d1 | gemini-4-hydrogen-high | implement | 7 | unpushed_branch | 9.1 | $2.05 | independent expert evaluation | Right tier; branch unpushed (sandbox push gap, not model quality) |
