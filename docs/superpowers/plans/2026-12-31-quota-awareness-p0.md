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
| P1 | **A per-route concurrency cap**, and the rest of the durable node lifecycle (blocked-node revival, lease-token admission, a recurring readiness trigger) | See R7 for the full list and the rationale. P0 keeps the existing `max_parallel` behaviour exactly as it is and adds no capacity control of its own. Capping concurrent launches on one `(harness, gateway, track)` route is a different, useful control once P1's pool model lands, but it is not needed for "classify, back off, show the cause": nothing selects a refused route and preflight refuses anything that reaches it. Nothing in this plan assumes such a cap exists. |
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
| `synlynk/launch_dag.py` (modify) | **The runner integration file.** Three seams only: the failover chain (`_failover_candidates`, `_next_failover_harness`, `handle_job_outcome`), the one readiness pass (`get_ready_nodes` — one park record per route, then keep / re-point / withhold), and `cmd_run_dag`'s empty-result return, which reports the pass's deferred causes. No node status, lease or capacity mechanics are added. See "Route selection model" below. | 5 |
| `tests/test_quota_park_retry_budget.py` (create) | The only focused tests for the runner integration — `tests/` has no `launch_dag` suite. Covers the Task 5 acceptance matrix (sibling eligible; every route parked defers and reports the cause; next-invocation recovery; a real failure charged once whether or not a route is eligible, and a preflight refusal charged nothing; re-parking after selection; one readiness result and one reset time per pass; forced dispatch respects parks; an override leaves the park intact; an eligible node keeps its own route; a committed park honoured under a held writer reservation, with an open failure surfaced rather than read as eligible) plus the retry-storm shape itself: one rejection does not produce repeated dispatches, nested retries stop, and the attempt counter is shared rather than per layer. | 5 |
| `synlynk/jobs.py`, `synlynk/status.py` (modify) | Render the cause on `synlynk jobs` and `synlynk status`. | 6 |
| `tests/test_quota_show_cause.py` (create) | Both surfaces print kind + next eligible. | 6 |
| `tests/test_quota_parks_cli.py` (create) | `quota parks` / `quota unpark`, the unpark authority gate, and its scoping: omitted `--gateway`/`--track` leave sibling parks intact, and a failed or empty release does not spend the approval. | 7 |

Seven tasks, one commit each, each sized for one dispatched job. Order is load-bearing: 1 → 2 → 3 → 4 → 5 → 6 → 7.

