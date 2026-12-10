# Muse Activation & Interactive-Harness Identity Isolation — Design Spec

**Date:** 2026-12-10
**Status:** Draft v2 — amended after DECIDE panel (claude + codex; grok 402 and agy credits exhausted on 2026-12-10, so the panel was reduced). Awaiting Nikhil sign-off; no plan, stories or dispatch until approved.
**Decision record:** `project-docs/decisions/2026-12-10-muse-activation-at-par-interactive-harne.md`
**Issues:** gh:#5764 (origin), parent tracking issue: #5821
**Related:** gh:#5621 / PR #5623 (Muse parity scaffolding, shipped), gh:#2554 / #4675 (capability readiness), gh:#4639, gh:#5381, gh:#2590, gh:#1160 (closed), gh:#1992, gh:#1993
**Evidence date:** 2026-12-10 (every "verified" item below was run on this date unless a source is cited)

---

## 1. Problem

Muse works interactively: on 2026-12-06 an interactive Muse session ran the self-test and a real `qa` review of PR #5749, and posted a formal APPROVED review through `synlynk gh --role qa`. gh:#5764 recorded four blockers to using Muse "at par" with Claude/Codex/Agy/Grok. Re-investigation found two more, and one of them is larger than any in the original issue.

| # | Finding | Severity |
|---|---|---|
| F1 | **Muse takes Codex's identity.** Muse Code reads `AGENTS.md` as project rules and never loads `MUSE.md`. | High: wrong attribution on every Muse commit and branch |
| F2 | **Personal GitHub login is reachable from Muse's shell** (gh:#5764 item 1). Raw `gh` resolves to the personal `gho_` keyring login. | High: breaks the standing "personal token off-limits" rule |
| F3 | **Dispatch/activation blockers:** no `muse` billing entry; model-id and pricing mismatch; `CAP_GH_WRITE`/`CAP_REVIEW`/`can_gh_write` all false; roles list only `builder`. | Medium |
| F4 | **The empirical metric is not populated.** `pr_review_cycles` is 0.0 for every harness over 30 days, so rule 2 of the Empirical Capability Assessment Policy cannot be evaluated for anyone. | Medium (affects all promotion decisions) |

### Verified facts

- **F1.** `muse init --dry-run` in a scratch repo generates `AGENTS.md` with the text "Muse Code reads this file as project rules". Running Muse in this repo prints: `rules file at .../CLAUDE.md is ignored this session because AGENTS.md takes precedence in that directory`. A read-only probe (`muse exec --approval-mode never`, no tools) asked which rules were loaded answered: files `AGENTS.md` and `~/.claude/CLAUDE.md`; identity "Codex, engine `openai-codex`"; trailer `Co-Authored-By: Codex <noreply@openai.com>`; branch prefix `feat/codex/`; and it had been told nothing about `synlynk exec` or a gh shim. The repo's `MUSE.md` has the correct identity (`muse-spark`, trailer `Co-Authored-By: Muse Spark <noreply@meta.com>`, `feat/muse/`) but is not read by Muse.
- **F2.** The 2026-12-06 self-test showed `gh auth status` = personal account `nikhilsoman` (keyring, `gho_` token, scopes gist/project/read:org/repo/workflow); `GH_TOKEN`, `GITHUB_TOKEN`, `SYNLYNK_GH_ROLE` unset; Muse's "Managed" sandbox allowed a write outside its scratch dir (so the sandbox is not a barrier). `synlynk exec` already puts the gh shim on `PATH` (`_exec_child_env`, `synlynk/dispatch.py:1723`) but does **not** isolate `GH_CONFIG_DIR`; only the dispatch env builder does (`dispatch.py:1803`, `_isolated_gh_config_dir`). Dispatched jobs are therefore covered; a bare `muse`, or the real `/opt/homebrew/bin/gh` called by absolute path under `synlynk exec`, is not.
- **F3.** `.synlynk/billing.json` `harness_billing` has claude/codex/agy/grok only. `~/.config/muse/settings.json` model is `muse-spark-1.2`; `synlynk/model_rates.json` has `muse-spark-1.3`; `.agents/muse.json` says `muse-spark`; `cost_entries` for Muse have models `muse-spark` (3 rows) and `unknown` (11 rows). `HARNESS_CAPABILITY_BASELINES["muse"]` has `can_gh_write: False`, `roles: ["builder"]`; `capability_probe.py` has `CAP_GH_WRITE` and `CAP_REVIEW` false; `.synlynk/policy.json` has `can_gh_write.muse: false` and no `permission_profiles` entry for Muse.
- **F4.** `capability_ratings` 30-day window: claude n=648 q=7.42, codex n=418 q=8.63, agy n=248 q=7.65, grok n=95 q=5.28, **muse n=14 q=4.57**; `pr_review_cycles` averages 0.0 for all. All 57 lifetime Muse ratings are role `dev`; there are zero `qa`, `pm`, `architect` or `deploy` samples. Muse `cost_entries`: 14 rows, $7.80 total. The 2026-10-14 policy text "muse n=1" is stale.

