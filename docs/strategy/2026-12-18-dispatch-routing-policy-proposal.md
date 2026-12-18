# Dispatch routing policy proposal: make model allocation effective and efficient

Status: Proposed, pending owner review (assigned to nikhilsoman)
Evidence: `docs/strategy/2026-12-18-dispatch-model-fit-audit.md` (last 100 dispatches), `synlynk/dispatch.py` (`resolve_model_tier`, `_DEFAULT_MODELS_BY_TIER`), `.synlynk/policy.json` (`overrides.dev_authority.task_allocation`).

Owner decisions 2026-12-19: P1/P2 approved as a small fix PR; Grok and Muse are NOT excluded (quota exhaustion is a temporary dispatch exclusion, see P8); P3-P5 go to a DECIDE panel; the Codex unpushed-branch gap is ticketed as #6020. Everything else here is still a proposal.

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

Static starting table (replaces the single `review: codex` entry), grounded in the audit. Grok and Muse stay eligible; each row lists a primary and its fallbacks, and a harness under temporary quota exclusion (P8) is skipped until it recovers.

| Band | Review | Implement |
| --- | --- | --- |
| 1-3 (docs, records, spec review) | Grok 4.6 (18 of 19 Grok reviews done, about $0.30), then Agy medium (6 of 7, $0.35-0.54) | Agy medium, or Claude Sonnet with a full brief |
| 4-6 (single-module code) | Grok 4.7, then Agy medium; Claude Sonnet if risk-flagged | Agy medium (3 of 4 done); Muse for calibration runs per policy |
| 7-10 (cross-module, state, concurrency) | Claude Opus 5 or Codex sol, whichever is not the implementer's harness | Codex sol or Agy high |

Muse is not yet measured on review (review excluded in `calibration_overrides`, see the Muse shadow-review hold), so it appears only as an implement/test fallback until its spec rolls out.

### P5. Escalate on failure instead of re-running the same model

Today a failed or no-op job is re-dispatched by hand, often at the same tier. Add an automatic ladder in the dispatcher: on `failed`, `failed_verification`, or `FAILED_NOOP_DENIED` with zero files touched, retry once at the next tier on a different harness, and stop after one retry (the cost cap per job still applies). This turns the Haiku and Claude-review no-op failures into one retry rather than a manual reroute each time. It would also have handled today's G3 and G0 reroutes without PM intervention.

### P8. Temporary quota exclusion with automatic reinstatement

Quota expiry is routine (Codex was out until Dec 19 00:00, Grok has shown 402/weekly-quota failures). Handle it as a state, not a removal:

- The router reads `quota federated` per harness. A harness that is exhausted, or above the 1.5x pace block threshold for non-critical work, is skipped for new dispatch and carries a `excluded_until` timestamp (from the reset window when known, otherwise a short re-probe interval).
- Exclusion lifts automatically when the window resets or a probe succeeds; no policy edit is needed in either direction.
- A job already running is never killed by an exclusion; a job that fails with a quota error is retried once on the next eligible harness (shares the P5 ladder) and does not count against the failed harness's quality ratings.
- Unknown quota (`codex` and `grok` currently report `unknown`) is treated as available, but a quota error flips the harness to excluded immediately.

This keeps Grok and Muse in every routing table while preventing wasted jobs against an exhausted account.

### P6. Fix the Codex unpushed-branch gap before judging Codex

12 of 13 Codex implement jobs ended `unpushed_branch` (sandbox push path), so Codex quality is unmeasured, not poor. Until the push path is fixed, `capability_ratings` should not count `unpushed_branch` as a failure for Codex, and the router should not penalise Codex for it. File as its own ticket; it blocks fair comparison for P4.

### P7. Match review depth to the artefact

Review dispatch should take the artefact kind (docs-only, spec, code) from the PR's changed paths. Docs-only PRs get the cheapest eligible reviewer in P4's band 1-3 row and never Opus or Codex sol. This removes the over-powered cases in the audit (Opus on a spec review at $1.80 and a $4.60 failure, Codex sol on docs PRs).

## 3. Expected effect, stated with its limits

- The sample is 100 jobs and the complexity scores are the PM's heuristic, so these are directional. P3 is what turns the next audit into measurement.
- Cost per merged change should fall mainly from P2 and P5 (fewer failed-and-redone jobs). I have not computed a dollar figure and will not quote one until P3 data exists.
- P1 and the deny list are deterministic fixes; the rest depend on measurement.

## 4. Owner decisions (answered 2026-12-19)

1. P1 and P2 as a small fix PR now: **approved** (job-078dac55 dispatched).
2. Grok: **not excluded**; quota expiry handled as temporary exclusion (P8); Muse to be used as well.
3. P3-P5 (and P8): **approved for a spec and DECIDE panel**, with the audit report shared with the panel.
4. Codex unpushed-branch gap: **ticketed** as #6020.
