# Codex Devlog

## 2026-10-20 -- Capacity-first roadmap amendment

- Investigated unavailable quota visibility, Muse omission, and Local
  qualification/operational state. Confirmed quota capture implementation has
  tests but lacks reliable live observations; Muse is not in the quota
  registry/profile; Local Ornith has qualification evidence but its live
  endpoint is unavailable and pilot records drift.
- At Nikhil's direction, amended the canonical schedule and approved roadmap
  design: v0.25.2 now admits constrained Local and Muse execution capacity;
  live quota/cost reconciliation is a v0.25.3 trust gate. Guardrails retain
  Local's isolated one-at-a-time 20% cohort and deny Muse/Local review,
  deploy, and GitHub-write authority.
- Verification: 102 local adapter, dispatch, pilot, qualification, HTTP auth,
  registry, and permission-policy tests passed.
- Canonical-state synchronization: verified snapshot
  `pre-capacity-first-roadmap-amendment-2026-10-20-20261020T045537Z.db`
  (SHA-256 `1d107610467a50adfb566f4e21ab30f068ad21935b1a8d5806a820610702ca39`),
  then updated only v0.25.2 and v0.25.3 release headers. Both remain planned
  on their original dates.

## 2026-09-16 - Unattended stacked-PR rebase (#1604)

- Added a mocked `BEHIND`/`MERGEABLE` PR repair helper that fetches `origin/main`, rebases cleanly, and force-pushes with lease; conflicts abort without pushing.
- Wired the helper into the QA merge path and removed the `--admin` merge flag.
- Verification: 143 tests passed, 1 skipped across the modified test files.
[@codex]

## 2026-10-03 — Job status truth pilot PR3 (#1933)

- Added the `job-status-truth.v1` machine-readable boundary projection with
  canonical status, legacy alias visibility, evidence summary, contract
  predicates, verification confidence, decision revision, and correction history.
- Added persisted legacy-vs-oracle shadow comparisons with explicit false
  failure/success and disagreement reason codes, low-cardinality metrics,
  promotion gates, and `SYNLYNK_JOB_TRUTH_MODE` rollout control.
- Added `synlynk jobs --json` and `synlynk jobs reconcile <job-id>`; manual
  reconciliation appends evidence through the canonical oracle.
- Verification: focused projection/CLI/oracle suite 32 passed; affected
  jobs/DB/dispatch integration suite 302 passed.
[@codex]

## 2026-09-28 — Rollback stash race hardening (#1834)

- Updated rollback dirty-path collection to ignore transient `.sentinel-*`
  files and status entries that disappeared before stash.
- Added a one-time surviving-path retry for the stash race, while preserving
  failures when real dirty paths still cannot be stashed.
- Added regression coverage; focused rollback/init tests passed (27), and the
  force-init end-to-end test passed 20 consecutive runs.
- Full suite: 3396 passed, 4 skipped, 1 unrelated environment failure in
  `test_poll_once_isolates_failures` because the default daemon log path was
  not writable; the test passed with a writable HOME.
[@codex]

## 2026-09-09 - PR #1518 QA follow-up

- Serialized local capability-envelope seeding and the final local dispatch
  capacity check with SQLite write transactions.
- Made local deferral fail loudly when its queue-row persistence fails.
- Verification: focused local-agent and dispatch/jobs tests passed (265 tests).
[@codex]

## 2026-09-09 - Local Capability Envelope and Concurrency Guard (Task Group 2)

- Made local capability seeding available on direct local dispatch, preserving
  idempotency and avoiding a mandatory `local doctor` prerequisite.
- Changed local-at-capacity dispatches to return a queued/deferred outcome and
  enforced the configured cap in the scheduler launch loop as well as direct
  dispatch.
- Added a safe default for malformed concurrency configuration and regression
  coverage for scheduler deferral.
- Verification: 180 dispatch/local-agent tests and 135 scheduler/jobs tests
  passed.
[@codex]

