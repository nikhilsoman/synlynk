# Muse Activation & Interactive-Harness Identity Isolation — Design Spec

**Date:** 2026-12-10
**Status:** Draft v3 — amended after the DECIDE panel (claude + codex; grok 402 and agy credits exhausted) and after Nikhil's owner decisions of 2026-12-10 (below). Awaiting sign-off of v3; no plan, stories or dispatch until approved.
**Owner decisions 2026-12-10 (override the panel where they differ):**
1. Muse billing is **subscription, US $8/month** (`muse usage` reports tier "Muse Code High Usage" with allowance windows in percent, not tokens).
2. **Onboard Muse immediately and at par for implement, test and gh_write**; the owner accepts the token-burn risk, provided the **non-authoring review gate is strictly guarded**. This replaces the panel's review-only Stage 1.
3. Codex implements P1-P5 (as proposed); Claude reviews except for Claude-authored changes. Shadow thresholds and spend caps accepted as proposed.
5. **Muse's models belong in the catalog.** Nikhil confirmed Muse has a `/model` command listing wonder-1.0, ember-1.0, spark-1.3 and spark-1.2. The catalog gap is in scope (finding F5, Section 4.3) and discovery reads Muse's own provider-catalog cache.
4. **Muse reviews and merges are shadow/advisory.** Muse is the shadow reviewer for Codex- and Claude-implemented PRs; if its outcomes match the binding reviewer's, it is upgraded (Section 4.4).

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
| F5 | **Muse has no model-catalog discovery.** Muse is registered in none of the discovery paths, so the catalog holds a single stale row and `unknown`. | Medium: wrong pricing, `unknown` cost rows |
| F4 | **The empirical metric is not populated.** `pr_review_cycles` is 0.0 for every harness over 30 days, so rule 2 of the Empirical Capability Assessment Policy cannot be evaluated for anyone. | Medium (affects all promotion decisions) |

### Verified facts

- **F1.** `muse init --dry-run` in a scratch repo generates `AGENTS.md` with the text "Muse Code reads this file as project rules". Running Muse in this repo prints: `rules file at .../CLAUDE.md is ignored this session because AGENTS.md takes precedence in that directory`. A read-only probe (`muse exec --approval-mode never`, no tools) asked which rules were loaded answered: files `AGENTS.md` and `~/.claude/CLAUDE.md`; identity "Codex, engine `openai-codex`"; trailer `Co-Authored-By: Codex <noreply@openai.com>`; branch prefix `feat/codex/`; and it had been told nothing about `synlynk exec` or a gh shim. The repo's `MUSE.md` has the correct identity (`muse-spark`, trailer `Co-Authored-By: Muse Spark <noreply@meta.com>`, `feat/muse/`) but is not read by Muse.
- **F2.** The 2026-12-06 self-test showed `gh auth status` = personal account `nikhilsoman` (keyring, `gho_` token, scopes gist/project/read:org/repo/workflow); `GH_TOKEN`, `GITHUB_TOKEN`, `SYNLYNK_GH_ROLE` unset; Muse's "Managed" sandbox allowed a write outside its scratch dir (so the sandbox is not a barrier). `synlynk exec` already puts the gh shim on `PATH` (`_exec_child_env`, `synlynk/dispatch.py:1723`) but does **not** isolate `GH_CONFIG_DIR`; only the dispatch env builder does (`dispatch.py:1803`, `_isolated_gh_config_dir`). Dispatched jobs are therefore covered; a bare `muse`, or the real `/opt/homebrew/bin/gh` called by absolute path under `synlynk exec`, is not.
- **F3.** `.synlynk/billing.json` `harness_billing` has claude/codex/agy/grok only. `~/.config/muse/settings.json` model is `muse-spark-1.2`; `synlynk/model_rates.json` has `muse-spark-1.3`; `.agents/muse.json` says `muse-spark`; `cost_entries` for Muse have models `muse-spark` (3 rows) and `unknown` (11 rows). `HARNESS_CAPABILITY_BASELINES["muse"]` has `can_gh_write: False`, `roles: ["builder"]`; `capability_probe.py` has `CAP_GH_WRITE` and `CAP_REVIEW` false; `.synlynk/policy.json` has `can_gh_write.muse: false` and no `permission_profiles` entry for Muse.
- **F4.** `capability_ratings` 30-day window: claude n=648 q=7.42, codex n=418 q=8.63, agy n=248 q=7.65, grok n=95 q=5.28, **muse n=14 q=4.57**; `pr_review_cycles` averages 0.0 for all. All 57 lifetime Muse ratings are role `dev`; there are zero `qa`, `pm`, `architect` or `deploy` samples. Muse `cost_entries`: 14 rows, $7.80 total. The 2026-10-14 policy text "muse n=1" is stale.

