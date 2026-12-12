# Muse par calibration, P4 results (2026-12-12)

Epic gh:#5821 (goal `goal-d407aadc`, arc v0.42.0), story `story-600b69e1`. Question: can the Muse harness run at par for `implement`, `test` and `gh-write`? Review and merge stay shadow/advisory (the automated shadow-review run is parked, gh:#5850).

This is a hand-run ladder of seven jobs, not a statistical sample. Per the Empirical Capability Assessment Policy it cannot by itself move routing (the bar is 5 merged jobs per harness and task type). It answers the narrower question of whether Muse is *capable* of each task type, and what it costs.

## Method

- Every job was dispatched with `synlynk dispatch --force-harness muse --role dev` from a worktree of current `origin/main`, with an explicit `--model`.
- Task for the implement rungs: fix gh:#5848 (`synlynk cost audit report` crashes with "no such table: cost_audit_link"), using the same brief for every model.
- Each job was verified independently, never from its own status. Checks: read the commit diff, run the job's tests, remove the fix and confirm a test fails, and run a parity script that builds a v44 database missing the five `cost_audit_*` tables, runs `_migrate_db`, then the cost audit report and reconcile.
- Evidence (job branches `dispatch/muse/job-*`, and `fix/muse/cost-audit-link-5848` for spark-1.2, which renamed its own branch) is local to the author's checkout and not pushed. The figures below were taken from the state ledger and job logs on 2026-12-12.

## Results

| Rung | Model | Task | Verdict |
|---|---|---|---|
| 1 | muse-spark-1.3 | implement, gh:#5848 | Correct. Clean diff: a 7-table migration (a harmless superset), registration, one regression test. |
| 2 | muse-wonder-1.0 | implement, gh:#5848 | Correct. 5-table migration, exactly the real gap. |
| 3 | muse-spark-1.3 | test, `git_ref_lock.py` | Pass, with one gap. 9 tests, one per requested behaviour, no mocks. 4 of 6 mutations were caught. Swapping `LOCK_EX` for `LOCK_SH` survives, because no test has two lock holders contend. Muse reported that survivor itself. |
| 4 | muse-ember-1.1 | implement, gh:#5848 | Correct, and its test discriminates, but it also changed `synlynk/db.py` so `_add_column_if_missing` silently ignores "no such table" at all 19 call sites. Not needed, and it could hide real schema errors. |
| 5 | muse-spark-1.3 | gh-write probe | Pass. Posted exactly one comment on gh:#5850 as `synlynk-synlynk-dev[bot]` (the role token, not host auth). |
| 6 | muse-spark-1.2 | implement, gh:#5848 | Fix correct (parity passes, 16 tests), same `db.py` guard as Ember. The job was killed (exit -9) at 674 s after already committing, and cost 3x the per-job cap. |

Rung 2 was first marked "incomplete" in error: the first repro dropped two tables the real database already has. The real `~/.synlynk/workspaces/synlynk/state.db` was at v44 and missing only the five `cost_audit_*` tables. Check the real database before building a repro.

## Cost

Ledger figures are API-equivalent estimates. Muse is billed as a flat $8/month subscription, so none of this is cash spend.

| Job | Model | Tokens in / out | Ledger cost |
|---|---|---|---|
| 4a5b31b6 | spark-1.3 | 2.17M / 11K | $7.26 |
| 1a868d20 | wonder-1.0 | 2.19M / 10K | $7.32 |
| a1dcf20e | spark-1.3 | 1.32M / 22K | $4.67 |
| 6ffe99cf | ember-1.1 | 3.13M / 12K | $10.46 (priced at spark rates, see below) |
| 022b5af1 | spark-1.3 | 0.14M / 2K | $0.49 |
| 279b58de | spark-1.2 | 6.52M / 13K | $8.20 |

- Every implement job consumed 2-6M input tokens for a roughly 200-line change. The $3/job and $30 total caps were exceeded; the ledger total for the calibration jobs is about $41 (including the $2.82 Codex attribution-fix job).
- Dispatch's pre-flight estimate is $0.02-0.16, roughly 60x too low for Muse, and there is no hard per-job budget or turn limit, so a cap can only be checked after the fact (related: gh:#2590).
- The dispatch completion summary and the ledger disagree for some jobs (for example spark-1.3 on rung 1: $3.05 in the summary, $7.26 in the ledger). The cause is unconfirmed.
- `model_rates.json` has rows for spark only. Wonder and Ember have no entry, so their cost is a spark-rate figure on different models. Candidate Ember rates from a web search are unverified and are not applied here.

