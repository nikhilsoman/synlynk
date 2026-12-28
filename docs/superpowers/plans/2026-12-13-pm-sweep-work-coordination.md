---
status: implemented
---

# PM Sweep and Work Coordination: Stage One Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Implementation is dispatched through `synlynk dispatch` to Codex, Grok or Agy; Claude reviews. Muse is shadow-only.

**Goal:** One authoritative, single-host coordinator in `state.db` so that two sessions (interactive, sweep, dispatch) can never both start the same work item, with fenced attempts, heartbeat-bound leases, ordered write reservations in observe mode, and PM overlap evidence for concurrent drafts, piloted on epic #5821.

**Architecture:** A new `synlynk/coordinator.py` owns every ledger write behind one transaction-scoped API (`BEGIN IMMEDIATE`, alias resolution and claim in one transaction). Existing entry points (`acquire_task_lease`, `cmd_story_claim`, dispatch preflight, TPM sweep) become thin callers. Each PR sits behind `coordination.<item>.mode` (`observe` first, then `enforce`), read through the same composed config path as `flow_control`. Stage one is single host; the endpoint is an in-process API plus a CLI, with no network surface. Stage two (multi-host) is a separate plan.

**Tech Stack:** Python 3 stdlib, SQLite WAL (`state.db`), `git worktree`, `gh` via `synlynk gh --role <role>`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-pm-sweep-and-work-coordination-design.md` (owner sign-off recorded in PR #5884). The spec wins over this plan if they disagree. Pilot parameters (owner sign-off): epic #5821, heartbeat 60 s, lease 5 min, park deadline 24 h, reconcile deadline 4 h, alert owner = the owner, overlaps in observe mode first.

**Order and branches:** PR-1 to PR-7 below. Each is one branch off current `origin/main`, one worktree, TDD, cross-harness review (reviewer differs from implementer in harness and model). Run the full suite with `pytest -q`, never `-v`. Docs updates go in separate PRs.

**Verified facts this plan relies on (checked against the sign-off branch, base `d6d84c41`):**
- `synlynk/jobs.py:4360 acquire_task_lease(...)` does a read-then-insert: it SELECTs the newest `status='active'` row, then UPDATEs or INSERTs, with no enclosing `BEGIN IMMEDIATE`. This is the reproduced double-claim race. It treats `is_same_holder` as stale, and staleness is TTL-only by design (gh:#2511); the dead one-shot CLI PID must not invalidate a lease on that path.
- Callers of `acquire_task_lease`: `synlynk/db.py:5265`, `synlynk/dispatch.py:7011`, `synlynk/jobs.py:4679` (`cmd_story_claim`). The `dispatch.py:7011` call runs **after** the process has spawned (it passes `proc.pid`), uses `override=True`, and ignores the result, so it is an advisory record, not a gate. Migrating it alone leaves the launch race open. The pre-spawn gate must go in `dispatch_agent`'s preflight block (`synlynk/dispatch.py` around lines 5942 to 5967, where `_preflight_dispatch` runs and a failed preflight writes a sentinel alert and stops) before any spawn.
- `task_leases` (`synlynk/db_schema.py:622`) has columns lease_id, story_id, leased_by, pid, harness, acquired_at, heartbeat_at, expires_at, status; index `idx_task_leases_story(story_id, status)`. It has no fencing token, no purpose, and no uniqueness on active rows.
- `synlynk/session.py` keeps `.synlynk/active_session.json` and `.synlynk/active_claims.json` checkout-locally. Another session in the same checkout overwrites the pointer. The `sessions` table (`db_schema.py:487`) is a project-work-session log, not a process registry; do not reuse it.
- `heartbeat_claims_for_pid` (`jobs.py:4496`) and `heartbeat_claims_by_story_ids` (`jobs.py:4529`) extend by 2700 s. The sign-off lease is 300 s, so their default must become the coordination expiry when the mode is on.
- `BEGIN IMMEDIATE` is already used in `synlynk/worktree_flow_prune.py:137`, `job_truth.py:357`, `dispatch.py:2901`; follow that pattern.
- `synlynk/flow_control.py` reads dotted keys from the composed config (`_load_config().get("flow_control")`) and logs to `flow_control_events`. Reuse its reader shape for `coordination`; the spec for flow control records that those settings live in `.synlynk/workspace.json`.
- Schema is created with `CREATE TABLE IF NOT EXISTS` in `synlynk/db_schema.py`; additive columns use the `_ensure_*_columns` pattern in `jobs.py`.

## File structure

| File | Responsibility |
|---|---|
| `synlynk/coordinator.py` (new) | Incarnation, attempts, fencing tokens, alias resolution, admission, reservations, the only module that writes the new tables |
| `synlynk/coordination_config.py` (new) | Read `coordination.*` settings and modes with pilot defaults |
| `synlynk/session_registry.py` (new) | Register sessions, heartbeat, freshness labels |
| `synlynk/planning_overlap.py` (new) | Draft intake records, overlap evidence, canonical promotion CAS |
| `synlynk/db_schema.py` (modify) | New tables |
| `synlynk/jobs.py`, `synlynk/db.py` (modify) | Route the interactive claim paths through the coordinator |
| `synlynk/dispatch.py` (modify) | Add the pre-spawn coordination gate in `dispatch_agent` preflight; turn the post-launch lease write into a record bound to the admitted attempt |
| `synlynk/effects_journal.py` (new) | Journal managed external effects before sending, verify token and target revision, confirm GitHub state, retain uncertain effects |
| `synlynk/status_json.py` or the existing `synlynk status --json` builder (modify) | Expose sessions, freshness and owned work for CLI and Vizor |
| `synlynk/pm_agent.py`, `synlynk/tpm_sweep.py` (modify) | Surface overlaps and admission queue in `pm wake` / `pm sweep` and TPM routing |
| `tests/test_coordinator_*.py`, `tests/test_session_registry.py`, `tests/test_planning_overlap.py`, `tests/test_coordination_acceptance.py` (new) | Tests |

## Design decisions fixed by this plan

1. **Single transaction admission.** `admit()` opens `BEGIN IMMEDIATE`, resolves aliases, checks the active owner for (item, purpose), then inserts. Nothing reads outside that transaction.
2. **Item identity** is a `work_items` row; `work_item_aliases(alias, kind, work_item_id)` maps story IDs, `gh:#N`, and local aliases to it. An alias resolving to more than one item, or an unmapped alias, returns `ambiguous` and blocks autonomous admission.
3. **Fencing.** Table `attempts(attempt_id, work_item_id, purpose, incarnation, seq, token, owner_session, status, branch, ...)`. `seq` is monotonic per workspace; the token is `"<incarnation>:<seq>"` plus a random suffix. Every worker start, renewal, completion, yield and protected write presents the token; mismatch is a hard reject.
4. **Lease expiry** is heartbeat-bound (`heartbeat_at + 300 s`), not PID-bound. The one-shot CLI claim keeps working because renewal comes from the session registry, not the CLI process. The PID is advisory evidence only.
5. **Modes.** Admission atomicity ships `enforce` immediately (it only removes a bug). Reservations and overlap detection ship `observe`. Alerts for deadlines go to the owner through the existing PM alert path.
6. **Gate before spawn.** `coordinator.gate_dispatch()` runs in `dispatch_agent` preflight for every caller (interactive launch, TPM, Maintainer). It admits or queues; on a ledger that is unreachable it waits and returns a `queued` preflight result (operators keep drafting locally). The post-launch `acquire_task_lease` call at `dispatch.py:7011` no longer overrides: it records the PID and harness on the already-admitted attempt.
7. **Back-compat.** `acquire_task_lease` keeps its signature and return shape and delegates to `coordinator.admit`; existing tests continue to pass unchanged.

