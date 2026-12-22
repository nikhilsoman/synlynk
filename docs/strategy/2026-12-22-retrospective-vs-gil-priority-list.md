# Retrospective vs Elad Gil's "AI 10X in 2027": verified gaps and a ranked priority list

Status: proposal, not approved. Assigned to nikhilsoman.
Date: 2026-12-22
Related: gh:#6096 (Enterprise Bifrost track), `docs/retrospectives/2026-12-20-synlynk-2026-year-in-review-retrospective-draft.md`, `docs/investigations/velocity-retrospective-synthesis.md`, `docs/strategy/2026-12-19-release-sequence-revision.md`, gh:#6000 (autonomy stays supervised)

## Review needed from you (summary first)

**What this is.** I read the velocity retrospective trio and the year-in-review draft, read Gil's primary essay (blog.eladgil.com/p/ai-10x-in-2027, 17 Dec 2026), and checked Gemini's gap table against `state.db` and the repo. Then I ranked what to do.

**What I found.**
- Gil's essay makes forecasts, not measurements. It has no eval, reliability or coding-productivity figures. Most of the numbers in the write-ups Gemini likely drew on come from charts or an X version, not the essay text.
- The parts that bear on synlynk: default agent swarms in 2027, enterprise agent guardrails as a new security area, "move to evals vs roadmaps?", and weak RSI (each model builds more of the next). Synlynk's governance and measurement design points the right way. Its measurement loop is the weak spot.
- Of Gemini's claims I could check, these hold: calibration last ran 2026-09-07 (24 results), `capability_incidents` has 0 rows, 210 of 417 docs resolve to no code, Native Skill has 0 code nodes. Others I could not check (see table).

**Decisions I need.**