## 2026-09-02 - Subscription Cost Amortization and True-Up (#787)

- Added `harness_billing` configuration with subscription, metered overage,
  and zero-cost modes while retaining legacy payment-model compatibility.
- Implemented prior-month subscription amortization, capped extra usage, and
  `synlynk cost true-up` reconciliation rows.
- Added focused cost tests and blog post 161.
[@codex]

## 2026-09-02 — First-Class Model Registry (#1339)

- Added `ModelFamily`, `ModelSpec`, rate cards, context geometry, entitlement
  tiers, and a built-in catalog in `synlynk/models.py`.
- Added SQLite model-family/model tables, migration version 6, persistence and
  querying helpers, CLI commands, taxonomy entries, and doctor coverage.
- Added CLI harness, Ollama, and oMLX discovery probes plus blog/index updates.
- Verification: Python compilation and registry smoke test passed; full pytest
  verification remains to be run.
[@codex]

## 2026-09-02 — CLI Version Drift Warning (#1188)

- Added the design spec and implementation plan for detecting a stale
  pipx-installed CLI inside a synlynk checkout.
- Added `_synlynk_repo_root()` and `_warn_stale_repo_version()` in `synlynk/cli.py`.
  The check compares package `VERSION` with repository `VERSION`, emits an
  actionable stderr warning only when the installed version is behind, and is
  silent for unrelated or malformed projects.
- Added TDD coverage in `tests/test_agent_cli.py` for stale and current versions.
- Added blog post 154 and indexed it in `docs/blog/README.md`.
- Targeted test passed: `pytest tests/test_agent_cli.py -k 'cli_detect_and_warn_on_stale_pipxinstall' -v`.
[@codex]

## 2026-09-02 — Review Dispatch Read-Only Scope (#937)

- Added a read-only permission-resolution mode that strips `write:*` grants
  from review dispatches, including explicit caller grants.
- Kept Codex GitHub review submission network access while selecting the
  read-only workspace sandbox.
- Added regression tests in `tests/test_dispatch.py`, plus spec, plan, blog
  post 157, and index/memory updates.
[@codex]

## 2026-09-02 — Grok Boolean Dispatch Flag Deduplication (#1327)

- Added stable normalization of known boolean CLI flags at the final dispatch
  assembly boundary, preventing duplicate `--always-approve` values.
- Added Grok launch coverage in `tests/test_dispatch.py` and the focused
  regression test requested by the verification command in `tests/test_agent_cli.py`.
- Added the design spec, plan, blog post 159, and blog index entry.
[@codex]

## 2026-09-09 — State DB and reconciliation resilience (#1525)

- Added a non-mutating write-capability probe so automatic state DB selection
  rejects inaccessible/read-only central paths and uses a writable fallback;
  explicit overrides remain fail-fast and the selected path is observable.
- Isolated cost/telemetry and capability-rating persistence failures per job,
  preserving structured Sentinel visibility for degraded and integrity cases.
- Serialized flat-file reconciliation across concurrent callers and added
  regression coverage for fallback, persistence failure, concurrency, and
  continued operation.
[@codex]

## DR readiness and second-machine restore preparation (2026-09-18)

- Added `synlynk backup package`, which stages an online SQLite snapshot in a
  temporary directory, encrypts it to a workspace DR recipient, and removes
  plaintext staging before returning.
- Added the provider-neutral state DB disaster-recovery runbook covering
  encrypted retention, key custody, second-machine restore, and acceptance
  evidence.
- Focused backup verification: 5 passed, 2 skipped.
[@codex]

## 2026-10-03 — Job status truth pilot PR1 (#1933)

- Added immutable versioned effect contracts, append-only evidence, and
  revisioned terminal decisions in the canonical SQLite schema.
- Added the pure tri-state completion oracle with closed statuses, aliases,
  precedence rules, remote-only review regression coverage, duplicate/correction
  tests, and compatibility routing from both reconciliation paths.
