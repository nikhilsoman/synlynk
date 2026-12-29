# Continuous Eval Framework: Trajectory, Autonomy, and Promotion Evidence

**Status:** Approved (decision dec-e55e8857, panel codex + claude, 2026-12-16). Plan: `docs/superpowers/plans/2026-12-29-continuous-eval-framework-phase1.md`.
**Tracking:** design for deliverables 3 and 4 of epic gh:#2547 (Harness velocity / RSI loops); velocity recovery parent gh:#5926.
**Phases:** this spec fully specifies Phase 1 (decisions A and B). Phases 2 and 3 (decisions C and D) are scoped here and get their own specs.

## 1. Intent

Evals here are not a fixed task set run on change. They are continuous measurement of the platform's own production work: every dispatched job, review, merge and sweep is a sample. The goal is four standing answers: is the platform getting more **efficient**, **reliable**, **fast**, and **outcome-oriented**, where is it not, and which change made it so.

An eval earns its place only by driving a decision. Phase 1 drives two:

- **A. Promotion evidence.** Evidence for moving a gate, sweep or role from `observe` to `enforce` or acting (and for demoting it).
- **B. Bottleneck location.** Per-stage dwell and loop data that says where velocity is lost.

Decision C (routing and capability by evidence) and D (release and launch readiness) follow as Phases 2 and 3.

## 2. What already exists, and what happens to each piece

The Google Research Harness² mapping (`docs/architecture/harness-squared-mapping.md`, arXiv:2610.14224) and epic #2547 already define most of the vocabulary. This spec consolidates them instead of adding a parallel scheme.