### Decision 1: what is the single organising goal until Core+Personal ships?
**Recommendation: A.**
- [ ] **A. Reliable measured autonomy.** Close the measurement loop, run the three sweeps at L2, steer through GitHub. Core+Personal ships when exit criteria (below) pass, not on a date. Pros: this is what the evidence says is weakest, and it is what Gil's swarm and guardrail points require. Cons: no new headline features before launch.
- [ ] **B. Enterprise first.** Run the JHS Bifrost POC (#6096) as the lead goal. Pros: a customer is waiting. Cons: a gateway adapter on an unmeasured router adds a second unreliable layer.
- [ ] **C. Features first** (Native Skill, Domain Pack, Goals v2) with reliability in parallel. Pros: more to show. Cons: repeats the pattern the retrospective flagged (specs outrun code).
- [ ] **D. Other (write in).**

### Decision 2: L2 versus gh:#6000
You decided on 2026-12-18 that autonomy stays supervised, with no L2 carve-out in v0.41.3. Your new priority 5 asks for PM, TPM and MAINTAINER at L2. I will not treat these as compatible silently.
**Recommendation: A.**
- [ ] **A. Supersede #6000 with a staged rule:** L2 for docs and low-risk merges once the exit criteria for the measurement loop pass; supervised for everything else.
- [ ] **B. Keep #6000 until v0.42.0**, then revisit.
- [ ] **C. Other (write in).**

**How to answer:** tick a box, or comment `D1: A, D2: A`. I act on the next tick.

## 1. Gemini's claims, checked

| Claim | Result | Evidence |
| --- | --- | --- |
| Calibration stale since 7 Sep | **Verified** | `capability_calibration_results`: 24 rows, newest `run_at` 2026-09-07 |
| `capability_incidents` empty | **Verified** | 0 rows (2026-12-22) |
| 210 of 417 spec/strategy docs map to no code | **Verified as quoted** | Draft retrospective §4, docgraph `308317bd` (built 2026-12-14, so already 8 days old) |
| Native Skill has 0 code nodes | **Verified as quoted** | Draft retrospective §5 matrix: 29 docs, 0 code files |
| Cost estimates about 2x off, stale quota (~65h) | **Quoted, not re-measured** | From the 12-16 sequence doc, window ending 2026-12-16. Quota stale-reading fix shipped in v0.41.2 (gh:#6053), so the quota half may be outdated |
| 296 of 301 failed Claude jobs lack a failure reason | **Quoted, not re-measured** | Same 12-16 doc |
| Weak-RSI loop not closed | **Partly** | Ratings do flow (1,477 `capability_ratings` rows since 1 Dec) but routing does not yet consume them above the 5-sample floor with fresh calibration. I have not traced `LiveQueryRouter` end to end |
| OS-level sandboxing gap | **Not checked** | Needs a code read of dispatch sandboxing |
| SuperAgents Pipeline, DeepSeek Harness Plugin, Synaptic AI Capability Index have zero code | **Not checked** | I found no doc by those names in the retrospectives; confirm they exist before parking them |
| Q1–Q4 2027 plan | **Not adopted** | A plan, not a claim. Folded into the ranking below only where evidence backs it |

## 2. Retrospective versus Gil

| Gil says | Synlynk today | Reading |
| --- | --- | --- |
| Default agent swarms replace hand-built coordination in 2027 | Coordination ledger merged (m0049, 88 nodes); multi-session admission works | Ahead on mechanism, behind on measured outcome |
| Enterprise guardrails for agents are a new security area | Fail-closed policy, role-scoped GitHub identities, cross-harness review (observe mode) | Strong position. Cross-harness review is still observe-only |
| "Move to evals vs roadmaps?" | Roadmap is derived, but capability evals are stale and incident capture is empty | **The biggest gap.** We have the roadmap discipline and not the eval discipline |
| Weak RSI: models build more of the next model | Synlynk's version is the ratings-to-routing loop | Half-built, see above |
| Companies have not reworked org and workflow | Roles, charters, sweeps designed; PM/TPM/MAINTAINER not operating at L2 | The product's thesis, not yet demonstrated on ourselves |
| Linear companies should not get exponential valuations; fast growth or move on | 417 docs, 210 with no code; 343 orphaned specs; 4,334 mined plan-step items from a miner defect | Spec growth is linear-to-worse and delivery is not. Spec TTL and pruning matter |
| Agents will choose tools; taste matters | Domain packs and Native Skill target exactly this, with 0 code in Native Skill | Opportunity, correctly parked as non-gating |

The retrospectives themselves agree with the table: velocity held, review latency rose from minutes to hours, and the dominant failure class is unverified or misleading status.

## 3. Ranked priority list

Ranked by effect on "reliable autonomy", then by cost to do.

1. **Close the measurement loop** (v0.41.3 / v0.42.1). Re-run calibration; wire `capability_incidents` capture; record a failure reason on every failed job; fix cost-estimate error; re-measure quota freshness. Exit: calibration under 14 days old, incidents non-empty after a real failure, under 5% of failures lacking a reason, cost estimate within 25% on a sample of 20 jobs.
2. **Sweeps operational at L2 with GitHub steering.** Finish the two open v0.41.3 stories (backlog miner defect story-dd63bf60, ownership registry spec story-44e48097). Ship the checkbox-and-verbs protocol (#6069) so owner steering is a tick or a comment, which is the format this very document uses. Decision 2 gates the L2 part.
3. **Conformance-gated routing and dispatch preflight** (#5992). Makes eligibility enforced by code rather than prose. Prerequisite for putting any gateway model (Bifrost, OpenRouter) into routing safely.
4. **Enterprise Bifrost POC** (#6096). Time-boxed to what the JHS meeting needs: connectivity plus one governed dispatch (option A on that ticket). Runs in parallel because it is mostly configuration and a customer is waiting.
5. **Planning framework.** Goals v2 foundation (v0.43.0, approved in #6030), doc status headers and a generated index (goal-6b44e21c, in progress), then spec TTL: any `proposed` doc older than 60 days is flagged for archive or approval.
6. **Core+Personal exit criteria, replacing the date.** See section 4.
7. **Native Skill and Domain Pack on the external lanes.** Parallel, non-gating (dec-d8475e8f). Lane machines first need their synlynk install repaired (broken on ceeborg and j8fuel).
8. **Park, after confirming they exist:** the three zero-code concepts Gemini named.

## 4. Core+Personal: readiness, not a date

Proposed launch gate. Ship the public Core+Personal preview when all hold for 14 consecutive days:
- Item 1 exit criteria met and holding.
- PM, TPM, MAINTAINER sweeps ran unattended with no owner intervention beyond proposals and checkboxes.
- Zero unexplained failed jobs in the last 50.
- Clean-machine install and first-run passes on macOS and Linux.
- No open sev1.

A Dev Preview release can go out at any point those pass, in parallel with later work. This replaces the arbitrary-date Dev Preview. It keeps `v0.40.0-legacy` as the historical anchor.

## 5. What I will do next, pending your answers

- Run a DECIDE panel on this list and the past roadmap versions (priority 3 of your message), recording on #6096 and the retrospective ticket.
- Supersede #6000 or leave it, per Decision 2.
- Create GOVERNS stories for items 1 and 2 with owners and caps.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
