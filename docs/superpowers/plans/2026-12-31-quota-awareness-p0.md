# Quota Awareness P0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** Plan (architect/dev, 2026-12-31). Approved spec: gh:#6366 (owner decisions 2026-12-30), umbrella gh:#6400. Owner approved the P0 slice.

**Goal:** When a harness rejects a job for quota or billing, synlynk classifies the rejection by kind, parks *that route* until that kind's reset instead of retrying into the wall, and shows the cause and the next eligible time on the surfaces an operator already looks at.

**Architecture:** Three layers, built bottom-up. (1) A pure classifier (`synlynk/quota_classifier.py`) turns harness log text plus optional HTTP metadata into a `kind` and a `next_eligible_at`, driven by a per-harness signature table held as module data. (2) A park ledger (`harness_parks`, migration 67, accessors in `synlynk/quota_parks.py`) records an active park per **(harness, gateway, track)** — the account/model-track route, not the whole provider — and is consulted by `provider_pool_preflight` before any headroom arithmetic. (3) The two read surfaces #6400's P0 line names (`synlynk jobs`, `synlynk status`) render the park's kind, reason and next eligible time, and two new read/clear commands (`synlynk quota parks`, `synlynk quota unpark`) let an operator inspect and correct a park. Every layer that can re-dispatch a job shares one park-scoped retry budget so nested retry loops cannot each spend their own attempts into the same wall.

**Tech Stack:** Python 3 stdlib only (`re`, `sqlite3`, `datetime`, `email.utils`), pytest, the existing `synlynk/migrations` runner, `synlynk/taxonomy.py` + `synlynk/generate_command_docs.py` for the command surface, the existing `approval_tickets` owner-approval path (`synlynk/db.py`, `synlynk/approval_gate.py`) for the override.

---

## Scope boundaries (read before starting)

P0 is exactly the first phase of #6400: **classification, backoff until reset, visible cause on `synlynk jobs` and `synlynk status`.** Explicitly **not** in this plan:

| Deferred to | Item | Why it is not here |
|---|---|---|
| P1 | `pool` column (`subscription` / `extra_credits` / `api_payg` / `gateway_budget`) on quota state | Decision 2 is phase P1 in #6400. Migration 67 below deliberately leaves room for it: a later migration can `ALTER TABLE harness_parks ADD COLUMN pool` without rewriting rows, and no code in this plan assumes more than one pool exists (owner addition to Decision 2: the design must work for a user with exactly one pool). |
| P1 | Reconciling the poller against an observed rejection | #6400 phase P1. |
| P1 | **Show-cause completion: `synlynk quota`'s own park rendering, `synlynk doctor`, the daily summary, and the `synlynk logs --job` workspace-log fallback** | #6400's P0 line names `synlynk jobs` and status, and nothing else. Decision 7's "show the cause everywhere" names five surfaces; the remaining ones (including the main-repo log fallback that hid the 2026-12-30 cause after the worktree was pruned, and `cmd_quota`'s park line) are the P1 show-cause completion. The P1 phase kickoff on #6400 files its own tracking issue — **this slice files no follow-up issue**; see "Handover to P1" below for the exact text to carry over. |
| P1 | **A per-route concurrency cap** | P0's only concurrency bound is `_select_and_admit`'s per-invocation, DAG-global `max_parallel` slice (L4.3). Capping concurrent launches on one `(harness, gateway, track)` route is a different control, and a useful one once P1's pool model lands, but it is not needed for "classify, back off, show the cause": nothing retries into a refused route, and the first launch that re-parks a route defers every later admission in the same pass. Nothing in this plan assumes such a cap exists. |
| P1 | A finer account scope than `gateway` | The park key is `(harness, gateway, track)`, which is every account/route dimension `harness_quotas` has today. A user running two accounts behind one gateway on one track still has both parked together. Narrowing that needs the pool/key model from Decision 2. |
| P2 | Dispatching a canary probe at reset | #6400 phase P2. P0 only has to behave safely when the reset is unknown — it parks with a conservative interval and lets the next ordinary dispatch be the probe. |
| P2 | Chaos fixtures replaying every recorded failure through dispatch | #6400 phase P2. P0 ships unit fixtures of the real error text against the classifier only (Task 1), not an end-to-end replay harness. |
| P3 | Terminal capture for Muse and Grok, gateway budgets, local capacity | #6400 phase P3. |
| P4 | Opt-in credits with a cap and owner approval | #6400 phase P4. `provider_pool_preflight`'s existing `credit_pool_exhausted` behaviour is left exactly as it is. |
| Out of scope entirely | `sentinel.py`'s own `_force_exhaust_quota` call site (line ~1262) | #6366 scopes the dispatch path. Changing the sentinel's independent QUOTA_EXHAUSTED handling is a separate behaviour change; Task 3 leaves it untouched and the P1 handover note records it. |

**In scope deliberately, despite touching `synlynk quota`:** the two *new* subcommands `synlynk quota parks` and `synlynk quota unpark` (Task 7). They are not "show the cause on an existing surface" — once dispatch hard-blocks on a park (Task 4), an operator has no way to see or correct a park without them, so they are part of the backoff mechanism itself. `cmd_quota`'s own output is left untouched in P0.

**Assumption stated explicitly (not owner-decided):** Decision 7's "signature registry as data" was *not* in the owner's included D7 list. Classification nonetheless needs a per-harness signature list to exist somewhere. This plan holds signatures as an ordered module-level tuple in `synlynk/quota_classifier.py` with a `source` field per entry — data, versioned with the code, tested against recorded real error text. It does **not** build the separate versioned registry file or the output-format drift warning from that D7 item. If the owner wants those, they are a P1 addition.

---

## File structure

| File | Responsibility | Task |
|---|---|---|
| `synlynk/quota_classifier.py` (create) | Pure functions: kind vocabulary, signature table, `classify_quota_failure()`, `_parse_retry_after()`. No DB, no I/O. | 1 |
| `tests/test_quota_classifier.py` (create) | Recorded real error text per harness → expected kind and reset. | 1 |
| `synlynk/migrations/m0067_harness_parks.py` (create) | Migration 67: `harness_parks` table, keyed on `(harness, gateway, track)`, + indexes. | 2 |
| `synlynk/migrations/runner.py` (modify) | Register M0067. | 2 |
| `synlynk/db_schema.py` (modify) | Fresh-DB `harness_parks` DDL alongside `harness_reservations`. | 2 |
| `synlynk/quota_parks.py` (create) | Park ledger accessors: `record_park`, `active_park`, `list_active_parks`, `release_park` (`commit=` for atomic callers), `is_route_parked`, `park_attempt_count`, `resolve_rejected_route`, `park_override_scope`, and the owner-approval API in two phases — `authorize_park_override` + `consume_park_override_ticket`, with `consume_park_override_approval` as the one-call wrapper for an admission that has no mutation. | 2, 4 |
| `tests/test_quota_parks.py` (create) | Ledger semantics: one active park per route, expiry on read, release, route isolation. | 2 |
| `synlynk/dispatch.py` (modify) | `_record_provider_quota_exhaustion` classifies and parks the rejected route; `_format_job_summary` names the kind. | 3 |
| `synlynk/dispatch_pipeline.py` (modify) | `finalize` passes `model=request.model` into `_write_job_summary`, so the summary can name the parked route's track. | 3 |
| `tests/test_quota_park_on_rejection.py` (create) | A rejected job writes a park on the right route and kind; a healthy sibling route stays eligible; the summary names it. | 3 |
| `synlynk/quota.py` (modify) | `provider_pool_preflight` consults the park ledger first. | 4 |
| `synlynk/cli.py` (modify) | `--override-quota-park <approval-ref>` on dispatch; `quota parks` / `quota unpark` subparsers. | 4, 7 |
| `synlynk/taxonomy.py` (modify) | `dispatch --override-quota-park` entry (Task 4); `quota parks`, `quota unpark` and `quota unpark --approval-ref` entries (Task 7). | 4, 7 |
| `docs/reference/commands.md`, `README.md` (modify) | Regenerated after each taxonomy change — never hand-edited. | 4, 7 |
| `tests/test_quota_park_preflight.py` (create) | Parked route blocks preflight, survives `--force-harness`, yields only to an approved override. | 4 |
| `synlynk/scheduler.py` (modify) | `_compute_schedule_plan` excludes a candidate whose own route is parked. | 5 |
| `synlynk/launch_dag.py` (modify) | **The runner integration file.** Three seams: the failover chain (`_next_failover_harness`, `handle_job_outcome`), the one readiness trigger (`get_ready_nodes`, restructured into lift → readiness walk → reroute/apply via `_lift_quota_parked_nodes` and `_resolve_quota_routes`), and the admission seam (`LaunchDAG.admit_claimed_node` / `_defer_claimed_node`, reached through `_select_and_admit` from `cmd_run_dag`). See "Node lifecycle model" below. | 5 |
| `tests/test_quota_park_retry_budget.py` (create) | The only focused tests for the runner integration — `tests/` has no `launch_dag` suite. Covers: one rejection does not produce repeated dispatches; nested retries stop; the block derives durably from the ledger across a DAG rebuild; a blocked node revives on whichever route of its failover set returns first; a fresh or lease-revived node on a parked route is re-pointed onto an eligible one rather than yielded on the refused route; expiry and manual release both revive inside a readiness pass; one capacity slot admits exactly one of two distinct revived nodes, and `claim_node` is shown to be per-node mutual exclusion rather than capacity; a re-park between selection and admission blocks without spending a retry; a stale lease token neither admits nor blocks. | 5 |
| `synlynk/jobs.py`, `synlynk/status.py` (modify) | Render the cause on `synlynk jobs` and `synlynk status`. | 6 |
| `tests/test_quota_show_cause.py` (create) | Both surfaces print kind + next eligible. | 6 |
| `tests/test_quota_parks_cli.py` (create) | `quota parks` / `quota unpark`, the unpark authority gate, and its scoping: omitted `--gateway`/`--track` leave sibling parks intact, and a failed or empty release does not spend the approval. | 7 |

Seven tasks, one commit each, each sized for one dispatched job. Order is load-bearing: 1 → 2 → 3 → 4 → 5 → 6 → 7.