| Existing artifact | Role today | Disposition |
|---|---|---|
| Harness² components **T_trk** (telemetry) and **V_har** (verification) | Named in the mapping doc; implemented as costs, sentinel, capability sweep, gates | **The eval layer is the join of T_trk and V_har.** The mapping doc gains a section pointing here. No renaming of code. |
| Harness² **Propose-Probe-Compose** | Action loop for self-improvement | **Unchanged.** Evals are the *observe* and *compare* inputs to it. Phase 1 reads operational sources and persists only derived evaluation records (section 7). |
| #2547 job-level RSI loop (observe, hypothesize, probe, compare, adopt/revert) | Design in the 2026-10-23 comment; not built | Becomes **Phase 2** (decision C). Its guardrails are adopted as framework-wide rules for any eval-driven change (section 7). |
| #2547 persistent harness/workflow loop | Design only | Becomes **Phase 4** after Phase 2 has data. |
| #2547 sentinel job-closure report | Design only; no code exists (checked: no `closure_report` in `synlynk/`) | **Absorbed** as the terminal row of the story trace (section 4.1). The report fields are the trace's terminal attributes. |
| `rsi_evaluations` table | Existing ledger with a demotion-tripwire writer and 0 rows at the snapshot | **Adopted as the per-agent-cycle ledger** (section 4.3). No second table. |
| `autonomy.py` levels L1/L2/L3, `promote_agent_autonomy(authorized_by="human")` | Human-gated promotion | **Unchanged.** Evals produce a recommendation; the human act stays. |
| `capability_ratings`, `cost_entries`, `capability_report` | Per-job quality and cost, empirical routing | Reused by Phase 2. Phase 1 reads them only for cost and attribution. |
| Specs 2026-10-10 quality-signal, 2026-10-19 real capability and cost metrics, 2026-10-23 rework-rate | Individual metric designs | **Reused as graders**, not replaced. |
| `policy_gate_events`, `flow_control_events`, `review_attempts`, shadow review | Gate and flow verdicts, observe-mode counterfactuals | **Primary inputs** to decision A. |
| Sentinel alerts | Fault alerting | Stays the alert path. Evals add trend and attribution; they do not replace alerts. |
| Harness² framework verdict (#2547 section 4: pilot the concept, not the codebase) | Recommendation | **Adopted unchanged.** Heavy dependencies and the Codex executor's sandbox-disable rule out direct adoption. |

**Duplicate epic:** #4670 has the same title as #2547 and carries only the story link. Recommend the owner close it in favour of #2547.

## 3. Measured baseline (2026-12-16, canonical `state.db`)

These facts shaped the design.

- `daemon_jobs`: 6,560 rows, `enqueued_at` NULL on 0 (the October queue-time gap is closed), `started_at` NULL on 45, `completed_at` NULL on 6.
- `job_terminal_decision`: 4,180 rows. `policy_gate_events`: 2,451. `review_attempts`: 58. `flow_control_events`: 5.
- **`job_lifecycle_event`: 0 rows and `rsi_evaluations`: 0 rows.** Writers exist. `synlynk/autonomy.py` inserts a demotion-tripwire evaluation into `rsi_evaluations`, `synlynk/lifecycle.py` inserts lifecycle events into `job_lifecycle_event`, and `synlynk/jobs.py` inserts correction events into `job_lifecycle_event`. These writers had not fired in production as of the 2026-12-16 snapshot, so the records cannot yet feed graders.
- **`capability_ratings`: 5,604 rows, but `pr_review_cycles` is non-zero on 2.** The metric the empirical-capability policy names as its quality proxy is effectively empty. Ticket #2551 is closed; the metric is still inert.
- Codex retrospective (2026-12-15): merges per week 82 after 25 Nov against 65 before; median open-to-merge 18 minutes to 5 hours; 50.8% of 1,658 jobs ended failure-like; 7.4% of review jobs ended `succeeded_gh_write_failed`.

Consequence: a **metric-health grader** (section 4.2) is part of Phase 1. An eval that silently reads an empty column is worse than no eval.

## 4. Design

Three layers, each independently testable.

### 4.1 Trace layer: the story trajectory

A story's life is a sequence of stage events. `synlynk eval collect` materializes them idempotently into a new table `eval_stage_event`, so the history is rebuildable from sources and safe to re-run.

`eval_stage_event(story_id, pr_number, job_id, stage, ts, source, initiator, attrs_json)` with one unique key per (story, stage, ts, source).

Stages: `story_created`, `dispatched`, `job_started`, `job_terminal`, `pr_opened`, `review_requested`, `review_posted`, `changes_requested`, `ci_green`, `update_branch`, `merged`, `cleaned_up`, plus `released` where applicable.

Sources, all existing: `daemon_jobs`, `job_terminal_decision`, `review_attempts`, `cost_entries`, `policy_gate_events`, `flow_control_events`, and GitHub PR and check timestamps pulled through the role tokens. No new instrumentation in the dispatch path for Phase 1.

`initiator` is `daemon`, `sweep:<role>`, `interactive:<harness>` or `human`. It is derived from `daemon_jobs.dispatch_context` and the acting identity on GitHub events. Where it cannot be determined it is recorded as `unknown`, and `unknown` counts against the autonomy metric's confidence.

**Change annotations.** `eval_change_event(ts, kind, ref, attrs_json)`, `kind` one of `pr_merged`, `policy_changed`, `mode_flipped`, `model_changed`, `daemon_restarted`, `version_bumped`. Derived from git history of `main`, `policy.json` diffs and daemon start records. Every monitor result carries the nearest preceding changes, so a shift is attributed instead of guessed (the velocity retrospective did this by hand, and a daemon on a stale revision hid a finding for weeks).

### 4.2 Grader layer

Graders are pure functions over the trace and joined tables. They compute and return results without writing. Deterministic first. A sampled LLM judge is allowed only for fuzzy properties (brief quality, review usefulness) and must run on a different harness from the work it grades; none is needed for Phase 1.

| Grader | Output | Serves |
|---|---|---|
| `dwell` | Per-stage median and p90 time per story, and queue versus active split | B |
| `loops` | Counts of review-to-changes-to-review cycles, BEHIND update cycles, dispatch retries per story; share of stories on the happy path versus each named detour | B |
| `autonomy` | Per merged story: fraction of stage transitions initiated by `daemon` or `sweep:*`; stories with zero human or interactive transitions are "unattended". Reported with the share of `unknown` initiators | A, B |
| `gate_quality` | Per gate: false-block and escape counts, eligible denominators, and 14-day follow-up coverage (section 5) | A |
| `role_yield` | Computes and returns items surfaced, accepted, reverted and ignored per sweep or role cycle, plus precision, rework count and cost | A |
| `status_fidelity` | Claimed terminal status against verified effect (`job_effect_contract`); catches `succeeded_gh_write_failed`, silent exits, false completions | A, B (trust) |
| `metric_health` | Per metric: row coverage, non-null and non-zero rate, staleness. Marks a metric **ineligible** when below its floor | all |

Every grader result carries `n`, a confidence label (`measured`, `partial`, `estimated`) and the ineligibility flag. The Empirical Capability Assessment Policy requires **at least 5 merged samples** for a capability comparison to inform a decision. The separate gate and sweep or role promotion floors are in section 5.

Paired metrics are reported together and never alone: speed with escape rate, cost with rework. A cost-cap breach on correct work is efficiency data, not a failure.

### 4.3 Monitor and decision layer

- **Windows.** Rolling 7 and 28 days, median and p90. A shift is flagged when the recent window differs from the prior window beyond a configured band and both have n >= 5. Flags list the nearest change annotations.
- **Findings.** Written to `eval_finding(id, kind, subject, window, evidence_json, status)`. They are read by the TPM sweep as attributable intake. Monitors do not create tickets, edit the roadmap or change scope.
- **Promotion report.** `synlynk eval promotion --gate <name>` (and `--role <name>`) prints the evidence a human needs to flip a mode: clean-pass streak, `gate_quality` or `role_yield` over the window, sample size, open caveats. It states a recommendation (`promote`, `hold`, `demote`) with the thresholds used. **It changes nothing.** The flip remains a human act: `promote_agent_autonomy` still requires `authorized_by="human"`, and L3 stays restricted as today.
- **Per-agent ledger.** The monitor persists derived cycle results returned by `role_yield` in `rsi_evaluations` (`proposals_count`, `proposals_accepted`, `rework_count`, `verification_passes`, `estimated_cost`, `actual_cost`, `calculated_score`). `calculated_score` is accepted proposals minus rework, per dollar, clamped to [0, 1]; the exact formula is fixed in the plan and recorded in a constant so it can be audited.

### 4.4 Surfaces

`synlynk eval collect | report [--story ID | --window 7d|28d] | promotion --gate NAME | health`, plus an `eval` block in `synlynk status --json` so Vizor can render tiles. No new daemon; collection runs from the existing daemon tick and on demand.

## 5. Thresholds (defaults, owner-adjustable)

Defaults are conservative proposals, not decisions. The owner sets final values before enforcement is ever recommended.

| Gate or role promotion | Minimum evidence | Clean bar |
|---|---|---|
| Gate observe to enforce | >= 20 eligible verdicts with completed 14-day follow-up, spanning >= 14 days by verdict time | false-block rate <= 5%, escape rate <= 2%, no unattributed shift in the window |
| Sweep or role to acting | n >= 10 cycles | precision >= 80%, rework rate <= 10%, spend within its cap |
| Demotion trigger | Within a 14-day cohort, >= 20 eligible gate verdicts or >= 10 sweep or role cycles, with an eligible denominator for the relevant rate | Gate escape rate > 4% or sweep/role revert rate > 10%. The 10% revert threshold is a proposal for the owner to ratify. |

For the gate floor, count each distinct verdict for the named gate once, using its actual or observe-mode pass/block decision. A verdict becomes eligible only when its full 14-day follow-up from the verdict timestamp is complete and observable. Report verdicts with incomplete follow-up separately as immature. They never count toward the floor or as clean, even when an early outcome is already visible.

- **False-block rate.** Divide eligible blocked and would-have-blocked verdicts that were overridden or whose work merged without a defect during follow-up by all eligible blocked and would-have-blocked verdicts.
- **Escape rate.** Divide eligible passed and would-have-passed verdicts whose work was reverted or fixed within 14 days by all eligible passed and would-have-passed verdicts. Count a verdict with both outcomes once.
- **Sweep or role revert rate.** Divide accepted items reverted in the 14-day reporting window by the accepted items from the same evaluated sweep or role cycles in that window. Count each item once.

Report each rate's numerator and eligible denominator, the mature and immature verdict counts, follow-up coverage, and confidence. A zero denominator leaves the rate unavailable. Return `hold` and name the shortfall whenever the evidence required for a recommendation is insufficient or immature, including a missing denominator, a missed sample floor, or an insufficient verdict span. Apply the demotion bar only with eligible evidence. All outcomes are advisory.

## 6. Phasing

| Phase | Decision | Scope |
|---|---|---|
| **1 (this spec)** | A and B | Trace, change annotations, graders in section 4.2, monitors, promotion report, metric health |
| **2** | C: routing by evidence | Repair the inert `pr_review_cycles` metric or replace it with a measured equivalent; matched-task probes under the RSI guardrails; feed `LiveQueryRouter` |
| **3** | D: release and launch readiness | Outcome and escape evals at release level, release-gate canaries, first-run (FTUE) success time for Core/Personal |
| **4** | Persistent learning | Harness²-inspired lessons store (`memory_entries` with `source='rsi'`), only after Phase 2 has data |

## 7. Safety, independence, and cost

- **Phase 1 write boundary.** Operational sources are read-only. The collector and monitor may persist only derived evaluation records in `eval_stage_event`, `eval_change_event`, `eval_finding` and the existing `rsi_evaluations` ledger. Graders and reports perform no writes. No eval edits policy, charters, roadmap, GOVERNS files or tickets.
- **Guardrails adopted from #2547 for any eval-driven change** (Phases 2 and 4): holdout of 20% of natural traffic on baseline; at most 2 concurrent probes per harness; at most $5 per probe and $25 per week, $100 per month total, recorded in `cost_entries` with `category='rsi'`; adoption needs a >= 10% gain with no regression and human sign-off; automatic revert if success drops more than 5% within 14 days; 30-day expiry on adopted changes; every probe records `base_sha`, `task_hash`, `harness_version`, `model_id` and `config_hash`.
- **Evaluator independence.** Grader code, thresholds and the promotion report live in owner-controlled paths. A role being evaluated cannot edit its own thresholds or graders, in the same way release enforcement is owner-only.
- **Goodhart.** Paired metrics (section 4.2), `unknown`-initiator accounting, and a standing check that a metric which improves is not one the evaluated agents can write.
- **Cost.** Phase 1 uses no model calls. Collection is local SQL plus a bounded GitHub read per merged PR, cached.
- **Privacy.** Traces stay in the local `state.db`. Nothing is exported by this spec.

## 8. Testing

- Grader unit tests on synthetic traces with known dwell, loops and verdict outcomes, including empty and single-sample inputs.
- Collector idempotence: run twice, identical rows; rebuild from sources equals incremental.
- `metric_health` marks a column with 2 non-zero rows of 5,604 as ineligible, and promotion reports refuse to cite it.
- Evidence floor tests exercise 4 and 5 merged capability samples, 19 and 20 mature gate verdicts, gate verdict spans just below and exactly 14 days, and 9 and 10 sweep or role cycles. Below each applicable floor, the evidence is ineligible and the report names the shortfall. A promotion report returns `hold` below its applicable floor and never calls `promote_agent_autonomy`.
- Follow-up test: 20 verdicts spanning at least 14 days with one verdict just short of its 14-day follow-up must return `hold`, name the mature-verdict shortfall and show that verdict as immature. At exactly 14 days with full coverage it becomes eligible. Check that false-block and escape rates use their respective eligible verdicts and that a required zero denominator yields `hold`.
- Demotion tests with sufficient evidence check that rates exactly at 4% gate escapes or 10% sweep/role reverts do not trigger demotion, and that a rate above either applicable threshold returns `demote` without changing any mode.
- Write-boundary test exercises all Phase 1 eval paths and fails on any write to a table outside the section 7 allowlist. It also checks that graders, including `role_yield`, and report commands write nothing.
- Attribution test: a synthetic policy change before a step in dwell time appears in the finding's change list.
- Full-suite verification uses `pytest -q`, not `-v`.

## 9. Acceptance for Phase 1

1. `synlynk eval report --window 28d` prints per-stage dwell, loop counts and the autonomy rate for the last 28 days of real stories, with confidence labels.
2. The first run reproduces, within a stated tolerance, the Codex retrospective's merges per week and open-to-merge latency from the trace alone.
3. `synlynk eval promotion` gives an evidence-backed `hold`, `promote` or `demote` for the Muse shadow review and for each sweep currently in `observe`, reporting the evidence coverage and any shortfall as specified in section 5.
4. `synlynk eval health` flags `pr_review_cycles` as ineligible.
5. The Harness² mapping doc and epic #2547 are updated to point at this spec; #4670 is resolved by the owner.

## 10. Open questions for the owner

1. **Initiator provenance.** Is `dispatch_context` plus the acting GitHub identity enough to tell sweep-initiated from interactive-initiated work, or should dispatch record an explicit initiator? Phase 1 assumes the former and reports the `unknown` share.
2. **Threshold values** in section 5.
3. **Close #4670** as a duplicate of #2547?
4. **Roadmap placement** of Phase 1 relative to the velocity stories R1 to R7 under #5926 (the trace is the measurement those stories need).

## 11. Out of scope

Routing changes, model or harness selection, release publication, any enforcement flip, LLM-judge graders, external export, and Vizor visual design.