## Findings

1. **Capability.** All four models fixed #5848 correctly. Spark-1.3 gave the cleanest diff. Ember and spark-1.2 both added the same unneeded `db.py` guard, which is a scope-discipline signal worth tracking.
2. **gh-write works through a role token.** The probe wrote a real comment as the dev bot. `CAP_GH_WRITE` for Muse was already `True` on main (`capability_probe.py`, `_constants.py` baseline, `.synlynk/policy.json` eligibility), so no flag change was needed. Muse stayed in `not_yet_calibrated` and `shadow_only_harnesses` until PR #5853 (merged 2026-12-12), which recorded a scoped, reviewed override and left `shadow_only_harnesses` unchanged (see Outcome).
3. **Cost ledger attribution was wrong.** `cost_entries.model` held the bare family `muse-spark` for every Muse job. Root cause: daemon cost settlement read `daemon_jobs.resolved_model` and dropped it, so model extraction ran without the original arguments and fell back to the profile name. A fix (commit `215e9057`, local branch `dispatch/codex/job-dbe3f5c2`) makes `update_costs` prefer the job's resolved model. It was confirmed live: the spark-1.2 row reads `muse-spark-1.2`. That fix is not yet merged.
4. **The repair covers only part of the damage.** The commit's repair function relabels rows where the resolved model extends the stored family (spark rows). It does not cover wonder or ember. Those two rows were corrected by hand with a guarded two-row UPDATE on 2026-12-12; the other spark rows were not touched. Follow-up: gh:#5851.
5. **Model catalog gap.** After `synlynk models discover`, `models list` still shows only the spark ids, although wonder and ember are accepted by `--model`. Not yet ticketed.
6. **A Codex job also stored `None,` as its model** (job-dbe3f5c2), so the attribution problem is not limited to Muse.
7. **Job record loss.** After the gh-write job, `synlynk logs --job job-022b5af1` reported "No job found" with no worktree or branch, while the ledger row remained.
8. **Job-state staleness.** The killed spark-1.2 job still reads `running` in `daemon_jobs`.

## Mechanics worth keeping

- Dispatch from a worktree of current `origin/main`. A stale main checkout lacks Muse's `billing.json` entry and fails with `HARNESS_BILLING_CONFIG_INVALID`.
- Use full model ids: `muse-spark-1.3`, `muse-spark-1.2`, `muse-wonder-1.0`, `muse-ember-1.0`, `muse-ember-1.1`. Run `synlynk models discover` first for wonder and ember.
- Briefs should avoid the phrases "pull request" and "GitHub issue" (they trigger gh-write inference). Say "commit locally only".
- Dispatch worktrees are sparse checkouts. Use `pytest -q`, never `-v`.

## Outcome

PR #5853 (merged 2026-12-12, `7efb96c8`) records `calibration_overrides.muse` in `.synlynk/policy.json` (scope implement, test, gh_write; review excluded) and makes `capability_regen.py` preserve it. No routing changed, and `CAP_GH_WRITE` for Muse was already `True` on main and was left unchanged. Muse was already a fallback for those three task types, and `shadow_only_harnesses` still blocks only review and approve. Reviewed cross-harness (Codex implemented, Grok reviewed).

## Open decisions (owner)

- Whether to turn the scoped override into a measured promotion. PR #5853 records a reviewed override only (implement, test, gh-write; review excluded). A measured promotion still needs 5 merged jobs per task type.
- Whether the cost-cap breach should count toward the "2 consecutive failures" stop rule. It was left undefined, and the ladder stopped after the spark-1.2 overrun.
- Ember and Wonder rates, which need a verified source before a `model_rates.json` row is added.
- Whether to qualify the review role later through the parked shadow-review automation (gh:#5850).

## Related

gh:#5821, gh:#5848, gh:#5850, gh:#5851, gh:#2590.
