<!-- generated - source of truth is state.db -->
---
decision_id: dec-e55e8857
topic: "Should the continuous eval framework (docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md) ship Phase 1 as read-only trace+graders+promotion report, with promotion remaining a human act?"
date: 2026-12-16
panel: [codex, claude]
status: approved
---

## Topic
Should the continuous eval framework (docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md) ship Phase 1 as read-only trace+graders+promotion report, with promotion remaining a human act?

## Panel Inputs

### codex
[model=default; version=codex-cli 0.174.0]

Phase 1 would answer two immediate questions from the same production traces: where stories lose time, and whether gates or sweeps have earned more authority. The December 16 design cites a retrospective in which weekly merges rose from 65 to 82 while median open-to-merge time grew from 18 minutes to five hours. Per-stage dwell and loop counts can show whether the delay sits in queues, review, CI, or retries. Pairing speed with escapes and cost with rework helps reviewers see whether an apparent gain came at a cost elsewhere. [Phase 1 design](/Users/nikhilsoman/dev/synlynk/worktrees/docs+continuous-eval/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:39)

The promotion report needs to make uncertainty visible. The design found only five flow-control events and only two nonzero `pr_review_cycles` values across 5,604 capability ratings. Even at the proposed floor of 20 gate verdicts, one escape is 5% if all 20 are eligible and have completed the 14-day follow-up. Reports should show the numerator, eligible denominator, and follow-up coverage, and return `hold` when evidence is sparse or immature. Nearby policy or deployment changes can guide investigation, but timing alone cannot establish causation. [Graders and thresholds](/Users/nikhilsoman/dev/synlynk/worktrees/docs+continuous-eval/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:68)

The main cost of human promotion is decision latency. An auditable report reduces that cost by giving the owner the thresholds, sample sizes, and caveats in one place. Before shipping, I would verify that collection reproduces the retrospective within a stated tolerance, that insufficient evidence yields `hold`, and that eval writes are confined to evaluation records. [Tests and acceptance criteria](/Users/nikhilsoman/dev/synlynk/worktrees/docs+continuous-eval/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:126)

**My vote is yes. Ship Phase 1 as a read-only trace, deterministic graders, and an advisory promotion report. Keep promotion an explicit human act.** A well-supported `hold` is a valid launch result.

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Position: Yes, ship Phase 1 as read-only trace, graders and a promotion report, with promotion staying a human act.** I haven't re-read the spec for this answer, so the reasoning below rests on the repo's own stated policies.

**Why this scoping is right**

1. **The graders aren't calibrated yet.** The Empirical Capability Assessment Policy requires at least 5 merged-job samples before a comparison can influence routing. Phase 1 is how those samples and grader verdicts get produced. Letting an uncalibrated grader gate promotion would be circular. It would use unvalidated evidence to change the routing that generates the next round of evidence.

2. **Read-only is cheap to reverse.** A report that nobody acts on automatically can be wrong at no cost beyond a bad read. An auto-promotion that is wrong rewrites `task_allocation`, and that shifts cost and quality in ways that are hard to attribute afterward.

3. **It fits the existing invariants.** Past decisions (`feedback_invariants_always_hold`, the Hardened PR Review Policy) favor structural gates with no convenience exceptions. Human promotion keeps an accountable approver. Auto-promotion would also run into the solo-harness cross-review gap (gh:#5355), because the grader and the promoted harness could share a model.

4. **The data foundation is still unsettled.** Aggregate queries over `capability_ratings` and `cost_entries` depend on the `state.db` consolidation (#1926). Cost capture also has known gaps (LIVE-35, zero-row jobs). Phase 1 should surface those gaps rather than act on partial data.

**Risks and conditions**

- **A report nobody reads becomes shelfware.** Tie it to the existing ~25-job or monthly cadence, and have `synlynk pr check` or `synlynk doctor` flag when a report is overdue.
- **Human promotion can drift into rubber-stamping.** Require the report to show the sample size, the confidence, and the specific evidence rows behind each promotion candidate. It should refuse to emit a recommendation below n=5.
- **Graders can be gamed or biased.** Record grader harness and model in every verdict, so Phase 2 can test grader agreement before anyone considers automation.
- **Phase 2 needs written exit criteria.** For example: N consecutive reports whose human decisions matched the system's recommendation, plus a measured grader inter-rater agreement. Without these, "human act" tends to become permanent by inertia.

**Recommendation:** Ship Phase 1 as scoped. Keep promotion human-only and write the Phase 2 graduation criteria into the spec now. Have the report emit evidence and confidence, and make it decline to recommend when the sample is too small.

## Synthesis
Both panelists support shipping Phase 1. The December 15 retrospective found that weekly merges rose from 65 to 82 while median open-to-merge time climbed from 18 minutes to five hours. Story traces and deterministic graders can show how much time went to queues, review, CI, and retries. Pair speed with escapes and cost with rework. Use nearby policy and deployment changes as leads for investigation. [Phase 1 design](/Users/nikhilsoman/dev/synlynk/worktrees/docs+continuous-eval/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:39)

The promotion report should show the underlying evidence, thresholds, sample counts, eligible denominators, 14-day follow-up coverage for gate escapes, and confidence. The five-merged-sample floor applies to capability comparisons. The proposed promotion floors are 20 gate verdicts over at least 14 days and 10 sweep or role cycles. Sparse or immature evidence should yield `hold` with the shortfall named. Before shipping, verify that the trace reproduces the retrospective within a stated tolerance, metric health flags `pr_review_cycles` as ineligible, and writes are confined to evaluation records. Review the report on the existing cadence and define Phase 2 graduation criteria before using eval results to change routing. [Thresholds and acceptance criteria](/Users/nikhilsoman/dev/synlynk/worktrees/docs+continuous-eval/docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:101)

Decision: Ship Phase 1 with read-only story traces, deterministic graders, and an advisory promotion report. Every promotion requires explicit human authorization. An evidence-backed `hold` is a valid launch outcome.

## Decision
Decision: Ship Phase 1 with read-only story traces, deterministic graders, and an advisory promotion report. Every promotion requires explicit human authorization. An evidence-backed `hold` is a valid launch outcome.

> Signatures: see 2026-12-16-should-the-continuous-eval-framework-doc.json