**Before Task 4 and Task 7:** dispatch worktrees are sparse-checked-out and omit `docs/`. Run `git sparse-checkout disable` once in the worktree before either task regenerates command docs, or the regenerated `docs/reference/commands.md` will be written into a tree that does not contain the rest of `docs/` (gh:#6100).

---

## Node lifecycle model (one model; Tasks 4, 5 and 7 refer to it, none restates it)

Parking has to behave as a **deferral**, not a failure and not a termination. Everything below is stated once, here. Tasks 4, 5 and 7 cite this section rather than re-deriving it, so a reviewer checks one model, not three.

### L1. The durable carrier of a block is the ledger, not the node

`LaunchDAG` is **in-memory only**, despite its "Durable DAG" docstring: `launch_dag.py` contains no `INSERT`/`UPDATE` against any node table, and `cmd_run_dag` (line 435) rebuilds every node from the `stories` rows on each invocation. So a `blocked` status written onto a `DAGNode` **does not survive the process**, and `retry_count` / `failed_harnesses` do not either.

**Decision: the block is derived from the park ledger on every readiness pass, so it persists across invocations without any new schema.** `harness_parks` (Task 2) is the durable state; the node's `blocked` status is a *projection* of it. A rebuilt DAG re-derives the same block from the same ledger row, because the ledger row is what outlived the process.

Consequences, stated plainly rather than implied:

- **Within a process**, `retry_count` and `failed_harnesses` are retained exactly across block → revive (L3). A park spends no retry and refunds none.
- **Across invocations**, the whole retry budget resets to zero, because the DAG is rebuilt from `stories`. That is today's pre-existing behaviour for every node and every failure reason; this plan neither relies on it nor worsens it. Making DAG node state durable is out of scope for P0 and is **not** filed as a follow-up by this slice (see "Handover to P1").
- There is **no new table, no scheduler daemon and no timer thread.** The alternative — persisting node state — is strictly larger than P0.

### L2. There is exactly one readiness trigger: `LaunchDAG.get_ready_nodes()`

`get_ready_nodes` is the only place the DAG decides what may run next (`cmd_run_dag` line 474, and every other scheduling caller). It reconciles node state against the ledger **in three directions**, in a fixed order, on the same pass. The order is load-bearing, because two of the three can only be decided once readiness itself is known:

| # | Direction | Runs | Condition | Effect |
|---|---|---|---|---|
| 1 | **Lift** | **before** the readiness walk — the walk skips `blocked` unconditionally | node is `blocked` with a `quota_parked:` error, and some route in its failover set is eligible | `ready`, **pointed at that route** |
| 2 | **Reroute** | **after** the readiness walk, over exactly the nodes it produced | node is about to be yielded, its own route is parked, and some *other* route in its failover set is eligible | stays `ready`, **re-pointed at that route**, and is still yielded |
| 3 | **Apply** (makes the block durable) | **after** the readiness walk, same candidate list | node is about to be yielded and **no** route in its failover set is eligible | `blocked` with the `quota_parked:` error, and dropped from the yielded list |

**Why 2 and 3 run after the walk, not before it.** Readiness is not a property of the node's status field alone: `get_ready_nodes` itself resolves `deps_done`, promotes `pending` → `ready`, and reclaims a `running` node whose lease has expired back to `ready` (`launch_dag.py:217-221`). A reconcile pass that ran *before* that walk would examine the wrong set in both directions — it would consider a `pending` node whose dependencies are not done (and could block it for a park that will have expired long before it is runnable), and it would miss a node the walk is about to revive by lease expiry on this very pass. Running the route decisions over the walk's own output makes "otherwise runnable" mean exactly what the scheduler means by it, and gives lease-revived and newly-dependency-satisfied nodes the same route treatment as every other candidate. The lift direction is the one that must precede the walk, for the mirror-image reason: a `blocked` node is never in the walk's output at all, so nothing downstream of the walk could ever revive it.

**Reroute is not an optimisation; omitting it is a defect.** A node whose own route is parked while an alternative is healthy is *runnable* — on the alternative. If direction 2 is dropped and only 1 and 3 exist, such a node is neither blocked (an alternative is eligible, so direction 3 declines) nor re-pointed, so it is yielded on the parked route, refused at admission (L4), and blocked; the next invocation rebuilds it from `stories` on the same parked default route and repeats the cycle indefinitely. The three directions are therefore exhaustive over the candidate set by construction: for every otherwise-runnable node, either its own route is eligible (yield unchanged), or an alternative is (direction 2), or none is (direction 3).

**One eligibility predicate per pass, shared by all three directions.** It is built once at the top of `get_ready_nodes` and handed to each phase, so lift, reroute and apply cannot disagree about the ledger within one pass, and it is discarded when the pass returns (L4.1).

The *apply* direction is what L1 means by "derived": a node blocked in a previous invocation is re-blocked by the first readiness pass of the next one, from the ledger alone. The handler write in Task 5 Step 4 is only the within-pass fast path for a node that just failed; the reconcile pass is the durable path, and the two must produce the same `quota_parked:` error prefix (hence the shared `_QUOTA_PARK_ERROR_PREFIX` constant).

**`cmd_run_dag` makes one readiness pass and returns.** It is not a tick loop, and nothing in the repo calls it on a schedule (`grep -rn 'cmd_run_dag' synlynk/` → `synlynk/cli.py:3978` only). This plan therefore does **not** claim a "next tick" inside one invocation. The next readiness pass is the next invocation of `synlynk run --dag --unattended`, by an operator or by whatever external cadence already drives it; L1's derivation is what makes that next invocation see the same block. **No recurring scheduling entry point is added by P0.** Of the two ways to make a deferral survive — add a recurring scheduler, or persist the block across invocations — this plan takes the second, by derivation from the ledger.

**Tests may not call the phase helpers (`_lift_quota_parked_nodes`, `_resolve_quota_routes`) directly** to prove a revival, a reroute or a block. Every lifecycle test drives `get_ready_nodes()` (and, where admission matters, `claim_node` + `admit_claimed_node`), so the trigger wiring and the phase ordering are under test and not just the helpers.

### L3. Every route decision re-evaluates the same failover set, and persists the route it picks

A node is blocked only when **no** route in its failover set is eligible. It must therefore revive when **any** of them becomes eligible — not only when its own current route does. A current route with an indefinite `auth` or `balance` park (no reset on a timer, Task 1) and a sibling candidate whose `burst` park expires in 60 seconds is the exact case a current-harness-only check strands forever.

**The same rule governs a node that was never blocked.** A node whose own route is parked is in exactly the same position whether it arrived there by failing over, by a lift on an earlier pass, or by being rebuilt fresh from `stories` onto a parked default route (L1) — in all three cases the failover set is the thing that decides, and the route it returns must be *assigned*, not merely consulted. A route decision that resolves an eligible alternative and then leaves `node.harness` pointing at the parked route has done nothing: the node is yielded on the refused route, bounced at admission, and rebuilt onto the same route next invocation (L2 direction 2). **Every call site that asks the helper must either assign its answer or block the node; none may test it and discard it.**

So the failover decision (Task 5 Step 4), the lift decision, the reroute decision and the apply decision (L2 directions 1-3) all call **the same helper with the same arguments**:

```python
_next_failover_harness(node.harness, node.failed_harnesses, node.required_capabilities, is_parked=...)
```

- Returns `None` → nothing eligible → stay/become `blocked`.
- Returns a harness → **assign it to `node.harness`** (that is what "persists the selected route" means — the node runs on the route that is actually eligible, not on the one it was parked on or rebuilt onto) and leave/set the node `ready`.
- `node.retry_count` and `node.failed_harnesses` are **not read for mutation and not written** on any of these edges. Re-pointing the harness deliberately does not append the parked route to `failed_harnesses`: the route was never tried, it was refused before the attempt.

`_next_failover_harness` returns `current` unchanged when `current` is unparked, so the common case — the node's own route being healthy, or returning — keeps today's behaviour, and the assignment is a no-op rather than a special case the callers have to branch on.

### L4. Admission: fresh exact-route validation, a current lease, and deferral as one guarded transition

Selection (`get_ready_nodes` → `claim_node`) and dispatch are separated in time, so a park recorded *after* selection must still be honoured, a cached eligibility answer must never be the thing a launch is authorised on, and a *lease* issued before that gap must still be the current one when admission acts on it.

1. **The reconcile pass's predicate cache is per pass.** It is built once at the top of `get_ready_nodes`, shared by the three phases of that pass, and discarded when the pass returns, so no eligibility answer crosses a pass boundary. It is a read-consistency device for one pass, never an admission token.
2. **Fresh exact-route validation at admission.** `LaunchDAG.admit_claimed_node(node_id, token)` re-resolves the node's concrete route and re-reads the ledger with **no cache**, immediately before launch. A stale "eligible" from selection cannot admit anything; the ledger read at admission is the authority. The same holds one layer down: `provider_pool_preflight` (Task 4) re-reads the ledger for the exact `(harness, gateway, track)` on every call, so a dispatch that slips past the DAG is still refused.
3. **Capacity and mutual exclusion are two different mechanisms, and only one of them bounds concurrency.** This distinction is pinned here because conflating them produces tests that look like contention tests and prove nothing.

   | Mechanism | Owner | Scope | What it actually guarantees |
   |---|---|---|---|
   | **Capacity** | `_select_and_admit(dag, max_parallel)`, called by `cmd_run_dag` (Task 5 Step 6) — the single named capacity owner | **Per invocation, DAG-global**: at most `max_parallel` nodes are claimed and admitted per readiness pass, counted across the whole DAG | A bound on total concurrent launches per pass. It is **not** per route, per harness or per gateway, and it does not know a route from any other. |
   | **Mutual exclusion** | `LaunchDAG.claim_node` | **Per node** | That one node is claimed once: it returns `None` unless `node.status == "ready"` and flips it to `running`. It is an idempotence guard on a single node, **not** a capacity device. |

   The consequence a reviewer should check: **claiming `n1` does not in any way prevent claiming `n2`, including on the very same route.** If both fall inside the `max_parallel` slice, both get tokens. What stops the second one launching on a route that was re-parked in between is not the claim — it is admission's own uncached ledger read (point 2), which each node performs independently. **A test that claims one node twice exercises mutual exclusion only**; proving the one-slot behaviour requires two *distinct* nodes driven through `_select_and_admit` with `max_parallel=1`.

   **P0 adds no per-route capacity.** A route-level concurrency cap ("at most N concurrent launches on `grok native/default`") does not exist today and is not introduced here; it is recorded in "Handover to P1". Reviving several nodes onto one route is therefore safe only in the sense that each re-validates at admission and the first re-park defers all the later ones in that pass — not in the sense that the route is rate-limited.
4. **A quota deferral at admission requires a current lease and is one guarded transition.** Admission acts on a node it does not exclusively own: the lease can expire and `get_ready_nodes` can reclaim the node (`launch_dag.py:217-221`), after which another pass may re-claim it under a *new* token. So:

   - **A current lease token is required for both outcomes, admit and defer.** `admit_claimed_node` first checks `node.lease_token == token` and that `node.lease_expires` has not passed. A stale or superseded token admits nothing *and blocks nothing* — it returns a refusal and leaves the node exactly as it is. Without this check a holder of an expired token could admit a launch for a node another pass now owns, or could block a node that is legitimately running under a newer claim.
   - **Clearing the lease and writing the block are a single guarded operation**, `_defer_claimed_node(node_id, token, error)`, which re-checks the token and then performs both under that one guard. The earlier draft's `release_claim(...)` followed by `advance_node(..., "blocked")` is wrong in two ways: it ignores `release_claim`'s return value, so a token that had already been replaced produced an unconditional `advance_node` that clobbered the newer claim; and it passes through a transient `ready` state (`release_claim` sets `running` → `ready`) that another reader can observe between the two calls. One guarded transition has neither problem — and `advance_node` already clears the lease itself, so no separate release call is needed.
   - **Charge no retry.** `retry_count` and `failed_harnesses` are untouched: a launch refused by preflight is not an attempt. The node is then an ordinary `quota_parked:` block and revives through L2/L3 like any other.

A node can therefore cycle `ready → running → blocked → ready` across passes without spending budget. That cycle is bounded by the re-park's own duration, not by the retry budget, and it is the intended shape: the work is deferred until the provider accepts it, and `synlynk jobs` / `synlynk status` (Task 6) show the cause throughout.

### L5. Release, expiry and override are three different things

| Mechanism | What it changes | Effect on a `quota_parked:` blocked node |
|---|---|---|
| **Timed expiry** (Task 2) | nothing is written; `active_park` returns `None` once `next_eligible_at` has passed | **Ledger wakeup.** The next readiness pass sees the route eligible and revives the node (L2/L3). |
| **Manual release** — `synlynk quota unpark` (Task 7) | marks the row `released` | **Ledger wakeup.** Identical to expiry from the node's point of view: `is_route_parked` returns `False`, the next readiness pass revives the node. |
| **One-shot dispatch override** — `dispatch --override-quota-park <ref>` (Task 4) | **nothing in the ledger**; it admits exactly one dispatch past preflight and consumes one owner approval | **None.** The park stays active and the predicate stays true, so a blocked DAG node is **not** revived by an override. The override is an admission exception for one dispatch, not a wakeup. |

This is the distinction the earlier draft of this plan collapsed. Expiry and release are *ledger wakeups* and are indistinguishable to every caller — which is why there is no expiry hook and no unpark callback: both already surface as `is_route_parked(...) is False` on the next readiness pass, and a hook would add a second, racier path to the same transition for no behaviour gain. The override is a *separate admission path* that leaves the ledger alone; an operator who wants a blocked node to run again uses `quota unpark`, which carries the same owner authority (Task 7).

### L6. Precedence: an exhausted retry budget outranks a quota deferral

Pinned, so the failure handler has one evaluation order and no ambiguity:

1. **`retry_count >= max_retries` is checked first.** The node goes `failed` (terminal) and the park is not consulted. A node with no budget left has no attempt to defer, so deferring it would strand it in `blocked` with nothing that could ever dispatch it.
2. **Otherwise** the route-aware failover set is resolved (L3). `None` → `blocked` (`quota_parked:`), with no mutation of `retry_count` or `failed_harnesses`.
3. **Otherwise** today's behaviour: append the current harness to `failed_harnesses`, increment `retry_count`, point `node.harness` at the chosen route, set `ready`.

"A park spends no retry" is a statement about step 2, not a claim that a park restores budget spent in step 3 or defers the terminal decision in step 1.

### L7. The node state table — every edge, with its trigger and retry effect

This is the only copy of this table in the plan.

| From | Trigger (named entry point) | To | `retry_count` | `failed_harnesses` | `harness` |
|---|---|---|---|---|---|
| `pending` | dependencies all `done` — `get_ready_nodes` | `ready` | unchanged | unchanged | unchanged |
| `ready` | no route in the failover set eligible — `get_ready_nodes` → `_resolve_quota_routes` (**new**, L2 direction 3 / apply) | `blocked` (`quota_parked:`) | **unchanged** | **unchanged** | **unchanged** |
| `ready` | own route parked, an alternative eligible — `get_ready_nodes` → `_resolve_quota_routes` (**new**, L2 direction 2 / reroute) | `ready` (still yielded) | **unchanged** | **unchanged** | **the eligible alternative** |
| `ready` | `claim_node` | `running` | unchanged | unchanged | unchanged |
| `ready` | not inside this pass's `max_parallel` slice — `_select_and_admit` (capacity, L4.3) | `ready` | unchanged | unchanged | unchanged |
| `ready` | `claim_node` returns `None` (node no longer `ready`) — per-node mutual exclusion, **not** capacity (L4.3) | `ready` | unchanged | unchanged | unchanged |
| `running` | lease expiry — `get_ready_nodes` | `ready` | unchanged | unchanged | unchanged |
| `running` | `release_claim` | `ready` | unchanged | unchanged | unchanged |
| `running` | success — `handle_job_outcome` | `done` | unchanged | unchanged | unchanged |
| `running` | route parked at admission, or dispatch returned `deferred`, **with a current lease token** — `admit_claimed_node` → `_defer_claimed_node` (**new**, L4.4; one guarded transition, no separate release) | `blocked` (`quota_parked:`) | **unchanged** | **unchanged** | **unchanged** |
| `running` | admission called with a **stale or superseded** lease token — `admit_claimed_node` (**new**, L4.4) | `running` (**no transition**; refusal only) | unchanged | unchanged | unchanged |
| `running` | failure, `retry_count >= max_retries` — `handle_job_outcome` (L6 step 1, evaluated **before** any park check) | `failed` (terminal) | unchanged | unchanged | unchanged |
| `running` | failure, budget left, **no** eligible route in the failover set — `handle_job_outcome` (**new**, L6 step 2) | `blocked` (`quota_parked:`) | **unchanged** | **unchanged** | **unchanged** |
| `running` | failure, budget left, an eligible failover route exists — `handle_job_outcome` (L6 step 3) | `ready` | **+1** | current appended | next route |
| `blocked` (`quota_parked:`) | some route in the failover set became eligible, by expiry or by `quota unpark` — `get_ready_nodes` → `_lift_quota_parked_nodes` (**new**, L2 direction 1 / L3) | `ready` | **unchanged** | **unchanged** | **the eligible route** (current if unparked, else the first unparked failover candidate) |
| `blocked` (`quota_parked:`) | no route eligible — same pass | `blocked` | unchanged | unchanged | unchanged |
| `blocked` (`quota_parked:`) | `dispatch --override-quota-park` — admission exception only, no ledger change (L5) | `blocked` | unchanged | unchanged | unchanged |
| `blocked` (any other error) | any pass — the lift phase is scoped by the `quota_parked:` prefix | `blocked` | unchanged | unchanged | unchanged |
| `pending` \| `ready` \| `running` \| `failed` | `escalate_node` | `awaiting_approval` | unchanged | unchanged | unchanged |
| `blocked` (`quota_parked:`) | `escalate_node` | **not reachable** | — | — | — |

Note what the `harness` column shows: **every** row that consults the failover set either writes a route into `harness` or moves the node to `blocked`. There is no row where the helper is asked and its answer discarded — that absence is L3's assignment rule, stated as a property of the table (L2 direction 2 is the row that the earlier draft was missing).

Three rows carry the invariants a reviewer should check hardest:

- **The bolded "unchanged" columns are the budget-preservation invariant.** Every edge into and out of a `quota_parked:` block leaves `retry_count` and `failed_harnesses` exactly as they were. A park is a deferral in both directions.
- **Parking alone never escalates and never terminates.** The last row is the reconciliation of the old table's unrestricted `any → escalate_node` row: a `quota_parked:` blocked node is not an escalation source. It must first return to `ready` (L2/L3) and run again; escalation then comes from that run's outcome, not from the park. `escalate_node`'s own guard enumerates the states above, and the `quota_parked:` block is not among them.
- **Only a current lease token moves a `running` node, and the two `running` → `blocked`/no-transition rows are the pair to read together.** A stale token is a refusal with no state change at all; a current token performs the lease clear and the block as one guarded step (L4.4). No row writes `blocked` over a node another pass now owns, and no row passes through `ready` on the way there.

---

### Task 1: Quota failure classifier

Pure, dependency-free classification. No schema, no CLI, no dispatch wiring — those are Tasks 2-4.

**Files:**
- Create: `synlynk/quota_classifier.py`
- Test: `tests/test_quota_classifier.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_classifier.py`:

```python
"""Classification of real provider quota rejections (gh:#6366 P0, umbrella gh:#6400).

Every `log_text` below is recorded error text from the 2026-12-30 incident,
trimmed to the matching sentence. No host, key, account or personal detail.
"""

from datetime import datetime, timezone

from synlynk.quota_classifier import (
    QUOTA_KINDS,
    classify_quota_failure,
    _parse_retry_after,
)

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


def test_grok_balance_exhausted_is_a_balance_kind_with_no_reset():
    result = classify_quota_failure(
        "grok",
        "error: 402 Payment Required: Grok Build usage balance exhausted",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "balance"
    # A balance does not refill on a timer; a park with no reset must not
    # invent one, or the queue is released into the same wall.
    assert result["next_eligible_at"] is None


def test_agy_credit_balance_is_a_balance_kind():
    result = classify_quota_failure(
        "agy",
        "RESOURCE_EXHAUSTED: your AI credits balance is too low to run this model",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "balance"
    assert result["next_eligible_at"] is None


def test_claude_monthly_spend_limit_is_a_monthly_kind():
    result = classify_quota_failure(
        "claude",
        '{"type":"error","error":{"type":"usage_limit_reached",'
        '"message":"You have reached your monthly spend limit."}}',
        status_code=429,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "monthly"


def test_claude_window_limit_without_monthly_wording_is_the_5h_window():
    result = classify_quota_failure(
        "claude",
        '{"type":"error","error":{"type":"usage_limit_reached",'
        '"message":"usage limit reached, resets in 5 hours"}}',
        status_code=429,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "window_5h"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 17, 0, 0, tzinfo=timezone.utc)


def test_retry_after_seconds_wins_over_the_kind_default():
    result = classify_quota_failure(
        "codex",
        "429 Too Many Requests: rate limit exceeded, slow down",
        status_code=429,
        retry_after="30",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "burst"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 12, 0, 30, tzinfo=timezone.utc)


def test_auth_failure_is_classified_separately_from_quota():
    result = classify_quota_failure(
        "codex",
        "401 Unauthorized: authentication_error, invalid api key",
        status_code=401,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "auth"
    assert result["next_eligible_at"] is None


def test_a_bare_429_with_no_body_evidence_is_unknown_not_healthy():
    # Classify by body first, status code second: a bare 429 is real evidence
    # of *something*, so it parks conservatively rather than being dropped.
    result = classify_quota_failure("grok", "HTTP 429", status_code=429, now=NOW)
    assert result is not None
    assert result["kind"] == "unknown"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 13, 0, 0, tzinfo=timezone.utc)


def test_an_ordinary_failure_is_not_a_quota_failure():
    assert classify_quota_failure("claude", "AssertionError: expected 3, got 4", now=NOW) is None
    assert classify_quota_failure("claude", "", now=NOW) is None
    assert classify_quota_failure("claude", None, now=NOW) is None


def test_a_job_log_mentioning_429_in_passing_is_not_a_quota_failure():
    # Regression on the reason _log_is_provider_quota_exhausted refused a bare
    # status match: job logs discuss retries and status codes as prose.
    text = "the client retries on 429 and 503 before giving up"
    assert classify_quota_failure("claude", text, now=NOW) is None


def test_every_signature_declares_a_known_kind_and_a_source():
    from synlynk.quota_classifier import QUOTA_SIGNATURES

    for signature in QUOTA_SIGNATURES:
        assert signature["kind"] in QUOTA_KINDS
        assert signature["source"], f"signature {signature['pattern'].pattern} has no source"


def test_parse_retry_after_accepts_seconds_and_http_date():
    assert _parse_retry_after("120", NOW) == datetime(2026, 12, 30, 12, 2, 0, tzinfo=timezone.utc)
    assert _parse_retry_after("Wed, 30 Dec 2026 13:00:00 GMT", NOW) == datetime(
        2026, 12, 30, 13, 0, 0, tzinfo=timezone.utc
    )
    assert _parse_retry_after("soon", NOW) is None
    assert _parse_retry_after(None, NOW) is None
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_classifier.py`
Expected: collection error — `ModuleNotFoundError: No module named 'synlynk.quota_classifier'`.

- [ ] **Step 3: Write the implementation**

Create `synlynk/quota_classifier.py`:

```python
"""Classify a provider quota or billing rejection by kind (gh:#6366 P0).

Pure functions only: no database, no I/O, no imports from synlynk modules
that touch state. The park ledger (synlynk/quota_parks.py) and dispatch
consume this; neither is imported here.

Classification reads the error *body* first and the HTTP status second. A
bare status code is weak evidence: job logs discuss "429" as prose, so a
status code alone only classifies when it appears as an actual rejection
line, and then only as `unknown` with a conservative interval.
"""

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

# Kinds, in the order a park escalates. `unknown` is last on purpose: a
# harness we cannot classify is never labelled healthy (owner, Decision 5).
QUOTA_KINDS = (
    "burst",
    "window_5h",
    "weekly",
    "monthly",
    "balance",
    "auth",
    "unknown",
)

# How long a park of each kind lasts when the provider states no reset.
# None means "no reset on a timer": a balance refills only when topped up and
# an auth failure clears only when the credential is fixed, so neither may be
# released automatically. `unknown` gets one conservative hour — long enough
# not to be a retry storm, short enough that a misclassification is cheap.
_DEFAULT_PARK_SECONDS: dict[str, Optional[int]] = {
    "burst": 60,
    "window_5h": 5 * 3600,
    "weekly": 7 * 86400,
    "monthly": 30 * 86400,
    "balance": None,
    "auth": None,
    "unknown": 3600,
}

# "resets in 5 hours" / "try again in 42 minutes" / "retry after 30 seconds".
_STATED_RESET_RE = re.compile(
    r"(?:resets?|try again|retry)\s+(?:in|after)\s+(\d+)\s*"
    r"(second|minute|hour|day)s?",
    re.IGNORECASE,
)

_UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}

# Ordered most specific first; the first match wins. Each entry records the
# evidence it was written from so a future reader can retire it.
QUOTA_SIGNATURES: tuple[dict[str, Any], ...] = (
    {
        "harness": "agy",
        "kind": "balance",
        "pattern": re.compile(
            r"resource_exhausted|credits balance is too low|your ai credits balance",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 recorded Agy rejections, 2026-12-29",
    },
    {
        "harness": "*",
        "kind": "balance",
        "pattern": re.compile(
            r"402\s+payment\s+required|usage balance exhausted|insufficient_quota"
            r"|balance is insufficient",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 recorded Grok 402 rejections, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "monthly",
        "pattern": re.compile(r"monthly (?:spend )?limit|monthly quota", re.IGNORECASE),
        "source": "gh:#6366 recorded Claude 429 usage_limit_reached, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "weekly",
        "pattern": re.compile(r"weekly (?:spend )?limit|weekly quota", re.IGNORECASE),
        "source": "gh:#6366 audit of provider window vocabulary, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "window_5h",
        "pattern": re.compile(
            r"usage_limit_reached|usage limit reached|quota_exceeded", re.IGNORECASE
        ),
        "source": "gh:#6366 recorded Claude 429 usage_limit_reached, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "auth",
        "pattern": re.compile(
            r"authentication_error|invalid api key|401\s+unauthorized"
            r"|403\s+forbidden",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 Gap 6 — auth must not be parked as quota, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "burst",
        "pattern": re.compile(
            r"rate limit exceeded|too many requests|rate_limit_error", re.IGNORECASE
        ),
        "source": "Microsoft retry-storm guidance cited in gh:#6366, 2026-12-30",
    },
)

# A status code counts only when it reads as a rejection line, not as prose.
_REJECTION_STATUS_RE = {
    429: re.compile(r"(?:^|[^0-9a-z])(?:http[/ ]?[\d.]*\s*)?429\b", re.IGNORECASE),
    402: re.compile(r"(?:^|[^0-9a-z])(?:http[/ ]?[\d.]*\s*)?402\b", re.IGNORECASE),
}


def _parse_retry_after(value, now: datetime) -> Optional[datetime]:
    """Resolve a Retry-After header to an absolute UTC instant.

    Accepts delta-seconds and an HTTP-date, per RFC 9110. Anything else is
    None: a header we cannot read must not become a fabricated reset time.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return now + timedelta(seconds=int(text))
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _stated_reset(text: str, now: datetime) -> Optional[datetime]:
    """Read a reset interval the provider stated in its own message."""
    match = _STATED_RESET_RE.search(text)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    seconds = amount * _UNIT_SECONDS[unit]
    return now + timedelta(seconds=seconds)


def _default_next_eligible(kind: str, now: datetime) -> Optional[datetime]:
    seconds = _DEFAULT_PARK_SECONDS.get(kind)
    if seconds is None:
        return None
    return now + timedelta(seconds=seconds)


def classify_quota_failure(
    harness: str,
    log_text: Optional[str],
    *,
    status_code: Optional[int] = None,
    retry_after=None,
    now: Optional[datetime] = None,
) -> Optional[dict]:
    """Classify a harness rejection, or return None when it is not one.

    Returns a dict with:
      kind:              one of QUOTA_KINDS
      matched_signature: the pattern that matched, or a status-code marker
      next_eligible_at:  aware UTC datetime, or None for "no reset on a timer"
      reason:            a short, stable, operator-readable cause string

    `None` means "this is not a quota or billing rejection" — the caller must
    not park on it.
    """
    now = now or datetime.now(timezone.utc)
    text = log_text or ""
    if not text.strip():
        return None

    lowered_harness = (harness or "").strip().lower()
    for signature in QUOTA_SIGNATURES:
        if signature["harness"] not in ("*", lowered_harness):
            continue
        match = signature["pattern"].search(text)
        if not match:
            continue
        kind = signature["kind"]
        next_eligible = (
            _parse_retry_after(retry_after, now)
            or _stated_reset(text, now)
            or _default_next_eligible(kind, now)
        )
        return {
            "kind": kind,
            "matched_signature": signature["pattern"].pattern,
            "next_eligible_at": next_eligible,
            "reason": f"{kind}:{match.group(0).strip().lower()[:48]}",
        }

    # Body said nothing we recognise. A rejection status code on its own is
    # still evidence that the provider refused us, so park conservatively as
    # `unknown` rather than report the harness healthy.
    pattern = _REJECTION_STATUS_RE.get(status_code)
    if pattern and pattern.search(text):
        next_eligible = (
            _parse_retry_after(retry_after, now)
            or _stated_reset(text, now)
            or _default_next_eligible("unknown", now)
        )
        return {
            "kind": "unknown",
            "matched_signature": f"status:{status_code}",
            "next_eligible_at": next_eligible,
            "reason": f"unknown:http_{status_code}",
        }
    return None
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_classifier.py`
Expected: `12 passed`.

- [ ] **Step 5: Run the neighbouring suites for regressions**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py`
Expected: all pass; nothing imports the new module yet, so this is a baseline check.

- [ ] **Step 6: Commit**

```bash
git add synlynk/quota_classifier.py tests/test_quota_classifier.py
git commit -m "feat(quota): classify provider quota rejections by kind

P0 Task 1 of gh:#6400 (spec gh:#6366). Pure classifier over recorded real
error text: burst, window_5h, weekly, monthly, balance, auth, unknown.
Body first, status code second; an unreadable rejection is unknown, never
healthy.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 2: Park ledger — migration 67 and accessors

The ledger is keyed on the **route**, not the harness: `(harness, gateway, track)`. `gateway` and `track` are the two account/model-track dimensions `harness_quotas` already carries, so a park binds exactly the route that was refused and leaves a healthy sibling route eligible (#6366 Decision 3, and oh-my-pi's sibling-blocking warning cited there).

**Files:**
- Create: `synlynk/migrations/m0067_harness_parks.py`
- Modify: `synlynk/migrations/runner.py:16-66` (import block and `MIGRATIONS` list)
- Modify: `synlynk/db_schema.py:626-639` (after the `harness_reservations` DDL)
- Create: `synlynk/quota_parks.py`
- Test: `tests/test_quota_parks.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_parks.py`:

```python
"""Park ledger: one active park per route, released at its reset.

P0 Task 2 of gh:#6400 (spec gh:#6366). A route is (harness, gateway, track).
"""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import (
    active_park,
    is_route_parked,
    list_active_parks,
    park_attempt_count,
    record_park,
    release_park,
)

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def test_migration_creates_the_parks_table(db_conn):
    row = db_conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_parks'"
    ).fetchone()
    assert row is not None


def test_the_table_carries_the_gateway_dimension(db_conn):
    cols = {row[1] for row in db_conn.execute("PRAGMA table_info(harness_parks)")}
    assert {"harness", "gateway", "track"} <= cols


def test_record_park_then_read_it_back(db_conn):
    record_park(
        db_conn,
        harness="grok",
        kind="balance",
        reason="balance:402 payment required",
        matched_signature="402\\s+payment\\s+required",
        next_eligible_at=None,
        evidence_job_id="job-aaaaaaaa",
        now=NOW,
    )
    park = active_park(db_conn, "grok", now=NOW)
    assert park is not None
    assert park["kind"] == "balance"
    assert park["gateway"] == "native"
    assert park["next_eligible_at"] is None
    assert park["evidence_job_id"] == "job-aaaaaaaa"
    assert park["attempts"] == 1


def test_a_park_is_scoped_to_one_track_not_the_whole_provider(db_conn):
    # oh-my-pi's warning, cited in gh:#6366: a provider-wide cooldown blocks
    # healthy sibling accounts. A park binds the account/model track only.
    record_park(
        db_conn, harness="agy", kind="balance", reason="balance:credits",
        matched_signature="credits balance is too low", next_eligible_at=None,
        track="track-a", now=NOW,
    )
    assert active_park(db_conn, "agy", track="track-a", now=NOW) is not None
    assert active_park(db_conn, "agy", track="track-b", now=NOW) is None


def test_a_park_is_scoped_to_one_gateway(db_conn):
    # The same harness reached through a different gateway is a different
    # account/route and must stay eligible.
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None,
        gateway="native", now=NOW,
    )
    assert active_park(db_conn, "grok", gateway="native", now=NOW) is not None
    assert active_park(db_conn, "grok", gateway="openrouter", now=NOW) is None


def test_is_route_parked_leaves_a_healthy_sibling_route_eligible(db_conn):
    # This is the predicate the routing filters in Task 5 call, so it must
    # answer per route. A park on one track of a harness must not report that
    # harness's sibling track as parked — collapsing the route dimension into
    # a harness-level set is exactly the sibling-blocking #6366 Decision 3
    # forbids.
    record_park(
        db_conn, harness="agy", kind="balance", reason="balance:credits",
        matched_signature="credits balance is too low", next_eligible_at=None,
        track="route-a", now=NOW,
    )
    assert is_route_parked(db_conn, "agy", track="route-a", now=NOW) is True
    assert is_route_parked(db_conn, "agy", track="route-b", now=NOW) is False
    assert is_route_parked(
        db_conn, "agy", gateway="gateway-b", track="route-a", now=NOW
    ) is False


def test_a_park_expires_on_read_once_its_reset_has_passed(db_conn):
    record_park(
        db_conn, harness="claude", kind="window_5h", reason="window_5h:usage limit",
        matched_signature="usage_limit_reached",
        next_eligible_at=NOW + timedelta(hours=5), now=NOW,
    )
    assert active_park(db_conn, "claude", now=NOW + timedelta(hours=4)) is not None
    assert active_park(db_conn, "claude", now=NOW + timedelta(hours=5, seconds=1)) is None


def test_a_balance_park_never_expires_on_a_timer(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    assert active_park(db_conn, "grok", now=NOW + timedelta(days=400)) is not None


def test_a_second_rejection_increments_the_shared_attempt_budget(db_conn):
    for _ in range(3):
        record_park(
            db_conn, harness="grok", kind="balance", reason="balance:402",
            matched_signature="402", next_eligible_at=None, now=NOW,
        )
    assert park_attempt_count(db_conn, "grok", now=NOW) == 3
    rows = db_conn.execute(
        "SELECT COUNT(*) FROM harness_parks WHERE harness='grok' AND status='active'"
    ).fetchone()
    assert rows[0] == 1, "repeat rejections must update one park, not stack rows"


def test_a_longer_kind_replaces_a_shorter_one(db_conn):
    # A monthly cap discovered while a burst park is active must not be
    # released in 60 seconds.
    record_park(
        db_conn, harness="claude", kind="burst", reason="burst:rate limit",
        matched_signature="rate limit exceeded",
        next_eligible_at=NOW + timedelta(seconds=60), now=NOW,
    )
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    park = active_park(db_conn, "claude", now=NOW + timedelta(minutes=5))
    assert park["kind"] == "monthly"


def test_release_park_clears_it_and_records_who(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    released = release_park(db_conn, "grok", released_by="operator", now=NOW)
    assert released == 1
    assert active_park(db_conn, "grok", now=NOW) is None
    row = db_conn.execute(
        "SELECT status, released_by FROM harness_parks WHERE harness='grok'"
    ).fetchone()
    assert row[0] == "released"
    assert row[1] == "operator"


def test_list_active_parks_returns_every_parked_route(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    parks = list_active_parks(db_conn, now=NOW)
    assert {p["harness"] for p in parks} == {"grok", "claude"}


def test_reads_do_not_fail_when_the_table_is_missing(db_conn):
    db_conn.execute("DROP TABLE harness_parks")
    db_conn.commit()
    assert active_park(db_conn, "grok") is None
    assert list_active_parks(db_conn) == []
    assert park_attempt_count(db_conn, "grok") == 0
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_parks.py`
Expected: collection error — `ModuleNotFoundError: No module named 'synlynk.quota_parks'`.

- [ ] **Step 3: Write the migration**

Create `synlynk/migrations/m0067_harness_parks.py`:

```python
"""Migration 67: harness_parks — backoff-until-reset ledger (gh:#6366 P0).

One active row per (harness, gateway, track) records why that route is
parked, which signature classified it, and when it next becomes eligible. A
NULL `next_eligible_at` means "no reset on a timer" (a balance or an auth
failure) and is never released automatically.

`gateway` and `track` mirror harness_quotas' own account/model-track columns
so a park binds the route the provider actually refused, leaving a healthy
sibling route (another gateway, another model track) eligible.

Deliberately has no `pool` column: Decision 2's pool separation is phase P1
of gh:#6400 and will be added by a later migration as a nullable column, so
nothing here assumes a user has more than one pool.
"""

import sqlite3

from synlynk.migrations import Migration

_DDL = """
CREATE TABLE IF NOT EXISTS harness_parks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    harness           TEXT NOT NULL,
    gateway           TEXT NOT NULL DEFAULT 'native',
    track             TEXT NOT NULL DEFAULT 'default',
    kind              TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',
    reason            TEXT,
    matched_signature TEXT,
    evidence_job_id   TEXT,
    attempts          INTEGER NOT NULL DEFAULT 1,
    parked_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    next_eligible_at  TIMESTAMP,
    released_at       TIMESTAMP,
    released_by       TEXT
)
"""


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(_DDL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_harness_parks_active "
        "ON harness_parks(harness, gateway, track, status)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_harness_parks_next_eligible "
        "ON harness_parks(next_eligible_at)"
    )
    # Partial unique index: at most one active park per route, so a repeat
    # rejection updates the existing park instead of stacking rows.
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_harness_parks_one_active "
        "ON harness_parks(harness, gateway, track) WHERE status = 'active'"
    )


MIGRATION = Migration(
    version=67,
    name="harness_parks",
    up=_up,
)
```

- [ ] **Step 4: Register the migration**

In `synlynk/migrations/runner.py`, add the import directly after the `m0066` import line:

```python
from synlynk.migrations.m0067_harness_parks import MIGRATION as M0067
```

and append `M0067` to the `MIGRATIONS` list, on its own line after `M0066,`:

```python
    M0066,
    M0067,
]
```

- [ ] **Step 5: Add the fresh-DB DDL**

In `synlynk/db_schema.py`, immediately after the `idx_harness_reservations_harness` index line (currently line 638), insert:

```sql
-- Backoff ledger (gh:#6366 P0): one active row per (harness, gateway, track)
-- records why that route is parked and when it is next eligible. NULL
-- next_eligible_at means "no reset on a timer" (balance, auth).
CREATE TABLE IF NOT EXISTS harness_parks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    harness           TEXT NOT NULL,
    gateway           TEXT NOT NULL DEFAULT 'native',
    track             TEXT NOT NULL DEFAULT 'default',
    kind              TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',
    reason            TEXT,
    matched_signature TEXT,
    evidence_job_id   TEXT,
    attempts          INTEGER NOT NULL DEFAULT 1,
    parked_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    next_eligible_at  TIMESTAMP,
    released_at       TIMESTAMP,
    released_by       TEXT
);
CREATE INDEX IF NOT EXISTS idx_harness_parks_active ON harness_parks(harness, gateway, track, status);
CREATE INDEX IF NOT EXISTS idx_harness_parks_next_eligible ON harness_parks(next_eligible_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_harness_parks_one_active
    ON harness_parks(harness, gateway, track) WHERE status = 'active';
```

- [ ] **Step 6: Write the accessors**

Create `synlynk/quota_parks.py`:

```python
"""Park ledger accessors: record, read, and release a route park.

P0 of gh:#6366 / umbrella gh:#6400. Kept out of synlynk/quota.py, which is
already long and owns headroom arithmetic; this module owns only the
backoff-until-reset ledger (`harness_parks`, migration 67).

A park is keyed on the route — (harness, gateway, track) — not on the
harness, so a refused account/model track does not block a healthy sibling.

Every read is defensive: an older state.db without the table must degrade to
"not parked" rather than hard-block dispatch, exactly as the quota gate's own
degraded mode does.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional

# Longest-lasting kind wins when a new rejection arrives while a park is
# already active: discovering a monthly cap during a burst park must not be
# released in 60 seconds.
_KIND_SEVERITY = {
    "burst": 1,
    "unknown": 2,
    "window_5h": 3,
    "weekly": 4,
    "monthly": 5,
    "auth": 6,
    "balance": 7,
}

DEFAULT_GATEWAY = "native"
DEFAULT_TRACK = "default"


def _now(now: Optional[datetime]) -> datetime:
    return now or datetime.now(timezone.utc)


def _to_text(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _from_text(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _table_exists(conn) -> bool:
    try:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_parks'"
            ).fetchone()
            is not None
        )
    except sqlite3.Error:
        return False


def _row_to_park(row) -> dict:
    return {
        "id": row[0],
        "harness": row[1],
        "gateway": row[2],
        "track": row[3],
        "kind": row[4],
        "reason": row[5],
        "matched_signature": row[6],
        "evidence_job_id": row[7],
        "attempts": int(row[8] or 0),
        "parked_at": row[9],
        "next_eligible_at": _from_text(row[10]),
    }


_SELECT = (
    "SELECT id, harness, gateway, track, kind, reason, matched_signature, "
    "evidence_job_id, attempts, parked_at, next_eligible_at FROM harness_parks"
)


def resolve_rejected_route(
    conn,
    harness: str,
    *,
    model: Optional[str] = None,
    gateway: Optional[str] = None,
    job_id: Optional[str] = None,
) -> tuple:
    """Resolve the (gateway, track) of the route that was actually refused.

    The rejection is observed in the job-completion path, which does not
    always carry the dispatched model. Resolution order, most reliable first:

      1. the caller's explicit `model`/`gateway` (the dispatch's own values),
      2. the `cost_entries` row for `job_id`, which records both per job,
      3. the harness defaults.

    Falling back to `resolve_harness_track(harness, None)` without trying
    `cost_entries` would park Agy's `gemini` track for a `claude_proxy`
    rejection, which is exactly the mis-scoping #6366 Decision 3 forbids.
    """
    from synlynk.quota import resolve_harness_track

    resolved_gateway = gateway
    resolved_model = model
    if (resolved_model is None or resolved_gateway is None) and job_id:
        try:
            row = conn.execute(
                "SELECT model, gateway FROM cost_entries WHERE job_id=? "
                "ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
        except sqlite3.Error:
            row = None
        if row:
            resolved_model = resolved_model or row[0]
            resolved_gateway = resolved_gateway or row[1]
    return (
        resolved_gateway or DEFAULT_GATEWAY,
        resolve_harness_track(harness, resolved_model),
    )


def record_park(
    conn,
    harness: str,
    kind: str,
    reason: Optional[str],
    matched_signature: Optional[str],
    next_eligible_at: Optional[datetime],
    *,
    gateway: str = DEFAULT_GATEWAY,
    track: str = DEFAULT_TRACK,
    evidence_job_id: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[int]:
    """Park one route until `next_eligible_at` (None = no timer).

    An existing active park for the same route is updated, not duplicated:
    `attempts` increments (the shared retry budget), and the kind is upgraded
    only when the new one is at least as severe.

    Returns the park row id, or None when the ledger is unavailable.
    """
    if not harness or not _table_exists(conn):
        return None
    moment = _now(now)
    existing = conn.execute(
        _SELECT + " WHERE harness=? AND gateway=? AND track=? AND status='active'",
        (harness, gateway, track),
    ).fetchone()
    if existing:
        park = _row_to_park(existing)
        keep_existing = _KIND_SEVERITY.get(kind, 0) < _KIND_SEVERITY.get(park["kind"], 0)
        new_kind = park["kind"] if keep_existing else kind
        new_eligible = park["next_eligible_at"] if keep_existing else next_eligible_at
        conn.execute(
            "UPDATE harness_parks SET kind=?, reason=?, matched_signature=?, "
            "evidence_job_id=COALESCE(?, evidence_job_id), attempts=attempts+1, "
            "next_eligible_at=? WHERE id=?",
            (
                new_kind,
                park["reason"] if keep_existing else reason,
                park["matched_signature"] if keep_existing else matched_signature,
                evidence_job_id,
                _to_text(new_eligible),
                park["id"],
            ),
        )
        conn.commit()
        return park["id"]
    cursor = conn.execute(
        "INSERT INTO harness_parks (harness, gateway, track, kind, status, reason, "
        "matched_signature, evidence_job_id, attempts, parked_at, next_eligible_at) "
        "VALUES (?, ?, ?, ?, 'active', ?, ?, ?, 1, ?, ?)",
        (
            harness, gateway, track, kind, reason, matched_signature, evidence_job_id,
            _to_text(moment), _to_text(next_eligible_at),
        ),
    )
    conn.commit()
    return cursor.lastrowid


def active_park(
    conn,
    harness: str,
    *,
    gateway: str = DEFAULT_GATEWAY,
    track: str = DEFAULT_TRACK,
    now: Optional[datetime] = None,
) -> Optional[dict]:
    """The active park for this route, or None.

    Expiry is lazy, matching `_open_reservations_sum`: a park whose
    `next_eligible_at` has passed reads as absent without a write, so an
    ordinary dispatch never pays for a sweep.
    """
    if not harness or not _table_exists(conn):
        return None
    try:
        row = conn.execute(
            _SELECT + " WHERE harness=? AND gateway=? AND track=? AND status='active'",
            (harness, gateway, track),
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    park = _row_to_park(row)
    eligible = park["next_eligible_at"]
    if eligible is not None and eligible <= _now(now):
        return None
    return park


def list_active_parks(conn, *, now: Optional[datetime] = None) -> list:
    """Every unexpired active park, for the read surfaces."""
    if not _table_exists(conn):
        return []
    try:
        rows = conn.execute(
            _SELECT + " WHERE status='active' ORDER BY harness, gateway, track"
        ).fetchall()
    except sqlite3.Error:
        return []
    moment = _now(now)
    parks = []
    for row in rows:
        park = _row_to_park(row)
        eligible = park["next_eligible_at"]
        if eligible is not None and eligible <= moment:
            continue
        parks.append(park)
    return parks


def is_route_parked(
    conn,
    harness: str,
    *,
    model: Optional[str] = None,
    gateway: Optional[str] = None,
    track: Optional[str] = None,
    now: Optional[datetime] = None,
) -> bool:
    """True when *this candidate's own route* is parked.

    The routing filters (Task 5) call this one, not a harness-level set. A
    `parked_harnesses()`-style set — "any active park anywhere on this
    harness" — would collapse the route dimension the ledger is keyed on and
    suppress a healthy sibling account/model track, which is the
    sibling-blocking #6366 Decision 3 exists to prevent. Every caller must ask
    about the route it is about to dispatch on.

    `track` is resolved from `model` when not passed explicitly, so a caller
    that knows only which model it is about to use still asks the right
    question; a caller with neither asks about the harness's default route.
    """
    from synlynk.quota import resolve_harness_track

    resolved_track = track if track is not None else resolve_harness_track(harness, model)
    park = active_park(
        conn,
        harness,
        gateway=gateway or DEFAULT_GATEWAY,
        track=resolved_track,
        now=now,
    )
    return park is not None


def park_attempt_count(
    conn,
    harness: str,
    *,
    gateway: str = DEFAULT_GATEWAY,
    track: str = DEFAULT_TRACK,
    now: Optional[datetime] = None,
) -> int:
    """The shared retry budget: rejections observed against the active park."""
    park = active_park(conn, harness, gateway=gateway, track=track, now=now)
    return park["attempts"] if park else 0


def release_park(
    conn,
    harness: str,
    *,
    gateway: Optional[str] = None,
    track: Optional[str] = None,
    kind: Optional[str] = None,
    released_by: str = "auto",
    now: Optional[datetime] = None,
    commit: bool = True,
) -> int:
    """Release active parks for `harness`; returns how many were released.

    `gateway=None` / `track=None` are **wildcards**: they release every
    gateway / every track for the harness. That breadth is deliberate at the
    accessor level, but it is dangerous at any authorised call site — an
    approval is granted for one concrete route, so a caller that holds one
    must pass concrete values (Task 7 Step 4). `synlynk quota unpark` never
    passes a wildcard; it resolves the route first.

    `commit=False` leaves the transaction open so the caller can make the
    release and a second write — spending an owner approval — succeed or fail
    together. The caller then owns the `commit()`/`rollback()`.
    """
    if not harness or not _table_exists(conn):
        return 0
    clauses = ["harness=?", "status='active'"]
    params: list = [harness]
    if gateway is not None:
        clauses.append("gateway=?")
        params.append(gateway)
    if track is not None:
        clauses.append("track=?")
        params.append(track)
    if kind is not None:
        clauses.append("kind=?")
        params.append(kind)
    cursor = conn.execute(
        "UPDATE harness_parks SET status='released', released_at=?, released_by=? "
        "WHERE " + " AND ".join(clauses),
        [_to_text(_now(now)), released_by] + params,
    )
    if commit:
        conn.commit()
    return cursor.rowcount or 0
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_parks.py`
Expected: `13 passed`.

- [ ] **Step 8: Verify the migration applies to an existing database**

Run: `pytest -q -k migration`
Expected: every collected test passes, and no new `Migration NN name mismatch` warning appears for version 67. (Versions 44 and 52 already warn on this workspace — see Risks.)

- [ ] **Step 9: Commit**

```bash
git add synlynk/migrations/m0067_harness_parks.py synlynk/migrations/runner.py \
        synlynk/db_schema.py synlynk/quota_parks.py tests/test_quota_parks.py
git commit -m "feat(quota): add the harness park ledger (migration 67)

P0 Task 2 of gh:#6400 (spec gh:#6366). One active park per
(harness, gateway, track) route, lazy expiry on read, NULL next_eligible_at
for kinds with no timer, and a shared per-route attempt budget. No pool
column: Decision 2 is P1.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 3: Park the rejected route, and name the kind in the job summary

**Files:**
- Modify: `synlynk/dispatch.py:3003-3038` (`_log_is_provider_quota_exhausted`, `_record_provider_quota_exhaustion`)
- Modify: `synlynk/dispatch.py:3090-3125` (`_format_job_summary`'s `provider_rejected` block)
- Modify: `synlynk/dispatch.py:3222-3246` (`_write_job_summary`: accept and forward the route)
- Modify: `synlynk/dispatch_pipeline.py:123-146` (`finalize`: pass `request.model`)
- Test: `tests/test_quota_park_on_rejection.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_park_on_rejection.py`:

```python
"""An observed provider rejection parks the rejected route (gh:#6366 P0 T3)."""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.dispatch import _format_job_summary, _record_provider_quota_exhaustion
from synlynk.quota_parks import active_park

GROK_402 = "error: 402 Payment Required: Grok Build usage balance exhausted"
AGY_CREDITS = "RESOURCE_EXHAUSTED: your AI credits balance is too low to run this model"
CLAUDE_MONTHLY = (
    '{"type":"error","error":{"type":"usage_limit_reached",'
    '"message":"You have reached your monthly spend limit."}}'
)

# Synthetic fixture model labels. These tests are about route *scoping*, not
# about any one vendor's model naming, so they never name a real model id;
# the autouse fixture below maps each label onto the track under test.
MODEL_A = "model-a"  # mapped to the first track
MODEL_B = "model-b"  # mapped to the sibling track
_FIXTURE_TRACKS = {MODEL_A: "track-a", MODEL_B: "track-b"}


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def patched_db(db_conn, monkeypatch):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    return db_conn


@pytest.fixture(autouse=True)
def synthetic_model_tracks(monkeypatch):
    """Map the synthetic labels onto two distinct tracks for each test.

    `resolve_harness_track` keys on vendor substrings inside a real model id,
    so the fixtures stub it instead of hard-coding a shipped model name. The
    stub keeps two sibling tracks (`track-a`/`track-b`) reachable, which is
    the only property these tests depend on.
    """
    monkeypatch.setattr(
        "synlynk.quota.resolve_harness_track",
        lambda harness, model=None: _FIXTURE_TRACKS.get(model, "default"),
    )


def test_a_402_rejection_parks_the_harness_as_balance(project_dir, patched_db):
    _record_provider_quota_exhaustion("grok", log_text=GROK_402, job_id="job-aaaaaaaa")

    park = active_park(patched_db, "grok")
    assert park is not None
    assert park["kind"] == "balance"
    assert park["next_eligible_at"] is None
    assert park["evidence_job_id"] == "job-aaaaaaaa"


def test_a_monthly_cap_does_not_zero_only_the_5h_window(project_dir, patched_db):
    # The 2026-12-30 bug: a monthly cap was recorded by zeroing the 5h window,
    # so the queue was released five hours later into the same wall.
    _record_provider_quota_exhaustion(
        "claude", log_text=CLAUDE_MONTHLY, job_id="job-bbbbbbbb"
    )

    park = active_park(patched_db, "claude")
    assert park["kind"] == "monthly"
    assert park["next_eligible_at"] > datetime.now(timezone.utc) + timedelta(days=20)


def test_the_park_lands_on_the_model_track_that_was_rejected(project_dir, patched_db):
    # #6366 Decision 3: scope the exclusion to the account and model track.
    _record_provider_quota_exhaustion(
        "agy",
        log_text=AGY_CREDITS,
        job_id="job-cccccccc",
        model=MODEL_A,
    )

    assert active_park(patched_db, "agy", track="track-a") is not None
    # The sibling track on the same harness was never refused.
    assert active_park(patched_db, "agy", track="track-b") is None


def test_the_route_is_recovered_from_cost_entries_when_the_model_is_absent(
    project_dir, patched_db
):
    # The completion path does not always carry the dispatched model; the
    # job's own cost_entries row does, for both model and gateway.
    patched_db.execute(
        "INSERT INTO cost_entries (session_date, harness, model, gateway, job_id, "
        "cost_source) VALUES (?,?,?,?,?,?)",
        ("2026-12-30", "agy", MODEL_A, "openrouter", "job-dddddddd",
         "dispatch"),
    )
    patched_db.commit()

    _record_provider_quota_exhaustion("agy", log_text=AGY_CREDITS, job_id="job-dddddddd")

    park = active_park(patched_db, "agy", gateway="openrouter", track="track-a")
    assert park is not None
    assert active_park(patched_db, "agy", gateway="native", track="track-a") is None


def test_an_ordinary_failure_parks_nothing(project_dir, patched_db):
    _record_provider_quota_exhaustion(
        "claude", log_text="AssertionError: nope", job_id="job-cc"
    )

    assert active_park(patched_db, "claude") is None


def test_the_job_summary_names_the_kind_and_the_next_eligible_time():
    summary = _format_job_summary(
        "job-aaaaaaaa", "grok", None, exit_code=1, duration_s=4.0,
        in_tokens=10, out_tokens=5, cost_usd=0.01, log_text=GROK_402,
    )
    assert "QUOTA_EXHAUSTED" in summary
    assert "balance" in summary
    # A balance has no reset; the summary must say so rather than imply a wait.
    assert "no reset until topped up" in summary


def test_the_job_summary_still_reports_partial_work():
    summary = _format_job_summary(
        "job-aaaaaaaa", "grok", None, exit_code=1, duration_s=4.0,
        in_tokens=10, out_tokens=5, cost_usd=0.01,
        files_touched=["synlynk/quota.py"], log_text=GROK_402,
    )
    assert "partial work, 1 files" in summary


def test_log_is_provider_quota_exhausted_still_matches_the_agy_phrases():
    # Back-compat: sentinel.py and the summary path both still call it.
    from synlynk.dispatch import _log_is_provider_quota_exhausted

    assert _log_is_provider_quota_exhausted("RESOURCE_EXHAUSTED") is True
    assert _log_is_provider_quota_exhausted(GROK_402) is True
    assert _log_is_provider_quota_exhausted("AssertionError") is False
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_park_on_rejection.py`
Expected: FAIL — `_record_provider_quota_exhaustion() got an unexpected keyword argument 'log_text'`, and the summary assertions fail because the label carries no kind.

- [ ] **Step 3: Widen the detector and park the rejected route**

In `synlynk/dispatch.py`, replace `_log_is_provider_quota_exhausted` and `_record_provider_quota_exhaustion` (lines 3003-3038) with:

```python
def _log_is_provider_quota_exhausted(log_text: Optional[str]) -> bool:
    """True when a harness log shows a provider credit or quota rejection.

    A bare HTTP 429 is not enough: job logs mention that status for unrelated
    retries. Delegates to the classifier (gh:#6366) so one signature table
    serves both this boolean and the park ledger; the three original Agy
    phrases are retained there as signatures.
    """
    from synlynk.quota_classifier import classify_quota_failure

    return classify_quota_failure("", log_text) is not None


def _quota_rejection_kind(agent: str, log_text: Optional[str]) -> Optional[dict]:
    """Classify a rejection for this agent, or None when it is not one."""
    from synlynk.quota_classifier import classify_quota_failure

    return classify_quota_failure(agent or "", log_text)


def _record_provider_quota_exhaustion(
    agent: str,
    log_text: Optional[str] = None,
    job_id: Optional[str] = None,
    model: Optional[str] = None,
    gateway: Optional[str] = None,
) -> None:
    """Park the rejected route by the kind the rejection actually was.

    Replaces the previous blunt "zero the 5h window" response, which told the
    scheduler a monthly cap would clear in five hours (gh:#6366). The 5h
    window is still zeroed for a `window_5h` kind, where that was the correct
    reading.

    The park binds the route that was refused — (harness, gateway, track),
    resolved from the dispatched model when the caller has it and from the
    job's own `cost_entries` row otherwise. A ledger failure must never hide
    the job summary.
    """
    if not agent:
        return
    try:
        classification = _quota_rejection_kind(agent, log_text)
        if classification is None:
            return
        get_db = _pkg("_get_db")
        if not get_db:
            return
        from synlynk.quota_parks import record_park, resolve_rejected_route

        conn = get_db()
        try:
            resolved_gateway, resolved_track = resolve_rejected_route(
                conn, agent, model=model, gateway=gateway, job_id=job_id
            )
            record_park(
                conn,
                harness=agent,
                kind=classification["kind"],
                reason=classification["reason"],
                matched_signature=classification["matched_signature"],
                next_eligible_at=classification["next_eligible_at"],
                gateway=resolved_gateway,
                track=resolved_track,
                evidence_job_id=job_id,
            )
            if classification["kind"] == "window_5h":
                from synlynk.quota import _force_exhaust_quota

                _force_exhaust_quota(conn, agent, "5h")
        finally:
            conn.close()
    except Exception:
        return
```

- [ ] **Step 4: Pass the job id and the route at the call sites**

`_record_provider_quota_exhaustion` is called from the completion path in `synlynk/dispatch.py` (near the `_log_is_provider_quota_exhausted` checks around lines 3106 and 3245). Add `model: Optional[str] = None` and `gateway: Optional[str] = None` parameters to `_write_job_summary` and `_format_job_summary`, and at each call site use:

```python
_record_provider_quota_exhaustion(
    agent, log_text=log_text, job_id=job_id, model=model, gateway=gateway
)
```

In `synlynk/dispatch_pipeline.py`'s `finalize`, pass `model=request.model` into `_write_job_summary` (`DispatchRequest` already carries `model`). Where a call site genuinely has no model or gateway in scope, pass nothing and let `resolve_rejected_route` recover them from `cost_entries` — do not invent a value. Confirm you found every call site with `grep -n "_record_provider_quota_exhaustion\|_write_job_summary(" synlynk/*.py`.

- [ ] **Step 5: Name the kind in the summary label**

In `_format_job_summary` (`synlynk/dispatch.py`, the `provider_rejected` block around lines 3090-3125), replace the `if status_label is None and provider_rejected:` block with:

```python
    classification = (
        _quota_rejection_kind(agent, log_text) if provider_rejected else None
    )
    if status_label is None and provider_rejected:
        kind = (classification or {}).get("kind", "unknown")
        next_eligible = (classification or {}).get("next_eligible_at")
        when = (
            f"next eligible {next_eligible.isoformat()}"
            if next_eligible is not None
            else "no reset until topped up"
        )
        if files_touched:
            status_label = (
                f"QUOTA_EXHAUSTED [{kind}] (partial work, {len(files_touched)} files)"
            )
            note = note or (
                f"provider rejected the job: {kind}; {when}; "
                "touched files in the worktree are partial and unusable"
            )
        else:
            status_label = f"QUOTA_EXHAUSTED [{kind}] (no files written)"
            note = note or (
                f"provider rejected the job before any file was written: {kind}; {when}"
            )
```

Leave the `provider_rejected` computation itself (which calls `_log_is_provider_quota_exhausted`) exactly as it is.

- [ ] **Step 6: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_park_on_rejection.py`
Expected: `8 passed`.

- [ ] **Step 7: Run the dispatch and quota suites for regressions**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py tests/test_quota_classifier.py tests/test_quota_parks.py`
Expected: all pass. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 8: Commit**

```bash
git add synlynk/dispatch.py synlynk/dispatch_pipeline.py \
        tests/test_quota_park_on_rejection.py
git commit -m "feat(quota): park the rejected route by kind instead of zeroing 5h

P0 Task 3 of gh:#6400 (spec gh:#6366). An observed rejection is classified
and recorded as a park on the (harness, gateway, track) route it actually
came from; only a window_5h kind still zeroes the 5h window. A healthy
sibling track stays eligible. The job summary names the kind and the next
eligible time.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 4: Enforce the park at preflight, with an owner-approved override

**Read L4 and L5 of "Node lifecycle model" before this task.** Two properties of the override come from there and are not restated below: preflight re-reads the ledger for the exact `(harness, gateway, track)` on **every** call with no caching, so it is the admission authority and no earlier eligibility answer can stand in for it (L4.2); and the override is a **one-shot admission exception that writes nothing to the ledger** (L5) — the park stays active, the predicate stays true, and a `quota_parked:` blocked DAG node is *not* revived by it. An operator who wants a blocked node to run again uses `synlynk quota unpark` (Task 7), which writes the ledger and is therefore a wakeup.

`--force-harness` must not bypass a park (Decision 3A). The only way past one is an override that carries a **resolved owner approval** through the repo's existing `approval_tickets` path — the same mechanism `tpm_sweep` uses for every action whose authority `requires_approval`: find a resolved ticket, consume it (single use), otherwise refuse and open the ticket. A bare `store_true` flag would let any session self-grant the bypass, which is exactly what the Invariants policy forbids.

**Files:**
- Modify: `synlynk/quota_parks.py` (add `park_override_scope`, `authorize_park_override`, `consume_park_override_ticket`, `consume_park_override_approval`)
- Modify: `synlynk/quota.py:1121-1168` (`provider_pool_preflight`)
- Modify: `synlynk/dispatch.py:5903-5978` (the preflight call and the exhausted branch)
- Modify: `synlynk/cli.py:1474-1487` (new `--override-quota-park` option on `dispatch`)
- Modify: `synlynk/taxonomy.py` (entry for `dispatch --override-quota-park`)
- Modify: `docs/reference/commands.md`, `README.md` (regenerated)
- Test: `tests/test_quota_park_preflight.py`

- [ ] **Step 1: Disable sparse checkout**

Run: `git sparse-checkout disable`
Expected: `ls docs/reference/commands.md` succeeds. This task regenerates the command docs (Step 7); dispatch worktrees omit `docs/` and a regeneration inside a sparse tree writes an incomplete file (gh:#6100).

- [ ] **Step 2: Write the failing test**

Create `tests/test_quota_park_preflight.py`:

```python
"""A park blocks preflight, survives --force-harness, yields only to an
approved override.

P0 Task 4 of gh:#6400 (spec gh:#6366), Decision 3A.
"""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota import provider_pool_preflight
from synlynk.quota_parks import record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)

# Synthetic fixture model labels — see the same convention in
# tests/test_quota_park_on_rejection.py. No real model id appears in these
# tests; only the existence of two sibling tracks matters.
MODEL_A = "model-a"  # mapped to the first track
MODEL_B = "model-b"  # mapped to the sibling track
_FIXTURE_TRACKS = {MODEL_A: "track-a", MODEL_B: "track-b"}


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def synthetic_model_tracks(monkeypatch):
    """Map the synthetic labels onto two distinct tracks for each test.

    `provider_pool_preflight` resolves a route's track from the dispatched
    model via `resolve_harness_track`, which keys on vendor substrings; the
    stub keeps that resolution deterministic without naming a shipped model.
    """
    monkeypatch.setattr(
        "synlynk.quota.resolve_harness_track",
        lambda harness, model=None: _FIXTURE_TRACKS.get(model, "default"),
    )


def _healthy_window(conn, harness, track="default"):
    sl._upsert_agent_quota(
        harness, "5h", limit_tokens=500_000, used_tokens=0,
        track=track, model="unknown", unit="tokens", conn=conn,
    )


def test_a_parked_harness_is_exhausted_even_with_full_headroom(db_conn):
    _healthy_window(db_conn, "grok")
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402 payment required",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )

    status = provider_pool_preflight(db_conn, "grok", None, estimated_tokens=1_000)

    assert status["status"] == "exhausted"
    assert status["reason"] == "quota_parked:balance"
    assert status["degraded"] is False
    assert status["park"]["kind"] == "balance"
    assert status["park"]["next_eligible_at"] is None


def test_a_parked_route_does_not_block_a_healthy_sibling_route(db_conn):
    # #6366 Decision 3 / oh-my-pi's sibling-blocking warning.
    _healthy_window(db_conn, "agy", track="track-a")
    _healthy_window(db_conn, "agy", track="track-b")
    record_park(
        db_conn, harness="agy", kind="balance", reason="balance:credits",
        matched_signature="credits balance is too low", next_eligible_at=None,
        track="track-a", now=NOW,
    )

    blocked = provider_pool_preflight(
        db_conn, "agy", MODEL_A, estimated_tokens=1_000
    )
    healthy = provider_pool_preflight(
        db_conn, "agy", MODEL_B, estimated_tokens=1_000
    )

    assert blocked["status"] == "exhausted"
    assert blocked["reason"] == "quota_parked:balance"
    assert healthy["status"] == "ok"
    assert "park" not in healthy


def test_the_park_reason_carries_the_next_eligible_time(db_conn):
    _healthy_window(db_conn, "claude")
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )

    status = provider_pool_preflight(db_conn, "claude", None, estimated_tokens=1_000)

    assert status["reason"] == "quota_parked:monthly"
    assert status["park"]["next_eligible_at"] == NOW + timedelta(days=30)


def test_an_expired_park_stops_blocking_without_a_sweep(db_conn):
    _healthy_window(db_conn, "claude")
    record_park(
        db_conn, harness="claude", kind="burst", reason="burst:rate limit",
        matched_signature="rate limit exceeded",
        next_eligible_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    status = provider_pool_preflight(db_conn, "claude", None, estimated_tokens=1_000)

    assert status["status"] == "ok"


def test_an_unparked_harness_is_unaffected(db_conn):
    _healthy_window(db_conn, "codex")
    status = provider_pool_preflight(db_conn, "codex", None, estimated_tokens=1_000)
    assert status["status"] == "ok"
    assert "park" not in status


def test_an_approved_override_lets_an_owner_past_a_park(db_conn):
    _healthy_window(db_conn, "grok")
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )

    status = provider_pool_preflight(
        db_conn, "grok", None, estimated_tokens=1_000, override_park=True
    )

    assert status["status"] == "ok"
    assert status["park_overridden"] is True


def test_the_override_is_refused_without_a_resolved_owner_approval(
    project_dir, db_conn, monkeypatch
):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.quota_parks import consume_park_override_approval

    allowed, reason = consume_park_override_approval(
        db_conn, "grok", gateway="native", track="default", approval_ref=""
    )
    assert allowed is False
    assert "approval" in reason.lower()


def test_a_resolved_approval_is_accepted_once_and_then_consumed(
    project_dir, db_conn, monkeypatch
):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    scope = "quota-park:grok:native:default"
    db_conn.execute(
        "INSERT INTO approval_tickets (story_id, action, issue_url, status) "
        "VALUES (?, 'quota_park_override', ?, 'resolved')",
        (scope, "https://github.com/example/repo/issues/1"),
    )
    db_conn.commit()
    from synlynk.quota_parks import consume_park_override_approval

    allowed, _ = consume_park_override_approval(
        db_conn, "grok", gateway="native", track="default",
        approval_ref="https://github.com/example/repo/issues/1",
    )
    assert allowed is True
    # Single use: the same approval cannot authorise a second override.
    allowed_again, reason = consume_park_override_approval(
        db_conn, "grok", gateway="native", track="default",
        approval_ref="https://github.com/example/repo/issues/1",
    )
    assert allowed_again is False
    assert "approval" in reason.lower()


def test_dispatch_exposes_the_override_as_an_approval_bearing_option():
    # --force-harness must NOT bypass a park (Decision 3A); only an explicit,
    # owner-approved override may, and it must carry the approval reference.
    from synlynk.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(
        ["dispatch", "grok", "--task", "t", "--force-harness",
         "--override-quota-park", "https://github.com/example/repo/issues/1"]
    )
    assert args.force_agent is True
    assert args.override_quota_park == "https://github.com/example/repo/issues/1"

    args = parser.parse_args(["dispatch", "grok", "--task", "t", "--force-harness"])
    assert args.override_quota_park is None


def test_the_override_flag_is_registered_in_the_command_taxonomy():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert "dispatch --override-quota-park" in commands
```

If `synlynk.cli` exposes its parser under a different name than `build_parser`, import whatever the module already uses (find it with `grep -n "def .*parser" synlynk/cli.py | head`) and keep the assertions unchanged.

- [ ] **Step 3: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_park_preflight.py`
Expected: FAIL — `provider_pool_preflight() got an unexpected keyword argument 'override_park'`, `cannot import name 'consume_park_override_approval'`, and the parked-harness tests report `status == "ok"`.

- [ ] **Step 4: Add the owner-approval gate**

Append to `synlynk/quota_parks.py`:

```python
PARK_OVERRIDE_ACTION = "quota_park_override"


def park_override_scope(harness: str, gateway: str, track: str) -> str:
    """The approval_tickets scope key for one route's override."""
    return f"quota-park:{harness}:{gateway}:{track}"


def authorize_park_override(
    conn,
    harness: str,
    *,
    gateway: str = DEFAULT_GATEWAY,
    track: str = DEFAULT_TRACK,
    approval_ref: Optional[str] = None,
) -> tuple:
    """Find — but do **not** consume — the owner approval for one route.

    Authorisation is deliberately separate from consumption so a caller that
    mutates state can consume the approval only once the mutation has
    actually happened (see `cmd_quota_unpark`, Task 7). Returns
    `(ticket_or_None, reason)`.

    `gateway` and `track` must already be **concrete**. Never pass `None`
    through to this function: the scope key it builds is what authorises the
    mutation, and the mutation must be scoped to exactly the same key.

    Reuses the repo's existing owner-approval path rather than inventing a
    second one: `approval_tickets` rows, resolved by the owner on GitHub and
    swept to `resolved` by `events._scan_approval_tickets`, found with
    `db._find_ticket` — exactly how `tpm_sweep` gates every action whose
    authority `requires_approval`.
    """
    from synlynk.db import _find_ticket

    scope = park_override_scope(harness, gateway, track)
    if not (approval_ref or "").strip():
        return None, (
            "quota park override refused: pass the resolved owner-approval "
            f"reference for {scope} (see synlynk quota parks)"
        )
    ticket = _find_ticket(scope, PARK_OVERRIDE_ACTION, "resolved")
    if not ticket:
        return None, (
            f"quota park override refused: no resolved owner approval for {scope}; "
            f"ask the owner to approve the override ticket for action "
            f"{PARK_OVERRIDE_ACTION!r}"
        )
    if approval_ref.strip() not in (ticket.get("issue_url") or ""):
        return None, (
            "quota park override refused: the approval reference does not match "
            f"the resolved ticket for {scope}"
        )
    return ticket, f"owner approval {ticket['issue_url']} authorises {scope}"


def consume_park_override_ticket(ticket) -> None:
    """Spend one authorisation. Single use: the ticket becomes `consumed`."""
    from synlynk.db import _mark_ticket_consumed

    _mark_ticket_consumed(ticket["id"])


def consume_park_override_approval(
    conn,
    harness: str,
    *,
    gateway: str = DEFAULT_GATEWAY,
    track: str = DEFAULT_TRACK,
    approval_ref: Optional[str] = None,
) -> tuple:
    """Authorise **and** consume, for an admission that has no mutation.

    The dispatch override's only effect is to admit one dispatch past
    preflight; there is no ledger write that could fail afterwards, so
    authorise-then-consume in one call is correct here. A caller that
    *mutates* the ledger must use `authorize_park_override` plus
    `consume_park_override_ticket` instead, so a failed or empty mutation
    cannot spend the approval. Returns `(allowed, reason)`.
    """
    ticket, reason = authorize_park_override(
        conn, harness, gateway=gateway, track=track, approval_ref=approval_ref
    )
    if ticket is None:
        return False, reason
    consume_park_override_ticket(ticket)
    return True, f"owner approval {ticket['issue_url']} consumed"
```

When no ticket exists at all, the caller (Step 6) files one through the existing `approval_gate.raise_approval_ticket` + `db._insert_ticket` pair, with `story_id=scope` and `action=PARK_OVERRIDE_ACTION`, and then refuses — the same refuse-then-open sequence `tpm_sweep` uses, so the owner gets an actionable issue instead of a dead end.

**One scope key, resolved once, used for both halves.** `park_override_scope` is the only place the key is built, and both the authorisation and whatever mutation it authorises must be given the *same concrete* `(harness, gateway, track)`. Passing an omitted filter straight through to a mutation that treats `None` as a wildcard is the defect Task 7's Step 4 exists to avoid — an approval scoped to `native/default` must never be able to clear a park on a sibling gateway or track.

- [ ] **Step 5: Consult the park ledger in preflight**

In `synlynk/quota.py`, change `provider_pool_preflight`'s signature and insert the park check as its first action:

```python
def provider_pool_preflight(
    conn,
    harness: str,
    model: Optional[str],
    estimated_tokens: Optional[int],
    estimated_requests: int = 1,
    gateway: str = "native",
    override_park: bool = False,
) -> dict:
    """Check the park ledger, the resolved model track, reservations, credits.

    A park (gh:#6366 P0) is checked first and is decisive: a route the
    provider has refused must not be admitted on stale headroom, however much
    the window claims to have. The check is keyed on (harness, gateway,
    track), so a sibling account/model track stays eligible.
    `override_park=True` means an owner approval has already been verified and
    consumed by the caller (`quota_parks.consume_park_override_approval`);
    `--force-harness` deliberately does *not* set it.

    Subscription headroom is read for the harness track of ``model``
    (gh:#5012). An empty or expired credit pool blocks even when the token
    window still has headroom. Unknown quota with no credit rows stays
    degraded.
    """
    track = resolve_harness_track(harness, model)
    from synlynk.quota_parks import active_park

    park = active_park(conn, harness, gateway=gateway, track=track)
    if park is not None and not override_park:
        return {
            "status": "exhausted",
            "state": QUOTA_STATE_FRESH,
            "headroom": 0,
            "unit": "tokens",
            "degraded": False,
            "reason": f"quota_parked:{park['kind']}",
            "track": track,
            "gateway": gateway,
            "park": park,
        }
    status_fn = _pkg("_quota_status_for_agent") or _quota_status_for_agent
```

Then, immediately before the existing final `return status`, add:

```python
    if park is not None and override_park:
        status["park_overridden"] = True
        status["park"] = park
```

and leave the rest of the body unchanged. The override path simply falls through to the ordinary headroom read, so `test_an_approved_override_lets_an_owner_past_a_park` gets `status == "ok"` from the healthy 5h window the test seeds.

- [ ] **Step 6: Thread the option through dispatch**

In `synlynk/dispatch.py`, add `override_quota_park: Optional[str] = None` to `dispatch_agent`'s signature next to `force_agent`, pass it through the intermediate wrappers that already forward `force_agent` (around lines 2546/2576, 5199, 5365, 5575, 6150, 7030 — confirm with `grep -n "force_agent=" synlynk/dispatch.py`), and before the preflight call resolve the authorisation:

```python
            _park_override_ok = False
            if override_quota_park is not None:
                from synlynk.quota_parks import (
                    PARK_OVERRIDE_ACTION,
                    consume_park_override_approval,
                    park_override_scope,
                    resolve_rejected_route,
                )

                _ovr_gateway, _ovr_track = resolve_rejected_route(
                    dconn, agent, model=model
                )
                _park_override_ok, _park_override_reason = (
                    consume_park_override_approval(
                        dconn, agent, gateway=_ovr_gateway, track=_ovr_track,
                        approval_ref=override_quota_park,
                    )
                )
                if not _park_override_ok:
                    _open_park_override_ticket(
                        dconn, agent, _ovr_gateway, _ovr_track, story_id
                    )
                    raise RuntimeError(_park_override_reason)
```

`_open_park_override_ticket` is a small helper next to the other dispatch gate helpers: if `db._find_ticket(scope, PARK_OVERRIDE_ACTION, "open")` is absent, call `approval_gate.raise_approval_ticket(story_id=scope, action=PARK_OVERRIDE_ACTION, …)` and record it with `db._insert_ticket`. It must never raise — a failed `gh` call still leaves the refusal in place.

Then change the preflight call (line ~5907) to:

```python
            qstatus = provider_pool_preflight(
                dconn, agent, model, _weighted_est_tokens,
                override_park=_park_override_ok,
            )
```

In the exhausted branch, prefer the park's own next-eligible time over a quota row's `reset_at`, and name the park in `blocked_reason`:

```python
        if qstatus.get("status") == "exhausted":
            park = qstatus.get("park")
            reset_at = None
            if park and park.get("next_eligible_at") is not None:
                reset_at = park["next_eligible_at"].isoformat()
            if reset_at is None:
                rows_fn = _pkg("_read_agent_quota_rows")
                if rows_fn:
                    for _r in rows_fn(dconn, agent) or []:
                        if _r.get("reset_at"):
                            reset_at = _r["reset_at"]
                            break
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
            reason = qstatus.get("reason") or ""
            if reason.startswith("quota_parked:"):
                blocked_reason = reason
            elif reason == "credit_pool_exhausted":
                blocked_reason = "credit_pool_exhausted"
            else:
                blocked_reason = "quota_exhausted"
```

Leave everything after `blocked_reason` in that branch unchanged — the review-fallback path, the queued-job insert, and the `{"deferred": True, ...}` return all already read `blocked_reason` and `reset_at`.

- [ ] **Step 7: Add the CLI option, its taxonomy entry, and the regenerated docs**

In `synlynk/cli.py`, directly after the `--force-harness` argument (line ~1474), add:

```python
    dispatch_parser.add_argument(
        "--override-quota-park", metavar="APPROVAL_REF", default=None,
        dest="override_quota_park",
        help="Owner-approved override: dispatch to a route that is parked for "
             "quota or billing exhaustion anyway (gh:#6366). Takes the resolved "
             "owner-approval reference; refused without one. --force-harness "
             "deliberately does NOT bypass a park.",
    )
```

and pass `override_quota_park=getattr(args, "override_quota_park", None)` wherever the `dispatch` command branch already passes `force_agent=args.force_agent` into `dispatch_agent`.

In `synlynk/taxonomy.py`, add the flag as its own entry (the `run --trio` entry is the precedent for a flag-bearing command), next to the `dispatch` entry:

```python
    {"command": "dispatch --override-quota-park", "governs_stage": "execute", "maturity_tier": 2,
     "prominence": "secondary", "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["override a quota park", "dispatch anyway despite the park",
                         "owner-approved quota override"], "hook_event": None},
```

Then regenerate the docs — never hand-edit them:

Run: `python3 scripts/generate_command_docs.py`
Expected: `docs/reference/commands.md` and the `<!-- commands:start -->` block in `README.md` gain `dispatch --override-quota-park`. Verify with `git diff --stat docs/reference/commands.md README.md` (both changed) and `git diff docs/reference/commands.md README.md` (only that one entry added).

- [ ] **Step 8: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_park_preflight.py`
Expected: `10 passed`.

- [ ] **Step 9: Run the dispatch, quota, CLI and taxonomy suites**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py tests/test_agent_cli.py tests/test_taxonomy.py tests/test_quota_parks.py tests/test_quota_park_on_rejection.py`
Expected: all pass. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 10: Commit**

```bash
git add synlynk/quota.py synlynk/quota_parks.py synlynk/dispatch.py synlynk/cli.py \
        synlynk/taxonomy.py docs/reference/commands.md README.md \
        tests/test_quota_park_preflight.py
git commit -m "feat(quota): block dispatch to a parked route until its reset

P0 Task 4 of gh:#6400 (spec gh:#6366), Decision 3A. The park ledger is
consulted before any headroom arithmetic, keyed on (harness, gateway,
track) so a sibling route stays eligible. --force-harness no longer gets a
job past it; --override-quota-park requires a resolved owner approval from
the existing approval_tickets path and consumes it once. blocked_reason now
carries quota_parked:<kind>.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 5: Wire the shared retry budget into the retry decisions

A park at preflight only helps the layers that *go through* preflight. #6366's retry-storm guidance is explicit that one retry budget must be shared across nested layers; without this task, a rejection parks the route and three independent loops each keep choosing it.

Audit of the four retry/failover entry points:

| Entry point | Goes through `provider_pool_preflight`? | Action |
|---|---|---|
| `synlynk/jobs.py:_retry_internal_timeout_job` (line 1962) | Yes — it calls `dispatch()` | No code change. Add a test that it stops, because this is the nested-retry path that the budget must visibly cut off. |
| `synlynk/review_fallback.py:_eligible` (line 136) | Yes — it already filters on `provider_pool_preflight(...)["status"] != "exhausted"` | No code change. Add a test that a parked harness drops out of the eligible set and `next_attempt` escalates when every candidate is parked. |
| `synlynk/scheduler.py:_compute_schedule_plan` (line ~90) | **No** — it reads `_quota_status_for_agent` directly, bypassing the park check | Change: exclude a candidate whose **own route** is parked from the per-story gate. |
| `synlynk/launch_dag.py:_next_failover_harness` / `LaunchDAG.handle_job_outcome` (lines 90-405) | **No** — no quota awareness at all | Change: do not fail over *into* a parked **route**; when no route in the failover set is eligible, block the node rather than requeue the parked current route. Blocking is only one edge of the lifecycle — Steps 5 and 6 add the three-direction readiness pass that lifts the block and re-points a runnable node onto an eligible route (L2/L3), and the admission seam that converts a quota deferral into a block under a current lease (L4). |

Both changes ask `is_route_parked(conn, harness, …)` about the candidate's own
route — never "does this harness have a park anywhere". The ledger is keyed on
`(harness, gateway, track)` precisely so a refusal on one account/model track
leaves the sibling tracks eligible (Task 2, #6366 Decision 3); a harness-level
exclusion here would undo Tasks 3-4 and break acceptance step 9. The scheduler
knows the candidate's `model` and so resolves its track from it; launch_dag
nodes carry no model, so a candidate's route there is that harness's default
track — when a node gains a model field, pass it through as `model=`.

**Files:**
- Modify: `synlynk/scheduler.py:_compute_schedule_plan`
- Modify: **`synlynk/launch_dag.py`** — the runner integration file for this task. Four seams:
  - `_next_failover_harness` (route-aware predicate, `None` when nothing is eligible) — Step 4
  - `LaunchDAG.handle_job_outcome` (the three outcome handlers, in L6's evaluation order) — Step 4
  - `LaunchDAG.get_ready_nodes` restructured into three phases + new `_lift_quota_parked_nodes` / `_resolve_quota_routes` (**the one readiness trigger**, L2) — Step 5
  - new `LaunchDAG.admit_claimed_node` + `LaunchDAG._defer_claimed_node`, and new `_select_and_admit` (**the admission seam and the named capacity owner**, L4) called from `cmd_run_dag`'s execution loop — Step 6
- Test: `tests/test_quota_park_retry_budget.py` — the only focused tests for all four seams; `tests/` has no `launch_dag` suite, so do not create a second file. The runner-integration cases specifically are `test_a_quota_blocked_node_survives_a_dag_rebuild`, `test_a_fresh_node_on_a_parked_route_is_rerouted_on_its_first_pass`, `test_a_node_revived_by_lease_expiry_is_rerouted_on_the_same_pass`, `test_an_alternative_route_revives_the_node_while_the_current_route_stays_parked`, `test_an_all_blocked_pass_revives_after_expiry`, `test_an_all_blocked_pass_revives_after_a_manual_unpark`, `test_a_park_that_expires_inside_the_readiness_pass_revives_the_node`, `test_one_slot_admits_exactly_one_of_two_revived_nodes`, `test_claim_node_is_per_node_mutual_exclusion_not_capacity`, `test_a_reparked_route_is_refused_at_admission_without_spending_a_retry`, `test_admission_refuses_a_stale_lease_token_without_blocking`, `test_a_stale_deferral_after_a_lease_replacement_is_refused`, and the parametrized `test_a_parked_current_route_is_never_requeued`.

**Read "Node lifecycle model" (L1-L7) before Step 4.** It holds the one state
table, the one readiness trigger, the admission contract, the
release/expiry/override distinction and the precedence rule for this whole
slice. This task implements it; it does not restate it. In particular:

- L1 — the block is derived from the ledger, because `LaunchDAG` is in-memory and `cmd_run_dag` makes one pass.
- L2 — `get_ready_nodes` is the single trigger, in three ordered directions: lift (before the readiness walk), then reroute and apply (both *after* it, over the candidate list the walk produced).
- L3 — every one of those edges calls the same `_next_failover_harness` with the same arguments, and **assigns** the route it returns; none may test it and discard it.
- L4 — admission re-validates the exact route with no cache and requires a *current* lease token; capacity is `_select_and_admit`'s per-invocation DAG-global `max_parallel` slice, which is not what `claim_node` does; a deferral is one guarded transition and charges no retry.
- L6 — an exhausted retry budget is evaluated **before** any park check.

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_park_retry_budget.py`:

```python
"""One rejection, one park, one shared retry budget (gh:#6366 P0 T5).

Decision 3A: "One shared retry budget per harness across nested layers."

The lifecycle cases below also pin the plan's "Node lifecycle model" (L1-L7):
one readiness trigger with three ordered directions, a block derived durably
from the ledger, every route decision *assigning* the route it resolves,
admission-time revalidation under a current lease, the distinction between
DAG-global capacity and per-node mutual exclusion, and the precedence of an
exhausted budget over a quota deferral. They drive `get_ready_nodes()` /
`claim_node()` / `admit_claimed_node()` / `_select_and_admit()` only — never
`_lift_quota_parked_nodes` or `_resolve_quota_routes` directly — so the
trigger wiring and the phase ordering are under test, not just the helpers.

Harness names here are the repo's own failover chain; model labels are
synthetic (`model-a` / `route-a`), as in tests/test_quota_park_preflight.py.
"""

import time
from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.jobs import STATUS_CIRCUIT_BREAKER_TRIPPED, STATUS_FAILED_VERIFICATION
from synlynk.quota import resolve_harness_track
from synlynk.quota_parks import (
    is_route_parked,
    park_attempt_count,
    record_park,
    release_park,
)

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def _park(conn, harness="grok", kind="balance", track=None, next_eligible_at=None):
    record_park(
        conn, harness=harness, kind=kind, reason=f"{kind}:402",
        matched_signature="402", next_eligible_at=next_eligible_at,
        **({"track": track} if track is not None else {}),
        now=NOW,
    )


def _freeze(monkeypatch, when):
    """Move the ledger's clock without touching any park row.

    Expiry is a *ledger wakeup* (L5): nothing is written, `active_park` just
    stops returning the row once `next_eligible_at` has passed. Patch
    `quota_parks._now` — the single clock Task 2's accessors read — so the
    reconcile pass observes the later time through the ordinary read path.
    """
    monkeypatch.setattr("synlynk.quota_parks._now", lambda now=None: now or when)


def _node(dag, node_id="n1", harness="codex", **kw):
    """One implement node on `harness`, with no dependencies."""
    from synlynk.launch_dag import DAGNode

    dag.nodes[node_id] = DAGNode(
        node_id=node_id, story_id=f"story-{node_id}", stage="implement",
        harness=harness, status=kw.pop("status", "ready"), **kw,
    )
    return dag.nodes[node_id]


def test_one_rejection_does_not_trigger_repeated_dispatches(
    project_dir, db_conn, monkeypatch
):
    # The 2026-12-30 shape: six Grok runs for one exhausted balance. After the
    # first rejection is parked, further dispatch attempts must defer, not run.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    _park(db_conn)

    spawned = []
    monkeypatch.setattr(
        "synlynk.dispatch._spawn_with_pty_fallback",
        lambda *a, **k: spawned.append(a) or pytest.fail("a parked route was spawned"),
    )

    from synlynk.dispatch import dispatch_agent

    for _ in range(3):
        result = dispatch_agent("grok", task="t", force_agent=True)
        assert result.get("deferred") is True
        assert result.get("reason", "").startswith("quota_parked:")
    assert spawned == []


def test_a_nested_retry_stops_instead_of_re_dispatching(
    project_dir, db_conn, monkeypatch
):
    # jobs._retry_internal_timeout_job re-dispatches through dispatch(), so a
    # park must cut the nested retry off rather than spend its own attempts.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    _park(db_conn)

    from synlynk.jobs import _retry_internal_timeout_job

    job = {"id": "job-aaaaaaaa", "agent": "grok", "task": "t", "retry_count": 0}
    jobs: list = []
    assert _retry_internal_timeout_job(job, jobs, None) is False
    assert jobs == []


def test_the_attempt_counter_is_shared_not_per_layer(db_conn):
    # Three layers observing the *same* rejection must not each open a park.
    for _ in range(3):
        _park(db_conn)
    assert park_attempt_count(db_conn, "grok", now=NOW) == 3
    rows = db_conn.execute(
        "SELECT COUNT(*) FROM harness_parks WHERE status='active'"
    ).fetchone()
    assert rows[0] == 1


def test_the_scheduler_does_not_route_a_story_to_a_parked_harness(
    project_dir, db_conn, monkeypatch
):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    _park(db_conn)

    from synlynk.scheduler import _compute_schedule_plan

    out = _compute_schedule_plan()
    assert all(entry.get("agent") != "grok" for entry in out["plan"])


def test_a_park_on_one_route_leaves_the_sibling_route_eligible(
    project_dir, db_conn, monkeypatch
):
    # The regression this task must not introduce: one refused track parking
    # the whole harness, so a healthy sibling track stops being scheduled.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr(
        "synlynk.quota.resolve_harness_track",
        lambda harness, model=None: "route-a" if model == "model-a" else "route-b",
    )
    _park(db_conn, harness="grok", track="route-a")

    # The predicate itself answers per route, not per harness.
    assert is_route_parked(db_conn, "grok", model="model-a", now=NOW) is True
    assert is_route_parked(db_conn, "grok", model="model-b", now=NOW) is False

    # And the scheduler gate follows it: the story whose candidate resolves to
    # the parked route is blocked, the sibling-route story is still planned.
    monkeypatch.setattr(
        sl,
        "_capability_candidates_for_story",
        lambda conn, engg, org, industry, phase: (
            [("grok", 10, "model-a")] if engg == "domain-a" else [("grok", 10, "model-b")]
        ),
    )
    _seed_story(db_conn, "story-parked-route", engg="domain-a")
    _seed_story(db_conn, "story-healthy-route", engg="domain-b")
    db_conn.commit()

    from synlynk.scheduler import _compute_schedule_plan

    out = _compute_schedule_plan()
    planned = {entry["story_id"] for entry in out["plan"]}
    blocked = {entry["story_id"]: entry["reason"] for entry in out["blocked"]}
    assert "story-healthy-route" in planned
    assert blocked.get("story-parked-route") == "quota_parked"


def test_failover_does_not_pick_a_parked_route(db_conn):
    from synlynk.launch_dag import _next_failover_harness

    chosen = _next_failover_harness("codex", [], None, is_parked=lambda h: h == "grok")
    assert chosen != "grok"


def test_failover_keeps_a_harness_whose_route_is_not_parked(db_conn):
    # `is_parked` is asked per candidate route, so a harness the ledger has
    # no active park for on this route stays a valid failover target even as
    # the last resort in the relaxed loop.
    from synlynk.launch_dag import _next_failover_harness

    chosen = _next_failover_harness(
        "codex", ["agy", "claude"], None, is_parked=lambda h: False
    )
    assert chosen == "grok"


def test_failover_reports_no_eligible_route_when_every_route_is_parked(db_conn):
    # The helper must be able to say "nothing left" instead of handing back
    # `current` — otherwise the caller requeues the route just refused.
    from synlynk.launch_dag import _next_failover_harness

    assert _next_failover_harness("codex", [], None, is_parked=lambda h: True) is None


@pytest.mark.parametrize(
    "status",
    [STATUS_FAILED_VERIFICATION, STATUS_CIRCUIT_BREAKER_TRIPPED, "failed"],
)
def test_a_parked_current_route_is_never_requeued(
    project_dir, db_conn, monkeypatch, status
):
    # One case per outcome handler. Before this task the relaxed loop ended in
    # `return current`, so with every alternative parked each handler set
    # `node.status = "ready"` on the very route the provider had just refused:
    # one more attempt on a dead route, and one DAG retry spent on it.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, DAGNode, LaunchDAG

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness)

    dag = LaunchDAG()
    dag.nodes["n1"] = DAGNode(
        node_id="n1", story_id="story-a", stage="implement", harness="codex",
    )

    assert dag.handle_job_outcome("n1", status) is False
    node = dag.nodes["n1"]
    assert node.status == "blocked"
    assert node.harness == "codex"        # never re-pointed at a parked route
    assert node.retry_count == 0          # and the park cost no retry budget
    assert node.failed_harnesses == []
    assert "quota_parked" in (node.error or "")


def test_an_all_blocked_pass_revives_after_a_manual_unpark(
    project_dir, db_conn, monkeypatch
):
    # The other half of the blocked edge (L2 lift). `get_ready_nodes` skips
    # `blocked`, so without the reconcile pass the node never runs again
    # however long the park lasts: a permanent block, not a deferral.
    #
    # Note what this test does NOT do: it never calls
    # `_lift_quota_parked_nodes` itself. Revival must happen through the one
    # readiness trigger (L2), so the only thing driven here is
    # `get_ready_nodes()` — the wiring is under test, not just the helper.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness)

    dag = LaunchDAG()
    _node(dag, harness="codex")
    assert dag.handle_job_outcome("n1", "failed") is False
    assert dag.nodes["n1"].status == "blocked"
    assert dag.get_ready_nodes() == []  # an all-blocked pass

    # The route returns by operator action. `quota unpark` and timed expiry
    # are the same ledger wakeup to the caller (L5).
    release_park(
        db_conn, "codex", gateway="native", track="default",
        released_by="operator", now=NOW,
    )

    ready = dag.get_ready_nodes()
    node = dag.nodes["n1"]
    assert [n.node_id for n in ready] == ["n1"]
    assert node.status == "ready"
    assert node.error is None
    assert node.harness == "codex"      # resumes on its own route
    assert node.retry_count == 0        # blocking and unblocking spend none
    assert node.failed_harnesses == []

    # And the restored node is claimable, i.e. genuinely dispatchable again.
    assert dag.claim_node("n1") is not None
    assert dag.nodes["n1"].status == "running"


def test_an_all_blocked_pass_revives_after_expiry(
    project_dir, db_conn, monkeypatch
):
    # Same edge, reached by expiry rather than by an operator: nothing is
    # written to the ledger at all, `active_park` simply stops returning the
    # row once `next_eligible_at` has passed (L5). Again driven only through
    # `get_ready_nodes()`.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness, next_eligible_at=NOW + timedelta(minutes=5))

    dag = LaunchDAG()
    _node(dag, harness="codex")
    assert dag.handle_job_outcome("n1", "failed") is False
    assert dag.get_ready_nodes() == []

    # Wall clock moves past every park's reset. The ledger is not touched.
    _freeze(monkeypatch, NOW + timedelta(minutes=6))

    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]
    assert dag.nodes["n1"].retry_count == 0


def test_a_park_that_expires_inside_the_readiness_pass_revives_the_node(
    project_dir, db_conn, monkeypatch
):
    # Expiry *within* a pass: the node is blocked and the park's reset has
    # already passed when the very same `get_ready_nodes()` call runs, so the
    # apply and lift directions of the reconcile pass must not fight. The
    # node must come back ready on that one pass, not on a second one.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _QUOTA_PARK_ERROR_PREFIX, LaunchDAG

    _park(db_conn, harness="codex", next_eligible_at=NOW - timedelta(seconds=1))

    dag = LaunchDAG()
    _node(
        dag, harness="codex", status="blocked",
        error=f"{_QUOTA_PARK_ERROR_PREFIX} balance",
    )

    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]
    assert dag.nodes["n1"].status == "ready"
    assert dag.nodes["n1"].error is None


def test_an_alternative_route_revives_the_node_while_the_current_route_stays_parked(
    project_dir, db_conn, monkeypatch
):
    # L3. The node's own route carries an indefinite park (`balance`/`auth`
    # have no reset on a timer, Task 1) while a sibling candidate's `burst`
    # park expires. A current-harness-only check strands this node forever,
    # which is the whole point of re-evaluating the *same failover set* on
    # wakeup rather than just asking about `node.harness`.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness)

    dag = LaunchDAG()
    _node(dag, harness="codex")
    assert dag.handle_job_outcome("n1", "failed") is False
    assert dag.nodes["n1"].status == "blocked"

    # `codex` stays parked indefinitely; exactly one alternative returns.
    alternative = next(h for h in _HARNESS_FAILOVER_CHAIN if h != "codex")
    release_park(
        db_conn, alternative, gateway="native", track="default",
        released_by="operator", now=NOW,
    )

    ready = dag.get_ready_nodes()
    node = dag.nodes["n1"]
    assert [n.node_id for n in ready] == ["n1"]
    assert node.status == "ready"
    assert node.harness == alternative   # the selected route is persisted
    assert node.retry_count == 0         # and switching route spent no retry
    assert node.failed_harnesses == []   # codex was refused, never tried


def test_a_quota_blocked_node_survives_a_dag_rebuild(
    project_dir, db_conn, monkeypatch
):
    # L1. `LaunchDAG` is in-memory and `cmd_run_dag` rebuilds every node from
    # `stories` on each invocation, so an in-memory `blocked` status does not
    # persist. The ledger is what persists, and the reconcile pass re-derives
    # the block from it — which is what makes the block survive at all.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import (
        _HARNESS_FAILOVER_CHAIN,
        _QUOTA_PARK_ERROR_PREFIX,
        LaunchDAG,
    )

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness)

    # A freshly built DAG: this node has never run and carries no error.
    rebuilt = LaunchDAG()
    _node(rebuilt, harness="codex")
    assert rebuilt.get_ready_nodes() == []
    node = rebuilt.nodes["n1"]
    assert node.status == "blocked"
    assert (node.error or "").startswith(_QUOTA_PARK_ERROR_PREFIX)
    assert node.retry_count == 0

    # And it lifts from the same rebuilt DAG once the ledger says so.
    release_park(
        db_conn, "codex", gateway="native", track="default",
        released_by="operator", now=NOW,
    )
    assert [n.node_id for n in rebuilt.get_ready_nodes()] == ["n1"]


def test_a_fresh_node_on_a_parked_route_is_rerouted_on_its_first_pass(
    project_dir, db_conn, monkeypatch
):
    # L2 direction 2 / L3. The rebuild case's other half, and the one the
    # earlier draft got wrong. A fresh node — never run, no error, rebuilt
    # from `stories` onto its default route — whose own route carries an
    # *indefinite* park while an alternative is healthy. Only one route is
    # parked, so the apply direction correctly declines to block it; if the
    # reroute direction does not then assign the alternative, the node is
    # yielded on the parked route, bounced at admission, and rebuilt onto the
    # same parked route next invocation — forever. So this drives the whole
    # first pass: readiness, claim, and admission.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    _park(db_conn, harness="codex")  # indefinite: balance has no timed reset
    alternative = next(h for h in _HARNESS_FAILOVER_CHAIN if h != "codex")

    dag = LaunchDAG()
    _node(dag, harness="codex")

    ready = dag.get_ready_nodes()
    node = dag.nodes["n1"]
    assert [n.node_id for n in ready] == ["n1"]     # runnable, not blocked
    assert node.status == "ready"
    assert node.harness == alternative              # re-pointed, not just tested
    assert node.error is None
    assert node.retry_count == 0                    # rerouting spends nothing
    assert node.failed_harnesses == []              # codex was refused, not tried

    # And the reroute is real all the way to launch: the claimed node is
    # admitted, because admission re-reads the ledger for the route the node
    # now actually carries.
    token = dag.claim_node("n1")
    assert token is not None
    admitted, reason = dag.admit_claimed_node("n1", token)
    assert (admitted, reason) == (True, "admitted")
    assert dag.nodes["n1"].status == "running"


def test_a_node_revived_by_lease_expiry_is_rerouted_on_the_same_pass(
    project_dir, db_conn, monkeypatch
):
    # L2's ordering rule. `get_ready_nodes` itself reclaims a `running` node
    # whose lease has expired back to `ready` (launch_dag.py:217-221). A route
    # decision that ran *before* that walk would never see this node, so it
    # would be yielded on its parked route. Running reroute/apply over the
    # walk's own output is what covers it.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    _park(db_conn, harness="codex")
    alternative = next(h for h in _HARNESS_FAILOVER_CHAIN if h != "codex")

    dag = LaunchDAG()
    node = _node(dag, harness="codex", status="running")
    node.lease_token = "stale-token"
    node.lease_expires = time.time() - 1        # expired before this pass

    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]
    assert dag.nodes["n1"].status == "ready"
    assert dag.nodes["n1"].harness == alternative
    assert dag.nodes["n1"].retry_count == 0


def test_one_slot_admits_exactly_one_of_two_revived_nodes(
    project_dir, db_conn, monkeypatch
):
    # L4.3, capacity. Two *distinct* nodes revived onto the same route, driven
    # through the real one-slot path: `_select_and_admit(dag, max_parallel=1)`
    # — the named capacity owner — rather than by claiming one node twice.
    # Capacity is the per-invocation, DAG-global `max_parallel` slice; it is
    # the only thing that bounds concurrency here.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import LaunchDAG, _select_and_admit

    dag = LaunchDAG()
    _node(dag, "n1", harness="codex")
    _node(dag, "n2", harness="codex")

    admitted, deferred = _select_and_admit(dag, max_parallel=1)

    # Exactly one node was admitted, and the other was never claimed at all:
    # it did not lose a claim race, it was outside the capacity slice.
    assert len(admitted) == 1
    assert deferred == []
    winner, token = admitted[0]
    loser = "n2" if winner.node_id == "n1" else "n1"
    assert dag.nodes[winner.node_id].status == "running"
    assert dag.nodes[winner.node_id].lease_token == token
    assert dag.nodes[loser].status == "ready"          # waits for the next pass
    assert dag.nodes[loser].lease_token is None        # and was never claimed
    assert dag.nodes[loser].retry_count == 0           # and spends nothing

    # The next pass admits the other one: capacity defers, it does not drop.
    admitted_2, _ = _select_and_admit(dag, max_parallel=1)
    assert [n.node_id for n, _ in admitted_2] == [loser]


def test_claim_node_is_per_node_mutual_exclusion_not_capacity(
    project_dir, db_conn, monkeypatch
):
    # L4.3, mutual exclusion — the companion to the test above, pinning the
    # distinction rather than conflating the two. A second claim on the *same*
    # node is refused (idempotence), but claiming n1 does not reserve any
    # capacity: n2 on the very same route is still claimable. This is why a
    # double-claim of one node proves nothing about a one-slot bound.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import LaunchDAG

    dag = LaunchDAG()
    _node(dag, "n1", harness="codex")
    _node(dag, "n2", harness="codex")
    assert {n.node_id for n in dag.get_ready_nodes()} == {"n1", "n2"}

    assert dag.claim_node("n1") is not None
    assert dag.claim_node("n1") is None            # same node: refused
    assert dag.claim_node("n2") is not None        # same route: NOT refused
    assert dag.nodes["n2"].status == "running"


def test_a_reparked_route_is_refused_at_admission_without_spending_a_retry(
    project_dir, db_conn, monkeypatch
):
    # L4.2/L4.4. The park lands *between* selection and admission. The
    # selection-time answer must not authorise the launch: admission re-reads
    # the ledger for the exact route with no cache and, under the node's
    # current lease, blocks it as a resumable deferral charging no retry.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _QUOTA_PARK_ERROR_PREFIX, LaunchDAG

    dag = LaunchDAG()
    _node(dag, harness="codex")

    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]  # eligible here
    token = dag.claim_node("n1")
    assert token is not None

    _park(db_conn, harness="codex")  # re-parked after selection, before launch

    admitted, reason = dag.admit_claimed_node("n1", token)
    node = dag.nodes["n1"]
    assert admitted is False
    assert reason.startswith(_QUOTA_PARK_ERROR_PREFIX)
    assert node.status == "blocked"
    assert node.lease_token is None            # the claim was released first
    assert node.retry_count == 0               # a refused launch is no attempt
    assert node.failed_harnesses == []
    assert node.harness == "codex"

    # It is an ordinary quota_parked block, so it revives like any other.
    release_park(
        db_conn, "codex", gateway="native", track="default",
        released_by="operator", now=NOW,
    )
    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]


def test_a_dispatch_deferral_at_admission_blocks_rather_than_failing(
    project_dir, db_conn, monkeypatch
):
    # The same edge reached from the other side: the ledger looks clear to the
    # DAG, but the dispatch itself comes back `deferred` from preflight
    # (Task 4). `admit_claimed_node` must map that to the same resumable
    # block, not to `failed` and not to a retry.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _QUOTA_PARK_ERROR_PREFIX, LaunchDAG

    dag = LaunchDAG()
    _node(dag, harness="codex")
    token = dag.claim_node("n1")

    admitted, reason = dag.admit_claimed_node(
        "n1", token,
        dispatch_result={"deferred": True, "reason": "quota_parked:balance"},
    )
    node = dag.nodes["n1"]
    assert admitted is False
    assert node.status == "blocked"
    assert (node.error or "").startswith(_QUOTA_PARK_ERROR_PREFIX)
    assert node.retry_count == 0
    assert node.failed_harnesses == []


def test_admission_refuses_a_stale_lease_token_without_blocking(
    project_dir, db_conn, monkeypatch
):
    # L4.4. Admission does not exclusively own the node: the lease can expire
    # and a later pass can re-claim it under a new token. A holder of the old
    # token must neither admit a launch nor block a node that is legitimately
    # running — it gets a refusal and changes nothing. The route is parked
    # here too, so the test fails if the token check is skipped and the park
    # check alone decides.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import LaunchDAG

    _park(db_conn, harness="codex")

    dag = LaunchDAG()
    node = _node(dag, harness="codex", status="running")
    node.lease_token = "current-token"
    node.lease_expires = time.time() + 300

    admitted, reason = dag.admit_claimed_node("n1", "superseded-token")
    assert admitted is False
    assert "lease" in reason                    # refused on the lease, not the park
    assert dag.nodes["n1"].status == "running"  # untouched
    assert dag.nodes["n1"].lease_token == "current-token"
    assert dag.nodes["n1"].error is None


def test_a_stale_deferral_after_a_lease_replacement_is_refused(
    project_dir, db_conn, monkeypatch
):
    # L4.4, the deferral half. The dangerous ordering the earlier draft had:
    # `release_claim` (whose False return it ignored) followed by an
    # unconditional `advance_node(..., "blocked")`. With the claim replaced in
    # between, that sequence blocks a node the new holder is running. The
    # guarded transition must refuse instead, and must leave the newer claim
    # intact.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import LaunchDAG

    dag = LaunchDAG()
    _node(dag, harness="codex")

    first_token = dag.claim_node("n1")
    assert first_token is not None

    # The lease expires and the next readiness pass reclaims it; a later pass
    # re-claims it under a new token.
    dag.nodes["n1"].lease_expires = time.time() - 1
    assert [n.node_id for n in dag.get_ready_nodes()] == ["n1"]
    second_token = dag.claim_node("n1")
    assert second_token is not None and second_token != first_token

    # The holder of the first token now reports a quota deferral.
    admitted, reason = dag.admit_claimed_node(
        "n1", first_token,
        dispatch_result={"deferred": True, "reason": "quota_parked:balance"},
    )
    node = dag.nodes["n1"]
    assert admitted is False
    assert "lease" in reason
    assert node.status == "running"                  # not blocked out from under
    assert node.lease_token == second_token          # newer claim survives
    assert node.error is None
    assert node.retry_count == 0


def test_an_exhausted_retry_budget_outranks_a_quota_deferral(
    project_dir, db_conn, monkeypatch
):
    # L6. A node with no budget left has no attempt to defer, so it must fail
    # terminally rather than sit in `blocked` with nothing that could ever
    # dispatch it. The park is not consulted on this path at all.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _HARNESS_FAILOVER_CHAIN, LaunchDAG

    for harness in _HARNESS_FAILOVER_CHAIN:
        _park(db_conn, harness=harness)

    dag = LaunchDAG()
    node = _node(dag, harness="codex")
    node.retry_count = node.max_retries

    assert dag.handle_job_outcome("n1", "failed") is False
    assert dag.nodes["n1"].status == "failed"
    assert "quota_parked" not in (dag.nodes["n1"].error or "")

    # And a terminal node is not revived by the route coming back.
    release_park(
        db_conn, "codex", gateway="native", track="default",
        released_by="operator", now=NOW,
    )
    assert dag.get_ready_nodes() == []
    assert dag.nodes["n1"].status == "failed"


def test_an_override_does_not_revive_a_quota_blocked_node(
    project_dir, db_conn, monkeypatch
):
    # L5. `dispatch --override-quota-park` is a one-shot admission exception
    # that writes nothing to the ledger, so the predicate stays true and a
    # blocked DAG node stays blocked. Only `quota unpark` or expiry revives
    # it. This pins the distinction the earlier draft collapsed.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import _QUOTA_PARK_ERROR_PREFIX, LaunchDAG
    from synlynk.quota import provider_pool_preflight

    _park(db_conn, harness="codex")

    dag = LaunchDAG()
    _node(
        dag, harness="codex", status="blocked",
        error=f"{_QUOTA_PARK_ERROR_PREFIX} balance",
    )

    # The override admits one dispatch past preflight...
    assert provider_pool_preflight(
        db_conn, "codex", None, 1000, override_park=True
    ).get("park_overridden") is True

    # ...and changes nothing about the ledger or the blocked node.
    assert is_route_parked(db_conn, "codex", now=NOW) is True
    assert dag.get_ready_nodes() == []
    assert dag.nodes["n1"].status == "blocked"


def test_a_node_blocked_for_a_non_quota_reason_is_not_revived(
    project_dir, db_conn, monkeypatch
):
    # The recheck is scoped by the `quota_parked:` error prefix. A node
    # blocked for any other reason must stay blocked even though the ledger
    # holds no park for its route.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    from synlynk.launch_dag import DAGNode, LaunchDAG

    dag = LaunchDAG()
    dag.nodes["n1"] = DAGNode(
        node_id="n1", story_id="story-a", stage="implement", harness="codex",
        status="blocked", error="merge conflict needs a human",
    )
    assert dag.get_ready_nodes() == []
    assert dag.nodes["n1"].status == "blocked"


def test_review_fallback_drops_a_parked_harness_from_the_eligible_set(
    project_dir, db_conn, monkeypatch
):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    _park(db_conn)

    from synlynk.review_fallback import _eligible

    eligible = _eligible(db_conn, 1, "review PR #1")
    assert "grok" not in eligible


def test_review_fallback_escalates_when_every_candidate_is_parked(
    project_dir, db_conn, monkeypatch
):
    # The other half of the review-fallback row in the audit table: when the
    # park empties the eligible set, the sweep must hand the PR to a human
    # rather than loop on an empty candidate list.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    # Seed a known candidate universe so the assertions below are about the
    # parks, not about whatever the ambient policy file happens to hold.
    monkeypatch.setattr(
        "synlynk.dispatch._eligible_harnesses_for_task_type",
        lambda task_type, config_path=".synlynk/policy.json": ["codex", "agy", "claude"],
    )

    from synlynk.review_fallback import _eligible, next_attempt

    # Assert the set is non-empty *before* any park. Without this the test
    # passes vacuously on a fixture that produced no candidates at all, and
    # proves nothing about the park having caused the escalation.
    before = _eligible(db_conn, 1, "review PR #1")
    assert before, "no eligible reviewers before the park: the park proves nothing"

    # Park exactly those routes — each candidate's own (harness, track), not
    # the harness wholesale, so this stays consistent with Tasks 2-4.
    for harness, model in before.items():
        _park(db_conn, harness=harness, track=resolve_harness_track(harness, model))

    eligible = _eligible(db_conn, 1, "review PR #1")
    assert eligible == {}, f"{before} were parked but {eligible} survived"
    action, reason = next_attempt(
        {}, eligible=eligible, author_harness="codex", head_oid="deadbeef",
    )
    assert (action, reason) == ("escalate", "no_eligible")
```

Adjust the `_compute_schedule_plan` and `_eligible` fixtures to whatever minimal story/PR seeding those functions already require in the existing suites rather than inventing new scaffolding: `_seed_story` / `_seed_capability` live in `tests/test_fleet_scheduler.py:136-159` (reuse them — import them or lift them into a shared fixture; the snippet above calls `_seed_story`), and the review-fallback seeding lives in `tests/test_review_fallback.py`. `review_fallback._eligible` needs no PR row to return candidates — it derives them from the policy task-type list — so the escalation test pins that list by monkeypatch rather than seeding a PR; keep the non-empty assertion either way, since it is what makes the later empty-set assertion meaningful.

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_park_retry_budget.py`
Expected: FAIL, in four distinguishable shapes — confirm all four appear, since each maps to a different step below:

1. `_next_failover_harness() got an unexpected keyword argument 'is_parked'` (Step 4) and `cannot import name '_QUOTA_PARK_ERROR_PREFIX'` (Step 4).
2. `AttributeError: 'LaunchDAG' object has no attribute 'admit_claimed_node'` and `cannot import name '_select_and_admit'` (Step 6).
3. The scheduler tests route both the parked-route story and the sibling-route story to `grok` (Step 3).
4. Every lifecycle case fails on `node.status == "ready"` where it expects `blocked`, because before Step 4 the node is never blocked at all; once Step 4 lands they fail instead on the *revival* assertions, because Step 5's phases do not yet exist.

Four cases fail even with Step 4 complete and nothing else, because none of them goes through `handle_job_outcome` — each is satisfied only by a specific later step, and together they are what keeps the lifecycle model honest rather than the failover chain:

| Case | Satisfied only by | Pins |
|---|---|---|
| `test_a_quota_blocked_node_survives_a_dag_rebuild` | Step 5, apply direction | L1 |
| `test_a_park_that_expires_inside_the_readiness_pass_revives_the_node` | Step 5, lift direction | L2 direction 1 |
| `test_a_fresh_node_on_a_parked_route_is_rerouted_on_its_first_pass` | Step 5, **reroute** direction | L2 direction 2 / L3's assignment rule |
| `test_a_node_revived_by_lease_expiry_is_rerouted_on_the_same_pass` | Step 5, reroute direction **running after the readiness walk** | L2's phase ordering |

The last two fail in a specific and informative way if the reroute direction is missing or mis-ordered: the node is yielded `ready` with `node.harness` still pointing at the parked route (reroute absent), or is not yielded at all / not re-pointed (reroute present but running before the walk). Both read as "runnable on a refused route", which is exactly the defect the direction exists to prevent.

Likewise `test_admission_refuses_a_stale_lease_token_without_blocking` and `test_a_stale_deferral_after_a_lease_replacement_is_refused` fail on the lease guard alone (Step 6) even once the park logic is right: without the token check the first blocks a node it does not own, and the second clobbers a newer claim.

- [ ] **Step 3: Exclude a candidate whose own route is parked, in the scheduler**

In `synlynk/scheduler.py`'s `_compute_schedule_plan`, ask the ledger about each candidate's own `(harness, track)` route — the loop already has the candidate's `model`, which is what resolves the track. Memoize per run so repeated candidates cost one lookup each, not one per story:

```python
        from synlynk.quota import resolve_harness_track
        from synlynk.quota_parks import is_route_parked

        park_cache: dict = {}
```

then inside the `for agent, score, model in usable:` loop, before the headroom read:

```python
                route = (agent, resolve_harness_track(agent, model))
                if route not in park_cache:
                    park_cache[route] = is_route_parked(conn, agent, track=route[1])
                if park_cache[route]:
                    continue
```

Do **not** reduce this to a set of parked harness names: the same harness on a healthy sibling track must stay eligible, which is what Tasks 3-4 and acceptance step 9 depend on.

When every candidate's route is parked, append `{"story_id": story_id, "reason": "quota_parked"}` to `blocked` instead of falling through to a routed plan entry — matching how `no_capability_candidates` and `retry_cap_exceeded` already report. Distinguish it from the existing `quota_exhausted` block: a story reaches the headroom gate only if at least one candidate route was unparked, so set `quota_parked` when `usable` was non-empty and the park filter emptied it, and leave `quota_exhausted` for the headroom path.

- [ ] **Step 4: Stop failing over into a parked route, and block when no route is left**

In `synlynk/launch_dag.py`, give the pure helper a route-aware predicate rather than a database handle or a harness set, and let it report "no eligible route" explicitly instead of handing back the route that was just refused:

```python
def _next_failover_harness(
    current: str,
    failed_list: List[str],
    required_capabilities: Optional[Set[str]] = None,
    is_parked: Optional[Callable[[str], bool]] = None,
) -> Optional[str]:
```

Skip `is_parked and is_parked(h)` in both candidate loops, including the second (relaxed) loop — a candidate whose own route the provider has already refused is not a valid last resort. Then replace the helper's trailing `return current` with:

```python
    if is_parked and is_parked(current):
        return None
    return current
```

`None` is the **no-eligible-route outcome**: every alternative is parked *and* the current route is parked too, so there is nothing left to retry on. It matters because the three outcome handlers all assign the helper's return to `node.harness` and set `node.status = "ready"` — so a bare `return current` marks the node ready on the parked route and spends a DAG retry on a route the provider has already refused, which is exactly the retry-budget spend this task exists to stop. Returning `current` unchanged when it is *not* parked preserves today's behaviour for every unparked case.

Add the predicate as a `LaunchDAG` method — Step 5's recheck needs the same one, so build it once rather than as a closure inside `handle_job_outcome`:

```python
    def _route_park_predicate(self) -> Callable[[str], bool]:
        """A memoized "is *this candidate's* route parked?" predicate.

        launch_dag nodes carry no model, so the candidate's route is that
        harness's default track; a park on one of its sibling tracks must
        leave it in the chain. Pass `model=` here once DAGNode carries one.
        The cache is per returned predicate, i.e. per call — one tick or one
        outcome must not read a stale answer from an earlier one.
        """
        cache: Dict[str, bool] = {}

        def _is_parked(harness: str) -> bool:
            if harness not in cache:
                try:
                    from synlynk import _get_db
                    from synlynk.quota_parks import is_route_parked

                    conn = _get_db()
                    try:
                        cache[harness] = is_route_parked(conn, harness)
                    finally:
                        conn.close()
                except Exception:
                    cache[harness] = False
            return cache[harness]

        return _is_parked
```

The `except Exception` is deliberate and matches the ledger's own degraded-read contract: an unavailable ledger must not stop failover entirely. Note which way it fails: an unreadable ledger reports *not parked*, so failover, Step 5's reconcile pass and Step 6's admission check all behave exactly as they do today rather than stranding nodes. Add `Callable` to the module's `typing` import if it is not already there.

In `handle_job_outcome`, build it once at the top of the method (`_is_parked = self._route_park_predicate()`) and pass it to all three `_next_failover_harness` call sites.

Also add a module-level constant next to `_HARNESS_FAILOVER_CHAIN`, so the three writers of the block — this handler, Step 5's reconcile pass and Step 6's admission seam — and the one reader cannot drift apart:

```python
_QUOTA_PARK_ERROR_PREFIX = "quota_parked:"
```

**Evaluation order inside each handler is L6's, and it is the thing to get right.** The park check must sit *between* the terminal budget check and the mutations:

1. **First**, the existing `retry_count >= max_retries` terminal check, unchanged and unconditional. A node with no budget left goes `failed` and the ledger is never read for it — deferring it would strand it in `blocked` with nothing that could dispatch it (`test_an_exhausted_retry_budget_outranks_a_quota_deferral`).
2. **Then** the `_next_failover_harness` call below, before any mutation.
3. **Then** today's `failed_harnesses.append(...)` / `retry_count += 1` / reassign / `ready`, reached only when a route is eligible.

Do not reorder 1 and 2 to "check the park first": that is the variant that produces a permanently blocked node whose budget is already gone.

**What each of the three callers does with `None`.** All three handlers — the noop/verification one (line ~351), the circuit-breaker one (line ~374) and the other-failures one (line ~396) — currently read `next_harness`, assign it to `node.harness`, and mark the node `ready`. Each must short-circuit before that assignment:

```python
                next_harness = _next_failover_harness(
                    node.harness,
                    node.failed_harnesses,
                    node.required_capabilities,
                    is_parked=_is_parked,
                )
                if next_harness is None:
                    self.advance_node(
                        node_id,
                        "blocked",
                        error=(
                            f"{_QUOTA_PARK_ERROR_PREFIX} no eligible failover "
                            f"route for {node.harness} after {status}; "
                            f"awaiting reset or synlynk quota unpark"
                        ),
                    )
                    return False
```

The same shape goes at all three sites, differing only where a handler already phrases its own error text. Two details the handlers must get right:

- **Do not spend a DAG retry.** Each handler today appends to `node.failed_harnesses` and increments `node.retry_count` *before* choosing the next harness. Move the `_next_failover_harness` call ahead of both mutations so the `None` branch leaves `retry_count` and `failed_harnesses` untouched. A park is a deferral, not a failed attempt: when the park lifts — by expiry or by `synlynk quota unpark` (Task 7) — the node must still have its full retry budget. The parametrized test in Step 1 asserts exactly this (`retry_count == 0`, `failed_harnesses == []`). Note the two mechanisms named here and the one that is *not*: the owner-approved `--override-quota-park` (Task 4) does not lift a block at all (L5), so do not phrase the error text as if it did.
- **`blocked`, not `failed`.** `blocked` is already in `DAGNode.status`'s documented set and `advance_node` clears the lease on it; `failed` is terminal and would strand the node once the park expires. This mirrors Step 3's scheduler escalation, which reports `quota_parked` in `blocked` rather than dropping the story — the work is parked and resumable, and Task 6's cause column surfaces why. **`blocked` is only resumable because Step 5 adds the lift direction** — `get_ready_nodes` skips `blocked` unconditionally today, so Steps 4, 5 and 6 must land in the same commit or the block is permanent.
- **`blocked`, not `awaiting_approval`.** Parking alone never escalates (L7's last row). Do not call `escalate_node` from this branch: a quota-blocked node must first return to `ready` and run again, and escalation then follows from *that* run's outcome.

`return False` is correct for this branch: `handle_job_outcome`'s contract is "True if the node was failed over for re-dispatch", and a blocked node is not being re-dispatched.

- [ ] **Step 5: Reconcile node state against the ledger, in three ordered directions, on the one readiness trigger**

Step 4 only writes the `blocked` state, and only for a node that has just failed. Three gaps remain (L2):

1. **Nothing ever moves a node *out* of `blocked`.** `LaunchDAG.get_ready_nodes` (line 210) opens with `if node.status in ("done", "blocked", "awaiting_approval"): continue`, and both Task 2's expiry and Task 7's `release_park` only touch the ledger. Without the **lift** direction a parked node is blocked forever, which is strictly worse than the retry storm it replaces.
2. **The block does not survive the process.** `LaunchDAG` holds node state in memory only — `grep -n 'INSERT INTO\|UPDATE ' synlynk/launch_dag.py` returns nothing — and `cmd_run_dag` (line 435) rebuilds every node from the `stories` rows on each invocation, so the `blocked` status Step 4 wrote is simply gone next time. The **apply** direction re-derives it from the ledger, which is the durable thing (L1).
3. **A runnable node on a parked route is never re-pointed.** A node whose own route is parked while an alternative is healthy is not a block case at all — apply correctly declines it, because an alternative *is* eligible. But nothing assigns that alternative, so the node is yielded on the parked route, refused at admission (Step 6), blocked, and then rebuilt from `stories` onto the same parked default route by the next invocation — a loop that never terminates and never dispatches. The **reroute** direction closes it by assigning the route the helper already resolved (L3).

**Restructure `get_ready_nodes` into three phases.** The ordering is the design, not an implementation detail — see L2 for why lift must precede the readiness walk and why reroute and apply must follow it:

```python
    def get_ready_nodes(self) -> List[DAGNode]:
        """Return all nodes whose dependencies are done and status is ready or pending-ready."""
        # One eligibility predicate for the whole pass, shared by all three
        # phases and discarded when the pass returns: a read-consistency
        # device for this pass only, never an admission token (L4.1).
        # Admission re-reads the ledger itself (Step 6).
        is_parked = self._route_park_predicate()

        # Phase 1 (lift) — before the walk, which skips `blocked` outright.
        self._lift_quota_parked_nodes(is_parked)

        ready = []
        now = time.time()
        for node in self.nodes.values():
            ...                               # the existing walk, unchanged:
            ...                               # deps_done, pending -> ready,
            ...                               # lease-expiry reclaim
        # Phases 2 and 3 (reroute, apply) — over the walk's own output, so
        # "otherwise runnable" means what the scheduler means by it.
        return self._resolve_quota_routes(ready, is_parked)
```

The existing walk body is not modified. The two new phases are:

```python
    def _lift_quota_parked_nodes(
        self, is_parked: Callable[[str], bool]
    ) -> List[str]:
        """Phase 1: revive `quota_parked:` blocked nodes (plan L2 direction 1).

        The ledger is the durable state; a node's `quota_parked:` block is a
        projection of it (L1). A blocked node whose failover set now holds an
        eligible route becomes `ready` on **that** route (L3).

        Runs before the readiness walk because the walk skips `blocked`
        unconditionally, so no later phase could ever see these nodes.
        Reads and writes neither `retry_count` nor `failed_harnesses` (L7).
        """
        lifted: List[str] = []
        for node in list(self.nodes.values()):
            if node.status != "blocked":
                continue
            if not (node.error or "").startswith(_QUOTA_PARK_ERROR_PREFIX):
                continue                      # not ours; leave it blocked
            route = _next_failover_harness(
                node.harness,
                node.failed_harnesses,
                node.required_capabilities,
                is_parked=is_parked,
            )
            if route is None:
                continue                      # still nothing eligible
            node.harness = route              # assign, never just test (L3)
            node.status = "ready"
            node.error = None
            node.lease_token = None
            node.lease_expires = None
            node.updated_at = time.strftime("%Y-%m-%dT%H:%M:%S")
            lifted.append(node.node_id)
        return lifted

    def _resolve_quota_routes(
        self, candidates: List[DAGNode], is_parked: Callable[[str], bool]
    ) -> List[DAGNode]:
        """Phases 2 and 3: settle the route of every yieldable node (L2).

        `candidates` is the readiness walk's own output — nodes whose
        dependencies are done, whose `pending` has been promoted and whose
        expired lease has been reclaimed. For each one, exactly one of three
        things is true, and this method makes the corresponding decision:

        * its own route is eligible      -> yielded unchanged;
        * an alternative route is        -> **re-pointed** at it and yielded
          eligible (direction 2)            (a node on a parked route is
                                             runnable *on the alternative*;
                                             resolving the route without
                                             assigning it is the defect this
                                             direction exists to prevent);
        * no route is eligible           -> `blocked` and dropped from the
          (direction 3)                      returned list. This is what makes
                                             the block outlive the process: a
                                             rebuilt DAG re-derives it (L1).

        Reads and writes neither `retry_count` nor `failed_harnesses` (L7).
        """
        yieldable: List[DAGNode] = []
        for node in candidates:
            if not is_parked(node.harness):
                yieldable.append(node)        # cheap path: own route is fine
                continue
            route = _next_failover_harness(
                node.harness,
                node.failed_harnesses,
                node.required_capabilities,
                is_parked=is_parked,
            )
            if route is not None:
                node.harness = route          # direction 2: assign it
                node.updated_at = time.strftime("%Y-%m-%dT%H:%M:%S")
                yieldable.append(node)
                continue
            self.advance_node(                # direction 3: block and drop
                node.node_id,
                "blocked",
                error=(
                    f"{_QUOTA_PARK_ERROR_PREFIX} no eligible route for "
                    f"{node.harness}; awaiting reset or synlynk quota unpark"
                ),
            )
        return yieldable
```

Note the shape of the loop in `_resolve_quota_routes`: there is no `continue` that leaves a node both un-reassigned and in the returned list. Every branch either assigns a route and yields, or blocks and drops. That exhaustiveness is the fix for the reroute gap — a branch that merely *tested* the helper's answer is what produced the non-terminating cycle described in gap 3 above.

**Where the phases are called from: the one readiness trigger, and nowhere else.** `get_ready_nodes` is the one place the DAG decides what may run next (`cmd_run_dag` line 474, and every other scheduling caller), which is what makes it the single trigger for all three directions. Neither phase helper is called anywhere else, and tests must drive `get_ready_nodes()` rather than the helpers (L2). Three things follow, and the plan commits to all three:

- **No expiry hook and no unpark callback.** The ledger expires lazily on read (Task 2: `active_park` returns `None` once `next_eligible_at` has passed) and `release_park` marks the row released, so timed expiry and `synlynk quota unpark` are the *same* ledger wakeup to these phases — each simply makes the predicate false on the next readiness pass (L5). A hook would add a second, racier path to one transition for no behaviour gain. The owner-approved `--override-quota-park` is **not** in that list: it writes nothing to the ledger and lifts nothing (L5), and `test_an_override_does_not_revive_a_quota_blocked_node` pins that.
- **No recurring in-process tick is added, and none is claimed.** `cmd_run_dag` makes one readiness pass and returns; nothing in the repo invokes it on a schedule. The next pass is the next `synlynk run --dag --unattended`. Persisting the block across invocations — via the apply direction above — is this plan's answer to that, and it needs no scheduler, no daemon and no new table.
- **Ordering within a pass is what makes a same-pass revival work.** A node lifted by phase 1 enters the readiness walk as an ordinary `ready` node and is route-settled by phases 2-3 with the same predicate, so a park that expired just before the pass yields a ready node on that one pass rather than flapping (`test_a_park_that_expires_inside_the_readiness_pass_revives_the_node`). A node revived by the walk's own lease-expiry reclaim gets the same treatment, which a pre-walk reconcile could not give it (`test_a_node_revived_by_lease_expiry_is_rerouted_on_the_same_pass`).

Five properties to get right:

- **Scoped by the error prefix on the lift side.** Only nodes whose `error` starts with `_QUOTA_PARK_ERROR_PREFIX` are lift candidates. A node blocked for a merge conflict or any other reason stays blocked — `test_a_node_blocked_for_a_non_quota_reason_is_not_revived` pins this. Terminal states (`failed`, `done`) are in neither phase's input, so an exhausted-budget failure is never resurrected by a route returning (L6).
- **Every direction uses the failover set, not `node.harness` alone, and assigns what it gets.** This is L3. Asking only about the node's current route strands a node whose own route has an indefinite `balance`/`auth` park while a sibling candidate's `burst` park expires (`test_an_alternative_route_revives_the_node_while_the_current_route_stays_parked`); resolving an alternative and not assigning it strands it differently, in an admission-bounce loop (`test_a_fresh_node_on_a_parked_route_is_rerouted_on_its_first_pass`). Both are regression tests for exactly these mistakes.
- **Only otherwise-runnable nodes are blocked.** Because phase 3 runs over the walk's output, a `pending` node whose dependencies are not done is never examined and never blocked for a park that may well have expired by the time it becomes runnable. This is a deliberate consequence of the ordering, not an omission.
- **No budget movement, in any direction.** `retry_count` and `failed_harnesses` are not read for mutation and not written. Combined with Step 4's "move the failover call ahead of both mutations" and Step 6's guarded deferral, a park costs zero retries on the way in and refunds none on the way out. Re-pointing `harness` deliberately does **not** append the parked route to `failed_harnesses`: that route was refused, never attempted.
- **`ready`, not `pending`, on a lift.** `ready` is the state the node held before the park. The readiness walk re-evaluates `deps_done` on the same pass anyway, so a revived node whose dependency was somehow rolled back is still not yielded.

Cost on a pass with no parks is one `is_parked` call per candidate node plus one per blocked node, each served from the per-pass cache after the first — so one ledger read per distinct harness in the DAG, and none at all when the DAG has no runnable and no `quota_parked:` blocked nodes.

- [ ] **Step 6: Re-validate the exact route at admission under a current lease, and name the capacity owner**

Selection and launch are separated in time, so the last word on eligibility cannot be the selection pass — and the *lease* issued at selection may no longer be the current one by the time admission acts (L4). Add the admission seam, the guarded deferral, and the named capacity owner.

First the guarded transition, so admission has one place to refuse from:

```python
    def _defer_claimed_node(self, node_id: str, token: str, error: str) -> bool:
        """Clear the lease and block the node as ONE guarded operation (L4.4).

        Returns False and changes nothing if `token` is not the node's current
        lease. Doing this as `release_claim(...)` followed by
        `advance_node(..., "blocked")` is wrong twice over: `release_claim`'s
        False return would be ignored, so a token already replaced by a newer
        claim would still be blocked out from under its new holder; and the
        pair passes through a transient `ready` state that another reader can
        observe between the two calls. `advance_node` clears the lease itself,
        so there is no separate release to make.
        """
        node = self.nodes.get(node_id)
        if not node or not node.lease_token or node.lease_token != token:
            return False
        self.advance_node(node_id, "blocked", error=error)
        return True
```

Then admission itself:

```python
    def admit_claimed_node(
        self,
        node_id: str,
        token: str,
        dispatch_result: Optional[dict] = None,
    ) -> Tuple[bool, str]:
        """Last check before a claimed node is launched (plan L4).

        Requires a **current** lease token, then re-resolves the node's
        concrete route and re-reads the ledger with **no cache** — neither a
        selection-time eligibility answer nor a superseded lease authorises a
        launch. Also accepts an already-returned dispatch result, so a
        preflight deferral (Task 4's `{"deferred": True,
        "reason": "quota_parked:…"}`) maps to the same resumable block.

        On a quota refusal: block via the single guarded transition, and
        charge no retry — a launch refused by preflight is not an attempt.
        """
        node = self.nodes.get(node_id)
        if not node:
            return False, "unknown node"

        # The lease check comes first, and gates BOTH outcomes. A stale or
        # superseded token admits nothing and blocks nothing: the node may be
        # running under a newer claim, and this caller no longer owns it.
        if not node.lease_token or node.lease_token != token:
            return False, "stale lease: token is not the node's current lease"
        if node.lease_expires is not None and node.lease_expires < time.time():
            return False, "stale lease: lease expired before admission"

        reason = ""
        if dispatch_result and dispatch_result.get("deferred"):
            reason = str(dispatch_result.get("reason") or "")
            if not reason.startswith(_QUOTA_PARK_ERROR_PREFIX):
                return False, reason        # not a quota deferral; not ours
        else:
            try:
                from synlynk import _get_db
                from synlynk.quota_parks import active_park, resolve_rejected_route

                conn = _get_db()
                try:
                    gateway, track = resolve_rejected_route(conn, node.harness)
                    park = active_park(
                        conn, node.harness, gateway=gateway, track=track
                    )
                finally:
                    conn.close()
            except Exception:
                park = None                 # degraded-read contract: admit
            if park is not None:
                reason = f"{_QUOTA_PARK_ERROR_PREFIX}{park['kind']}"

        if not reason:
            return True, "admitted"

        if not self._defer_claimed_node(
            node_id,
            token,
            error=(
                f"{reason} on {node.harness} at admission; "
                f"awaiting reset or synlynk quota unpark"
            ),
        ):
            return False, "stale lease: claim was replaced before the deferral"
        return False, reason
```

Then the capacity owner — one named function, so "what bounds concurrency" has a single answer the tests can drive (L4.3):

```python
def _select_and_admit(
    dag: "LaunchDAG", max_parallel: int
) -> Tuple[List[Tuple[DAGNode, str]], List[Tuple[DAGNode, str]]]:
    """The capacity owner: select, claim and admit one pass's worth of work.

    Capacity is **this slice and nothing else** — at most `max_parallel`
    nodes per invocation, counted DAG-globally, not per route, per harness or
    per gateway (plan L4.3). `claim_node` below is per-node mutual exclusion,
    not capacity: it stops the same node being claimed twice and has no
    opinion about how many nodes share a route.

    Returns `(admitted, deferred)` as `(node, token_or_reason)` pairs; the
    caller does the reporting, so this function stays drivable from a test.
    """
    admitted: List[Tuple[DAGNode, str]] = []
    deferred: List[Tuple[DAGNode, str]] = []
    for node in dag.get_ready_nodes()[:max_parallel]:
        token = dag.claim_node(node.node_id)
        if token is None:
            continue                        # not `ready` any more; not ours
        ok, reason = dag.admit_claimed_node(node.node_id, token)
        if not ok:
            deferred.append((node, reason))
            continue
        admitted.append((node, token))
    return admitted, deferred
```

and wire `cmd_run_dag`'s execution loop to it, replacing its own claim loop:

```python
    admitted, deferred = _select_and_admit(dag, max_parallel)
    for node, reason in deferred:
        print(f"    - {node.node_id} deferred: {reason}")
    for node, token in admitted:
        print(f"    - Claimed {node.node_id} ({node.owner_role}/{node.harness}) [token: {token[:8]}]")
```

`cmd_run_dag` keeps its existing `ready_nodes` call for the report line it already prints; the slicing that used to live in its loop moves into `_select_and_admit` so there is exactly one place that applies `max_parallel`.

Five points, each matching a case in Step 1:

- **Fresh, exact, uncached.** `resolve_rejected_route` + `active_park` on the node's own `(harness, gateway, track)`, read here and not reused from the selection pass. A park recorded between selection and launch is honoured (`test_a_reparked_route_is_refused_at_admission_without_spending_a_retry`).
- **A current lease gates both outcomes.** The token check precedes the park check, so a superseded token cannot admit a launch and cannot block a node another pass now owns (`test_admission_refuses_a_stale_lease_token_without_blocking`, `test_a_stale_deferral_after_a_lease_replacement_is_refused`). This matters because `get_ready_nodes`' own lease-expiry reclaim can hand the node to a later pass between the claim and the admission.
- **Capacity has one owner, and it is not the claim.** `_select_and_admit`'s `max_parallel` slice is the only concurrency bound, per invocation and DAG-global; `claim_node` is per-node mutual exclusion (L4.3). The one-slot behaviour is proven with two *distinct* nodes through this function (`test_one_slot_admits_exactly_one_of_two_revived_nodes`), and the claim's own narrower guarantee is pinned separately (`test_claim_node_is_per_node_mutual_exclusion_not_capacity`). No new lock, queue or reservation is introduced, and **no per-route cap is added** — that is a P1 item.
- **Deferral is one guarded transition, not release-then-block.** `_defer_claimed_node` re-checks the token and writes the block in one step; `advance_node` clears the lease as part of it. There is no intermediate `ready` state and no path that ignores a failed release.
- **No retry is charged.** Neither the guarded deferral nor the `blocked` write touches `retry_count` or `failed_harnesses`. The node is an ordinary `quota_parked:` block from here and revives through Step 5 like any other — so the worst case is a `ready → running → blocked → ready` cycle across passes that spends no budget and is bounded by the re-park's own duration, not by the retry cap.

`cmd_run_dag`'s non-dry-run branch is a stub today (it claims and prints, and dispatches nothing), so this step adds the seam rather than a dispatch. The `dispatch_result` parameter is what the real dispatch will pass once it exists; `test_a_dispatch_deferral_at_admission_blocks_rather_than_failing` pins that path now so it cannot be wired up wrongly later. Add `Tuple` to the module's `typing` import if it is not already there.

**Keep the dry-run path on the same seam.** `cmd_run_dag`'s `dry_run` branch currently claims and then immediately `advance_node(..., "done")` inside the same loop. Move that into the `for node, token in admitted:` loop above, so a dry run exercises the same selection → claim → admission path as a real run; otherwise the dry run would report a node as runnable that the real run defers, which is the opposite of what a dry run is for.

- [ ] **Step 7: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_park_retry_budget.py`
Expected: `29 passed` (27 test functions, one of which is parametrized over the three outcome handlers). Count the collected tests rather than trusting this number if you add a case: `pytest -q --collect-only tests/test_quota_park_retry_budget.py | tail -1`.

- [ ] **Step 8: Run the retry/routing suites**

Run, with no discovery step — these are the exact suites that cover the two entry points this task changes plus the two it pins by test:

```bash
pytest -q tests/test_quota_park_retry_budget.py \
         tests/test_quota_park_preflight.py \
         tests/test_fleet_scheduler.py \
         tests/test_scheduler.py \
         tests/test_review_fallback.py \
         tests/test_dispatch_fallback_logging.py
```

Expected: all pass, with no new failures against the pre-change baseline. **`synlynk/launch_dag.py` is the runner integration file for this task and `tests/` has no dedicated `launch_dag` suite** — `_next_failover_harness`, `handle_job_outcome`, `get_ready_nodes`, `_lift_quota_parked_nodes`, `_resolve_quota_routes`, `admit_claimed_node`, `_defer_claimed_node` and `_select_and_admit` are covered only by the new `tests/test_quota_park_retry_budget.py` cases above, so if you add any further launch_dag coverage, add it there rather than creating a second file. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 9: Commit**

```bash
git add synlynk/scheduler.py synlynk/launch_dag.py tests/test_quota_park_retry_budget.py
git commit -m "fix(quota): share one retry budget across the retry entry points

P0 Task 5 of gh:#6400 (spec gh:#6366), Decision 3A. The scheduler's fleet
gate and launch_dag's failover chain now skip a candidate whose own
(harness, gateway, track) route is parked, leaving sibling routes eligible; the
dispatch-level and review-fallback paths already route through preflight and
are pinned by test. One rejection no longer buys each nested layer its own
attempts.

Implements the plan's node lifecycle model. get_ready_nodes is the one
readiness trigger, in three ordered directions: it lifts a quota-blocked node
onto whichever route returns first (before the readiness walk), and then, over
the walk's own output, re-points an otherwise-runnable node whose route is
parked onto an eligible alternative and blocks one with no eligible route at
all. Every direction re-evaluates the same failover set and assigns the route
it resolves, so a node is never yielded on a route the provider has refused,
and the block is derived from the ledger and survives the DAG rebuild each run
performs. admit_claimed_node requires a current lease token, re-reads the
ledger for the exact route immediately before launch, and defers via one
guarded transition; capacity is _select_and_admit's per-invocation
DAG-global max_parallel slice, which claim_node's per-node mutual exclusion is
not. An exhausted retry budget is still terminal and is evaluated before any
park check; parking itself spends no retry, refunds none, and never escalates.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 6: Show the cause on `synlynk jobs` and `synlynk status`

P0's visibility scope is exactly the two surfaces #6400's P0 line names. `synlynk quota`'s own park line, `synlynk doctor`, the daily summary and the `synlynk logs --job` workspace fallback are the P1 show-cause completion (see Scope boundaries and "Handover to P1").

**Files:**
- Modify: `synlynk/jobs.py:7169-7176` (the `blocked_by_job` query) and `:7287-7289` (the cause line)
- Modify: `synlynk/status.py:576-584` (after the quota-calibration warning)
- Test: `tests/test_quota_show_cause.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_show_cause.py`:

```python
"""The cause of a park is visible on jobs and status.

P0 Task 6 of gh:#6400 (spec gh:#6366), Decision 7 "show the cause", scoped to
#6400's P0 surfaces.
"""

from datetime import datetime, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def test_status_lists_every_parked_route(project_dir, db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.status import _format_park_lines

    lines = _format_park_lines(db_conn)
    assert any("grok" in line and "balance" in line for line in lines)
    assert any("no reset until topped up" in line for line in lines)


def test_status_names_the_route_not_just_the_harness(project_dir, db_conn):
    record_park(
        db_conn, harness="agy", kind="balance", reason="balance:credits",
        matched_signature="credits balance is too low", next_eligible_at=None,
        track="track-a", now=NOW,
    )
    from synlynk.status import _format_park_lines

    assert any("track-a" in line for line in _format_park_lines(db_conn))


def test_status_says_nothing_when_no_route_is_parked(project_dir, db_conn):
    from synlynk.status import _format_park_lines

    assert _format_park_lines(db_conn) == []


def test_jobs_renders_a_quota_parked_blocked_reason(project_dir, db_conn, monkeypatch, capsys):
    db_conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, "
        "enqueued_at, blocked_reason) VALUES (?,?,?,?,?,?,?,?)",
        ("job-aaaaaaaa", "grok", "review PR", "queued", 5, "[]",
         "2026-12-30T12:00:00", "quota_parked:balance"),
    )
    db_conn.commit()
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr("synlynk.jobs._reconcile_typed_purpose", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_reconcile_daemon_jobs", lambda *a, **k: None)

    from synlynk.jobs import cmd_jobs

    cmd_jobs(all_jobs=True)
    out = capsys.readouterr().out
    assert "quota_parked:balance" in out
    assert "synlynk quota parks" in out


def test_jobs_still_renders_the_pre_existing_blocked_reasons(
    project_dir, db_conn, monkeypatch, capsys
):
    db_conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, "
        "enqueued_at, blocked_reason) VALUES (?,?,?,?,?,?,?,?)",
        ("job-bbbbbbbb", "claude", "t", "queued", 5, "[]",
         "2026-12-30T12:00:00", "credit_pool_exhausted"),
    )
    db_conn.commit()
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr("synlynk.jobs._reconcile_typed_purpose", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_reconcile_daemon_jobs", lambda *a, **k: None)

    from synlynk.jobs import cmd_jobs

    cmd_jobs(all_jobs=True)
    assert "credit_pool_exhausted" in capsys.readouterr().out
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_show_cause.py`
Expected: FAIL — `ImportError: cannot import name '_format_park_lines' from 'synlynk.status'`, and the jobs test does not find the queued park reason.

- [ ] **Step 3: Show parked routes in `synlynk status`**

In `synlynk/status.py`, add this module-level helper above `cmd_status`:

```python
def _format_park_lines(db_conn) -> list:
    """Operator-readable lines for every route parked for quota (gh:#6366)."""
    if db_conn is None:
        return []
    from synlynk.quota_parks import list_active_parks

    lines = []
    for park in list_active_parks(db_conn):
        when = (
            park["next_eligible_at"].isoformat()
            if park["next_eligible_at"] is not None
            else "no reset until topped up"
        )
        lines.append(
            f"  ⛔ {park['harness']} ({park['gateway']}/{park['track']}) "
            f"parked [{park['kind']}] — {park['reason']} — next eligible: {when} "
            f"(rejections: {park['attempts']})"
        )
    if lines:
        lines.insert(0, "Quota parks:")
    return lines
```

and in the text branch of `cmd_status`, directly after the quota-calibration warning block, add:

```python
        extra_lines.extend(_format_park_lines(db_conn))
```

- [ ] **Step 4: Show the park cause on `synlynk jobs`**

In `synlynk/jobs.py`, widen the `blocked_by_job` query (line ~7170) so queued park-blocked jobs are included, not only `failed` `PREFLIGHT_BLOCKED` ones:

```python
            if "blocked_reason" in job_cols:
                blocked_by_job = dict(conn.execute(
                    "SELECT job_id, blocked_reason FROM daemon_jobs "
                    "WHERE (status='failed' AND blocked_reason LIKE ?) "
                    "   OR (blocked_reason LIKE 'quota_parked:%') "
                    "   OR (blocked_reason IN ('quota_exhausted', 'credit_pool_exhausted'))",
                    (f"{PREFLIGHT_BLOCKED}:%",),
                ))
```

and extend the render line (currently `print(f"    {blocked_by_job[job_id]}")`, line ~7288) to point at the inspect command:

```python
            if job_id in blocked_by_job:
                detail = blocked_by_job[job_id]
                if detail.startswith("quota_parked:"):
                    detail = f"⛔ {detail} — see `synlynk quota parks`"
                print(f"    {detail}")
```

`synlynk quota parks` ships in Task 7; the hint text and the command land in the same slice, so no release carries a pointer to a command that does not exist.

- [ ] **Step 5: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_show_cause.py`
Expected: `5 passed`.

- [ ] **Step 6: Run the affected suites**

First find the existing suites for these modules:

Run: `ls tests/ | grep -E "jobs|status"`

Then run the new file plus whatever that lists, for example:

Run: `pytest -q tests/test_quota_show_cause.py tests/test_quota_park_preflight.py tests/test_agent_quota_tracking.py`
Expected: all pass, plus every jobs/status suite the `ls` turned up. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 7: Commit**

```bash
git add synlynk/status.py synlynk/jobs.py tests/test_quota_show_cause.py
git commit -m "feat(quota): show the park cause on jobs and status

P0 Task 6 of gh:#6400 (spec gh:#6366), Decision 7 'show the cause', scoped to
#6400's P0 surfaces. Both surfaces now name the route, the kind, the reason
and the next eligible time. quota/doctor/daily-summary/logs are P1.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 7: `synlynk quota parks` / `synlynk quota unpark`, taxonomy and regenerated docs

Once dispatch hard-blocks on a park, an operator needs a way to see every park and to clear a wrong one. `unpark` carries the **same owner authority as the dispatch override** (Task 4): clearing a park and overriding one are the same act — admitting work the provider refused — so both consume a resolved `quota_park_override` approval.

They are not, however, the same *effect*, and Step 4 must keep them apart (L5): `unpark` writes to the ledger and is therefore a **ledger wakeup** that revives a blocked DAG node on the next readiness pass, while `dispatch --override-quota-park` writes nothing and only admits one dispatch. That difference is why `unpark` needs the two-phase approval API (authorise, mutate, then consume) while the dispatch override can authorise-and-consume in one call: only `unpark` has a mutation that can match nothing.

**Files:**
- Modify: `synlynk/quota.py` (add `cmd_quota_parks`, `cmd_quota_unpark`)
- Modify: `synlynk/cli.py:2296` (two subparsers, after `federated_parser`) and `:4405-4450` (the `quota` command branch)
- Modify: `synlynk/taxonomy.py:742-753` (three entries after `quota federated`: `quota parks`, `quota unpark`, `quota unpark --approval-ref`)
- Modify: `docs/reference/commands.md`, `README.md` (regenerated, not hand-edited)
- Test: `tests/test_quota_parks_cli.py`

- [ ] **Step 1: Disable sparse checkout**

Run: `git sparse-checkout disable`
Expected: `docs/` is fully present — `ls docs/reference/commands.md` succeeds. Dispatch worktrees omit `docs/`, and regenerating the command docs inside a sparse tree produces an incomplete file (gh:#6100).

- [ ] **Step 2: Write the failing test**

Create `tests/test_quota_parks_cli.py`:

```python
"""`synlynk quota parks` and `synlynk quota unpark` (gh:#6366 P0 T7)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import PARK_OVERRIDE_ACTION, active_park, record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
APPROVAL_URL = "https://github.com/example/repo/issues/1"


@pytest.fixture
def patched_db(tmp_path, monkeypatch):
    conn = sl._get_db(str(tmp_path / "state.db"))
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: conn)
    monkeypatch.setattr(conn, "close", lambda: None)
    try:
        yield conn
    finally:
        sqlite_close = type(conn).close
        sqlite_close(conn)


def _approve(conn, scope):
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, issue_url, status) "
        "VALUES (?, ?, ?, 'resolved')",
        (scope, PARK_OVERRIDE_ACTION, APPROVAL_URL),
    )
    conn.commit()


def test_parks_lists_an_active_park(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks()
    out = capsys.readouterr().out
    assert "grok" in out and "balance" in out


def test_parks_says_so_when_nothing_is_parked(project_dir, patched_db, capsys):
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks()
    assert "No route is parked" in capsys.readouterr().out


def test_parks_json_is_machine_readable(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks(json_output=True)
    payload = json.loads(capsys.readouterr().out)
    assert payload["parks"][0]["harness"] == "claude"
    assert payload["parks"][0]["kind"] == "monthly"
    assert payload["parks"][0]["gateway"] == "native"


def test_unpark_is_refused_without_an_owner_approval(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark("grok")
    assert rc != 0
    assert active_park(patched_db, "grok") is not None
    assert "approval" in capsys.readouterr().out.lower()


def test_unpark_releases_the_park_with_an_approval(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    _approve(patched_db, "quota-park:grok:native:default")
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark(
        "grok", gateway="native", track="default", approval_ref=APPROVAL_URL
    )
    assert rc == 0
    assert active_park(patched_db, "grok") is None
    assert "released 1" in capsys.readouterr().out


def test_a_failed_or_empty_release_does_not_spend_the_approval(
    project_dir, patched_db, capsys
):
    # Nothing is parked, so the release matches no rows. The approval must
    # survive: authorisation and mutation are atomic, so the operator can fix
    # the route and retry without asking the owner for a second approval.
    _approve(patched_db, "quota-park:grok:native:default")
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark(
        "grok", gateway="native", track="default", approval_ref=APPROVAL_URL
    )
    assert rc == 1
    assert "not parked" in capsys.readouterr().out

    status = patched_db.execute(
        "SELECT status FROM approval_tickets WHERE story_id=?",
        ("quota-park:grok:native:default",),
    ).fetchone()[0]
    assert status == "resolved", "an empty release must not consume the approval"

    # And it is still usable once there is something to release.
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    assert cmd_quota_unpark(
        "grok", gateway="native", track="default", approval_ref=APPROVAL_URL
    ) == 0
    assert active_park(patched_db, "grok") is None


def test_omitted_gateway_and_track_leave_sibling_parks_intact(
    project_dir, patched_db, capsys
):
    # The scope bug this shape exists to prevent: with --gateway and --track
    # omitted, the approval is granted for the *default* route, so the
    # release must be scoped to that same concrete route. Passing the omitted
    # filters straight through would hit `release_park`'s wildcards and clear
    # sibling tracks and gateways an owner never approved.
    for gateway, track in (
        ("native", "default"),
        ("native", "track-a"),      # sibling track, same gateway
        ("gateway-a", "default"),   # sibling gateway, same track
    ):
        record_park(
            patched_db, harness="grok", kind="balance", reason="balance:402",
            matched_signature="402", next_eligible_at=None,
            gateway=gateway, track=track, now=NOW,
        )
    _approve(patched_db, "quota-park:grok:native:default")
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark("grok", approval_ref=APPROVAL_URL)  # both omitted
    assert rc == 0

    assert active_park(patched_db, "grok", gateway="native", track="default") is None
    # The two the owner did not approve are untouched.
    assert active_park(patched_db, "grok", gateway="native", track="track-a") is not None
    assert active_park(patched_db, "grok", gateway="gateway-a", track="default") is not None
    assert patched_db.execute(
        "SELECT COUNT(*) FROM harness_parks WHERE status='active'"
    ).fetchone()[0] == 2


def test_both_commands_are_in_the_taxonomy():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert "quota parks" in commands
    assert "quota unpark" in commands


def test_every_new_flag_is_registered_too():
    # Flags are verified alongside commands: a flag-bearing entry is how the
    # taxonomy and the regenerated docs carry an option (precedent: run --trio).
    from synlynk.cli import build_parser
    from synlynk.taxonomy import COMMAND_TAXONOMY

    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert "dispatch --override-quota-park" in commands
    assert "quota unpark --approval-ref" in commands

    parser = build_parser()
    args = parser.parse_args(["quota", "unpark", "grok", "--approval-ref", "u"])
    assert args.approval_ref == "u"
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_parks_cli.py`
Expected: FAIL — `ImportError: cannot import name 'cmd_quota_parks' from 'synlynk.quota'`. Once Step 4 lands, the two scope cases must be the last to pass: `test_omitted_gateway_and_track_leave_sibling_parks_intact` fails with two sibling parks wrongly cleared if the omitted filters reach `release_park`, and `test_a_failed_or_empty_release_does_not_spend_the_approval` fails with `status == 'consumed'` if the approval is spent before the release is known to have matched a row. Both are the finding this step exists to pin — check them explicitly rather than reading the summary line.

- [ ] **Step 4: Add the two commands**

Append to `synlynk/quota.py`:

```python
def cmd_quota_parks(json_output: bool = False) -> int:
    """List every route parked for quota or billing exhaustion (gh:#6366)."""
    from synlynk.quota_parks import list_active_parks

    conn = _pkg("_get_db")()
    try:
        parks = list_active_parks(conn)
    finally:
        conn.close()

    payload = [
        {
            "harness": park["harness"],
            "gateway": park["gateway"],
            "track": park["track"],
            "kind": park["kind"],
            "reason": park["reason"],
            "attempts": park["attempts"],
            "evidence_job_id": park["evidence_job_id"],
            "parked_at": park["parked_at"],
            "next_eligible_at": (
                None if park["next_eligible_at"] is None
                else park["next_eligible_at"].isoformat()
            ),
        }
        for park in parks
    ]
    if json_output:
        print(json.dumps({"parks": payload}, indent=2))
        return 0
    if not payload:
        print("  No route is parked.")
        return 0
    print("  Parked routes  (backoff until reset — gh:#6366)")
    print("  " + "─" * 72)
    for park in payload:
        when = park["next_eligible_at"] or "no reset until topped up"
        route = f"{park['gateway']}/{park['track']}"
        print(
            f"  {park['harness']:10s} {route:22s} [{park['kind']}]  "
            f"next eligible: {when}  (rejections: {park['attempts']})"
        )
        print(f"    reason: {park['reason']}  evidence: {park['evidence_job_id'] or '-'}")
    print()
    print("  Clear a park you believe is wrong (needs owner approval):")
    print("    synlynk quota unpark <harness> --approval-ref <resolved-approval>")
    return 0


def cmd_quota_unpark(
    harness: str,
    gateway: Optional[str] = None,
    track: Optional[str] = None,
    kind: Optional[str] = None,
    approval_ref: Optional[str] = None,
) -> int:
    """Release a route park. Returns 0 when something was released.

    Clearing a park admits work the provider refused, so it carries the same
    owner authority as `dispatch --override-quota-park`: a resolved
    `quota_park_override` approval ticket, consumed once (gh:#6366).

    The route is resolved to concrete values **once**, and the same key
    authorises and scopes the release, so an approval for one route can never
    clear a park on a sibling gateway or track. Authorisation and release are
    atomic: an empty or failed release spends no approval.
    """
    from synlynk.quota_parks import (
        DEFAULT_GATEWAY,
        DEFAULT_TRACK,
        authorize_park_override,
        consume_park_override_ticket,
        park_override_scope,
        release_park,
    )

    # Resolve once. Omitted flags mean "this harness's default route", never
    # "every route": `release_park` treats None as a wildcard, and a
    # route-scoped approval must not reach it as one.
    route_gateway = gateway or DEFAULT_GATEWAY
    route_track = track or DEFAULT_TRACK
    scope = park_override_scope(harness, route_gateway, route_track)

    conn = _pkg("_get_db")()
    try:
        ticket, reason = authorize_park_override(
            conn,
            harness,
            gateway=route_gateway,
            track=route_track,
            approval_ref=approval_ref,
        )
        if ticket is None:
            print(f"  ✗ {reason}")
            return 2
        try:
            released = release_park(
                conn, harness,
                gateway=route_gateway,          # concrete, same key as `scope`
                track=route_track,              # concrete, same key as `scope`
                kind=kind,
                released_by="operator",
                commit=False,
            )
            if not released:
                conn.rollback()                 # approval stays unspent
            else:
                consume_park_override_ticket(ticket)
                conn.commit()
        except Exception:
            conn.rollback()                     # approval stays unspent
            raise
    finally:
        conn.close()
    if released:
        print(f"  ✓ {scope}: released {released} park(s)  [{reason}]")
        return 0
    print(f"  {scope} is not parked (nothing to release; approval not spent)")
    return 1
```

Three things this shape gets right, each with a test in Step 2:

- **One concrete key for both halves.** `route_gateway` / `route_track` are computed before anything else and handed unchanged to `park_override_scope` *and* to `release_park`. Omitting `--gateway` and `--track` therefore means "the default route", not "every route": a park on a sibling track survives (`test_omitted_gateway_and_track_leave_sibling_parks_intact`). An operator clearing several routes runs `unpark` once per route, as listed by `synlynk quota parks` — with one approval each, which is the point.
- **Atomic.** The release runs with `commit=False` and the approval is spent only after a non-zero `rowcount`, inside the same transaction. A release that matches nothing rolls back and leaves the ticket `resolved`, so the operator can correct the route and try again without re-asking the owner (`test_a_failed_or_empty_release_does_not_spend_the_approval`).
- **`kind` narrows, never widens.** It is an extra `AND`, so passing it can only match fewer rows than the route key already allows.

- [ ] **Step 5: Add the subparsers**

In `synlynk/cli.py`, after the `federated_parser` block (line ~2296), add:

```python
    parks_parser = quota_sub.add_parser(
        "parks",
        help="List routes parked for quota or billing exhaustion, with cause and next eligible time",
    )
    parks_parser.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Emit machine-readable JSON",
    )
    unpark_parser = quota_sub.add_parser(
        "unpark",
        help="Release a quota park you believe is wrong (requires a resolved owner approval)",
    )
    unpark_parser.add_argument(
        "harness", help="Harness name (claude, agy, codex, grok, muse, local)"
    )
    unpark_parser.add_argument(
        "--gateway", default=None, dest="gateway",
        help="Limit to one gateway (default: every gateway for the harness)",
    )
    unpark_parser.add_argument(
        "--track", default=None, dest="track",
        help="Limit to one quota track (default: every track for the harness)",
    )
    unpark_parser.add_argument(
        "--kind", default=None, dest="kind",
        help="Limit to one park kind (burst, window_5h, weekly, monthly, balance, auth, unknown)",
    )
    unpark_parser.add_argument(
        "--approval-ref", default=None, dest="approval_ref",
        help="Resolved owner-approval reference authorising this unpark (gh:#6366)",
    )
```

and in the `elif args.command == "quota":` branch, before the `elif getattr(args, "tpm_view", False):` arm:

```python
        elif action == "parks":
            from synlynk.quota import cmd_quota_parks
            return cmd_quota_parks(json_output=getattr(args, "json_output", False))
        elif action == "unpark":
            from synlynk.quota import cmd_quota_unpark
            return cmd_quota_unpark(
                args.harness,
                gateway=getattr(args, "gateway", None),
                track=getattr(args, "track", None),
                kind=getattr(args, "kind", None),
                approval_ref=getattr(args, "approval_ref", None),
            )
```

If the surrounding dispatcher does not return exit codes from its arms, assign to whatever variable it already uses for a command's exit code instead of returning directly — match the file's existing convention rather than introducing a new one.

- [ ] **Step 6: Add the taxonomy entries**

In `synlynk/taxonomy.py`, immediately after the `quota federated` entry (line ~753), add **three** entries — the two subcommands plus the flag-bearing entry for `--approval-ref`, which Step 2's `test_every_new_flag_is_registered_too` asserts (same precedent as `run --trio` and the `dispatch --override-quota-park` entry added in Task 4):

```python
    {"command": "quota parks", "governs_stage": "sustain", "maturity_tier": 2, "prominence": "secondary",
     "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["which harness is parked", "show quota parks", "why is this harness blocked"], "hook_event": None},
    {"command": "quota unpark", "governs_stage": "sustain", "maturity_tier": 2, "prominence": "secondary",
     "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["unpark a harness", "release a quota park", "clear a wrong quota park"], "hook_event": None},
    {"command": "quota unpark --approval-ref", "governs_stage": "sustain", "maturity_tier": 2,
     "prominence": "secondary", "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["unpark with an owner approval", "clear a quota park with an approval ref",
                         "owner-approved unpark"], "hook_event": None},
```

- [ ] **Step 7: Regenerate the command docs and verify the diff**

Run: `python3 scripts/generate_command_docs.py`

Expected: `docs/reference/commands.md` and the `<!-- commands:start -->` block in `README.md` now list `quota parks`, `quota unpark`, and `quota unpark --approval-ref` — three additions, one per Step 6 entry. Verify with `git diff --stat docs/reference/commands.md README.md` — both files changed — and read `git diff docs/reference/commands.md README.md` to confirm it contains **only** those three additions. `dispatch --override-quota-park` must already be present from Task 4; if it is missing, Task 4's regeneration step was skipped and must be completed before this commit.

No new documentation *files* are added by this slice, so `docs/INDEX.md` needs no regeneration — confirm with `synlynk docs index` leaving the file unchanged (`git diff --stat docs/INDEX.md` empty), so the docs-index freshness check stays green.

- [ ] **Step 8: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_parks_cli.py tests/test_taxonomy.py tests/test_selftest.py`
Expected: all pass. `test_taxonomy.py` and `test_selftest.py` both read `COMMAND_TAXONOMY` and fail if an entry is malformed.

- [ ] **Step 9: Check the README release validator**

Run: `synlynk release --check-docs`
Expected: no unwaived errors. The `commands` check reads every `` `synlynk <cmd>` `` mention in inline or fenced code, so the `synlynk quota parks` hint added to `synlynk jobs` in Task 6 and the `--override-quota-park` and `quota unpark --approval-ref` mentions resolve against the taxonomy entries added in Tasks 4 and 7. If the `test_count` check now fails because the suite grew, update the README's `tests-N collected` badge to the number `pytest -q --collect-only tests/ | tail -1` reports, then re-run.

- [ ] **Step 10: Run the full suite**

Run: `pytest -q`
Expected: no new failures relative to `origin/main`. Capture the baseline count before the first task of this plan and compare; a pre-existing failure on `main` is not this slice's to fix, but must be named in the PR body. If the captured output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep only the exit code and the last 30 lines in the transcript.

- [ ] **Step 11: Commit**

```bash
git add synlynk/quota.py synlynk/cli.py synlynk/taxonomy.py \
        docs/reference/commands.md README.md tests/test_quota_parks_cli.py
git commit -m "feat(quota): add synlynk quota parks and quota unpark

P0 Task 7 of gh:#6400 (spec gh:#6366). Read and clear surfaces for the park
ledger, with taxonomy entries and regenerated command docs. unpark carries
the same owner authority as the dispatch override: a resolved
quota_park_override approval, consumed once.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

## Handover to P1 (no issue filed by this slice)

The P1 phase kickoff on #6400 owns filing its tracking issue. Carry these four items into it verbatim; do not file them from inside this slice:

1. **Show-cause completion.** P0 shipped the cause on `synlynk jobs` and `synlynk status` (plus the new `synlynk quota parks`). Decision 7 also names `synlynk quota`'s own output, `synlynk doctor` and the daily summary, and the `synlynk logs --job` fallback to the main workspace log directory — the last of which is *why* the 2026-12-30 cause was invisible after the worktree was pruned, so it is the highest-value item of the four.
2. **`sentinel.py`'s independent handling.** Its own `_force_exhaust_quota` call site (line ~1262) still zeroes the 5h window on its separate QUOTA_EXHAUSTED detection rather than classifying and parking. Worth routing through `quota_classifier` for consistency.
3. **Durable DAG node state, and a readiness cadence.** `LaunchDAG` is in-memory and `cmd_run_dag` makes one readiness pass per invocation, so P0 derives the `quota_parked:` block from the ledger each pass rather than storing it (plan L1/L2), and a park that expires between invocations has no effect until the command runs again. Two things P1 may want, neither assumed by P0: persisting node state (which would also make `retry_count` meaningful across runs — it resets today for every failure reason, not just parks), and a recurring readiness cadence so a reset takes effect without an operator re-running the command. Both are deliberately outside P0's "classify, back off, show the cause" scope.
4. **Per-route capacity.** P0's only concurrency bound is `_select_and_admit`'s per-invocation, DAG-global `max_parallel` slice (plan L4.3); there is no cap on how many of those launches may target the same `(harness, gateway, track)` route. Several nodes revived onto one route can therefore all be admitted in a single pass, each having independently re-read the ledger and found it clear. P0 is safe without the cap — the first launch that re-parks the route defers every later admission in the same pass, and nothing retries into a refused route — but a route-level cap is the natural next control once P1's pool model exists, and would reduce the window in which a route is probed concurrently. Explicitly not built here, and nothing in P0 assumes it.

---

## Acceptance criterion for the whole slice

#6366's own measure: **the 2026-12-30 failure replays without retries.**

Concretely, after Task 7, this sequence must hold on a scratch workspace:

1. A Grok job ends with `402 Payment Required: ... usage balance exhausted`.
2. `synlynk quota parks` shows `grok native/default [balance] next eligible: no reset until topped up`, with the evidence job id.
3. `synlynk status` lists the same park under `Quota parks:`.
4. `synlynk dispatch grok --task ... --force-harness` does **not** start a job; it queues with `blocked_reason=quota_parked:balance`, and `synlynk jobs --all` prints that reason plus the `synlynk quota parks` pointer under the job.
5. Repeating step 4 twice more still queues and never spawns — one rejection does not buy three attempts, and the park's `rejections:` count is the single shared counter.
6. `synlynk dispatch grok --task ... --override-quota-park <ref>` is **refused** with no resolved owner approval, and an approval ticket is opened. With a resolved approval it starts, and the approval is consumed — a second override needs a second approval.
7. `synlynk quota unpark grok --approval-ref <resolved-approval>` clears it and the next ordinary dispatch runs; without `--approval-ref` it is refused. With `--gateway`/`--track` omitted it clears only the default route — a park listed by `synlynk quota parks` on a sibling track or gateway is still there afterwards. Run against a harness with no active park, it reports "nothing to release" and the approval is still `resolved`, i.e. reusable.
8. A Claude job ending with a monthly spend limit parks for ~30 days, **not** 5 hours.
9. An Agy job rejected on the `claude_proxy` track parks only that route: an Agy dispatch on a Gemini model still runs.
10. **The DAG defers rather than storms, and resumes.** With every failover route parked, `synlynk run --dag --unattended` reports the node deferred and dispatches nothing; running it again — a second invocation, since one run makes one readiness pass — reports the same thing, with no attempt spent. After `synlynk quota unpark` on one of those routes (or after its reset passes), the next invocation of the same command dispatches the node on **that** route, not on the one that was refused. And with only *one* route parked and a sibling route healthy, the **first** `synlynk run --dag --unattended` dispatches the node on the healthy route — it does not report the node deferred and it does not attempt the parked one, including on a workspace where the command has never been run before (the node is rebuilt onto its parked default route each invocation, so a re-point that only happened after a failure would never fire here).
11. **An override does not unblock the DAG.** While a route is parked, `synlynk dispatch <harness> --task ... --override-quota-park <ref>` starts that one job, and `synlynk quota parks` still lists the park afterwards; a DAG node blocked on the same route is still reported deferred by the next `synlynk run --dag --unattended`. Only `quota unpark` or the reset changes that.

This is a manual acceptance walk-through, not an automated test — the automated equivalent (replaying every recorded failure end-to-end through dispatch) is the P2 chaos-fixtures item and is explicitly out of this plan.

## Risks

- **A signature table is a maintenance surface.** Decision 3A names this cost openly. P0 contains it by making an unmatched rejection classify as `unknown` with a one-hour park rather than falling through as healthy: a drifted provider message degrades to a conservative park, not to a retry storm.
- **A wrong park blocks real work.** Mitigated three ways: `synlynk quota parks` makes every park visible with its evidence job, `synlynk status` surfaces it unprompted, and two different owner-approved exits exist — `quota unpark` clears the park, and the dispatch override admits one job without clearing it (L5). Both require a resolved owner approval that is consumed on use, so no agent can self-grant its way past a park and every exercise leaves an auditable ticket (the audit requirement gh:#1992 records for the host-auth fallback). `unpark` consumes its approval only once the release has actually matched a row, so a mistyped route costs nothing and the operator can retry without re-asking the owner.
- **An over-broad unpark would be worse than the park.** `release_park`'s `gateway=None`/`track=None` wildcards exist at the accessor level, so a caller that forwarded an omitted CLI flag straight through would clear sibling tracks and gateways under an approval granted for one route. `cmd_quota_unpark` resolves the route to concrete values once and uses that same key for both the authorisation and the release; `test_omitted_gateway_and_track_leave_sibling_parks_intact` is the regression test. Any future authorised caller of `release_park` must do the same — the wildcard is for internal/automatic releases only.
- **The approval path adds a human round-trip to a blocked dispatch.** That is the intended cost: #6366 Decision 4 and the Invariants policy both put spend-bearing exceptions through the owner. The refusal is immediate and files the ticket itself, so the operator is never left guessing what to approve.
- **Park scope could still be too wide.** oh-my-pi's warning (cited in #6366) is that a provider-wide cooldown blocks healthy sibling accounts. The ledger is keyed on `(harness, gateway, track)` and the route is resolved from the dispatched model (or the job's own `cost_entries` row), so a park binds one account/model track. It is still *coarser* than a per-key scope: a user running two accounts behind one gateway on one track will have both parked together. That is a known P0 limitation and belongs to the P1 pool work.
- **`_log_is_provider_quota_exhausted` now matches more text than before.** It delegates to the classifier, which includes `auth` and `burst` signatures the old three-phrase check did not. Task 3's back-compat test pins the original Agy phrases; before merging, run `grep -rn "_log_is_provider_quota_exhausted" synlynk/ tests/` and check nothing else keys off that boolean expecting the narrow behaviour.
- **Task 5 touches the failover chain.** Excluding parked routes from `_next_failover_harness`'s *second*, relaxed loop means a DAG node can run out of candidates where it previously always returned something. That is the correct behaviour (failing over into a refused provider is the bug), but it turns a previously total function into one that can return `None`, which puts the node into a `blocked` state the DAG has no exit from today. The exit is Step 5's lift direction, called from `get_ready_nodes`: **Steps 4, 5 and 6 must ship in the same commit**, since Step 4 alone converts a retry storm into a permanent block. `tests/test_quota_park_retry_budget.py` must confirm every part — the node blocks with a clear error instead of looping, it becomes dispatchable again with an unchanged retry count once *any* route in its failover set clears, an otherwise-runnable node on a parked route is re-pointed rather than yielded on it, and an admission-time re-park blocks it without spending a retry (there is no separate launch_dag suite).
- **Resolving a route without assigning it is the subtlest failure mode in this task, and it does not look like a bug.** Three of the four seams ask `_next_failover_harness` the same question, and a caller that treats the answer as a yes/no eligibility test rather than as *the route to use* produces a node that is `ready`, unblocked, budget intact and completely stuck: yielded on a refused route, bounced at admission, rebuilt onto the same route next invocation, forever. Nothing about it reads as an error — no exception, no `failed` node, no retry spend — which is why L3 states the assignment rule as an invariant, L7's `harness` column shows it per edge, and `_resolve_quota_routes` is written with no branch that both skips the assignment and yields the node.
- **Capacity and mutual exclusion are easy to conflate, and conflating them produces a vacuous test.** `claim_node` looks like an arbiter but bounds nothing beyond a single node; the only concurrency bound is `_select_and_admit`'s `max_parallel` slice (L4.3). A one-slot test written against `claim_node` by claiming one node twice passes without exercising capacity at all. P0 deliberately adds no per-route cap, so two nodes on the same route can both be admitted in one pass if the slice allows — what protects the second is admission's own ledger read, not any reservation.
- **Admission does not exclusively own the node it is admitting.** The lease can expire and `get_ready_nodes` can reclaim the node mid-flight, after which a later pass re-claims it under a new token. Any admission or deferral performed on the old token would act on a node someone else now owns — the reason the token check gates both outcomes and the deferral is a single guarded transition rather than `release_claim` + `advance_node` (L4.4).
- **The DAG's node state is not durable, and this plan leans on that rather than fixing it.** `LaunchDAG` keeps nodes in memory and `cmd_run_dag` rebuilds them from `stories` each invocation, so the block is *derived from the ledger* on every readiness pass instead of stored (L1). Two consequences worth stating: a node's `retry_count` already resets across invocations today, for every failure reason and not just parks, so "the park preserved the budget" is only observable within one run; and the apply direction now runs on every readiness pass, which makes a node whose route is parked visibly `blocked` even if it never ran. Both are deliberate. Making DAG node state durable is a larger change than P0 and **this slice files no follow-up issue for it** — it is recorded in "Handover to P1" with the rest.
- **The one readiness trigger is only as frequent as its caller.** `synlynk run --dag --unattended` makes one pass and returns; no daemon drives it. A park that expires between invocations therefore has no effect until something runs that command again. P0 accepts that: the ledger holds the truth, every surface shows the park and its next eligible time (Task 6), and the first pass after the reset revives the node. Adding a scheduler is out of scope and is not a hidden prerequisite — nothing in this plan assumes a tick that does not exist.
- **Migration 67 lands while the drift warning already fires** for versions 44 and 52 (`name mismatch` on this workspace's `state.db`). That is pre-existing (see gh:#6365's repair path) and unrelated; do not try to fix it inside this slice, but do confirm migration 67 records as `harness_parks` with no new mismatch.