- **F5.** `synlynk models` discovery (`synlynk/models.py`) probes a harness three ways: a CLI list command (`CLI_MODEL_LIST_COMMANDS`: claude, agy, grok only), a config reader (`_CONFIG_MODEL_READERS`: codex only), else `_curated_rows`, which filters `BUILTIN_MODEL_CATALOG` by harness. Muse is in none of them, and `BUILTIN_MODEL_CATALOG` has no Muse model entry (only the static tier map at `models.py:163,171`, which names `muse-spark-1.3`). Muse has no `muse models` subcommand, but it **does** have an interactive `/model` command (corrected on 2026-12-10 by Nikhil; my first draft wrongly said Muse has no listing surface). `/model` shows `muse-wonder-1.0`, `muse-ember-1.0`, `muse-spark-1.3` and `muse-spark-1.2` (selected). Muse also writes a machine-readable catalog cache at `~/.local/share/muse/model-catalog/<provider>__<profile>.json` (`schema_version 3`, `source: provider_catalog`; rows carry `model_id`, `visibility`, `release_date`, `is_default`, `is_current`, `context_limit`, `output_limit`). Its visible rows are `muse-wonder-1.0` (**the provider default**, 2026-10-12), `muse-ember-1.1` (2026-10-08), `muse-ember-1.0`, `muse-spark-1.3` and `muse-spark-1.2` (the current one); the `-contributor`, `assetgen-*` and `muse-image-1.0` rows are hidden. `/model` omits `muse-ember-1.1`, so it filters by something the cache does not record (probably entitlement). `/model` cannot be used headlessly: `muse exec "/model"` was submitted as an ordinary prompt turn (a small unintended spend), and `muse model-profile show` accepts any id, including the nonexistent `muse-spark-9.9`, so it cannot validate one. `harness_models` in `state.db` therefore holds only `muse-spark-1.3` (status `stale`, source `execution_log`) and `unknown`; `muse-spark-1.2`, the id in `~/.config/muse/settings.json` and so the one an interactive Muse actually runs, was never registered, and neither were `muse-wonder-1.0`, `muse-ember-1.0` or `muse-ember-1.1`. All 14 recorded Muse jobs (and so the n=14, q=4.57 figure) are on the spark line, so **nothing is known about wonder or ember**. `model_rates.json` has only 1.3, with source "legacy hardcoded rate; no published vendor pricing page found". Muse was 1.4.25 earlier today and is 1.4.28 now, so the installed version also moves under us.

