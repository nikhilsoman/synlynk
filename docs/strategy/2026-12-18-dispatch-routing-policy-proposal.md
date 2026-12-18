# Dispatch routing policy proposal: make model allocation effective and efficient

Status: Proposed, pending owner review (assigned to nikhilsoman)
Evidence: `docs/strategy/2026-12-18-dispatch-model-fit-audit.md` (last 100 dispatches), `synlynk/dispatch.py` (`resolve_model_tier`, `_DEFAULT_MODELS_BY_TIER`), `.synlynk/policy.json` (`overrides.dev_authority.task_allocation`).

Nothing here changes behaviour until the owner approves. Grok is excluded from every recommendation below per the standing owner rule; where Grok data supports a finding it is cited as evidence only.

## 1. What the code does today, and why the audit looks the way it does

| Audit finding | Root cause in code | Evidence |
| --- | --- | --- |
| Haiku 4.5: 0 of 22 implement/test jobs done | `resolve_model_tier` returns FAST for any task that is not multi-target, not >12 impact, and has no "multi-file/repo-wide/refactor" keyword. FAST maps to `claude-haiku-4-5` for Claude. A bare ticket title with no keyword therefore always lands on Haiku, whatever the real complexity. | `dispatch.py` `resolve_model_tier`, `_DEFAULT_MODELS_BY_TIER[FAST]` |
| `claude-opus-4-6-thinking` via Agy: 4 of 4 failed | The REASONING tier maps Agy to `claude-opus-4-6-thinking`. Any Agy job with role pm/architect/tpm, or a "spec/architecture/root cause" word in the task, resolves to a model known to be invalid (#2592). | `_DEFAULT_MODELS_BY_TIER[REASONING]["agy"]` |
| Codex never escalates | REASONING for Codex is `gpt-5.6-luna`, the same model as FAST. The reasoning tier does nothing for Codex. | `_DEFAULT_MODELS_BY_TIER[REASONING]["codex"]` |
| Codex sol reviews on docs PRs, 3 of 8 hit the breaker | `task_allocation.review` is `codex` primary for every review regardless of what is being reviewed. | `policy.json` `review` entry |
| Complexity is invisible | Nothing records complexity at dispatch, so the audit had to assign it by hand. The router cannot learn from it. | no complexity column in `daemon_jobs` or `cost_entries` |

So the audit's biggest losses are not model weakness. They are three defaults (FAST is the fallthrough, an invalid Agy reasoning model, a Codex reasoning tier that is the same as fast) plus a router that cannot see complexity.

## 2. Proposed changes

### P1. Fix the three tier-table defects (small, no new design)

1. Agy REASONING: `claude-opus-4-6-thinking` -> `gemini-4-hydrogen-high`. Removes the always-fail path.
2. Codex REASONING: `gpt-5.6-luna` -> `gpt-6.2-sol`, so the tier actually escalates.
3. Add a startup validation: `resolve_dispatch_model` raises if the resolved model is on a deny list (`claude-opus-4-6-thinking` on Agy), instead of dispatching a job that is certain to fail.

Expected effect: removes the 4 certain failures in the sample and makes Codex's reasoning tier meaningful. Footprint: `synlynk/dispatch.py`, one test.

### P2. Never default implement/test work to the FAST tier

Change `resolve_model_tier` so FAST is no longer the fallthrough for code-writing task types:

- `implement`, `test`, `refactor`, `cli-plumbing`, `infra`, `js`, `canvas` start at PRO.
- FAST remains the default for `content`, `templates`, `css`, `subpages`, and for docs-only briefs.
- A Haiku-class model on `implement` needs an explicit `--model` override and a brief of at least 300 characters (the audit's rule (a)). Otherwise dispatch refuses with a message saying why.

Expected effect: the 22 Haiku implement/test failures would have run on a PRO model (about $1-2 each per the Agy and terra rows) instead of failing at about $0.25 and being redone, so total cost per merged change falls even though per-job cost rises. This is the single largest gain.

### P3. Compute and record a complexity score at dispatch

Replace the keyword heuristic with a score recorded on the job row (new `complexity` and `complexity_basis` columns, nullable):

| Signal | Source | Weight |
| --- | --- | --- |
| Impact score / blast radius | existing `impact["score"]` | high |
| Files in the story footprint | story record | high |
| Brief length and whether it names files, tests, acceptance criteria | task text | medium |
| Task type | dispatch args | medium |
| Concurrency, state, schema, migration words | task text | medium |
| Dependencies on unmerged stories | story links | low |

Output is a 1-10 integer plus the basis, stored with the job. This replaces the PM's hand-assigned scores and is what makes every later audit measurable. It also feeds P4.

### P4. Route by (task type, complexity band) once data exists

`LiveQueryRouter` already ranks by live `capability_ratings` and `cost_entries` once a harness x task_type pair reaches 5 samples. Extend the bucket key to harness x task_type x complexity band (1-3, 4-6, 7-10). Below 5 samples in a band, use the static table below; at 5 or more, use measured median `pr_review_cycles` and `total_cost_usd`. No new thresholds: this reuses the existing sample floor in `capability_policy.min_sample_size`.

Static starting table (replaces the single `review: codex` entry), grounded in the audit and excluding Grok:

| Band | Review | Implement |
| --- | --- | --- |
| 1-3 (docs, records, spec review) | Agy hydrogen-medium (6 of 7 done, $0.35-0.54) | Agy medium, or Claude Sonnet with a full brief |
| 4-6 (single-module code) | Agy medium; Claude Sonnet if risk-flagged | Agy medium (3 of 4 done) |
| 7-10 (cross-module, state, concurrency) | Claude Opus 5 or Codex sol, whichever is not the implementer's harness | Codex sol or Agy high |

Open item: with Grok excluded, review capacity for bands 1-6 rests on Agy alone (the audit's Grok reviews, 18 of 19 done at about $0.30, would otherwise carry this band). That concentrates load on one harness already near 63% weekly quota. Decision for the owner in section 4.

### P5. Escalate on failure instead of re-running the same model

Today a failed or no-op job is re-dispatched by hand, often at the same tier. Add an automatic ladder in the dispatcher: on `failed`, `failed_verification`, or `FAILED_NOOP_DENIED` with zero files touched, retry once at the next tier on a different harness, and stop after one retry (the cost cap per job still applies). This turns the Haiku and Claude-review no-op failures into one retry rather than a manual reroute each time. It would also have handled today's G3 and G0 reroutes without PM intervention.

### P6. Fix the Codex unpushed-branch gap before judging Codex

12 of 13 Codex implement jobs ended `unpushed_branch` (sandbox push path), so Codex quality is unmeasured, not poor. Until the push path is fixed, `capability_ratings` should not count `unpushed_branch` as a failure for Codex, and the router should not penalise Codex for it. File as its own ticket; it blocks fair comparison for P4.

### P7. Match review depth to the artefact

Review dispatch should take the artefact kind (docs-only, spec, code) from the PR's changed paths. Docs-only PRs get the cheapest eligible reviewer in P4's band 1-3 row and never Opus or Codex sol. This removes the over-powered cases in the audit (Opus on a spec review at $1.80 and a $4.60 failure, Codex sol on docs PRs).

## 3. Expected effect, stated with its limits

- The sample is 100 jobs and the complexity scores are the PM's heuristic, so these are directional. P3 is what turns the next audit into measurement.
- Cost per merged change should fall mainly from P2 and P5 (fewer failed-and-redone jobs). I have not computed a dollar figure and will not quote one until P3 data exists.
- P1 and the deny list are deterministic fixes; the rest depend on measurement.

## 4. Decisions needed from the owner

1. **Approve P1 and P2 as a small fix PR now** (tier-table defects, no Haiku on implement without a full brief)? Recommended: yes. They remove failures the audit shows directly.
2. **Review capacity in bands 1-6 without Grok**: Agy only (recommended, cheapest of the eligible options), or allow Claude Sonnet as a second reviewer, or reconsider Grok for review-only seats given 18 of 19 done?
3. **Approve P3-P5 as a spec and plan** (complexity score, band routing, escalation ladder), to be drafted as a proposal PR for review and run through a DECIDE panel? Recommended: yes, after P1/P2 land.
4. **P6 ticket**: file the Codex unpushed-branch integration gap as a blocker for fair Codex measurement? Recommended: yes.

Per the decision-request format, I will turn these four into a ticketed question with checkboxes once you confirm you want to proceed, and I will act on the ticks on the next tick.