---

## PR-1: Ledger schema, incarnation and config

**Files:** modify `synlynk/db_schema.py`; create `synlynk/coordinator.py` (schema helpers only), `synlynk/coordination_config.py`; test `tests/test_coordinator_schema.py`.

- [ ] **Step 1: Failing tests.** In `tests/test_coordinator_schema.py` assert (a) a fresh DB has tables `work_items`, `work_item_aliases`, `attempts`, `coordinator_meta`, (b) `coordinator.current_incarnation(conn)` returns a stable non-empty ID across calls, (c) `coordinator.new_incarnation(conn)` changes it and marks tokens from the previous incarnation invalid via `coordinator.token_valid(conn, token) is False`, (d) `coordination_config.get("heartbeat_seconds")` is 60, `lease_seconds` is 300, `park_deadline_hours` 24, `reconcile_deadline_hours` 4, `epic` "gh:#5821", `alert_owner` "owner", and each mode key defaults to `observe` except `admission.mode` = `enforce`.
- [ ] **Step 2: Run** `pytest -q tests/test_coordinator_schema.py`; expect failures for missing tables and modules.
- [ ] **Step 3: Implement.** Add the four tables with a UNIQUE index `ux_attempts_active ON attempts(work_item_id, purpose) WHERE status='active'` (SQLite partial index) so a second active attempt for the same item and purpose is impossible at the database level. Implement `current_incarnation`, `new_incarnation`, `token_valid`. Implement `coordination_config.get(key)` reading `.synlynk/workspace.json` `coordination` with the defaults above.
- [ ] **Step 4: Run** the new tests and `pytest -q tests/test_db*.py`; expect pass.
- [ ] **Step 5: Commit** `feat(coordination): ledger schema, incarnation and pilot config`.