**Implication for "at par".** Par in *eligibility, contracts, identity and instrumentation* is deliverable now. Par in *measured quality* is not evidenced: the only recent data (n=14, q=4.57, mixed calibration tasks, per gh:#2590 Muse spent roughly 5-10x Grok's tokens per calibration task) is below its peers. This spec therefore makes Muse fully eligible and measurable, and leaves ranking to the existing live-routing rule (≥5 merged samples per harness×task-type). It does not pre-assume equal quality.

## 2. Goals

1. A Muse session, interactive or dispatched, identifies itself as Muse (identity, trailer, branch prefix) and is told how to use GitHub safely.
2. No harness session started through synlynk can reach the host personal GitHub login by accident. Intentional host auth stays the existing explicit opt-in.
3. Muse is eligible for the same implementation duties as the other harnesses immediately, with the same contracts, billing, pricing and gates; its **review and merge authority is shadow-only until evidence upgrades it** (Section 4.4).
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
| Billing | no `muse` entry, so a dispatched job fails with `HARNESS_BILLING_CONFIG_INVALID` | add `harness_billing.muse`: `payment_mode: subscription`, `monthly_base_fee_usd: 8.0`, `allow_extra_usage: false`, and `projected_monthly_tokens` set to a **provisional 10,000,000** (same as the Grok entry; the 14 jobs so far used about 2.5M input tokens in seven weeks, and at-par use will raise that). It is re-derived from the first two weeks of `muse usage` and cost rows (**Open Question 1**) |
| Model identity and pricing | settings `muse-spark-1.2`, rates `muse-spark-1.3`, cost rows `muse-spark`/`unknown` | **Catalogue all visible Muse models** (both spark ids plus wonder and ember, see below), dispatch passes an explicit model, and the model actually used is recorded on every cost row so `unknown` stops appearing |
| `.agents/muse.json` | model `muse-spark` | align with the pinned model id |
| Roles | `["builder"]` | add `verifier` (as the other `builder`+`verifier` harnesses have it). `architect`/`pm` stay deferred (Section 4.4) |
| Dispatch identity | job inherits Codex identity from `AGENTS.md` | the Muse job header states harness identity, trailer and branch prefix explicitly (this is the dispatched-job part of P2, shipped in P3 so onboarding is not blocked on P0) |
| Capability flags | `CAP_GH_WRITE`, `CAP_REVIEW`, `can_gh_write` false | `CAP_GH_WRITE` and `can_gh_write` **true** (owner decision). `CAP_REVIEW` true **only as shadow** (see 4.4): the capability probe records it as `shadow`, never as a binding review capability |
| Routing | muse in `not_yet_calibrated`; eligible for little | per-task-type allowlist in `routing.py`: Muse is routable for `implement`, `test`, `gh_write`, and `review` **in shadow mode only**. `LiveQueryRouter` round-robins it with the other eligible harnesses below the 5-sample floor and ranks it only once it clears that floor. It is never primary by decree |
| `GH_WRITE_HARNESS_PRIORITY` | codex, grok, claude, agy | append `muse` last, noting pending calibration |
| Permission profile | none | add a `muse` profile mirroring `dev` with an explicit allow-list for `synlynk pr check`, `synlynk gh --role`, and an explicit **deny** for `gh pr merge`, `gh pr review --approve` and `--request-changes`. The sandbox is not relied on (it allowed a write outside scratch); the profile counts as a boundary only once shown to hold against it |
| Role-token reach in worktrees | `.synlynk/github_apps` symlink exists in the main checkout; gh:#1160 closed | verify, do not assume, by the first dispatched Muse job minting a role token |
| Cost capture for native Muse sessions | only dispatched jobs auto-captured | stopgap: `synlynk cost log --pr <n> --harness muse`; automatic capture is a follow-up ticket |

**Catalog fix (F5), delivered in P3.**

1. Add `muse-spark-1.2` and `muse-spark-1.3` to `BUILTIN_MODEL_CATALOG` with `harness_binding="muse"`, so `_curated_rows("muse")` still registers them as a fallback when no cache is present.
2. Add a Muse **provider-catalog reader** to the discovery path (a new `probe_muse_catalog()` beside `probe_cli_harness`): read every `~/.local/share/muse/model-catalog/*.json`, register each row with `visibility == "visible"` as `discovery_source=provider_catalog`, carry `context_limit` and `output_limit` (1,007,997 / 128,000) into the context-window columns, and mark `is_default` and `is_current`. This makes **wonder-1.0, ember-1.0, ember-1.1, spark-1.3 and spark-1.2 all appear automatically**, and new models appear whenever Muse refreshes its cache. Also add a config reader in `_CONFIG_MODEL_READERS` for `~/.config/muse/settings.json` as a second source. Hidden rows are not registered. The cache path and schema are Muse internals, so the reader checks `schema_version` and falls back to curated rows with a doctor warning if it changes.
3. Add rate entries for `muse-spark-1.2` and `muse-spark-1.3` to `model_rates.json`. They are API-equivalent estimates (billing is a subscription), so `source` states that no vendor price is published and 1.2 reuses 1.3's figures as an assumption. **Wonder and ember get no invented rate**: they are catalogued as unpriced, their cost rows carry `api_equivalent_usd` null, and the doctor check reports them as unpriced rather than guessing.
4. Dispatch passes an explicit model. Default is the tier-map value `muse-spark-1.3`, the line the existing evidence covers; every catalogued model stays selectable. **Muse's own default is `muse-wonder-1.0`, so the model is a variable the calibration must record, not a constant.** `capability_ratings` already carries the model, so P4 includes a small model comparison (spark-1.3 versus wonder-1.0 on the same task types) inside the existing $30 calibration cap, and which model is the better default is decided from that data, not by this spec. P3 first verifies that Muse's `--model` (or `-c model=...`) applies under `provider: meta`.
5. `synlynk doctor` gains a catalogue-consistency check for **every** harness, not only Muse: the model in the harness's own config must exist in `harness_models` and in `model_rates.json`, and a harness with no discovery path (no list command, no config reader) is reported as "curated only, will go stale". This is the generic fix for the gap: today nothing notices when a harness's model drifts from the catalog.
6. Discovery is now self-updating as long as Muse refreshes its cache. Two honest limits remain: the cache is only as fresh as Muse's last run, and `/model` filters by entitlement the cache does not record. So a discovered model is registered as **discovered, not verified**; it becomes dispatchable by default only after one successful verified job. `synlynk models discover` also re-runs when `muse --version` changes.

### 4.4 Muse implementation at par; review and merge in shadow mode

**Implementation (immediate).** Once P3 is merged, Muse is dispatchable for `implement`, `test` and `gh_write` on the same terms as other harnesses. Every Muse-implemented PR still needs the existing **non-authoring cross-harness-and-model review** from a binding reviewer (not Muse), and `synlynk pr check` is unchanged.

**Review and merge: shadow only.** The non-authoring review gate stays strictly guarded by making Muse structurally unable to satisfy it:

1. **Comment-only.** A Muse review is posted as a GitHub **COMMENT** review prefixed `SHADOW (muse):` with an explicit verdict line (`WOULD-APPROVE` / `WOULD-REQUEST-CHANGES` / `WOULD-MERGE` / `WOULD-NOT-MERGE`). The Muse permission profile denies `--approve`, `--request-changes` and `gh pr merge`; a `synlynk` wrapper refuses those flags when `SYNLYNK_HARNESS_NAME=muse`. This matters because a role App APPROVE would otherwise satisfy GitHub's required non-author review.
2. **Excluded from gates.** `synlynk pr check` and `synlynk policy check-merge` ignore any review authored by the Muse harness when evaluating `cross_harness_review_required` and merge authority; a PR whose only approval is from Muse fails the gate. This is covered by a regression test (a PR with Muse as its only reviewer must be blocked).
3. **Scope.** Muse shadow-reviews PRs implemented by **Codex or Claude** (and other non-Muse harnesses) in parallel with the binding reviewer. It never sees the binding review before posting (the job brief contains neither). Muse's own PRs are reviewed by a binding non-Muse reviewer, not by Muse.
4. **Record.** Each shadow review is stored with PR, head SHA, Muse verdict, the binding reviewer's final verdict, cost and timestamps (a `shadow_reviews` table, or `capability_ratings` rows with `signal_source=shadow`, to be decided in the P5 plan).

**Upgrade criteria (proposed; Nikhil to confirm or change, Open Question 3).** Muse's review is upgraded to binding for the `review` task type when, over a window of **≥10 shadow reviews across ≥5 distinct PRs**:

- verdict agreement with the binding reviewer is **≥90%**; and
- there are **zero false approvals** (Muse WOULD-APPROVE where the binding reviewer found a blocking defect); and
- median cost per shadow review ≤ **$3**.

Disagreements are inspected individually, not just counted. A false approval resets the window. The upgrade itself is a small separate PR that cites the data and flips the shadow flag; merge-shadow (WOULD-MERGE) is upgraded separately and later, only after review has been binding for a window of its own, because merging is the higher-blast-radius action.

**Spend controls (owner accepts the burn; these bound it).** Per-job cap **$3**, shadow-review programme cap **$25 per week**, calibration implement/test jobs capped at **$30** in total, stop after 2 consecutive failures. If a cap is hit before the evidence criteria are met, that is reported as **insufficient evidence**, not a pass or a fail. Each dispatch logs `estimated_cost` first.

**Still deferred.** `pm`, `architect`, `brainstorm` and `deploy` (via the Infra role) are not opened; they need ≥5 verified samples after the `review` upgrade, per the empirical policy.

### 4.5 Fix the metric (F4)

Filed as gh:#5822. Until `pr_review_cycles` is populated, comparisons use verified quality, cost per merged PR, and the number of CHANGES_REQUESTED reviews counted directly from GitHub. Shadow-vs-binding agreement (4.4) is an additional, directly measurable signal that does not depend on it.

## 5. Work breakdown (each a separate PR; docs go in their own PRs)

| PR | Content | Implementer | Reviewer (binding) |
|---|---|---|---|
| P0 | Find whether Muse supports a rules-file override (`-c`/config); report only | Claude (read-only probe) | n/a |
| P1 | Section 4.2 isolation + amended T2 tests + launch-rule text. **Security item; start first.** | Codex | Claude |
| P3 | Section 4.3 activation config: billing, model catalog fix (both ids, config reader, rates, generic doctor check), roles, flags, routing allowlist, permission profile, dispatch identity header, `.agents/muse.json`. **This is what onboards Muse.** | Codex | Claude |
| P5 | Section 4.4 shadow mechanism: comment-only enforcement, gate exclusion + regression test, shadow record, `synlynk shadow-review` dispatch helper | Codex | Claude |
| P2 | Section 4.1 interactive identity fix, **gated on P0** (C, else B, else A) + generator/doctor/gate updates + amended T1 tests | Codex | Claude |
| P4 | Operate: dispatch Muse implement/test jobs and shadow reviews under the spend caps; results recorded in a docs PR | Muse jobs, verified by Claude | cross-harness |
| F | Follow-ups: #5822 `pr_review_cycles`; native Muse cost capture; `synlynk herdr launch <harness>` wrapper | n/a | n/a |

Order: **P1, P3 and P0 in parallel immediately after sign-off; P5 right behind P3; P2 when P0 reports.** Dispatched Muse work can begin as soon as P3 and P5 are merged, because dispatch already isolates `GH_CONFIG_DIR` and P3 puts the identity in the job header; P1 and P2 govern *interactive* Muse. Review pairing always differs from the implementer in harness and model; Claude cannot review Claude-authored changes. **Quota note:** Grok and Agy were unavailable on 2026-12-10 (402 / credits exhausted), so P1-P5 assume Codex only until that is resolved.

## 6. Cross-harness guard

Add a doctor check that, for every harness, compares the instruction file the harness actually loads with the file generated for it, and warns when they differ (the F1 class of bug). Muse's loader rule (AGENTS.md precedence) is encoded in `HARNESS_CAPABILITY_BASELINES` as `instruction_file: "AGENTS.md"` so the check is data-driven.

## 7. Risks

- **Muse is weaker and burns more tokens.** Evidence: 30-day quality 4.57 (n=14) versus 5.28-8.63 for peers, and gh:#2590 reported roughly 5-10x Grok's tokens per calibration task. The owner accepts this. It is bounded by the spend caps, by Muse-authored PRs needing a binding non-Muse review, and by routing that round-robins rather than favours Muse below the 5-sample floor.
- **A Muse review satisfying the merge gate by accident** (a role App APPROVE counts for GitHub). Mitigated by the comment-only wrapper, the permission-profile deny, and the gate exclusion with a regression test (Section 4.4 items 1-2). This is the control the owner asked to be strict; P5 is a precondition for dispatching any Muse review.
- **Model applies the wrong identity.** Mitigation: the dispatch header states identity and trailer, the `commit-msg` hook rejects a mismatched trailer, and the interactive fix is gated on P0.
- **Isolating `GH_CONFIG_DIR` breaks a user's `gh` workflow inside an exec'd session.** Intended: host `gh` use there goes through `synlynk gh --role`, or the existing explicit `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` opt-in.
- **Muse's sandbox is permissive** (write outside scratch allowed). The permission profile and role-token scope are the controls, and the profile is proven against the sandbox before it counts.
- **Shadow data is correlated with the binding reviewer** if Muse sees their output. Mitigated by briefs that exclude it. Agreement with one reviewer is also not proof of correctness; disagreements are inspected.
- **Subscription quota.** Muse spend is flat-fee, so burn shows up as quota exhaustion rather than dollars; the cost caps above are expressed in API-equivalent dollars for comparability.

## 8. Open Questions for Nikhil

1. **Provisional `projected_monthly_tokens` of 10M** for Muse: confirm, or give a figure. It affects cost estimates only, and is re-derived after two weeks of real use.

(Settled on 2026-12-10: subscription at $8/month; all visible Muse models catalogued from Muse's own cache with an explicit dispatch default and a wonder-versus-spark comparison in calibration; immediate at-par onboarding for implement/test/gh_write; shadow review and merge with the proposed upgrade thresholds and the $25/week shadow and $30 calibration caps; Codex implements P1-P5. Nothing else blocks sign-off.)

## 9. Verification summary

- P1/T2: isolation tests (inherited tokens, credential helpers and keyring, absolute-path `gh`, host-auth opt-in, role path unaffected) pass; `gh auth status` is unauthenticated under `synlynk exec`.
- P3: a dispatched Muse job passes preflight (no billing error), commits with the Muse trailer and branch prefix, mints a role token, and its cost row records a real model id (not `unknown`); `synlynk models list` shows every visible Muse model (wonder-1.0, ember-1.0, ember-1.1, spark-1.3, spark-1.2) with its context and output limits, none carrying an invented rate; `synlynk doctor` flags a harness whose configured model is missing from the catalog or rates.
- P5: a regression test shows a PR whose only review is from Muse fails `synlynk pr check` and `check-merge`, and that Muse cannot post `--approve`, `--request-changes` or merge.
- P2/T1: the identity probe reports Muse identity, trailer and prefix; Codex's probe is unchanged; `synlynk doctor` reports no instruction drift.
- P4: shadow reviews are posted as comment reviews and recorded against the binding verdict; the upgrade decision is made from that data, and the outcome is recorded in `capability_ratings`.
- gh:#5764 "done when" items 1-3 are met.
