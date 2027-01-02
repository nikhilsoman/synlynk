# T29 Minimal Vizor (GA Pilot View) & Agent Studio v1 Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the Minimal Vizor GA pilot view plus Agent Studio v1 for a non-owner pilot before GA on 4 January 2027: read-only Status, Jobs and Scorecard plus guarded read+write Agent Studio, with FinOps as a fast follow inside GA when schedule permits (otherwise immediately post-GA), followed by read+write Settings and Add workspace plus read-only Notices and Onboarding guide.

**Architecture:** One Vizor shell (`synlynk/viz/server.py`, `synlynk/viz/nav.py`, `synlynk/viz/chrome.py`) serves nine pages. Read-only pages render from `synlynk status --json` (`synlynk/status.py`), `state.db` (`daemon_jobs`, `capability_ratings`, `cost_entries`, `lane_registry`) and lane session state. Write pages go through `synlynk/viz/write_routes.py` with server-side diff preview, optimistic revision checks and atomic charter writes; governance, credential and policy fields stay read-only. The nine committed HTML mocks under `docs/brainstorm/t29-vizor-mocks/` are the visual contract for every page.

**Tech Stack:** Python, Vizor shell (`synlynk/viz/`), charter JSON (`synlynk/charter_schema.py`, `synlynk/agent_store.py`), roles file (`.synlynk/roles.yaml` via `synlynk/identity_roles.py`), GitHub App manifest flow, synthetic HTML/PNG mocks, pytest.