## PR-2: Atomic admission and alias resolution (fixes the double claim)

**Files:** modify `synlynk/coordinator.py`, `synlynk/jobs.py` (`acquire_task_lease`, `cmd_story_claim`), `synlynk/db.py:5265`, `synlynk/dispatch.py:7011`; test `tests/test_coordinator_admission.py`.

Core interface (implement exactly):

```python
def admit(conn, *, alias: str, purpose: str, owner_session: str,
          request_key: str, harness: str | None = None,
          lease_seconds: int | None = None, override: bool = False) -> dict:
    """Return {"admitted": True, "attempt_id", "token", "work_item_id"} or
    {"admitted": False, "reason": "already_owned"|"ambiguous"|"queued", ...}.
    Idempotent on request_key: a repeat returns the original attempt."""
```

- [ ] **Step 1: Failing tests.** (a) Two threads, each with its own connection, call `admit` for the same story with different `request_key`; exactly one is admitted (repeat 50 times). (b) A story ID and its `gh:#N` alias admit as the same item: admitting one then the other returns `already_owned`. (c) An alias mapped to two items returns `ambiguous`. (d) Same `request_key` twice returns the same `attempt_id`. (e) An expired lease (heartbeat older than `lease_seconds`) does not block; a one-shot claim whose PID is dead but whose heartbeat is fresh still blocks (regression for gh:#2511). (f) `acquire_task_lease` still returns `acquired`, `lease_id`, `reason="already_leased"` shapes used by existing callers; (g) `gate_dispatch` called from three simulated callers (interactive, TPM, Maintainer) for one item admits one and queues the others before any spawn function is invoked (assert the spawn mock is called once); (h) with the ledger unreachable (connection raises `sqlite3.OperationalError`), `gate_dispatch` returns `queued` and spawns nothing; (i) TPM-initiated and interactive build admission both require a readiness record tied to the approved plan revision and role and budget grants; a missing or stale revision is rejected, including for an interactive requester; (j) identity is product and repository scoped: the same story ID in two products does not collide; (k) a review claim carries its own role and head revision and does not block the build claim on the same item.
- [ ] **Step 2: Run** `pytest -q tests/test_coordinator_admission.py`; expect failure.
- [ ] **Step 3: Implement** `admit` with `conn.execute("BEGIN IMMEDIATE")`, alias resolution, active-owner check against the partial unique index, insert, `COMMIT`; map `sqlite3.IntegrityError` to `already_owned`. Backfill `work_items`/aliases lazily from `stories` and issue references the first time an alias is seen.
- [ ] **Step 4: Migrate the interactive call sites** (`db.py:5265`, `jobs.py:4679`) to call `admit` through `acquire_task_lease`'s existing signature; keep the `UPDATE stories SET status='in_progress'` inside the same transaction.
- [ ] **Step 4b: Add `gate_dispatch`** in `coordinator.py` and call it from `dispatch_agent` preflight (before `_preflight_dispatch` returns success and before any spawn). It validates the TPM readiness record against the approved plan revision and role and budget grants, admits or queues, and on `queued` or `ambiguous` returns a failed preflight with a clear reason. Change the `dispatch.py:7011` write to record `pid` and `harness` on the admitted attempt without `override=True`.
- [ ] **Step 5: Run** `pytest -q tests/test_coordinator_admission.py tests/test_jobs*.py tests/test_dispatch*.py`; expect pass.
- [ ] **Step 6: Commit** `fix(coordination): atomic admission with in-transaction alias resolution`.

## PR-3: Session registry and heartbeat

**Files:** create `synlynk/session_registry.py`; modify `synlynk/session.py` (pointer becomes a hint), `synlynk/jobs.py` heartbeat helpers; test `tests/test_session_registry.py`.

- [ ] **Step 1: Failing tests.** `register(conn, session_id, harness, host, workspace, branch, role, pane_ref=None)` stores a row; `heartbeat(conn, session_id)` updates `heartbeat_at`; `freshness(conn, session_id, now)` returns `fresh` (under 60 s), `stale` (under 300 s) or `lost` (over 300 s); two sessions in one checkout keep independent rows (the pointer overwrite case); a session may observe many items but `owns()` lists only explicit claims; unregistered sessions appear only with `verified=False`.
- [ ] **Step 2: Run** the tests; expect failure.
- [ ] **Step 3: Implement** the `registry_sessions` table and functions.
- [ ] **Step 3b: Wire a real 60 s heartbeat into session lifecycles.** Register on interactive session start (`synlynk/session.py` start path, keyed by session ID, not the checkout pointer) and on dispatch start; run a heartbeat thread for the life of each registered session (interactive and dispatched worker) that calls `session_registry.heartbeat` and renews the session's claims; stop it on close. Make `renew_task_lease`, `heartbeat_claims_for_pid`, `heartbeat_claims_by_story_ids` and `coordinator.renew` share one expiry policy read from `coordination_config.get("lease_seconds")` (300 s) when coordination is active; a test asserts all four renewal paths produce the same `expires_at` offset.
- [ ] **Step 3c: Visibility.** Add owned-work and freshness to the data behind `synlynk status --json`, so Vizor reads sessions with their freshness label and owned items; add independent discovery of unregistered sessions (existing `.synlynk` pointers and live harness processes) shown with `verified=False`; record the authenticated operator or automation principal separately from the App identity and role grant, and test that a human action and an automated action under the shared PM App are attributed differently.
- [ ] **Step 4: Add** `synlynk coordinate sessions` (read-only list with freshness labels) and add it to `COMMAND_TAXONOMY` with the help text.
- [ ] **Step 5: Run** the targeted tests and `pytest -q tests/test_session*.py`; expect pass.
- [ ] **Step 6: Commit** `feat(coordination): session registry with 60s heartbeat and freshness labels`.

## PR-4: Fencing, launch intent and worker-start compare-and-set

**Files:** modify `synlynk/coordinator.py`, `synlynk/dispatch.py` (launch path), `synlynk/jobs.py` (completion); test `tests/test_coordinator_fencing.py`.

- [ ] **Step 1: Failing tests.** (a) `record_launch_intent(conn, attempt_id, token, request_key)` before spawn, then `start_worker(conn, attempt_id, token, request_key)` with the same tuple succeeds once; replaying the identical tuple a second time fails (single start). (b) After `takeover(conn, attempt_id, new_session)` the old token is rejected by `start_worker`, `renew`, `complete`, `yield_attempt` and `check_protected_write`. (c) A crash before spawn (intent recorded, no start) is recoverable: `recover(conn)` marks the attempt `abandoned` after the lease passes, preserving the branch name. (d) After `new_incarnation`, every earlier token is invalid and `admit` refuses until `reconcile_uncertain(conn)` has run; (e) `start_worker` succeeds only when both the request key and the token match; a correct token with a different request key fails; (f) `yield_attempt` fences the prior token and reconciles in-flight effects before freeing the reservation, and a yield with an unreconciled effect is rejected; (g) an authorized takeover inherits the item's existing scope order after prior protected effects are reconciled; (h) a parked attempt older than `park_deadline_hours` (24) is escalated to the owner and still respects an unresolved reservation (use an injected clock); (i) pending effects not reconciled within `reconcile_deadline_hours` (4) of a takeover are escalated and retained.
- [ ] **Step 2: Run** the tests; expect failure.
- [ ] **Step 3: Implement** the functions with compare-and-set updates (`UPDATE attempts SET status='running' WHERE attempt_id=? AND token=? AND request_key=? AND status='launching'`, then check `rowcount == 1`). Dispatch records the launch intent (attempt_id, token, request_key) before spawn and passes all three to the worker through its launch environment; `start_worker` presents all three, so a mismatched request key cannot consume the start. Completion and yield verify the token.
- [ ] **Step 3b: Deadlines.** Add `coordinator.enforce_deadlines(conn, now)` (called from the daemon tick and from `pm wake`) that escalates parked attempts past 24 h and unreconciled effects past 4 h through the existing PM alert surface to the configured alert owner.
- [ ] **Step 4: Run** `pytest -q tests/test_coordinator_*.py tests/test_dispatch*.py`; expect pass.
- [ ] **Step 5: Commit** `feat(coordination): fenced attempts, launch intent, worker-start CAS and deadlines`.

## PR-5: Ordered write reservations (observe mode) and managed-effect journal

**Files:** modify `synlynk/coordinator.py`; create `synlynk/effects_journal.py`; modify the PR merge path helper used by `synlynk pr check` and the PR publish path; tests `tests/test_coordinator_reservations.py`, `tests/test_effects_journal.py`.

- [ ] **Step 1: Failing tests.** (a) `reserve(conn, attempt_id, paths)` normalises repository-relative paths and directory scopes and assigns a ledger `seq`; (b) an overlapping later reservation reports the earlier one as precedence in `overlaps(conn, attempt_id)`; non-overlapping work proceeds; (c) `compare_pr_paths(conn, attempt_id, pr_paths)` returns expansion paths not reserved; scope expansion gets a new `seq` for added paths only; (d) in `observe` mode `pr check` records an `observe` finding and never blocks; in `enforce` mode it blocks; (e) reservation ends at `verified_merge`, `verified_withdrawal`, or an authorized `yield`, and not when the worker exits; (f) a cycle on expansion parks the later attempt and records the handoff; (g) target-key reservations: `reserve_target(conn, attempt_id, key)` for an external action such as release publication blocks a second attempt on the same key; (h) pre-publish: staged paths are compared against reservations before the PR is published.
- [ ] **Step 2: Run** the tests; expect failure.
- [ ] **Step 3: Implement** with a `reservations` table, glob-free prefix matching on normalised paths, and the read-only check wired into `synlynk pr check` behind `coordination.reservations.mode` (default `observe`).
- [ ] **Step 3b: Effects journal tests first** in `tests/test_effects_journal.py`: (a) `journal(conn, attempt_id, token, effect)` writes a pending row **before** the effect function is called (assert via call order); (b) it checks the current token and the expected target revision (always on, also in observe mode) (for a PR merge, the expected PR head) and refuses a stale token or a head mismatch without sending; (c) after sending, `confirm(conn, effect_id, observed_state)` verifies the resulting GitHub state and only then releases the reservation; (d) if the send raises or confirmation is missing, the effect is marked `uncertain` and the reservation is retained; (e) `reconcile(conn, effect_id, actor)` accepts TPM for execution effects and PM for planning effects and rejects the other; (f) out-of-band writes (a PR path or head change not made through a journaled effect) are detected by a read-only scan and reported as visible findings, not blocked.
- [ ] **Step 3c: Implement** `effects_journal.py` and route the final protected merge path (the authorized reviewer merge with expected head) and PR publication through it, behind the `coordination.reservations.mode` switch, which governs only **overlap findings** (observe reports them, enforce blocks on them). The protected-write checks are always on during the pilot regardless of mode: the journal-before-send, the current-token check, the expected-target-revision (PR head) check, and the unresolved-target-reservation check all gate the send, and uncertain effects always retain their reservation. Add tests asserting, in observe mode, that a stale token refuses the send, a mismatched expected head refuses the send, and an unresolved target reservation refuses a second send, while a plain path overlap is only reported.
- [ ] **Step 4: Run** `pytest -q tests/test_coordinator_reservations.py tests/test_effects_journal.py tests/test_pr_check*.py`; expect pass.
- [ ] **Step 5: Commit** `feat(coordination): ordered write reservations in observe mode and managed-effect journal`.

## PR-6: Planning overlap evidence and canonical promotion

**Files:** create `synlynk/planning_overlap.py`; modify `synlynk/pm_agent.py`; test `tests/test_planning_overlap.py`.

- [ ] **Step 1: Failing tests.** (a) Two drafts with independent IDs and revisions for one epic are both listed with their source revisions and the shared reference; (b) overlap kinds are labelled `explicit_link`, `path_intersection` or `inferred` (inferred is excluded in the pilot); (c) a superseded draft leaves the active overlap view and keeps provenance; (d) `promote(conn, draft_id, expected_head)` compare-and-set fails visibly with the current head on conflict; (e) permission filtering hides links to sources the caller cannot read; (f) the projection cursor advances idempotently and `replay(conn)` rebuilds the same view.
- [ ] **Step 2: Run** the tests; expect failure.
- [ ] **Step 3: Implement** the tables `plan_drafts`, `plan_overlap_events`, `plan_projection_cursor`; write events in the same transaction as the source mutation. Surface unresolved overlaps and admission queue in `pm wake` output. Add `commission_design(conn, epic, architect_role)` so PM commissions an accountable Architect through headless dispatch; a duplicate request for the same commission attaches to the existing commission, and the approved revision is recorded for TPM to link ready stories to the approved plan.
- [ ] **Step 4: Run** `pytest -q tests/test_planning_overlap.py tests/test_pm_agent*.py`; expect pass.
- [ ] **Step 5: Commit** `feat(coordination): planning overlap evidence and canonical promotion CAS`.

## PR-7: Acceptance run and pilot enablement

**Files:** create `tests/test_coordination_acceptance.py`; modify `synlynk/tpm_sweep.py` (route only after admission), `.synlynk/workspace.json` template defaults; docs in a separate PR.

- [ ] **Step 1: Write the four acceptance tests** from the spec: (1) visibility, using two registered sessions on one host in stage one; (2) ownership, a race of sweep and interactive requests by story and ticket aliases with exactly one admitted attempt and one worker start, plus heartbeat loss, crash before and after spawn, stale tokens after takeover and after ledger restore, and zero unauthorized protected effects; (3) planning, two overlapping drafts, supersession clearing the alert, stale promotion failing visibly, replay recovering the same view; (4) ordering, observe first, then enforce after ordinary overlap, late expansion, explicit yield and updating to the first merge, and reprioritising an unstarted story preserves the release revision and candidate approval gates. Additional required cases: concurrent wakes admit one attempt; independent non-overlapping work proceeds during contention; PM commissions Architect work and the approved revision reaches TPM (readiness tied to that revision); QA evidence is bound to the PR head and publication approval to the candidate digest, so a changed head or digest invalidates both; existing review, merge and release gates are asserted unchanged.
- [ ] **Step 2: Run** `pytest -q tests/test_coordination_acceptance.py`; fix gaps found in earlier PRs by amending those PRs' follow-ups, not by weakening tests.
- [ ] **Step 3: Wire TPM routing through the shared gate, not a second claim.** TPM routing calls `coordinator.gate_dispatch(...)` (the same function dispatch preflight uses), which validates readiness against the approved plan revision, handles ledger outage by returning `queued`, and returns an `admission` object carrying `attempt_id`, `token` and `request_key`. TPM passes that `admission` into `dispatch_agent(..., admission=admission)`; when an `admission` is supplied, dispatch preflight verifies it (token and request key still current) and does **not** call `admit` again, so the claim is acquired exactly once and readiness is never bypassed. The concurrent-wake acceptance case drives the real TPM routing path (not a stub) from two simultaneous wakes and asserts one admitted attempt, one queued, and one spawn.
- [ ] **Step 4: Run** the full suite with `pytest -q`; expect pass.
- [ ] **Step 5: Pilot checklist** (recorded as a comment on the parent issue): drain legacy claims for epic #5821, set `coordination.epic` to `gh:#5821`, keep `reservations.mode` and `overlap.mode` at `observe`, confirm alerts reach the owner. Stage two (ceeborg and j8fuel as hosts) starts only after this run passes and gets its own plan.
- [ ] **Step 6: Commit** `feat(coordination): acceptance run and pilot enablement`.

## Self-review against the spec

| Spec requirement | Covered by |
|---|---|
| Session visibility, freshness, unverified external sessions | PR-3 |
| Canonical identity, ticket/story aliases, ambiguous blocks | PR-2 |
| Atomic admission, one owner per item and purpose, idempotent request key | PR-2 |
| Incarnation, monotonic attempts, token checks at start, renewal, completion, yield, protected writes | PR-1, PR-4 |
| Takeover revokes before replacement; branch preserved | PR-4 |
| Ordered writes, expansion sequence, cycle parking, pre-publish and final path/head check, target-key reservations | PR-5 |
| Reserve and journal effects before sending, token and target-revision check, confirm GitHub state, uncertain-effect retention, TPM/PM reconciliation, out-of-band detection | PR-5 (effects journal) |
| Gate before spawn across interactive, TPM and Maintainer; queue when ledger unreachable; readiness tied to approved plan revision | PR-2 (`gate_dispatch`) |
| Real heartbeat in session lifecycles, one expiry policy, CLI and Vizor views, unverified discovery, human vs automation attribution | PR-3 |
| Yield fences and reconciles first; takeover inherits scope order | PR-4 |
| Overlap evidence, supersession, canonical CAS, replayable projection | PR-6 |
| Acceptance 1 to 4, observe then enforce | PR-7 |
| Deadlines (park 24 h, reconcile 4 h) and owner alert | Config in PR-1; `enforce_deadlines` and its tests in PR-4 |

## Open items for implementers

- **Where to read `coordination.*`:** confirm against `synlynk/__init__.py` `load_config()` that `.synlynk/workspace.json` composes into the config the way `flow_control` does; the earlier flow-control plan recorded this ambiguity (Task A0 there). Mirror its resolution.
- **Parked-attempt escalation** reuses the existing PM alert surface; no new alert channel.