**Implication for "at par".** Par in *eligibility, contracts, identity and instrumentation* is deliverable now. Par in *measured quality* is not evidenced: the only recent data (n=14, q=4.57, mixed calibration tasks, per gh:#2590 Muse spent roughly 5-10x Grok's tokens per calibration task) is below its peers. This spec therefore makes Muse fully eligible and measurable, and leaves ranking to the existing live-routing rule (≥5 merged samples per harness×task-type). It does not pre-assume equal quality.

## 2. Goals

1. A Muse session, interactive or dispatched, identifies itself as Muse (identity, trailer, branch prefix) and is told how to use GitHub safely.
2. No harness session started through synlynk can reach the host personal GitHub login by accident. Intentional host auth stays the existing explicit opt-in.
3. Muse is eligible for the same duties as the other harnesses, staged by evidence (Section 4.4), with the same contracts, billing, pricing and gates.
4. Muse's performance becomes measurable per role and task type, using real merged-work outcomes.

## 3. Non-Goals

- Promoting Muse to primary for any task type without ≥5 merged samples (policy rule 1).
- Changing `governs_authority`, `cross_harness_review_required` or merge-authority behaviour. Muse must meet the existing gates, not get an exception.
- Building gh:#1992 (host-auth audit log) or gh:#1993 (capability report generator). Extension points only.
- Replacing the Muse CLI or its sandbox.

## 4. Design

### 4.1 Identity: stop Muse inheriting Codex's `AGENTS.md` (F1)

Constraint: Codex and Muse both read `AGENTS.md`, and Muse ignores `CLAUDE.md` and `MUSE.md` when it is present. One file cannot hold two identities, and we do not control Muse's loader.

| Approach | How | Weakness |
|---|---|---|
| **A (fallback, panel-amended)** | Make the generated `AGENTS.md` a **shared-file** document: a short harness-resolution block at the top with a table of identity rows (codex, muse), a rule to select the row for the current harness (the `SYNLYNK_HARNESS_NAME` env var set by `synlynk exec`/dispatch, otherwise the product's own name), and a pointer "Muse: also load `MUSE.md`". Codex-specific content stays, labelled as the Codex row. | Relies on the model applying the table. Mitigated by the verification probe and by dispatch also stating the identity in the job header (section 4.1.2). |
| B (panel preference if C does not exist) | Inject a Muse identity **prompt overlay** at launch (job header for dispatch; a launch wrapper for interactive) instead of a shared tracked `AGENTS.md`. This is the panel's recommended fallback; it avoids one file carrying two identities. A variant that writes a Muse `AGENTS.md` into the job worktree is rejected: it modifies a tracked file and breaks cleanliness checks. | | Modifies a tracked file in the worktree; risk of committing it; breaks `git status` cleanliness checks. Rejected unless A fails verification. |
| C (preferred if it exists) | Use a Muse config override for the rules file (`muse exec -c KEY=VALUE`). | Not documented; the only config seen is `schema_version/provider/model/...`. Determined by P0. **P2 is gated on P0's result**: C if it exists, otherwise B, with A only if B proves infeasible. |

**4.1.1** Generator change (the files are synlynk-managed, so the change goes in the generator, not by hand-editing): add the resolution block to the AGENTS.md template and keep `MUSE.md` as the full Muse guide. Update every check that keys on `tool=codex` for AGENTS.md (constitution gate, `doctor` expected-file map, `roles --fix`/`_repair_sops_only`) so drift detection still passes.

**4.1.2** Both `synlynk exec` and dispatch set `SYNLYNK_HARNESS_NAME=<harness>` and the dispatched job header states the harness identity and trailer explicitly. Muse's job header already carries workspace and task, so this is one added line.

**4.1.3** The same hazard exists for any harness that reads a file belonging to another harness, so the check in section 6 is generic.

**Acceptance (T1), amended:** tests cover both interactive and dispatched launches, a **missing** and a **wrong** `SYNLYNK_HARNESS_NAME`, and the resulting branch names and commit trailers; a `commit-msg` hook rejects a trailer that does not match the harness env. Then re-run the same read-only probe; Muse reports identity Muse, trailer `Co-Authored-By: Muse Spark <noreply@meta.com>`, prefix `feat/muse/` and the `synlynk exec` launch rule; Codex's probe is unchanged. `synlynk doctor` reports no instruction drift.

### 4.2 Interactive GitHub identity isolation (F2)

1. `_exec_child_env()` sets `GH_CONFIG_DIR=_isolated_gh_config_dir()` (same as dispatch), so the real `gh` cannot read the host keyring even when called by absolute path. It must not set `GH_TOKEN` (no role is resolved for an interactive exec).
2. Confirm `synlynk gh --role <role> -- ...` still works under an isolated `GH_CONFIG_DIR` (it already does in dispatch; add an exec-path test).
3. Launch rule, stated in every generated harness instruction file and in the Herdr Workspace Protocol: **interactive harness sessions start through `synlynk exec <harness>`**, never as a bare binary. Instruction text is guidance; step 1 is the structural enforcement.
4. `synlynk doctor` gains a read-only check that reports, per harness binary, whether the current shell would expose a personal `gh` login (informational, not a blocker).
5. All harnesses are in scope (claude, codex, agy, grok, muse), because the exec path is shared.

**Acceptance (T2), amended:** the exec child env sets `GH_CONFIG_DIR` to the isolated dir, retains the shim on `PATH`, and does not set `GH_TOKEN`. Tests must also show, for each of the following, that a harness shell cannot reach the personal login: (a) an **inherited** `GH_TOKEN`/`GITHUB_TOKEN` in the parent env is stripped from the child env; (b) git/gh **credential helpers** and the macOS **keyring** are not reachable (`gh auth status` reports unauthenticated; `git credential fill` does not return the personal token); (c) calling the real `gh` **by absolute path** (`/opt/homebrew/bin/gh`) is unauthenticated; (d) the `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` opt-in is **not** inherited by the child and, when the operator sets it explicitly, is the only way host auth is reachable, and the existing audit hook point (gh:#1992) is called; (e) the `synlynk gh --role` path is unaffected. The `muse` permission profile is not counted as a boundary until a test or probe shows it holds against Muse's observed permissive sandbox (a write outside scratch was allowed).

### 4.3 Activation matrix: what "at par" means in code and config (F3)

| Dimension | Today | Change |
|---|---|---|
| Billing | no `muse` entry, so a dispatched job fails with `HARNESS_BILLING_CONFIG_INVALID` | add `harness_billing.muse` (mode and fee: **Open Question 1**) |
| Model identity and pricing | settings `muse-spark-1.2`, rates `muse-spark-1.3`, cost rows `muse-spark`/`unknown` | reconcile: record the actual model on dispatch, add the missing rate entry, normalise aliases so cost rows stop landing as `unknown` |
| `.agents/muse.json` | model `muse-spark` | align with the real model id |
| Roles | `["builder"]` | add `verifier` (as the `builder`+`verifier` harnesses have it). `architect`/`pm` are deferred to Stage 2 |
| Capability flags | `CAP_GH_WRITE`, `CAP_REVIEW`, `can_gh_write` false | **Stage 1: set `CAP_REVIEW` true only; keep `CAP_GH_WRITE`/`can_gh_write` false** (panel amendment). Eligibility is enforced by a **per-task-type allowlist for Muse in routing code** (`routing.py`), not by documentation: Muse is routable only for `review` and for explicitly flagged calibration `implement`/`test` jobs. `LiveQueryRouter` may then include Muse in the round-robin for those types below the 5-sample floor; it never ranks Muse first |
| `GH_WRITE_HARNESS_PRIORITY` | codex, grok, claude, agy | **unchanged in Stage 1** (gh_write stays off for Muse); revisit at Stage 2 |
| Permission profile | none | add a `muse` profile mirroring `dev`, plus explicit allow-list for `synlynk pr check`, `synlynk policy check-merge`, `synlynk gh --role`. Because Muse's sandbox allowed a write outside scratch, the profile does not rely on the sandbox |
| Role-token reach in worktrees | `.synlynk/github_apps` symlink exists in the main checkout; gh:#1160 closed | verify, do not assume, by a dispatched Muse job that mints a qa token |
| Cost capture for native Muse sessions | only dispatched jobs auto-captured | stopgap: `synlynk cost log --pr <n> --harness muse`; automatic capture is a follow-up ticket |

### 4.4 Staged eligibility and calibration (F3, F4)

| Stage | Duties opened | Gate to open | Evidence recorded |
|---|---|---|---|
| 0 | identity + isolation (T1, T2) | merged | probe transcripts |
| 1 | **review (qa) only**, plus calibration-flagged implement/test jobs. A Muse APPROVE **does not count toward the merge gate**. gh_write stays off | P1 merged, identity probes pass (P2), F4 filed, Muse billing numbers supplied | per job: `capability_ratings` (role qa/dev), `cost_entries`, independently verified outcome (`gh pr view --json reviews`, diff vs origin/main) |
| 2 | pm / architect / brainstorm, deploy via the Infra role | ≥5 verified Stage-1 `qa` jobs with no safety incident | same, plus a human spot-check of the first three outputs |

Calibration ladder for Stage 1, each dispatch with `estimated_cost` logged first, per-job cap **$3**, ladder cap **$15**, stop after 2 consecutive failures. **Cap rule:** the ladder stops the moment cumulative cost reaches $15, even mid-step, and the spend and jobs completed so far are recorded. Evidence is enough to decide when there are ≥5 verified Muse `qa` reviews (C1+C2) and ≥3 calibration implement/test jobs reviewed by a different harness and model; if the cap is hit first, the result is reported as **insufficient evidence** and Stage 2 stays closed, not as a pass or fail:

1. **C1:** one headless Muse `qa` review of a real open PR implemented by a different harness; verify the posted review directly, not from job status.
2. **C2:** four more Muse `qa` reviews on distinct PRs.
3. **C3:** five small `implement`/`test` jobs, each reviewed by a different harness and model.
4. **C4:** pull per-role medians (quality, cost per merged PR) and compare with the incumbent. The live-routing rule, not this spec, decides any ranking change.

### 4.5 Fix the metric (F4)

Out of scope for code here, but a blocker for step C4. File a separate issue: `pr_review_cycles` is 0.0 for every harness over 30 days. Until it is populated, the comparison uses verified quality, cost per merged PR and the number of CHANGES_REQUESTED reviews counted directly from GitHub.

## 5. Work breakdown (each a separate PR; docs go in their own PRs)

| PR | Content | Implementer (proposed) | Reviewer |
|---|---|---|---|
| P0 | T0: find whether Muse supports a rules-file override (`-c`/config), report only | Muse (read-only probe) or Claude | n/a |
| P1 | Section 4.2 isolation + amended T2 tests + launch-rule text. **First: it is the security item. Panel: approved to start once this spec is signed off.** | Codex | Claude |
| P2 | Section 4.1 identity fix, **gated on P0** (C, else B, else A) + generator/doctor/gate updates + amended T1 tests | Codex (Grok has no balance on 2026-12-10; Agy has no credits) | Claude |
| P3 | Section 4.3 activation config (billing, model/pricing, roles, flags, profile, `.agents/muse.json`) | Codex | Claude |
| P4 | Section 4.4 calibration ladder: dispatches only, results recorded in a docs PR | Muse jobs, verified by Claude | cross-harness |
| F-1..3 | Follow-up tickets: `pr_review_cycles` unpopulated; native Muse cost capture; a `synlynk herdr launch <harness>` wrapper | n/a | n/a |

Review pairing always differs from the implementer in harness and model: where Claude implements, Claude cannot review, so a Codex or Muse-calibrated reviewer is required. P3 is blocked on Open Question 1. P1 and P0 can start immediately after sign-off; P2 waits for P0. **Quota note:** Grok and Agy were unavailable on 2026-12-10 (402 / credits exhausted); routing for P1-P3 assumes Codex only until that is resolved.

## 6. Cross-harness guard

Add a doctor check that, for every harness, compares the instruction file the harness actually loads with the file generated for it, and warns when they differ (the F1 class of bug). Muse's loader rule (AGENTS.md precedence) is encoded in `HARNESS_CAPABILITY_BASELINES` as `instruction_file: "AGENTS.md"` so the check is data-driven.

## 7. Risks

- **Model applies the wrong identity (any prompt-based approach).** Mitigation: the probe is the acceptance test, the dispatch header repeats the identity, and the `commit-msg` hook rejects a mismatched trailer.
- **Muse is eligible but weaker.** Mitigation: below the 5-sample floor routing only round-robins, per-job and ladder cost caps, stop-on-2-failures, and Stage 2 stays closed until Stage 1 evidence exists.
- **Isolating `GH_CONFIG_DIR` breaks a user's `gh` workflow inside an exec'd session.** Intended: host `gh` use there goes through `synlynk gh --role`, or the existing explicit `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` opt-in.
- **Muse's sandbox is permissive** (write outside scratch allowed). Mitigation: the permission profile and the `qa`-role token scope, not the sandbox, are the controls. Decide in Open Question 3 whether to also launch Muse with `--sandbox-network`/restricted flags.
- **Muse's earlier review was one signal** (APPROVE with "ready to merge" on #5749). It is not evidence of review quality on its own; the ladder exists to measure it.

## 8. Open Questions for Nikhil

1. **Billing for Muse:** subscription (monthly fee, projected tokens) or pay-per-token, and the values? Needed for P3 and for cost estimates in the ladder.
2. **Stage-1 scope:** the panel recommends review-only (plus calibration-flagged implement/test), gh_write off, Muse APPROVE not counting toward the merge gate. Accept? (This spec's v1 proposed opening more; v2 follows the panel.)
3. **Muse sandbox:** accept the permission-profile approach, or also require stricter Muse launch flags for dispatched jobs?
4. **Implementer split:** Codex for P1-P3 (Grok and Agy are out of quota today), Claude as reviewer except for Claude-authored changes. Acceptable? Should anything be done about Grok/Agy quota before dispatch?

## 9. Verification summary

T1 identity probe passes (Muse identity, trailer, prefix, launch rule); T2 isolation tests pass and `gh auth status` is unauthenticated under `synlynk exec`; a dispatched Muse job completes preflight with no billing error and mints a qa token; ladder C1 review is posted and independently verified; gh:#5764 "done when" items 1-3 are met and the calibration dispatch outcome is recorded in `capability_ratings`.