**Spec:** [Issue #6447](https://github.com/nikhilsoman/synlynk/issues/6447) (approved Approach A: minimal GA pilot plus staged fast follow; CLOSED), [GA public surface #6396](https://github.com/nikhilsoman/synlynk/issues/6396), design question #6424, FTUE spec #6455, studio stub #6041 (parent epic #6034), lane slice 1 (#6448 / #6450). Story 1:1 map: T29.1 = Status + Jobs, T29.2 = Scorecard, T29.3 = Agent Studio, T29.4 = FinOps, T29.5 = Settings + Add workspace + Notices + Onboarding guide.

## Global Constraints

- Docs-scope plan only: this change adds the plan document and zero implementation code. Each task below is tests-first at implementation time: add the listed test file before the route or view code, then run the listed `pytest -q` gate. Never use `pytest -v`.
- Offline verification for every task: zero external network calls, zero live GitHub requests, and zero external background daemons. Fixture-backed tests for Tasks 1, 2, 4, 5 and Task 3's unit/handler checks run without a browser; Task 3 additionally requires one offline headless-browser end-to-end test (see Review Focus and Task 3 for offline browser prerequisites and the local mocked loop) covering actual form submission and HTTP redirects on `127.0.0.1`.
- Data-boundary rule: no Vizor route renders `worktree_path`, `log_path`, `dispatch_context`, `task` free text, `gh_host_auth_audit`, hostnames, home directories, secrets or PEM contents. Empty states name what is missing and which command fills it.
- Mock-screens requirement: every page builds against its committed mock (`01-status` through `09-ftue` HTML + PNG under `docs/brainstorm/t29-vizor-mocks/` on `chore/t29-vizor-mocks-2`), and every fixture uses synthetic sample data with zero hostnames, customer names, keys or personal data.
- GA pilot stays CLI-first for FTUE stages 1-4 and 8 plus redacted `synlynk report --last` help; Vizor never replaces those paths at GA.
- Public-repo redaction: plan, fixtures, mocks, reports and PR text omit customer, host, key, user, vendor and personal details; refer to other repositories by tier letters A-E only.
- Legacy pre-GOVERNS cycle labels are retired everywhere; the 7-stage GOVERNS cycle (`Goal / Open / Visualize / Execute / Release / Notify / Sustain`, canonical `CYCLES` from `synlynk/hud.py`) is the only cycle vocabulary.
- One docs branch, one docs PR, no merge from the implementing session; independent review merges.

## Review Focus

- Agent key join mismatch: `agents` in `status --json` is keyed by canonical harness name (e.g. `claude`, `codex`, `agy`, `grok`) while `capability_ratings.agent` may hold either canonical harness names or dispatch-string agent keys (e.g. `dispatch/codex/job-0001`, `codex:review`, `claude-sonnet`); the offline acceptance gate is a synthetic fixture covering both key shapes, with any live `state.db` comparison kept as a separate optional non-blocking check.
- Path or secret leakage: `daemon_jobs.task`, path columns, hostnames or PEM contents crossing any HTTP response boundary fail the task regardless of rendered output.
- Browser-to-server App flow: handler tests alone miss hidden form fields, form encoding, or callback redirect issues; Task 3's offline headless-browser end-to-end test for manifest POST plus `/auth/callback` plus `/auth/sync` is mandatory, not optional, and runs exclusively against local `127.0.0.1` HTTP servers with zero GitHub network calls.
- GA schedule compression: when Agent Studio guarded edits or FinOps slip past 3 January, hold FinOps as the immediate post-GA fast follow first without blocking Status, Jobs, Scorecard and the GitHub App hand-off.

### Task 1 — T29.1 Status and Jobs pages (read-only, GA pilot)

**Files:** Extend `synlynk/viz/data.py`, `synlynk/viz/server.py`, `synlynk/viz/nav.py`; add `tests/test_vizor_t29_status_jobs.py` with synthetic `status --json` plus `state.db` fixtures (`daemon_jobs`, `lane_registry`, sessions). Visual contract: mocks `01-status` and `02-jobs`.

**Interfaces:** `status_view() -> FleetStatus`; `jobs_view(lane, harness, agent, status, limit=20) -> JobList`. Status rows come from `synlynk/status.py` plus `lane_registry` and lane heartbeat state; Jobs rows come from `daemon_jobs` joined with lane and session attribution, newest 20 by `enqueued_at`.

- [ ] Add tests for fleet summary fields (`attached`, `total`, `dispatch_mode`, sentinels, worktree counts), one harness row per `agents` entry with 7-stage GOVERNS capability columns (`full`, `partial`, `none`) and no legacy cycle names, one resident lane session row per session (state, access route, bound harness and role, heartbeat age, weekly spend vs cap), and Jobs filtering by `lane`, `harness`, `agent` and `status`.
- [ ] Add tests asserting the data-boundary rule: responses contain zero `worktree_path`, `log_path`, `task` text, `gh_host_auth_audit`, hostnames, secrets or home paths; empty states name the missing source and the filling command.
- [ ] Build the two read-only views against mocks `01-status` and `02-jobs` with synthetic data only. Run `pytest -q tests/test_vizor_t29_status_jobs.py` and commit. Acceptance requires GOVERNS columns on every harness row, lane rows with live heartbeat age, Jobs newest-20 ordering, and a clean boundary scan.

### Task 2 — T29.2 Scorecard page (read-only, GA pilot)

**Files:** Extend `synlynk/viz/data.py` and `synlynk/viz/server.py`; add `tests/test_vizor_t29_scorecard.py` with a synthetic `status --json` plus `capability_ratings` fixture covering both canonical harness names (`claude`, `codex`, `agy`, `grok`) and dispatch-string agent keys (e.g. `dispatch/codex/job-0001`, `codex:review`, `claude-sonnet`). Visual contract: mock `03-scorecard`.

**Interfaces:** `scorecard_view() -> Scorecard`. Groups `capability_ratings` by reconciled `agent` (normalizing both canonical harness names and dispatch-string agent keys to the canonical harness key used in Status rows).

- [ ] Add tests for sample size (`COUNT(*)`), quality median, review-cycle median, rework sums, test-pass average over non-null, last-sample max, `unmeasured` rendering with suppressed medians when `COUNT(*) < 5`, reconciled agent-key join across the synthetic fixture containing both canonical harness names and dispatch-string agent keys, and an actionable empty state on zero samples.
- [ ] Add tests asserting no cross-workspace comparison output and a clean data-boundary scan on the Scorecard route.
- [ ] Build the read-only view against mock `03-scorecard` with synthetic data only. Run `pytest -q tests/test_vizor_t29_scorecard.py` and commit. Offline acceptance requires `unmeasured` suppression below 5 samples and the synthetic fixture-backed join passing across both canonical harness names and dispatch-string agent keys; any live `state.db` comparison is a separate optional non-blocking check.

### Task 3 — T29.3 Agent Studio read plus guarded write (GA pilot)

**Files:** Extend `synlynk/viz/roles.py`, `synlynk/viz/onboarding.py`, `synlynk/viz/server.py`, `synlynk/viz/write_routes.py`; read `synlynk/charter_schema.py`, `synlynk/agent_store.py`, `synlynk/identity_roles.py`. Add `tests/test_vizor_t29_agent_studio.py`. Visual contract: mock `04-agent-studio`.

**Interfaces:** `GET roles/status`; `POST roles/create`; guarded charter edit with `parent_revision` check and atomic write; manifest hand-off (`POST` manifest form to GitHub in an interactive browser session, `/auth/callback?code=...` exchange, Install plus `/auth/sync` plus readiness check). GitHub App creation requires the interactive browser session because the App Manifest flow cannot be automated via REST API, which is the foundational reason this write surface exists.

**Offline Browser Test Prerequisites & Mocked Local Flow:** Requires Python stdlib `http.server.HTTPServer` bound to ephemeral `127.0.0.1:0` ports (one local Vizor server and one local mock GitHub server) plus a pre-installed offline headless browser driver (Playwright with a locally cached Chromium binary; zero runtime browser or network downloads). Onboarding/callback helpers accept configurable GitHub web and API base URLs in test mode so rendered form `action` targets and backend conversion/installation requests stay on `127.0.0.1`. The end-to-end test drives the browser through: (1) loading Agent Studio and submitting the rendered manifest `<form method="POST">` with its hidden `manifest` payload to the local mock GitHub server (handling `target="_blank"` within the browser context); (2) mock GitHub validating the manifest JSON (`syn-<slug>-<role>`, permissions, `redirect_url`) and returning a `302`/`303` redirect to `http://127.0.0.1:<vizor_port>/auth/callback?code=...&role=...&state=...`; (3) browser following the redirect to Vizor `/auth/callback`, which POSTs to the mock GitHub `/app-manifests/<code>/conversions` endpoint, writes `.app.json` and `.private-key.pem` at `0600` (with zero PEM/secret bytes in HTML), and `302`-redirects back to the role view in `Pending Installation` state; and (4) browser following the mocked install and `GET /auth/sync?role=...` loop against mock GitHub `/app/installations`, persisting `installation_id`, updating `.synlynk/roles.yaml`, and redirecting back to `Installed` status without contacting GitHub.

- [ ] Add tests for role inventory reconciliation (durability, target harness, charter revision, App status `Installed` / `Pending App Setup` / `Not Configured`), allowlist enforcement on charter edits (display name, description, GOVERNS cycle SLA, mandate and instructions only), server-side diff preview, stale `parent_revision` conflict rejection, atomic charter JSON write, read-only lock on policy, credential and `merge_authority` fields, and role create persisting mandate.
- [ ] Add tests for the manifest hand-off with mocked GitHub: valid manifest payload render (`syn-<slug>-<role>`, permissions, callback URL), mocked `/auth/callback` conversion storing PEM at `0600` with no secret in HTML, and `.synlynk/roles.yaml` update on `/auth/sync`. Include the mandatory offline headless-browser end-to-end loop above (actual form submission and redirects across local `127.0.0.1` Vizor and mock GitHub servers); handler-only coverage does not satisfy this step.
- [ ] Build the read+write views against mock `04-agent-studio` with synthetic data only. Run `pytest -q tests/test_vizor_t29_agent_studio.py` and commit. Acceptance requires a rejected stale revision, an untouched governance field set, `0600` PEM storage and a passing offline headless-browser loop.

### Task 4 — T29.4 FinOps page (read-only fast follow)

**Files:** Extend `synlynk/viz/data.py` and `synlynk/viz/server.py`; read `synlynk/cdc.py`, `synlynk/capability_pack.py`, `synlynk/preflight.py`. Add `tests/test_vizor_t29_finops.py` with synthetic `cost_entries`, `daemon_jobs` and `capability_ratings` fixtures. Visual contract: mock `05-finops`.

**Interfaces:** `finops_view() -> UnitEconomics`. Cost per verified fix (median across merged PRs), cost per completed story (implementation plus review plus rework spend per `story_id`), harness unit efficiency (7d jobs, spend, p50 cost per job, cost per verified fix, cache hit ratio, quality per dollar), GOVERNS-stage spend rollup, burn and ceiling utilization (daily spend vs `$60`, per-job `$3.00` guard, weekly vs `$300`, per-lane `$60/wk` caps).

- [ ] Add tests for each metric definition, `unmeasured` suppression when `n < 5`, GOVERNS stage rollup across all 7 stages, and daily, weekly and per-lane cap utilization rendering.
- [ ] Add tests asserting the data-boundary rule on the FinOps route and synthetic-only fixture data.
- [ ] Build the read-only view against mock `05-finops`. Run `pytest -q tests/test_vizor_t29_finops.py` and commit. Acceptance requires verified metric definitions on fixtures and correct cap arithmetic; when the GA date slips, this task ships as the first immediate post-GA fast follow without blocking Tasks 1-3.

### Task 5 — T29.5 Settings, Add workspace, Notices, Onboarding guide (fast follow)

**Files:** Extend `synlynk/viz/server.py`, `synlynk/viz/write_routes.py`, `synlynk/viz/onboarding.py`; read `synlynk/ibpd.py`, `synlynk/workspace.py`. Add `tests/test_vizor_t29_settings_workspace.py` and `tests/test_vizor_t29_notices_ftue.py`. Visual contracts: mocks `06-settings`, `07-add-workspace`, `08-notices`, `09-ftue`.

**Interfaces:** `GET/POST settings` (optimistic revision, audit history, future-dispatches-only scope); `GET/POST workspaces` (mono vs poly-repo plan, reuse-or-clone per repository, idempotent retry); `GET notices` (placeholder streams); `GET onboarding` (12-stage map from #6455 with per-stage release labels).

- [ ] Add Settings tests for defaults (`GOVERNS=OFF`, `Solo` / `Assisted` / `Agentic` modes, redacted-report prompt, AIQuotient pilot flag `OFF`), authorized writes persisting across restarts and workspaces, stale revision rejection, policy-lock enforcement (`.synlynk/policy.json`, `merge_authority`, PEM credentials and role permissions immutable), hosted-infra placeholder rendering (`Coming Later`, `$-- TBD`), and future-dispatches-only semantics.
- [ ] Add Add workspace tests for mono-repo and poly-repo setup, workspace context preview (slug, industry and domain, goal, scope, acceptance evidence), clean-checkout reuse versus authorized clone, auth and preflight failure reporting, collision and dirty-checkout rejection preserving local files, per-repository progress, and idempotent retry skipping completed clones.
- [ ] Add Notices and Onboarding tests for channel filters, actionable empty state, redacted `synlynk report --last` preview contract, all 12 FTUE stages with Vizor tie-backs and release labels (`GA - CLI-first` for stages 1-4 and 8, `Fast follow` for the rest) matching #6455.
- [ ] Build the four surfaces against mocks `06-settings`, `07-add-workspace`, `08-notices` and `09-ftue` with synthetic data only. Run `pytest -q tests/test_vizor_t29_settings_workspace.py tests/test_vizor_t29_notices_ftue.py` and commit. Acceptance requires a rejected stale Settings write, a preserved dirty checkout, and a 12-stage map identical to #6455.

### Task 6 — Non-owner rehearsal verification gate

**Files:** Rehearsal script and results note (implementation-time artifacts, e.g. `project-docs/` rehearsal log); no product code.

**Interfaces:** Rehearsal protocol: one non-owner pilot on a workspace they did not bootstrap follows only public text plus the Vizor views (CLI-first stages 1-4 and 8, Agent Studio browser hand-off for stage 6, Jobs and Scorecard inspection without shell access).

- [ ] Define the rehearsal checklist before implementation ends: install parity, `synlynk doctor` provider inventory, `synlynk init` plus `synlynk scan`, bounded first job with recorded real `job_id` and independently verified effect, Agent Studio charter preview plus interactive GitHub App hand-off, read-only Status/Jobs/Scorecard inspection, redacted `synlynk report --last` preview.
- [ ] Run the rehearsal with a non-owner pilot on a clean checkout, record the real `job_id`, the verified effect and every deviation from the plan's views; fold fixes into the implementation tasks and re-run affected `pytest -q` gates before sign-off.
- [ ] Record the go or no-go outcome with evidence references in the rehearsal note. Acceptance requires a completed non-owner run with zero shell-access shortcuts and no unresolved boundary violations.

### Task 7 — Publish the plan and decision record

**Files:** This plan, including the decision record below. Complete publication before Tasks 1-6.

- [ ] Check the staged plan with `git diff --cached --check` and compare its scope with the #6447 owner approval (Approach A) and the T29.1-29.5 story map. Apply the pytest gates during implementation. This publication changes zero pytest files.
- [ ] Commit with `Co-Authored-By: Muse <noreply@meta.com>`. Push only the dispatch branch and open one docs PR against `main` using `gh pr create`. Include decision, verification and rollout impact. Never commit `GEMINI.md`.
- [ ] Verify base, head and changed files using `gh pr view`. Record the GitHub write exit status and leave the PR open for independent review.

## Decision Record — #6447 / #6396

On 2027-01-02 the owner-approved spec (#6447, CLOSED, Approach A) fixed the T29 shape: read-only Status, Jobs and Scorecard plus guarded read+write Agent Studio ship in the GA pilot (FinOps as a fast follow within GA when schedule permits, otherwise immediately post-GA), while read+write Settings and Add workspace plus read-only Notices and Onboarding guide follow post-GA. GA onboarding stays CLI-first for FTUE stages 1-4 and 8 per #6455; #6396 scopes the parallel public-surface rewrite. The browser-based GitHub App manifest hand-off stays in the GA pilot because App creation cannot be automated via API. This plan maps Tasks 1-5 onto stories T29.1-T29.5 one-to-one and gates the whole arc on a Task 6 non-owner rehearsal.

Follow-up scope covers live hosted infrastructure provisioning and pricing, team-chat delivery and notification preferences, cross-workspace comparisons, full multi-tenant lane delegation (governed by #6448 / #6450), and any Vizor editing of governance or security policy fields. Those require separate follow-up decisions.