**Before Task 4 and Task 7:** dispatch worktrees are sparse-checked-out and omit `docs/`. Run `git sparse-checkout disable` once in the worktree before either task regenerates command docs, or the regenerated `docs/reference/commands.md` will be written into a tree that does not contain the rest of `docs/` (gh:#6100).

---

## Route selection model (one model; Tasks 4, 5 and 7 refer to it, none restates it)

Parking is a **route-eligibility fact**, not a node lifecycle. Everything below is
stated once, here. The model is deliberately stateless: no DAG node state is
created, blocked, leased or revived by this slice, and nothing in P0 needs a
second invocation to undo something the first one wrote.

### R1. The ledger is the only durable state, and it is re-read every pass

`harness_parks` (Task 2) is the sole durable carrier of a park. `LaunchDAG` is
**in-memory only** despite its "Durable DAG" docstring — `launch_dag.py` contains
no `INSERT`/`UPDATE` against any node table, and `cmd_run_dag` (line 435)
rebuilds every node from the `stories` rows on each invocation, so a status
written onto a `DAGNode` does not survive the process and neither does
`retry_count`.

**P0 therefore writes no park-derived node state at all.** Each invocation asks
the ledger what is eligible *now* and acts on the answer within that pass. The
ledger already expires parks on read (`active_park` returns `None` once
`next_eligible_at` has passed, Task 2), so the next invocation re-evaluates
against a ledger that has already forgotten an expired park. There is no new
table, no scheduler daemon, no timer thread, no lease and no revival edge.

### R2. One pass, one readiness result, shared by reporting and selection

`cmd_run_dag` makes **one** readiness pass and returns. It is not a tick loop and
nothing in the repo calls it on a schedule (`grep -rn 'cmd_run_dag' synlynk/` →
`synlynk/cli.py:3978` only). P0 adds no recurring entry point, so this plan never
claims a "next tick" inside one invocation: the next pass is the next invocation
of `synlynk run --dag --unattended`.

Within a pass, route readiness is **computed exactly once** — one eligibility
predicate built at the top of `get_ready_nodes`, over one ledger read per route —
and the single result it produces is what both selection and reporting consume.
Selection may not re-derive eligibility, and reporting may not re-read the
ledger: a pass that answered "parked" for a route must report that same route as
parked, even if the park expires microseconds later. Consistency within the pass
is the contract; freshness is the next pass's job.

### R3. The current route wins when eligible; failover is only searched when it is not

The failover search is **not** run unconditionally. `_next_failover_harness`
checks the alternate harnesses *first* and returns `current` only as a trailing
fallback, so calling it on every ready node would reroute nodes whose own route
is perfectly eligible — a routing change this slice must not make. Two distinct
decisions, therefore:

1. **Initial readiness.** Ask the ledger about the node's **own** route only.
   Not parked → **keep `node.harness` unchanged** and yield the node. That is
   today's behaviour, unchanged, for every unparked node, and it is what the
   ready-node regression (matrix row 9) pins.
2. **Failover.** Only when the node's own route is parked, or a real failure has
   already called for failover, run the ordered search:

```python
_next_failover_harness(node.harness, node.failed_harnesses, node.required_capabilities, is_parked=...)
```

- Returns a harness → **assign it to `node.harness`**. The node runs on the
  route that is actually eligible, not on the one it was rebuilt onto.
- Returns `None` → no route in the failover set is eligible → the node is **not
  yielded this pass** (readiness) or **not re-dispatched this pass** (failure
  handler), and the pass reports it with an explicit
  `quota_parked: … next eligible <T>` cause derived from the *same cached park
  records* the selection used (R2).

Two refusals that must not be conflated:

- A **preflight refusal** — a launch that never happened because no route could
  carry it — charges nothing. `retry_count` and `failed_harnesses` are untouched
  on that edge, because a refused route was never tried.
- A **completed failed attempt** is a different event and is charged in full
  under R6, whether or not a follow-up route happens to be available.

**Resolving a route without assigning it is the subtle failure mode.** A caller
that treats the helper's answer as a yes/no eligibility test rather than as *the
route to use* yields the node on a refused route; preflight then bounces it and
the next invocation rebuilds it onto the same route. Every call site must either
assign the answer or withhold the node — none may test it and discard it.

### R4. Not yielding is not a state; preflight is the backstop

A node that no eligible route can carry is simply **absent from this pass's
yielded list**. Its status is left exactly as the readiness walk found it; no
`blocked` status is written, so no lift, revival or unblock edge exists or is
needed. Recovery is re-evaluation against the ledger, and it has exactly two
existing carriers, neither of them new state: within a running process, the next
readiness pass on the same `LaunchDAG` (reached by the walk's existing lease
reclaim, `launch_dag.py:217-221`, which is also the only reader of a deferred
node's `failed_harnesses` — see Task 5, "Where the retry history lives"); across
processes, the next invocation rebuilding the node from `stories` with a clean
budget (R1). That is the *entire* recovery mechanism.

Selection is an optimisation that keeps a refused launch from being attempted at
all. The authority is `provider_pool_preflight` (Task 4), which re-reads the
ledger for the exact `(harness, gateway, track)` on **every** call with no cache,
so a dispatch that bypasses the DAG — including `--force-harness` — is still
refused at zero retry cost. A refusal there is not an attempt: it charges no
retry and leaves no failure history.

### R5. Release, expiry and override are three different things

| Mechanism | What it changes | Effect on the next pass |
|---|---|---|
| **Timed expiry** (Task 2) | nothing is written; `active_park` returns `None` once `next_eligible_at` has passed | the route is eligible again and the node is yielded on it |
| **Manual release** — `synlynk quota unpark` (Task 7) | marks the row `released`, scoped to one `(harness, gateway, track)` | identical to expiry from every caller's point of view: `is_route_parked` returns `False` |
| **One-shot dispatch override** — `dispatch --override-quota-park <ref>` (Task 4) | **nothing in the ledger**; admits exactly one dispatch past preflight and consumes one owner approval | **none** — the park stays active and the predicate stays true, so the route is still refused for every other launch |

Expiry and release are *ledger wakeups* and are indistinguishable to every
caller — which is why there is no expiry hook and no unpark callback: both
already surface as `is_route_parked(...) is False` on the next pass. The override
is a separate admission path that leaves the ledger alone.

### R6. Precedence: an exhausted retry budget outranks a quota deferral

Pinned, so the failure handler has one evaluation order:

1. **`retry_count >= max_retries` is checked first.** The node goes `failed`
   (terminal) and the ledger is never read for it. A node with no budget left
   has no attempt to defer.
2. **Otherwise the failure is recorded and charged, once, unconditionally.**
   Append the current harness to `failed_harnesses` and increment `retry_count`
   — exactly as today, and *before* the route is resolved. A job that ran and
   failed is a completed failed attempt; whether a follow-up route happens to be
   eligible is a separate question that must not erase it. This ordering is also
   why the append is safe: `_next_failover_harness` excludes `current` in both
   of its loops regardless, so appending first changes neither loop's ordering.
3. **Then** the route-aware failover set is resolved (R3), over the history
   step 2 just recorded.
   - A harness → assign it, set `ready`, return `True`. Today's behaviour.
   - `None` → the **follow-up** is withheld for this pass: record the
     `quota_parked:` cause on `node.error`, charge **nothing further** (the one
     retry from step 2 stands, and no second increment happens), write **no**
     park-derived status (no `blocked`, no `failed` — R4), and return `False`.
     The next invocation rebuilds the node and re-resolves against the ledger,
     using the failure history from step 2.

A real failure therefore charges **exactly one** retry and keeps its history in
both branches of step 3; the all-parked branch differs only in that no follow-up
is dispatched this pass. The charge-nothing edge is the *preflight refusal*
(R3) — a launch that never happened — not a failure that did.

### R7. Deferred to P1 (not built, not assumed, nothing here depends on them)

The earlier draft of this plan grew a durable node lifecycle around the park.
That lifecycle is removed; these four mechanics belong to a separate P1 story and
**no part of P0 assumes any of them exists**:

| Mechanic | What it was | Why it is not P0 |
|---|---|---|
| **Blocked-node revival** | a `blocked` status written onto a `DAGNode` plus a lift phase in `get_ready_nodes` that revives it when any route clears | P0 writes no park-derived node state (R4), so there is nothing to revive. Recovery is the next invocation re-reading the ledger. |
| **Lease-token admission** | `admit_claimed_node` / `_defer_claimed_node` re-validating the exact route under a current lease token, as one guarded transition | With no deferral written at admission there is no transition to guard. `provider_pool_preflight` is the uncached authority (R4). |
| **Per-route capacity arbitration** | a cap on concurrent launches targeting one `(harness, gateway, track)` route, and a `_select_and_admit` capacity owner to enforce it | P0 does not need a rate limit to stop a retry storm: nothing selects a parked route, and preflight refuses anything that reaches it. A route cap becomes useful once P1's pool model lands. |
| **Recurring readiness trigger** | a daemon or cadence re-running the readiness pass so a reset takes effect without an operator re-running the command | P0's recovery unit is the invocation (R2). Adding a scheduler is strictly larger than "classify, back off, show the cause". |

File these four as one P1 story off #6400 when that phase opens; this slice files
no issue for them.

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

**Read R4 and R5 of "Route selection model" before this task.** Two properties of the override come from there and are not restated below: preflight re-reads the ledger for the exact `(harness, gateway, track)` on **every** call with no caching, so it is the launch authority and no earlier eligibility answer can stand in for it (R4) — which is also what makes `--force-harness` unable to bypass a park; and the override is a **one-shot admission exception that writes nothing to the ledger** (R5) — the park stays active and the predicate stays true, so every other launch on that route is still refused. An operator who wants the route itself to run again uses `synlynk quota unpark` (Task 7), which writes the ledger and is therefore a wakeup.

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

### Task 5: Make route selection park-aware, statelessly, in one pass

A park at preflight only helps the layers that *go through* preflight. #6366's
retry-storm guidance is explicit that one retry budget must be shared across
nested layers; without this task, a rejection parks the route and the loops that
bypass preflight each keep choosing it.

This task is deliberately **stateless and single-pass**. It adds no node status,
no lease, no revival edge, no capacity arbiter and no recurring trigger — see
"Route selection model" (R1-R7) for the one statement of the contract and R7 for
the four mechanics explicitly deferred to P1.

Audit of the four retry/failover entry points:

| Entry point | Goes through `provider_pool_preflight`? | Action |
|---|---|---|
| `synlynk/jobs.py:_retry_internal_timeout_job` (line 1962) | Yes — it calls `dispatch()` | No code change. Add a test that it stops, because this is the nested-retry path the shared budget must visibly cut off. |
| `synlynk/review_fallback.py:_eligible` (line 136) | Yes — it already filters on `provider_pool_preflight(...)["status"] != "exhausted"` | No code change. Add a test that a parked route drops out of the eligible set and `next_attempt` escalates when every candidate is parked. |
| `synlynk/scheduler.py:_compute_schedule_plan` (line ~90) | **No** — it reads `_quota_status_for_agent` directly, bypassing the park check | Change: exclude a candidate whose **own route** is parked from the per-story gate (Step 3). |
| `synlynk/launch_dag.py:_next_failover_harness` / `LaunchDAG.handle_job_outcome` / `LaunchDAG.get_ready_nodes` (lines 90-405) | **No** — no quota awareness at all | Change: never fail over *into* a parked route; when no route in the failover set is eligible, withhold the node from this pass with an explicit cause instead of requeueing the refused route (Steps 4-5). |

Every check asks `is_route_parked(conn, harness, …)` about the candidate's **own
route** — never "does this harness have a park anywhere". The ledger is keyed on
`(harness, gateway, track)` precisely so a refusal on one account/model track
leaves the sibling tracks eligible (Task 2, #6366 Decision 3); a harness-level
exclusion would undo Tasks 3-4 and break acceptance step 9. The scheduler knows
the candidate's `model` and resolves its track from it; `launch_dag` nodes carry
no model, so a candidate's route there is that harness's default track — pass
`model=` through once `DAGNode` carries one.

**Files:**
- Modify: `synlynk/scheduler.py:_compute_schedule_plan` — Step 3
- Modify: **`synlynk/launch_dag.py`** — three seams only:
  - `_failover_candidates` (new pure helper) + `_next_failover_harness` + the three `handle_job_outcome` handlers (route-aware predicate over one cached park record per route; `None` when nothing is eligible; the failure still charged once per R6) — Step 4
  - `LaunchDAG.get_ready_nodes` (one park record per route for the whole pass; keep the current route when eligible, re-point when parked, withhold when nothing is) — Step 5
  - `cmd_run_dag` (the `if not ready_nodes:` empty-result return, lines 475-477, fed by the `get_ready_nodes()` call on line 474) — print the pass's deferred causes from `dag.last_pass_deferred` *before* returning, so the command reports the cause instead of a bare "No ready nodes" — Step 5
- Test: `tests/test_quota_park_retry_budget.py` — the only focused tests for all three seams; `tests/` has no `launch_dag` suite, so do not create a second file.

**Interfaces this task pins** (no other new public surface in `launch_dag.py`):

```python
def _failover_candidates(
    current: str,
    failed_list: List[str],
    required_capabilities: Optional[Set[str]] = None,
) -> List[str]: ...                      # ordered routes the search may return, `current` last

def _next_failover_harness(
    current: str,
    failed_list: List[str],
    required_capabilities: Optional[Set[str]] = None,
    is_parked: Optional[Callable[[str], bool]] = None,
) -> Optional[str]: ...                  # first unparked candidate, or None

def _quota_park_cause(
    current: str,
    candidates: List[str],
    park_for: Callable[[str], Optional[dict]],
) -> str: ...                            # cause text from the cached park records only

class LaunchDAG:
    def _route_park_lookup(self) -> Callable[[str], Optional[dict]]: ...
    last_pass_deferred: List[DAGNode]    # set by get_ready_nodes, read by cmd_run_dag
```

**Read "Route selection model" (R1-R7) before Step 4.** This task implements it;
it does not restate it. In particular: R2 (one readiness result per pass, shared
by selection and reporting), R3 (keep the current route when it is eligible;
search failover only when it is not, and assign what you resolve), R4
(withholding is not a state; preflight is the authority) and R6 (an exhausted
budget outranks a deferral, and a real failure is recorded and charged exactly
once whether or not a follow-up route is eligible).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_quota_park_retry_budget.py`. Fixtures and helpers:

```python
"""One rejection, one park, one shared retry budget (gh:#6366 P0 T5).

Decision 3A: "One shared retry budget per harness across nested layers."

These tests pin the plan's stateless route-selection model (R1-R7): one
readiness result per pass (one ledger read per route, cause included), an
eligible node keeping its own route, a re-pointed node *assigning* the route
it resolves, a withheld node leaving no DAG state behind, recovery by the
next invocation re-reading the ledger, and the two different charges — a
real failure costs exactly one retry whether or not a follow-up route is
eligible, while a launch refused before it happened costs none.

Harness names are the repo's own failover chain; model labels are synthetic
(`model-a` / `route-a`), as in tests/test_quota_park_preflight.py.
"""

import pytest
from datetime import datetime, timedelta, timezone

import synlynk as sl
from synlynk.quota_parks import is_route_parked, park_attempt_count, record_park, release_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


def _park(conn, harness="grok", kind="balance", track=None, next_eligible_at=None):
    record_park(
        conn, harness=harness, kind=kind, reason=f"{kind}:402",
        matched_signature="402", next_eligible_at=next_eligible_at,
        **({"track": track} if track is not None else {}),
        now=NOW,
    )


def _freeze(monkeypatch, when):
    """Move the ledger's clock without touching any park row.

    Expiry is a ledger wakeup (R5): nothing is written, `active_park` just
    stops returning the row once `next_eligible_at` has passed. Patch
    `quota_parks._now` — the single clock Task 2's accessors read.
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
```

Then the cases named in the acceptance matrix at the end of this task, plus the
three carried over unchanged from the earlier draft — the ones that pin the
retry-storm shape itself:

- `test_one_rejection_does_not_trigger_repeated_dispatches` — three
  `dispatch_agent("grok", force_agent=True)` calls against a parked route all
  return `deferred` with a `quota_parked:` reason and `_spawn_with_pty_fallback`
  is never called.
- `test_a_nested_retry_stops_instead_of_re_dispatching` —
  `jobs._retry_internal_timeout_job` returns `False` and queues nothing.
- `test_the_attempt_counter_is_shared_not_per_layer` — three rejections produce
  one active row and `park_attempt_count == 3`.
- `test_the_scheduler_does_not_route_a_story_to_a_parked_harness` and
  `test_a_park_on_one_route_leaves_the_sibling_route_eligible` — Step 3's gate,
  per route rather than per harness.
- `test_a_parked_route_drops_out_of_the_review_fallback_set` — `review_fallback`
  needs no change but must be shown to inherit the behaviour.

**Tests drive the real entry points.** Every selection case goes through
`get_ready_nodes()` (or `cmd_run_dag` where the *reported cause* is the subject);
every launch case goes through `dispatch_agent()` or `_compute_schedule_plan()`.
No test may call a private phase helper to prove a re-point or a withhold, or the
wiring is not under test.

**Mind what `cmd_run_dag` actually does.** It claims nodes and simulates
execution — it does not spawn. A "nothing was spawned" assertion against that
runner alone therefore passes even when selection handed it a parked node, which
is no evidence at all. Split the two assertions: against the runner assert
**zero `claim_node` calls** (and the printed `quota_parked:` cause), and assert
**zero spawns** only where a real preflight runs, i.e. through `dispatch_agent`
with `_spawn_with_pty_fallback` patched (rows 5 and 7).

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python3 -m pytest -q tests/test_quota_park_retry_budget.py
```

Expect failures (not errors) for every case that asserts park awareness, and
passes for the pure-ledger cases that only exercise Task 2.

- [ ] **Step 3: Exclude a candidate whose own route is parked, in the scheduler**

In `synlynk/scheduler.py`'s `_compute_schedule_plan`, ask the ledger about each
candidate's own `(harness, track)` route — the loop already has the candidate's
`model`, which is what resolves the track. Memoize per run so repeated
candidates cost one lookup each, not one per story:

```python
        from synlynk.quota import resolve_harness_track
        from synlynk.quota_parks import is_route_parked

        park_cache: dict = {}
```

then inside the `for agent, score, model in usable:` loop, before the headroom
read:

```python
                route = (agent, resolve_harness_track(agent, model))
                if route not in park_cache:
                    park_cache[route] = is_route_parked(conn, agent, track=route[1])
                if park_cache[route]:
                    continue
```

Do **not** reduce this to a set of parked harness names: the same harness on a
healthy sibling track must stay eligible, which is what Tasks 3-4 and acceptance
step 9 depend on.

When every candidate's route is parked, append
`{"story_id": story_id, "reason": "quota_parked"}` to `blocked` instead of
falling through to a routed plan entry — matching how `no_capability_candidates`
and `retry_cap_exceeded` already report. Distinguish it from the existing
`quota_exhausted` block: a story reaches the headroom gate only if at least one
candidate route was unparked, so set `quota_parked` when `usable` was non-empty
and the park filter emptied it, and leave `quota_exhausted` for the headroom
path.

- [ ] **Step 4: Stop failing over into a parked route**

In `synlynk/launch_dag.py`, first factor the candidate set out of the existing
helper so the search and the cause formatter cannot disagree about *which*
routes were considered. The order is exactly today's two loops — unfailed
capability-allowed candidates, then the relaxed pass, then `current` last — so
this is a pure refactor with no behaviour change:

```python
def _failover_candidates(
    current: str,
    failed_list: List[str],
    required_capabilities: Optional[Set[str]] = None,
) -> List[str]:
    """The ordered routes the failover search may return, `current` last.

    Loop 1 (unfailed) then loop 2 (relaxed) then the `current` fallback —
    the same order `_next_failover_harness` had before this task, with
    duplicates dropped and order preserved. Both loops exclude `current`
    and apply `required_capabilities`; the trailing `current` entry is
    appended **unfiltered**, exactly as today's `return current` was, so
    this refactor changes no answer for any unparked input.
    """
```

Pin it with a parity check rather than trusting the reading: for every
`(current, failed_list, capabilities)` triple the existing routing tests already
exercise, `_next_failover_harness(..., is_parked=None)` must return what today's
implementation returns. `tests/test_agy_dispatch_fix.py` (Step 7) is the
existing coverage of that chain.

Then give the search a route-aware predicate rather than a database handle or a
harness set, and let it report "no eligible route" explicitly instead of handing
back the route that was just refused:

```python
def _next_failover_harness(
    current: str,
    failed_list: List[str],
    required_capabilities: Optional[Set[str]] = None,
    is_parked: Optional[Callable[[str], bool]] = None,
) -> Optional[str]:
    for h in _failover_candidates(current, failed_list, required_capabilities):
        if is_parked and is_parked(h):
            continue
        return h
    return None
```

The parked skip therefore applies in both loops *and* to the trailing `current`
fallback — a candidate whose own route the provider has already refused is not a
valid last resort. `None` is the **no-eligible-route outcome**. A bare
`return current` would mark the node ready on the parked route and spend a DAG
retry on a route the provider has already refused, which is exactly the spend
this task exists to stop. With no park anywhere (`is_parked` absent or always
false) the function returns precisely what it returns today, including `current`
for a chain of one.

**Cache the park record, not a boolean.** Step 5 and the cause text both need
the reset time, and a second `active_park` call for the cause would be a second
ledger read whose answer may have changed — the exact defect round 8 cites.
There is one lookup, returning the record:

```python
    def _route_park_lookup(self) -> Callable[[str], Optional[dict]]:
        """A memoized "the active park *record* for this candidate's route".

        One `active_park` read per route for the lifetime of this lookup —
        i.e. one pass or one outcome (R2); no answer may cross a pass
        boundary. The record carries `kind` and `next_eligible_at`, so
        selection and reporting are both derived from it and a park that
        expires mid-pass cannot change either (R2).

        launch_dag nodes carry no model, so the candidate's route is that
        harness's default track; a park on a sibling track must leave it in
        the chain. Pass `model=` here once DAGNode carries one.

        The ledger is opened **read-only**: readiness is a query, and it may
        not contend for the writer. An open that fails is not an answer, so
        it is never cached as "eligible" — it propagates.
        """
        cache: Dict[str, Optional[dict]] = {}

        def _park_for(harness: str) -> Optional[dict]:
            if harness not in cache:
                from synlynk import _get_db
                from synlynk.quota_parks import active_park

                conn = _get_db(read_only=True)
                try:
                    cache[harness] = active_park(conn, harness)
                finally:
                    conn.close()
            return cache[harness]

        return _park_for
```

The boolean predicate `_next_failover_harness` wants is *derived* from that one
cache, never from a fresh read:

```python
        _park_for = self._route_park_lookup()
        _is_parked = lambda h: _park_for(h) is not None
```

**Which open, exactly, and why there is no `except Exception` around it.**
Round 8's version called the plain `_get_db()`; round 9 is right that this is a
write-capable open. `synlynk/__init__.py:_get_db` (line 530) takes
`read_only: bool = False`, and the two branches of its inner `_connect` are
materially different:

| | `_get_db()` (write-capable: the `else` path of `_connect`, lines 633-696) | `_get_db(read_only=True)` (the `if read_only:` branch of `_connect`, lines 598-632) |
|---|---|---|
| Write reservation | `conn.execute("BEGIN IMMEDIATE")` then `ROLLBACK` at line 664, **before** WAL setup or migrations, so every open contends for the writer | none — opened through SQLite's read-only URI (`mode=ro&immutable=1`, or a consistent in-memory `backup()` snapshot taken through `mode=ro` when a non-empty `-wal` sidecar exists) |
| Directory / file creation | `os.makedirs` + `_check_write_capability` probe | skipped |
| WAL pragmas | `ensure_wal_pragmas` under `_database_bootstrap_lock` | skipped |
| Migrations | `_migrate_db_with_schema_retry` + session-registry init | skipped |
| Unavailable canonical ledger | may fall back to a sandbox ledger when `SYNLYNK_ALLOW_STATE_DB_FALLBACK=1` | never falls back — raises, by the docstring's own "read-only inspection must fail on an unavailable/corrupt canonical ledger" contract |

The edit is therefore exactly `_get_db(read_only=True)`, from `synlynk` (not
`synlynk.db._get_db`, which `cmd_run_dag`'s own `stories` read uses and which has
no read-only mode). A readiness query must not take a write reservation to
answer "is this route parked", and with the read-only open a writer holding
`BEGIN IMMEDIATE` on another connection cannot block or be blocked by it —
matrix row 10 pins that directly.

**No `try`/`except` wraps the open, and that is the fix, not an omission.** The
two failure classes are already distinct and must stay distinct:

- **Table absent** (migration 67 has not run on this ledger): handled *inside*
  `active_park`, which returns `None` via its `_table_exists(conn)` guard before
  it queries. This is not a swallowed error — a ledger with no `harness_parks`
  table provably holds no park, so "eligible" is the true answer. The read-only
  open skipping migrations is consistent with this: a park can only exist on a
  ledger some writer already migrated.
- **Open failure** (ledger missing, `PRAGMA quick_check` failure, corruption,
  permission denial, the canonical-ledger `RuntimeError`): **no answer at all.**
  It must never be rendered as "eligible". The exception propagates out of
  `_park_for`, and so out of `get_ready_nodes` / `handle_job_outcome`, and the
  operator sees the ledger failure instead of a silently all-eligible fleet
  quietly re-dispatching into refused routes. This replaces round 8's
  "an unreadable ledger reports *no park*" note, which round 9 correctly
  identifies as caching `eligible` over a committed park.

`active_park`'s own `except sqlite3.Error: return None` (Task 2) stays as it is
and is **not** duplicated here: that is the degraded-read contract for a query on
an *already-open* connection, a strictly narrower case than having no connection.
The lookup adds no second swallow on top of it.

Add `Callable` to the module's `typing` import if it is not already there.

Add a module-level constant next to `_HARNESS_FAILOVER_CHAIN`, plus one cause
formatter, so the handler, the readiness pass and `cmd_run_dag` cannot drift
apart in how they phrase the cause — and so the reported reset time is the one
the selection actually used:

```python
_QUOTA_PARK_CAUSE_PREFIX = "quota_parked:"


def _quota_park_cause(
    current: str,
    candidates: List[str],
    park_for: Callable[[str], Optional[dict]],
) -> str:
    """Cause text for an all-parked result, from the cached records only.

    `next eligible <T>` is the **earliest** `next_eligible_at` across the
    candidate routes — the first moment any of them could carry the node.
    When no candidate has a timed reset (every park is `auth` or `balance`,
    Task 1) there is nothing to wait for, so the cause says so explicitly
    rather than inventing a time.
    """
    resets = []
    for h in candidates:
        park = park_for(h)
        if park and park.get("next_eligible_at"):
            resets.append(park["next_eligible_at"])
    if resets:
        when = min(resets).isoformat()
        return (
            f"{_QUOTA_PARK_CAUSE_PREFIX} no eligible route for {current}; "
            f"next eligible {when} (or synlynk quota unpark)"
        )
    return (
        f"{_QUOTA_PARK_CAUSE_PREFIX} no eligible route for {current}; "
        f"reset required — run synlynk quota unpark"
    )
```

`park_for` here is the same memoized lookup the selection used, so formatting the
cause performs **zero** additional ledger reads. There is no `_next_eligible_at`
method: that was the second read.

**Evaluation order inside each handler is R6's**, and it is the thing to get
right. `handle_job_outcome` is reached because a job **ran and failed** — a
completed failed attempt, not a refusal — so the accounting for that attempt is
owed whether or not a follow-up route exists. Build one lookup at the top of
`handle_job_outcome` and derive the predicate from it:

```python
        _park_for = self._route_park_lookup()
        _is_parked = lambda h: _park_for(h) is not None
```

then pass `is_parked=_is_parked` to all three `_next_failover_harness` call
sites. At each site:

1. **First**, the existing `retry_count >= max_retries` terminal check,
   unchanged and unconditional — the node goes `failed` and the ledger is never
   read for it.
2. **Then today's accounting, unconditionally**: `failed_harnesses.append(...)`
   and `retry_count += 1`. The attempt happened; record it before anything can
   short-circuit. This also leaves both of the search's loops ordered exactly as
   they are today, because `_failover_candidates` excludes `current` regardless
   of whether it is in `failed_list`.
3. **Then** the `_next_failover_harness` call, over the history step 2 just
   recorded, and either assign + `ready` + `return True`, or take the `None`
   branch below.

Do not reorder 1 and 2 to "check the park first": that variant strands a node
whose budget is already gone. Do not move 2 after 3 either: that is the
round-8 defect — it silently drops a real failure whenever every retry route
happens to be parked, so the attempt is never recorded, the retry is never
charged, and the next invocation re-tries a route that already failed.

**What each of the three callers does with `None`.** All three handlers — the
noop/verification one (line ~351), the circuit-breaker one (line ~374) and the
other-failures one (line ~396) — currently read `next_harness`, assign it to
`node.harness` and mark the node `ready`. Each keeps its step-2 accounting and
then short-circuits in place of the assignment. The snippet below is the
noop/verification site; the other-failures site sits one indent level shallower
(it has no `if is_noop_status(...)` wrapper), and is otherwise identical:

```python
                if node.harness not in node.failed_harnesses:
                    node.failed_harnesses.append(node.harness)   # step 2: the
                node.retry_count += 1                            # attempt that failed
                next_harness = _next_failover_harness(
                    node.harness,
                    node.failed_harnesses,
                    node.required_capabilities,
                    is_parked=_is_parked,
                )
                if next_harness is None:
                    node.error = _quota_park_cause(
                        node.harness,
                        _failover_candidates(
                            node.harness,
                            node.failed_harnesses,
                            node.required_capabilities,
                        ),
                        _park_for,
                    )
                    node.updated_at = time.strftime("%Y-%m-%dT%H:%M:%S")
                    return False
```

Four details the handlers must get right:

- **Charge exactly once, and not again on this edge.** The single
  `retry_count += 1` of step 2 is the whole charge for this failure. The `None`
  branch adds no second increment and no second `failed_harnesses` entry (the
  `not in` guard already makes the append idempotent). The charge-nothing edge
  is the *preflight refusal* (R3/R4) — a launch that never happened — not this
  one.
- **Keep the history and use it.** `failed_harnesses` now carries the harness
  that just failed, so the next readiness pass's search starts from loop 1 with
  that route already excluded, rather than re-offering it. The consumer is named
  exactly in "Where the retry history lives, and who reads it on recovery" below;
  round 8's looser phrase "the next invocation" is wrong for this field and is
  corrected there.
- **Write no status, and leave the lease alone.** Do not call `advance_node`,
  `escalate_node` or any `blocked`/`failed` transition here (R4). The node keeps
  the status it already had — in particular it is **not** set to `ready`, since
  no follow-up route was assigned, and `lease_token`/`lease_expires` are **not**
  cleared the way the failover path clears them. A node whose job just failed is
  `running`; the readiness walk's existing lease reclaim
  (`launch_dag.py:217-221`) promotes it back to `ready` when its lease expires,
  and `cmd_run_dag` rebuilds it from `stories` on the next invocation regardless
  (R1). That is the whole of the recovery path, and it is why no lift phase
  exists.
- **`return False` is correct**: `handle_job_outcome`'s contract is "True if the
  node was failed over for re-dispatch", and this node is not being
  re-dispatched.

The cause text comes from `_quota_park_cause` over the cached records (above), so
the handler reports the same reset time the search just used and performs no
second ledger read.

**Where the retry history lives, and who reads it on recovery.** Round 9's second
finding is correct that round 8 named no consumer; the source read in
`launch_dag.py` is this, and nothing else:

| | Source | Lifetime | Who reads it after a deferral |
|---|---|---|---|
| **Ordinary retry history** — `retry_count`, `failed_harnesses` | the live `DAGNode` dataclass fields (`launch_dag.py:125-127`), mutated in place by step 2 of this handler | **the `LaunchDAG` instance only.** `LaunchDAG.__init__` (line 134) holds just `self.nodes`; there is no `dag_nodes` table in `db_schema.py` or in any migration, and no accessor writes one | the **next readiness pass on that same `LaunchDAG`** — `get_ready_nodes()`, whose Step 5 failover search passes `node.failed_harnesses` straight into `_next_failover_harness`, which excludes them in loop 1 |
| **Park state** | `harness_parks` (Task 2) | durable, pass-local on read (R2) | every pass, re-read — this is the only durable half, and it stays that way |

So the recovery unit for a *deferred* failure is the **next readiness pass of the
running process**, not the next OS invocation. The chain is already in the code
and this task adds no state to it: the handler leaves the node `running` with its
lease intact, the walk's existing reclaim (`launch_dag.py:217-221`) promotes it
back to `ready` once `lease_expires` passes, and that pass's Step 5 resolve finds
`node.harness` still parked, searches failover over the history step 2 just
recorded, and assigns the first eligible route. **That is the existing ordered
failover path** — the same `_failover_candidates` order, with the failed route
excluded by loop 1 and any parked route skipped by `is_parked`. A pending retry
takes no new path of its own.

Across a **process boundary** the history is gone by construction, and that is
the correct answer rather than a gap: `cmd_run_dag` builds a fresh `LaunchDAG()`
(line 466) and `build_from_stories` (line 137) constructs every `DAGNode` with
`retry_count=0`, `failed_harnesses=[]` and a `harness` recomputed by
`resolve_capable_dispatch_harness` (lines 141-152). Nothing durable claims
otherwise, so a new invocation legitimately starts with a clean budget on the
default route — the park ledger is the only thing that carries over, which is
precisely R1. Matrix row 3 is the test of that rebuild path; matrix row 4's
continuation is the test of the in-process pass path, because that is the only
place the history exists to be read. Do **not** add persistence for
`retry_count`/`failed_harnesses` to close this: a durable node lifecycle is R7's
P1 deferral.

- [ ] **Step 5: One readiness result per pass — keep, re-point or withhold**

`get_ready_nodes` is the only place the DAG decides what may run next
(`cmd_run_dag` line 474). Restructure it minimally:

1. **Build the park lookup once**, at the top of the method, before the
   readiness walk: `_park_for = self._route_park_lookup()` and
   `_is_parked = lambda h: _park_for(h) is not None`. One `active_park` read per
   route, for the whole pass (R2).
2. **Leave the readiness walk exactly as it is** — `deps_done`, `pending` →
   `ready`, and the existing reclaim of a `running` node whose lease has expired
   (`launch_dag.py:217-221`) are untouched. P0 adds nothing to the walk.
3. **Resolve routes over the walk's own output**, i.e. over the candidate list
   it produced, not over `self.nodes`. The node's **own** route is asked about
   first, and an eligible one is kept (R3) — the failover search runs only when
   the node's own route is parked:

```python
            if _park_for(node.harness) is None:
                ready.append(node)         # R3: current route eligible, routing unchanged
                continue
            route = _next_failover_harness(
                node.harness,
                node.failed_harnesses,
                node.required_capabilities,
                is_parked=_is_parked,
            )
            if route is None:
                node.error = _quota_park_cause(
                    node.harness,
                    _failover_candidates(
                        node.harness,
                        node.failed_harnesses,
                        node.required_capabilities,
                    ),
                    _park_for,
                )
                deferred.append(node)      # reported, not yielded
                continue
            node.harness = route           # R3: assign, never merely consult
            ready.append(node)
```

**Do not call `_next_failover_harness` unconditionally here.** It checks the
alternate harnesses before falling back to `current`, so an unconditional call
would move an eligible node off its own route whenever any sibling is also
eligible — a routing change outside this slice's scope. The `_park_for(...) is
None` guard is what keeps normal routing byte-identical, and matrix row 9 pins
it. Neither branch charges a retry or touches `failed_harnesses`: nothing here
is a completed attempt (R3).

Why the resolve runs *after* the walk and not before it: readiness is not a
property of the status field alone — the walk promotes `pending` nodes whose
dependencies have just completed and reclaims lease-expired `running` nodes. A
resolve that ran first would judge the wrong set in both directions. There is no
"before the walk" phase at all in P0, because there is no `blocked` state to
lift (R4).

`deferred` is exposed as `self.last_pass_deferred` (initialised to `[]` in
`__init__`, reassigned at the top of every pass) so the return type of
`get_ready_nodes` is unchanged and `cmd_run_dag` can report the cause **from the
same result** rather than re-reading the ledger (R2). Selection and reporting
consume one answer; a park that expires midway through a pass changes nothing
until the next pass.

4. **Report the cause in `cmd_run_dag`.** Its empty-result return
   (`launch_dag.py:475-477`) currently prints "No ready nodes to execute in
   milestone DAG." and returns, which hides a fully parked fleet behind a
   message indistinguishable from "nothing to do". Print the deferred causes
   before returning, and in the non-empty case too, so a partially parked pass
   is also legible:

```python
    ready_nodes = dag.get_ready_nodes()
    for node in dag.last_pass_deferred:
        print(f"  {_YELLOW}⏸{_RESET} {node.node_id} deferred — {node.error}")
    if not ready_nodes:
        print("  No ready nodes to execute in milestone DAG.")
        return
```

This is the only edit to `cmd_run_dag`: no second ledger read, no reordering of
the build/report/claim sequence, and no change to the `dag_view or not
unattended` early return above it. `_YELLOW` is already defined at
`launch_dag.py:26`; add no new colour constant.

Nothing else in `launch_dag.py` changes. No `admit_claimed_node`, no
`_defer_claimed_node`, no `_select_and_admit`, no lease-token validation, no
per-route capacity (R7). `claim_node` and `advance_node` keep their current
contracts untouched.

- [ ] **Step 6: Run the tests to verify they pass**

```bash
python3 -m pytest -q tests/test_quota_park_retry_budget.py
```

- [ ] **Step 7: Run the retry/routing suites**

```bash
python3 -m pytest -q tests/test_quota_park_preflight.py tests/test_quota_park_on_rejection.py \
  tests/test_scheduler.py tests/test_review_fallback.py tests/test_agy_dispatch_fix.py
```

If the captured output exceeds 4000 characters, write it to
`.synlynk/logs/` and keep the exit code plus the last 30 lines.

- [ ] **Step 8: Commit**

```bash
git add synlynk/scheduler.py synlynk/launch_dag.py tests/test_quota_park_retry_budget.py
git commit -m "feat(quota): make route selection park-aware in one stateless pass (gh:#6366)"
```

#### Task 5 acceptance matrix

This is the fixed matrix the single review of this task is judged against. Each
row is one named test driving a real entry point. A reviewer may raise a finding
only where an owner decision in #6366 or #6400 is broken.

| # | Case | Named test | Expected outcome |
|---|---|---|---|
| 1 | Sibling eligible | `test_a_parked_route_fails_over_to_an_eligible_sibling` | `get_ready_nodes()` yields the node with `node.harness` **assigned** to the eligible sibling; the parked route is not in `failed_harnesses`; `retry_count == 0`. |
| 2 | All parked, zero launches, cause reported by the command | `test_every_route_parked_defers_the_node_and_reports_the_cause` | Driving `cmd_run_dag(unattended=True)` with every route parked: `get_ready_nodes()` yields no node, the node appears in `dag.last_pass_deferred`, and the command's output carries `quota_parked:` with the **earliest** `next_eligible_at` across the candidate routes (and `reset required` when no candidate has a timed reset). `claim_node` is never called — asserted directly, since this runner only claims and simulates, so a "nothing spawned" assertion here would pass even on a parked selection. `retry_count == 0`, `failed_harnesses == []`, status unchanged (no `blocked`, no `failed`). |
| 3 | Next-invocation recovery | `test_the_next_invocation_runs_the_node_once_the_park_expires` | After `_freeze` past `next_eligible_at` (or a `release_park`), a **second** `get_ready_nodes()` on a DAG rebuilt from `stories` yields the node on the now-eligible route, with the retry budget still intact. Nothing was written to make this happen. "Intact" here means **rebuilt to zero, not preserved**: `build_from_stories` constructs a fresh `DAGNode` (`retry_count == 0`, `failed_harnesses == []`, harness from `resolve_capable_dispatch_harness`), because no retry history crosses a process boundary — see "Where the retry history lives". Assert that explicitly, so this row cannot be read as evidence of persistence. The in-process pass path is row 4's continuation, not this row. |
| 4 | A real failure is charged once, sibling eligible or not | `test_a_real_failure_charges_one_retry_whether_or_not_a_route_is_eligible` | The **same** genuine failure through `handle_job_outcome` is driven twice: once with an immediately eligible sibling, once with every route parked. Both charge exactly **one** retry and both append the tried harness to `failed_harnesses` — identical accounting and identical history, asserted before the pass ends. They differ only in the follow-up: eligible → route assigned, status `ready`, returns `True`; all parked → `quota_parked:` cause on `node.error`, status unchanged, returns `False`, and no second increment. Swapping a failure for a refusal on the fixture does **not** satisfy this row: the all-parked branch must be driven by a real failure. **Continuation — the deferred retry must reach the same route as the immediate one** (round-9 finding 2): the all-parked branch is then driven on to its next readiness pass *on the same `LaunchDAG`*, which is where the history it just recorded is read (see "Where the retry history lives"). `release_park` the sibling only, leave the node's own route parked, expire the lease (`node.lease_expires = time.time() - 1`) so the walk's existing reclaim at `launch_dag.py:217-221` promotes it to `ready`, then call `get_ready_nodes()`. Assert all three against the immediate-retry case: `retry_count == 1` (the readiness pass charges nothing, so the single step-2 charge still stands), `failed_harnesses == [<the failed harness>]` (unchanged — no second append), and `node.harness ==` **the same sibling the immediate case assigned**, since both resolve through the same `_failover_candidates` order with the failed route excluded by loop 1. A deferred retry that landed on a different route, charged twice, or lost its history fails this row. |
| 4b | A preflight refusal charges nothing | `test_a_preflight_refusal_charges_no_retry_and_appends_nothing` | A launch refused before it happened (`get_ready_nodes()` withholding, and `dispatch_agent` refusing at preflight) leaves `retry_count == 0` and `failed_harnesses == []`. This is the charge-nothing edge; row 4 is not. |
| 5 | Re-parking after selection | `test_a_route_reparked_after_selection_is_refused_at_preflight_without_spending_a_retry` | A park recorded *after* `get_ready_nodes()` yielded the node is still honoured: `dispatch_agent(...)` returns `deferred` with a `quota_parked:` reason, nothing spawns, and `retry_count` is unchanged. Preflight, not selection, is the authority (R4). |
| 6 | One readiness result across in-pass expiry | `test_one_readiness_result_and_one_reset_time_survive_in_pass_expiry` | With the ledger clock advanced past `next_eligible_at` *during* the pass (via `_freeze` after the first lookup), selection and the cause `cmd_run_dag` prints agree: the route stays parked for the whole pass and the reported time is the **original** `next_eligible_at`, not "reset required" and not a re-read. Pinned by counting `active_park` calls — **exactly one per route** for the pass — so a cause formatter that re-read the ledger fails this row. The route becomes eligible only on the next invocation. |
| 7 | Forced dispatch respects parks | `test_force_harness_does_not_bypass_a_park` | `dispatch_agent(..., force_agent=True)` on a parked route returns `deferred` with a `quota_parked:` reason and spawns nothing. `--force-harness` overrides capability routing, never a park. |
| 8 | Override leaves the park intact | `test_an_approved_override_runs_one_job_and_leaves_the_park_active` | With a resolved owner approval, `--override-quota-park <ref>` admits exactly one dispatch and consumes the approval; afterwards `is_route_parked(...)` is still `True`, a second dispatch is refused, and `synlynk quota parks` still lists the park (R5). |
| 9 | Ready node keeps its own route | `test_an_eligible_node_keeps_its_current_route_when_a_sibling_is_also_eligible` | With **no** park on the node's own route and a sibling route also eligible, `get_ready_nodes()` yields the node on `node.harness` **unchanged** — the failover search must not reroute an already-eligible node. `failed_harnesses == []`, `retry_count == 0`, `last_pass_deferred == []`. Also asserted with a non-empty `failed_harnesses` (a prior failure) to show the current route is still kept when it is eligible. |
| 10 | A committed park is honoured under a held writer, and an open failure is never "eligible" | `test_a_committed_park_is_honoured_while_a_writer_holds_the_ledger` | `record_park` + `commit` on the node's own route, then a **second** connection to the same ledger holds a write reservation open (`conn2.isolation_level = None; conn2.execute("BEGIN IMMEDIATE")`, rolled back in a `finally`). With that reservation held, `get_ready_nodes()` still withholds the node: it is in `dag.last_pass_deferred`, its `error` carries `quota_parked:` with the park's **own** `next_eligible_at`, and the pass neither blocks nor raises — because `_route_park_lookup` opens via `_get_db(read_only=True)` and takes no reservation of its own. A write-capable open would contend here, and round 8's `except Exception` would then have cached "eligible" over this committed park, which is the defect this row exists to catch. Paired with `test_an_unreadable_ledger_surfaces_instead_of_reporting_every_route_eligible`: with the open itself made to fail (e.g. `monkeypatch` `synlynk._get_db` to raise), `get_ready_nodes()` **raises** rather than returning every node as ready — no answer is not "eligible". |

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

They are not, however, the same *effect*, and Step 4 must keep them apart (R5): `unpark` writes to the ledger and is therefore a **ledger wakeup** — the next readiness pass simply finds the route eligible — while `dispatch --override-quota-park` writes nothing and only admits one dispatch. That difference is why `unpark` needs the two-phase approval API (authorise, mutate, then consume) while the dispatch override can authorise-and-consume in one call: only `unpark` has a mutation that can match nothing.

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
3. **The durable node lifecycle, as one story.** P0 is stateless by decision (R1-R4, R7): it writes no park-derived node state and recovers by the next invocation re-reading the ledger. The four mechanics removed from the P0 draft belong together in one P1 story — blocked-node revival (a durable `blocked` status plus a lift phase on the readiness pass), lease-token admission (exact-route revalidation under a current lease, as one guarded transition), per-route capacity arbitration, and a recurring readiness trigger so a reset takes effect without an operator re-running the command. Persisting node state would also make `retry_count` meaningful across runs — it resets today for every failure reason, not just parks. None of this is assumed by P0.
4. **Park management beyond `unpark`, and reset canaries.** P0 ships `quota parks` and `quota unpark` only; richer park-management commands are P1, and dispatching a canary probe at reset is P2 (#6400's own phasing).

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
10. **The DAG defers rather than storms, and resumes on the next invocation.** With every failover route parked, `synlynk run --dag --unattended` dispatches nothing and reports the node with an explicit `quota_parked:` cause and its next eligible time; running it again — a second invocation, since one run makes one readiness pass — reports the same thing, with no attempt spent and no node left in a `blocked` state in between. After `synlynk quota unpark` on one of those routes (or after its reset passes), the next invocation dispatches the node on **that** route, not on the one that was refused — nothing had to be written to make that happen. And with only *one* route parked and a sibling route healthy, the **first** `synlynk run --dag --unattended` dispatches the node on the healthy route, including on a workspace where the command has never been run before (the node is rebuilt onto its parked default route each invocation, so a re-point that only happened after a failure would never fire here).
11. **An override does not change the park.** While a route is parked, `synlynk dispatch <harness> --task ... --override-quota-park <ref>` starts that one job, and `synlynk quota parks` still lists the park afterwards; the next `synlynk run --dag --unattended` still reports a node on the same route as quota-parked. Only `quota unpark` or the reset changes that.

This is a manual acceptance walk-through, not an automated test — the automated equivalent (replaying every recorded failure end-to-end through dispatch) is the P2 chaos-fixtures item and is explicitly out of this plan.

## Risks

- **A signature table is a maintenance surface.** Decision 3A names this cost openly. P0 contains it by making an unmatched rejection classify as `unknown` with a one-hour park rather than falling through as healthy: a drifted provider message degrades to a conservative park, not to a retry storm.
- **A wrong park blocks real work.** Mitigated three ways: `synlynk quota parks` makes every park visible with its evidence job, `synlynk status` surfaces it unprompted, and two different owner-approved exits exist — `quota unpark` clears the park, and the dispatch override admits one job without clearing it (R5). Both require a resolved owner approval that is consumed on use, so no agent can self-grant its way past a park and every exercise leaves an auditable ticket (the audit requirement gh:#1992 records for the host-auth fallback). `unpark` consumes its approval only once the release has actually matched a row, so a mistyped route costs nothing and the operator can retry without re-asking the owner.
- **An over-broad unpark would be worse than the park.** `release_park`'s `gateway=None`/`track=None` wildcards exist at the accessor level, so a caller that forwarded an omitted CLI flag straight through would clear sibling tracks and gateways under an approval granted for one route. `cmd_quota_unpark` resolves the route to concrete values once and uses that same key for both the authorisation and the release; `test_omitted_gateway_and_track_leave_sibling_parks_intact` is the regression test. Any future authorised caller of `release_park` must do the same — the wildcard is for internal/automatic releases only.
- **The approval path adds a human round-trip to a blocked dispatch.** That is the intended cost: #6366 Decision 4 and the Invariants policy both put spend-bearing exceptions through the owner. The refusal is immediate and files the ticket itself, so the operator is never left guessing what to approve.
- **Park scope could still be too wide.** oh-my-pi's warning (cited in #6366) is that a provider-wide cooldown blocks healthy sibling accounts. The ledger is keyed on `(harness, gateway, track)` and the route is resolved from the dispatched model (or the job's own `cost_entries` row), so a park binds one account/model track. It is still *coarser* than a per-key scope: a user running two accounts behind one gateway on one track will have both parked together. That is a known P0 limitation and belongs to the P1 pool work.
- **`_log_is_provider_quota_exhausted` now matches more text than before.** It delegates to the classifier, which includes `auth` and `burst` signatures the old three-phrase check did not. Task 3's back-compat test pins the original Agy phrases; before merging, run `grep -rn "_log_is_provider_quota_exhausted" synlynk/ tests/` and check nothing else keys off that boolean expecting the narrow behaviour.
- **Task 5 touches the failover chain.** Excluding parked routes from `_next_failover_harness`'s *second*, relaxed loop means a DAG node can run out of candidates where it previously always returned something. That is the correct behaviour (failing over into a refused provider is the bug), but it turns a previously total function into one that can return `None`. P0 handles `None` by **withholding the follow-up with an explicit cause and writing no park-derived state** (R4) — in the failure handler the retry for the attempt that actually failed is still charged first (R6), so no real failure is lost on that edge. There is no block to exit from and no lift phase to add: **Steps 4 and 5 must ship in the same commit**, since Step 4 alone would leave the failure handler reporting a cause the readiness pass does not yet honour, and Step 5's `cmd_run_dag` edit is what makes that cause visible at all. `tests/test_quota_park_retry_budget.py` must confirm every row of the Task 5 acceptance matrix (there is no separate launch_dag suite).
- **Resolving a route without assigning it is the subtlest failure mode in this task, and it does not look like a bug.** Both seams run the same ordered search once the node's own route is parked (readiness keeps an eligible own route untouched, R3), and a caller that treats the search's answer as a yes/no eligibility test rather than as *the route to use* produces a node that is `ready`, budget intact and completely stuck: yielded on a refused route, bounced by preflight, rebuilt onto the same route next invocation, forever. Nothing about it reads as an error — no exception, no `failed` node, no retry spend — which is why R3 states the assignment rule as an invariant and the matrix's row 1 asserts the *assigned* harness rather than merely that the node was yielded.
- **The DAG's node state is not durable, and this plan leans on that rather than fixing it.** `LaunchDAG` keeps nodes in memory and `cmd_run_dag` rebuilds them from `stories` each invocation (R1), which is exactly why P0 can be stateless: the next invocation re-derives everything from the ledger. One consequence worth stating: a node's `retry_count` already resets across invocations today, for every failure reason and not just parks, so "the park preserved the budget" is only observable within one run. Making DAG node state durable is a larger change than P0 and **this slice files no follow-up issue for it** — it is recorded in "Handover to P1" with the rest (R7).
- **The readiness pass is only as frequent as its caller.** `synlynk run --dag --unattended` makes one pass and returns; no daemon drives it. A park that expires between invocations therefore has no effect until something runs that command again. P0 accepts that: the ledger holds the truth, every surface shows the park and its next eligible time (Task 6), and the first pass after the reset runs the node. A recurring trigger is deferred to P1 (R7) and is not a hidden prerequisite — nothing in this plan assumes a tick that does not exist.
- **Migration 67 lands while the drift warning already fires** for versions 44 and 52 (`name mismatch` on this workspace's `state.db`). That is pre-existing (see gh:#6365's repair path) and unrelated; do not try to fix it inside this slice, but do confirm migration 67 records as `harness_parks` with no new mismatch.