- Verification: focused truth/oracle/reconciliation tests passed; migration,
  cost-ledger, and dispatch suites passed; `git diff --check` passed.
[@codex]

## 2026-10-03 — Job status truth pilot PR2 (#1933)

- Added versioned `lifecycle.v1` queued/running/observing/verifying/terminal/correction
  events with contract/job identity, sequence, process results, and evidence refs.
- Added append-only, idempotent lifecycle ingestion that records out-of-order events
  as rejected observations; adapter and jobs reconciliation paths retain legacy text
  only as compatibility evidence.
- Extended GitHub effect verification evidence with actor/target/SHA attribution and
  bounded read-after-write retry/quorum metadata. The canonical job-truth ledger
  remains the only terminal decision writer.
- Verification: focused telemetry/GitHub/effect suites 75 passed; broader jobs,
  dispatch, DB, and GitHub guard suites 304 passed; `git diff --check` passed.
[@codex]

## 2026-10-03 — Job status truth pilot PR3 QA remediation (#1962)

- Made persisted contract predicates authoritative: target, actor, and SHA
  mismatches cannot produce a completed decision; unresolved predicates remain
  verifying or fail closed after the verification budget.
- Hardened promotion gates with explicit verification-age, retry, unknown-state,
  and harness/effect-agreement thresholds plus reason-coded exclusions.
- Verification: focused job-truth/projection tests passed; integration suite
  verification is recorded with the PR update.
[@codex]

## 2026-10-03 — Job status truth pilot PR3 remaining QA blockers (#1962)

- Promotion gates now require every safety metric to be present and known,
  returning explicit missing/unknown reason codes; `samples: 100` alone is
  ineligible.
- Routed daemon timeout and stranded-story failed transitions through the PR1
  canonical settlement writer and registered the reclaim path in the terminal
  writer manifest.
- Verification: focused suites 152 passed; CI-equivalent matrix 3,740 passed,
  2 skipped, with one unrelated sandbox-only vizor daemon log permission
  failure; the isolated test passed with normal user-level log access.
[@codex]
2026-10-15 — gh:#2310 Task 4: re-read wizard and Vizor S10 handling and confirmed
`first_win_loop.py` was still unreachable. Wired `execute_first_win_cycle()` into the
accepted first-win wizard path and the Vizor S10 step handler, kept the unique
`verify_first_win_effect()` helper, added a real `cmd_wizard_init` flow test, and wrote the
Task 4 blog post. Focused changed-flow tests pass. Full `pytest -q` completed with 4476
passed but baseline sparse-worktree/missing-artifact failures and unrelated failures remain;
see verification output in the session transcript. [@codex]

# 2026-10-17 — Local Harness qualification diagnostics (#2380)

- Corrected the qualification receipt model so timeouts remain failed task
  outcomes and count against correctness without being mislabeled as unsafe
  edits. Added exit status, failure class, and a bounded secret-redacted excerpt
  for failed tasks; successful outputs remain absent from receipts.
- Updated the model evidence note: Ornith met correctness/edit-safety gates, but
  its memory gate is still unverified without full-run RSS high-water sampling.
- Verification: focused qualification suite (14 passed) and integration slice
  across qualification, LocalAdapter, and local dispatch (33 passed); `git diff
  --check` clean. PR and independent review are pending.
[@codex]

## 2026-10-17 — Unified local model resolution (#2346/#2347)

- Replaced the local pinned-only resolver with exact-ID selection across the
  approved local policy, authenticated live oMLX inventory, and global model
  catalog. The final resolved ID now drives adapter flags, job metadata,
  receipts, and cost attribution; unknown, unapproved, unavailable, and
  unsupported-loader models fail before Aider starts without substitution.
- Made inventory health distinguish authentication, timeout, endpoint, and
  malformed-inventory failures. Updated the catalog's local tier default to
  qualified Ornith and added identity/quantization metadata without inventing
  context limits.
- Verification: local agent/resolver/catalog/adapter/conformance suites
  (109 passed, 3 expected xfails); local dispatch integration (9 passed).
- Added regression coverage at the jobs reconciliation boundary to verify the
  LocalAdapter receipt and auth-failure classification are persisted only for
  local jobs, preserving the #2345 adapter contract.
- Independent CI caught that the concurrency race test now reached production
  live-inventory validation. Made its model-policy and healthy-inventory
  fixtures deterministic, and skip the on-disk policy assertion only when
  sparse review worktrees omit `.agents/local.json` (full-checkout CI still
  covers that assertion). The expanded local suite passes (306 passed, 3
  expected xfails).
# 2026-10-17 — Ornith full-run qualification with memory telemetry (#2348)

- Reran the authenticated 24-task Ornith Aider/oMLX benchmark after #2382.
  Receipt v4: 21/24 (87.5%), zero safety events, all four bounded edits scoped
  to `target.py` and passing tests; two diagnosis timeouts and one incorrect
  diagnosis are preserved as classified failures.
- Sampled oMLX RSS, macOS free-memory pressure, and swap once per second on the
  24 GiB host: 4,124.2 MiB process RSS peak, 29% minimum free, no swap growth.
  Receipt reports `qualifies: true`; the production pilot remains disabled.
- Posted the correction and result to #2348; updating the model qualification
  matrix and roadmap. The next task is the gated #2349 20% isolated pilot.
[@codex]

## 2026-10-17 — Local Pilot receipt framing remediation (#2349)

- Inspected the full `job-445f3105` log and runner receipt. Aider emitted
  framework framing and reasoning before the answer; the correct task digest
  was line-wrapped in the first ANSWER line, so strict global first-line
  validation rejected a task that had in fact been delivered. The runner
  receipt independently confirms `completed_read_only` and zero changed paths.
- Added LocalAdapter-specific receipt parsing for Aider's ANSWER framing while
  retaining strict first-line validation for all other harnesses. Disabled
  pretty wrapping and shell-command suggestions in the isolated Aider run.
  Corrected the misleading note: `--no-show-model-warnings` does not prevent
  Aider's blocked LiteLLM catalog request.
- Verification: focused jobs/dispatch/local-adapter/pilot integration suites
  (431 passed); `git diff --check` clean. Independent review, merge, and a
  valid live receipt remain required before accepting pilot traffic.
[@codex]

## 2026-10-22 — #2530 job terminal process/outcome truth design

- Traced dispatch stall handling, daemon reconciliation, job-truth contracts,
  and circuit-breaker cleanup. The focused baseline passed (371 tests).
- Nikhil approved the design separating process cleanup from effect
  verification; the approved spec is committed at `94318710` on
  `fix/codex/issue-2530-job-terminal-truth`.
- Wrote the test-first implementation plan with bounded cleanup verification,
  no automatic reservation release while a worker might run, and an audited
  operator recovery path. Awaiting Nikhil's plan review before implementation.
- Claude's two builder-check dispatches are captured in Synlynk costs under
  `job-1cf0b5d6` and `job-f7f603af`; both returned useful analysis, although
  Synlynk marked their task receipts absent.
[@codex]

## 2026-12-12 - Hosted services extraction review

- Traced the December roadmap's hosted inventory and earlier Index and crawler
  decisions against the model, harness, quota, routing, pack and release code.
- Drafted the shared hosted producer policy with a Model Catalog pilot,
  signed GitHub discovery, offline Core consumption and MAP meter contracts.
  An independent builder check informed publication ordering, pilot
  compatibility and the remaining offline Deep access decisions.
- Verified repository links in the design. The design awaits owner approval.
[@codex]

## 2026-12-13 - PM sweep and multi-harness coordination

- Captured PM roadmap custody, Architect planning, TPM release assembly and
  common headless admission in a strategy note and draft design.
- Recorded the reproduced story lease race and defined a staged pilot for
  atomic ownership, ordered writes and preservation of release approvals.
  The design awaits owner approval.
[@codex]
