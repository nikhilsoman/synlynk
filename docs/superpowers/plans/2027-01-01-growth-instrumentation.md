---
status: approved
---

# Growth Instrumentation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build synlynk's reusable, opt-in growth instrumentation layer (`synlynk/growth/`), starting with a fail-closed event schema, consent gate, allow-list PII filter, local sink, and Google Analytics 4 adapter + synthetic pilot verification, followed by OpenTelemetry operational telemetry, read-only ad-platform pulls feeding goals-with-metrics, and a gated milestone specification for A/B experimentation.

**Architecture:** One typed, versioned event pipeline in `synlynk/growth/` sits in front of all analytics providers (`send(event)`, `allowed(event)`, `health()`). Every event passes through default-deny consent enforcement, strict per-event allow-list field projection, deterministic event-ID generation, and per-workspace/per-adapter kill switches before any external adapter can run, with a local sink, dry-run payload inspector, payload-free audit log, bounded retry queue, erasure hooks, and day-1 delivery/lag/rejection counters. OpenTelemetry carries operational telemetry linked by `trace_id`/`session_id`, read-only ad-platform clients update goal metric fields with cost/query caps and currency/time-zone/attribution reconciliation, and A/B experimentation remains isolated in a deferred follow-on milestone behind baseline measurement quality and traffic gates.

**Tech Stack:** Python 3.10+ stdlib only (`sqlite3`, `dataclasses`, `hashlib`, `hmac`, `json`, `urllib.request`, `urllib.parse`, `datetime`, `re`) so core CLI users pay zero dependency cost (`pyproject.toml` `dependencies = []`), `pytest` (offline-testable via injected transports and `tmp_path` SQLite DBs), `synlynk/migrations/runner.py`, `synlynk/config_schema.py`, `synlynk/taxonomy.py`, and `scripts/generate_command_docs.py`.

**Spec:** Approved design in GitHub issue `#6473` (owner ticks A/A/A: Build order A, Module A, Pilot A; "Decisions recorded" 2027-01-01 comment and decide-panel comment) implementing the first slice of GitHub issue `#6472` (Approach A: goals-with-metrics first, read-only connectors, no outbound user actions). Decision record: [project-docs/decisions/2027-01-01-growth-instrumentation-plan-issue-6473-p.md](../../../project-docs/decisions/2027-01-01-growth-instrumentation-plan-issue-6473-p.md) (`dec-894f7e67`).

---

## Global Constraints

- **Build order (Decision 1 = A):** (1) Schema + consent/PII gate + provider layer + local sink + day-1 counters, (2) Google Analytics 4 adapter behind opt-in flag + synthetic pilot, (3) OpenTelemetry operational telemetry, (4) Goals-with-metrics + read-only ad-platform pulls, (5) A/B experimentation deferred to a separate follow-on milestone.
- **Module & config placement (Decision 2 = A):** Reusable `synlynk/growth/` package with per-workspace opt-in configuration in `.synlynk/config.json` (default disabled/off). Zero new third-party runtime dependencies in `pyproject.toml`.
- **Pilot workspace (Decision 3 = A):** Newest idea-stage workspace first, using synthetic events and a dedicated GA4 test property, before any owner-approved narrow live pilot.
- **Default-deny consent at pipeline boundary:** Missing, expired, unknown, or revoked consent drops external export at the pipeline boundary (never inside adapters); queued events recheck consent right before retry/delivery.
- **Allow-list field projection (not regex-only redaction):** Unknown fields and free-text payloads fail closed; URLs strip scheme/host/query/fragment and external path fields require approved static/parameterized route templates (never arbitrary user paths such as `/users/alice-smith`); external campaign fields require controlled campaign identifiers (enum sources/mediums and registered `cmp_...` campaign IDs, never arbitrary slugs); pseudonymous/hashed IDs use per-workspace salts and are treated as identifying (gated on consent); logs and audit rows never store rejected values or raw payloads.
- **Kill switches & auditability:** Per-workspace and per-adapter kill switches immediately halt export; `dry-run` shows exact outbound payloads; every decision is written to a payload-free audit ledger; retention TTL and GDPR/CCPA erasure hooks purge queued and local records.
- **Day-1 operational counters:** Emit `delivery_failures`, `rejected_events`, `consent_drops`, and `queue_lag_seconds` from the pipeline foundation onward using approved attributes only (zero event payloads).
- **Read-only ad pulls & human gates:** Ad clients validate read-only scopes, enforce query-window and daily cost/request caps, and reconcile currency, time zones, and attribution windows before updating goal metrics. Campaign creation, budget edits, audience uploads, user contact, and payments remain strictly out of scope behind per-action human approval.
- **Public repository hygiene:** Never embed customer identifiers, internal hosts, live keys/tokens, or personal details in code, fixtures, docs, or tests; use synthetic placeholders (`ws-pilot-1`, `G-TEST000001`, `acct-ads-test-1`, `https://analytics.example.invalid/mp/collect`).
- **Offline testability:** Every task must pass offline via `pytest -q` using `tmp_path` databases and injected HTTP transports; no test may touch real `state.db` or the public network.
- **Migration numbering note:** Latest migration in `synlynk/migrations/runner.py` at plan authoring is `M0068`; Tasks 2 and 7 use `M0069` and `M0070` (confirm next free integer on `main` before committing implementation).

---

## Panel Conditions & Mandatory Gates

Every condition from the `#6473` decide-panel comment, owner "Decisions recorded" comment, and `dec-894f7e67` synthesis maps to an enforceable gate:

| Gate | Trigger Point | Mandatory Conditions Verified | Blocking Rule |
|---|---|---|---|
| **Gate 1: Phase 0 Fail-Closed Core** | After Task 3, before Task 4 (GA4) | Default-deny consent at pipeline boundary; queued retry consent recheck; direct adapter call refused; allow-list field projection + free-text rejection; approved route-template & controlled campaign-identifier enforcement (unapproved path/slug identifier rejection test passes); URL/log PII leak tests pass; deterministic `event_id`; bounded retry + dead-letter; retention + erasure hooks; per-workspace & per-adapter kill switches; payload-free audit log; dry-run mode; day-1 counters (`delivery_failures`, `rejected_events`, `consent_drops`, `queue_lag_seconds`). | Do not merge or enable any external adapter until Gate 1 tests pass and are cross-harness reviewed. |
| **Gate 2: Synthetic Pilot Readiness** | After Task 5 (Synthetic Pilot Verification), before OpenTelemetry (Task 6), ad pulls (Task 7), and any live workspace pilot | **Stage 2A (Offline CI mock checks):** synthetic acquisition-to-activation funnel in `ws-pilot-1` with injected mock GA4 transport meets explicit thresholds: deduplication rate `100%`, `p95` delivery lag `<= 5.0s`, unexpected rejection rate `0%` on valid synthetic events, `100%` drop on unconsented/revoked/erased/kill-switched events, unapproved path/slug identifiers rejected, zero PII in URLs/logs/payloads, and outbound campaign attribution continuity verified. **Stage 2B (Dedicated test-property run):** `dry-run` inspection + synthetic-only run against `G-TEST000001` verifies delivery (HTTP `200`/`204`, `/debug/mp/collect` zero validation messages, zero `delivery_failures`/DLQ rows, GA4 DebugView/Realtime receipt `<= 5.0s`) and attribution (shared salted `client_id` + `session_id` and controlled `utm_source`/`utm_medium`/`utm_campaign` from `acquisition_attributed` to `activation_completed`), plus kill-switch/revocation halt before requesting owner approval for a narrow live pilot. | Tasks 6 and 7 require both stages to pass. Live collection remains off by default (`growth.enabled=false`) until both Stage 2A mock checks and Stage 2B `G-TEST000001` test-property verification pass and workspace owner approves a narrow live pilot. |
| **Gate 3: Telemetry & Read-Only Ad Caps** | After Tasks 6 & 7 | OTel attribute allow-list CI check blocks PII in spans/metrics/logs; ad-pull clients reject write OAuth scopes; query-window and daily cost/request caps fail closed; currency, time zone, and attribution-window reconciliation verified against fixtures; goal metric fields updated only from reconciled read-only snapshots. | No ad-write client, campaign mutation, or audience upload code is permitted. |
| **Gate 4: Experimentation Precondition** | Follow-on milestone (Task 8 gate check) | Baseline funnel integrity and sufficient traffic verified; separate `synlynk/experiments/` package; pre-registered hypothesis, primary metric, counter-metrics (`churn`, `complaints`), minimum sample size, stopping rule, and owner approval for any user-facing/paid/PII action. | A/B experimentation stays non-implemented in this slice; Task 8 enforces the readiness gate check only. |

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `synlynk/growth/__init__.py` (create) | Package exports for pipeline entrypoints and public exceptions (`GrowthConfigError`, `SchemaValidationError`, `PipelineBypassError`). | 1 |
| `synlynk/growth/schema.py` (create) | Versioned `GrowthEvent` dataclass, `ALLOWED_EVENTS` allow-list registry, strict field projection, `APPROVED_ROUTE_TEMPLATES` + `normalize_route_template`, controlled campaign identifier checks, free-text & unapproved-path/slug rejection, salted pseudonymous hashing, deterministic `event_id`. | 1 |
| `tests/test_growth_schema.py` (create) | Offline unit tests for schema versioning, allow-list projection, unknown-field drop, free-text & path/slug identifier rejection, route-template normalization, salted hashing, deterministic IDs. | 1 |
| `synlynk/migrations/m0069_growth_instrumentation.py` (create) | Migration 69: `growth_consent_state`, `growth_event_queue`, `growth_dead_letters`, `growth_audit_log`, `growth_erasure_log`, `growth_metrics_snapshots`. | 2 |
| `synlynk/migrations/runner.py` (modify) | Import and register `M0069` (and `M0070` in Task 7) in `MIGRATIONS` and atomic transaction set. | 2, 7 |
| `synlynk/db_schema.py` (modify) | Add fresh-DB DDL for growth tables (Task 2) and goal metric columns + `growth_ad_metrics` (Task 7). | 2, 7 |
| `synlynk/config_schema.py` (modify) | Add opt-in `growth` block validation to `WORKSPACE_SCHEMA` (default disabled, kill switches, allowed providers, secret env-var names only). | 2 |
| `synlynk/growth/consent.py` (create) | Default-deny consent store (`is_consented`, `set_consent`, `revoke_consent`), per-workspace/adapter kill switches, GDPR/CCPA `erase_subject`, retention TTL purge. | 2 |
| `tests/test_growth_consent.py` (create) | Offline tests for migration 69, default-deny consent, revocation purging queued events, erasure lock, retention TTL, kill switches, config validation. | 2 |
| `synlynk/growth/providers.py` (create) | `AnalyticsProvider` protocol (`send`, `allowed`, `health`), pipeline-only capability token preventing direct adapter calls, `LocalSinkProvider`, selective per-event routing. | 3 |
| `synlynk/growth/pipeline.py` (create) | `GrowthPipeline` orchestrator: consent gate -> schema projection -> kill switch -> routing -> dry-run or delivery -> payload-free audit -> bounded retry/DLQ + day-1 counters. | 3 |
| `tests/test_growth_pipeline.py` (create) | Gate 1 suite: direct-call guard, path/slug identifier rejection, consent recheck on retry, dry-run payload output, payload-free audit verification, bounded retry/DLQ, day-1 counters, kill switches. | 3 |
| `synlynk/growth/adapters/__init__.py` (create) | Adapter registry package marker. | 4 |
| `synlynk/growth/adapters/ga4.py` (create) | GA4 Measurement Protocol adapter behind opt-in flag + `G-` property format check, injectable HTTP transport, URL/header/payload PII guard. | 4 |
| `synlynk/growth/cli.py` (create) | CLI handlers: `synlynk growth dry-run`, `synlynk growth status`, `synlynk growth erase`, `synlynk growth pilot-check` (Task 5), `synlynk growth pull-ads` (Task 7). | 4, 5, 7 |
| `synlynk/cli.py` (modify) | Add `"growth"` to `_TOP_LEVEL_COMMANDS` and register `growth` subparsers/dispatch; add `pilot-check` (Task 5); extend `goal create`/`update`/`list` with metric args (Task 7). | 4, 5, 7 |
| `synlynk/taxonomy.py` (modify) | Register `growth` subcommands (`dry-run`, `status`, `erase`, `pilot-check`, `pull-ads`) and `goal` metric flags for `scripts/generate_command_docs.py`. | 4, 5, 7 |
| `docs/reference/commands.md`, `README.md` (modify) | Regenerated via `python3 scripts/generate_command_docs.py` (never hand-edited). | 4, 5, 7 |
| `tests/test_growth_ga4.py` (create) | Offline GA4 adapter + CLI tests using mock HTTP transport, verifying URL/log PII safety, test-property enforcement, and taxonomy/doc sync. | 4 |
| `synlynk/growth/pilot.py` (create) | Synthetic acquisition-to-activation pilot runner, Gate 2 mock + test-property threshold evaluator, attribution/delivery verifier. | 5 |
| `tests/test_growth_pilot.py` (create) | Gate 2 offline synthetic pilot funnel, deduplication/lag/rejection/consent/kill-switch thresholds, outbound attribution continuity, and `pilot-check` CLI/debug-endpoint tests. | 5 |
| `synlynk/growth/telemetry.py` (create) | Operational metrics/spans collector (`record_metric`, `start_span`) enforcing `OTEL_ALLOWED_ATTRIBUTES` and linking via `trace_id`/`session_id`. | 6 |
| `synlynk/growth/adapters/otel.py` (create) | Zero-dep OTLP/JSON HTTP/file exporter with sampling, rate limiting, and injectable transport. | 6 |
| `tests/test_growth_otel.py` (create) | Offline tests for OTel attribute allow-list, sampling/rate limits, trace/session linkage, and zero PII in spans/metrics/logs. | 6 |
| `synlynk/migrations/m0070_goals_metrics_and_ad_pulls.py` (create) | Migration 70: add `metric_name`, `metric_target`, `metric_current`, `metric_unit`, `review_date`, `loop_owner` to `goals`; create `growth_ad_metrics`. | 7 |
| `synlynk/db.py` (modify) | Extend `cmd_goal_create`, `cmd_goal_update`, `cmd_goal_list` to support metric fields, review date validation, and loop owner. | 7 |
| `synlynk/growth/pulls/__init__.py`, `base.py`, `ads.py` (create) | Read-only `AdPullClient` protocol, scope check (reject write scopes), query/cost caps, currency/timezone/attribution reconciliation, Google Ads & Meta Ads read-only pullers. | 7 |
| `tests/test_growth_ad_pulls.py` (create) | Gate 3 tests: read-only scope refusal, window/cost caps, currency/TZ/attribution reconciliation, idempotent metric storage, goal updates, zero mutation methods. | 7 |
| `synlynk/growth/experiments_gate.py` (create) | Gate 4 A/B experimentation readiness evaluator + `FUTURE_TOOLS_CATALOG` (#6473 Item 3). | 8 |
| `synlynk/daemon_tick.py` (modify) | Optional, opt-in bounded growth retry flush & scheduled read-only ad pull step gated by `growth.daemon_sync.enabled` and cost cap. | 8 |
| `tests/test_growth_experiment_gate.py` (create) | Daemon tick opt-in + cost cap refusal and Gate 4 experiment readiness check tests. | 8 |

---

### Task 1: Event Schema, Allow-list Field Projection & Deterministic Event IDs

**Files:**
- Create: `synlynk/growth/__init__.py`
- Create: `synlynk/growth/schema.py`
- Test: `tests/test_growth_schema.py`

**Interfaces:**
- Consumes: Python 3.10+ stdlib only (`dataclasses`, `hashlib`, `hmac`, `re`, `urllib.parse`, `datetime`).
- Produces:
  - `SCHEMA_VERSION = "1.0"`
  - `ALLOWED_EVENTS: dict[str, EventSpec]` (defines allowed fields, types, max lengths, allowed enum values, and default provider allow-lists per event name)
  - `class SchemaValidationError(ValueError)`
  - `@dataclass(frozen=True) class GrowthEvent` with fields `event_id: str`, `schema_version: str`, `workspace_id: str`, `event_name: str`, `occurred_at: str`, `subject_hash: str | None`, `session_id: str | None`, `trace_id: str | None`, `properties: dict[str, str | int | float | bool]`
  - `hash_subject_id(workspace_id: str, raw_subject_id: str, *, salt: str) -> str`
  - `APPROVED_ROUTE_TEMPLATES` and `normalize_route_template(path: str) -> str`
  - `sanitize_url_path(raw_url: str) -> str`
  - `project_event(*, workspace_id: str, event_name: str, properties: dict, schema_version: str = SCHEMA_VERSION, raw_subject_id: str | None = None, salt: str = "", occurred_at: str | None = None, session_id: str | None = None, trace_id: str | None = None, dedupe_key: str = "") -> tuple[GrowthEvent, dict[str, int]]` (returns projected event plus drop counters `{"dropped_unknown_fields": int, "rejected_free_text": int}`, raising `SchemaValidationError` on unknown `event_name`, unknown `schema_version`, or disallowed free-text / PII-like values).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_schema.py`:

```python
import pytest

from synlynk.growth.schema import (
    SCHEMA_VERSION,
    SchemaValidationError,
    hash_subject_id,
    project_event,
    sanitize_url_path,
)


def test_allowlist_projection_drops_unknown_fields_and_computes_deterministic_id():
    event_a, counts_a = project_event(
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-synthetic-42",
        salt="unit-test-salt-1",
        occurred_at="2027-01-01T12:00:00Z",
        dedupe_key="step-1",
        properties={
            "funnel_step": "first_dispatch",
            "duration_ms": 1250,
            "email": "should-never-pass@example.invalid",
            "unexpected_extra": "drop-me",
        },
    )
    event_b, _ = project_event(
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-synthetic-42",
        salt="unit-test-salt-1",
        occurred_at="2027-01-01T12:00:00Z",
        dedupe_key="step-1",
        properties={"funnel_step": "first_dispatch", "duration_ms": 1250},
    )
    assert event_a.schema_version == SCHEMA_VERSION
    assert event_a.properties == {"funnel_step": "first_dispatch", "duration_ms": 1250}
    assert counts_a["dropped_unknown_fields"] == 2
    assert event_a.event_id == event_b.event_id
    assert event_a.subject_hash is not None
    assert "user-synthetic-42" not in event_a.subject_hash


def test_rejects_unknown_schema_version_and_unknown_event():
    with pytest.raises(SchemaValidationError, match="schema_version"):
        project_event(
            workspace_id="ws-pilot-1",
            event_name="page_viewed",
            schema_version="99.0",
            properties={"page_slug": "/docs"},
        )
    with pytest.raises(SchemaValidationError, match="event_name"):
        project_event(
            workspace_id="ws-pilot-1",
            event_name="unregistered_custom_event",
            properties={},
        )


def test_rejects_free_text_and_strips_url_queries():
    assert sanitize_url_path("https://example.invalid/quickstart?email=a@b.com&utm_source=ads") == "/quickstart"
    with pytest.raises(SchemaValidationError, match="free-text"):
        project_event(
            workspace_id="ws-pilot-1",
            event_name="page_viewed",
            properties={"page_slug": "Hello, please contact me at user@example.invalid about my account!"},
        )


def test_rejects_identifier_shaped_paths_before_projection():
    path = "/users/synthetic-42"
    with pytest.raises(SchemaValidationError):
        sanitize_url_path(path)
    for event, field in (("page_viewed", "page_slug"),
                         ("acquisition_attributed", "landing_slug")):
        with pytest.raises(SchemaValidationError):
            project_event(workspace_id="ws-pilot-1", event_name=event,
                          properties={field: path})


def test_projects_only_canonical_approved_routes():
    event, _ = project_event(workspace_id="ws-pilot-1", event_name="page_viewed",
                             properties={"page_slug": "/docs/quickstart"})
    assert event.properties == {"page_slug": "/docs/{topic}"}


def test_rejects_unregistered_campaign_values_before_projection():
    for event in ("page_viewed", "acquisition_attributed"):
        for field, value in (("utm_source", "synthetic-42"),
                             ("utm_medium", "synthetic-42"),
                             ("utm_campaign", "cmp_synthetic_42")):
            with pytest.raises(SchemaValidationError):
                project_event(workspace_id="ws-pilot-1", event_name=event,
                              properties={field: value})


def test_salted_hash_requires_nonempty_salt_and_isolates_workspaces():
    with pytest.raises(SchemaValidationError, match="salt"):
        hash_subject_id("ws-pilot-1", "subj-1", salt="")
    h1 = hash_subject_id("ws-pilot-1", "subj-1", salt="salt-a")
    h2 = hash_subject_id("ws-pilot-2", "subj-1", salt="salt-a")
    assert h1 != h2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_schema.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth'`.

- [ ] **Step 3: Write minimal implementation**

Create `synlynk/growth/__init__.py` and `synlynk/growth/schema.py` with:
1. `SCHEMA_VERSION = "1.0"`.
2. `FieldRule` and `EventSpec` dataclasses specifying exact allowed keys, value types (`str`, `int`, `float`, `bool`), enum sets, registered values, approved route templates, or strict internal slug regexes (`^[a-z0-9_./-]{1,64}$`), and numeric bounds. Any `str` value matching spaces, `@`, `://`, query strings, or failing the field's pattern raises `SchemaValidationError("free-text or identifying string rejected")` so arbitrary prose/PII cannot sneak into properties.
3. Initial `ALLOWED_EVENTS`:
   - `page_viewed`: `page_slug` (canonical approved route), plus controlled campaign fields. Default providers: `("local", "ga4")`.
   - `acquisition_attributed`: `landing_slug` (canonical approved route), plus controlled campaign fields. Default providers: `("local", "ga4")`.
   - `activation_completed`: `funnel_step` (`{"install", "init", "scan", "first_dispatch", "pr_merged"}`), `duration_ms` (`int >= 0`). Default providers: `("local", "ga4")`.
   - `retention_active`: `active_window` (`{"d1", "d7", "d30"}`), `action_kind` (`{"cli", "daemon", "review"}`). Default providers: `("local", "ga4")`.
   - `internal_funnel_sensitive`: `stage` (slug), `count` (`int >= 0`). Default providers: `("local",)` (demonstrates selective routing keeping internal-only events off third-party adapters).
4. Define `APPROVED_ROUTE_TEMPLATES` with exact static routes (including `/docs` and `/quickstart`) and explicit parameterized routes (for example, `/docs/{topic}`). `normalize_route_template` full-matches only approved route shapes, rejects ambiguous or malformed paths (including encoded separators and dot segments), and returns the registered template literal without any captured segment. Reject unmatched paths with a payload-free `SchemaValidationError`. `sanitize_url_path` uses `urllib.parse.urlsplit` to discard scheme, host, query, and fragment, then calls the same normalizer. Apply route normalization to both path fields before creating a projected event.
   - Define controlled `utm_source` and `utm_medium` enums (include `ads` and `cpc` for the synthetic funnel) and an explicit `utm_campaign` registry (include `cmp_pilot` for synthetic fixtures). Require exact membership before projection. A `cmp_` prefix or regex match alone grants no membership. Reject unknown values with a payload-free error before queueing, dry-run output, or provider export.
5. `hash_subject_id`: HMAC-SHA256 using `f"{workspace_id}:{salt}".encode("utf-8")` as key and `raw_subject_id.encode("utf-8")` as message, returning a 32-hex-char prefixed digest `"sub_" + digest[:32]`. Requires non-empty `salt`.
6. `project_event`: validates `schema_version == SCHEMA_VERSION` and `event_name in ALLOWED_EVENTS`; iterates keys in sorted order, dropping unknown keys (incrementing `dropped_unknown_fields`, never storing their names/values), validating every allowed key against its `FieldRule`, and computing deterministic `event_id = "gev_" + sha256(... )[:24]` over `(schema_version, workspace_id, event_name, occurred_at, subject_hash or "", dedupe_key, canonical_properties_json)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_schema.py`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```bash
git add synlynk/growth/__init__.py synlynk/growth/schema.py tests/test_growth_schema.py
git commit -m "feat(growth): add versioned event schema and allow-list field projection"
```

**Acceptance Criteria:**
- Unknown fields are silently dropped with count-only telemetry; no rejected field names or values are returned or logged.
- Unknown `schema_version`, unknown `event_name`, empty hash salt, and free-text/email strings fail closed with `SchemaValidationError`.
- Route and campaign rejection tests run offline. Approved paths project to canonical template literals and only registered campaign values reach the providers.
- `event_id` is deterministic across identical inputs and `hash_subject_id` isolates workspaces.

---

### Task 2: Default-Deny Consent Gate, Kill Switches, Retention & Erasure Hooks

**Files:**
- Create: `synlynk/migrations/m0069_growth_instrumentation.py`
- Modify: `synlynk/migrations/runner.py` (import `M0069`, append to `MIGRATIONS` and atomic transaction version set)
- Modify: `synlynk/db_schema.py` (add `GROWTH_INSTRUMENTATION_SCHEMA` and invoke in schema init)
- Modify: `synlynk/config_schema.py` (add `growth` opt-in block to `WORKSPACE_SCHEMA["fields"]`)
- Create: `synlynk/growth/consent.py`
- Test: `tests/test_growth_consent.py`

**Interfaces:**
- Consumes: `synlynk.migrations.Migration`, `synlynk.config_schema.validate`, `synlynk.wal_ledger.write_transaction`
- Produces:
  - SQLite tables (Migration 69): `growth_consent_state`, `growth_event_queue`, `growth_dead_letters`, `growth_audit_log`, `growth_erasure_log`, `growth_metrics_snapshots`
  - `check_consent(conn, workspace_id: str, subject_hash: str, scope: str = "analytics", *, now: str | None = None) -> tuple[bool, str]` (returns `(allowed, reason_code)`; default-deny when missing, expired, revoked, or erased)
  - `set_consent(conn, workspace_id: str, subject_hash: str, scope: str, *, granted: bool, expires_at: str | None = None) -> None`
  - `revoke_consent(conn, workspace_id: str, subject_hash: str, scope: str = "analytics") -> int` (marks revoked AND deletes pending `growth_event_queue` rows for that subject, returning deleted count)
  - `erase_subject(conn, workspace_id: str, subject_hash: str) -> dict[str, int]` (records erasure in `growth_erasure_log`, deletes from `growth_event_queue`, `growth_dead_letters`, and `growth_consent_state`, leaving only payload-free erasure tombstone)
  - `purge_expired_records(conn, *, now: str, queue_ttl_days: int = 7, audit_ttl_days: int = 30) -> dict[str, int]`
  - `is_kill_switch_active(config: dict, conn: sqlite3.Connection, workspace_id: str, provider: str) -> tuple[bool, str]`
  - `WORKSPACE_SCHEMA` updated with optional `growth` dict validation (`enabled: bool`, `kill_switch: bool`, `pilot_mode: bool`, `salt_env: str`, `providers: dict`, `routing: dict`, `retention: dict`).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_consent.py`:

```python
import sqlite3
from synlynk.config_schema import WORKSPACE_SCHEMA, validate
from synlynk.growth.consent import (
    check_consent,
    erase_subject,
    is_kill_switch_active,
    purge_expired_records,
    revoke_consent,
    set_consent,
)
from synlynk.migrations.runner import run_pending_migrations


def _fresh_db(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)
    return conn


def test_default_deny_expiry_and_revocation_purges_queue(tmp_path):
    conn = _fresh_db(tmp_path)
    allowed, reason = check_consent(conn, "ws-pilot-1", "sub_abc", "analytics", now="2027-01-01T12:00:00Z")
    assert (allowed, reason) == (False, "consent_missing")

    set_consent(conn, "ws-pilot-1", "sub_abc", "analytics", granted=True, expires_at="2027-01-01T13:00:00Z")
    assert check_consent(conn, "ws-pilot-1", "sub_abc", "analytics", now="2027-01-01T12:30:00Z") == (True, "granted")
    assert check_consent(conn, "ws-pilot-1", "sub_abc", "analytics", now="2027-01-01T13:00:01Z") == (False, "consent_expired")

    conn.execute(
        """INSERT INTO growth_event_queue
           (event_id, workspace_id, provider, subject_hash, payload_json, next_attempt_at, created_at)
           VALUES ('gev_1', 'ws-pilot-1', 'ga4', 'sub_abc', '{}', '2027-01-01T12:31:00Z', '2027-01-01T12:30:00Z')"""
    )
    conn.commit()
    purged = revoke_consent(conn, "ws-pilot-1", "sub_abc", "analytics")
    assert purged == 1
    assert check_consent(conn, "ws-pilot-1", "sub_abc", "analytics", now="2027-01-01T12:35:00Z") == (False, "consent_revoked")
    assert conn.execute("SELECT COUNT(*) FROM growth_event_queue").fetchone()[0] == 0


def test_erasure_blocks_future_consent_and_clears_dlq(tmp_path):
    conn = _fresh_db(tmp_path)
    set_consent(conn, "ws-pilot-1", "sub_xyz", "analytics", granted=True)
    conn.execute(
        """INSERT INTO growth_dead_letters
           (event_id, workspace_id, provider, subject_hash, reason_code, failed_at)
           VALUES ('gev_2', 'ws-pilot-1', 'ga4', 'sub_xyz', 'http_503', '2027-01-01T12:00:00Z')"""
    )
    conn.commit()

    summary = erase_subject(conn, "ws-pilot-1", "sub_xyz")
    assert summary["dead_letters_deleted"] == 1
    assert check_consent(conn, "ws-pilot-1", "sub_xyz", "analytics", now="2027-01-01T12:05:00Z") == (False, "subject_erased")


def test_kill_switches_and_retention_ttl(tmp_path):
    conn = _fresh_db(tmp_path)
    cfg = {"growth": {"enabled": True, "kill_switch": False, "providers": {"ga4": {"enabled": True, "kill_switch": True}}}}
    assert is_kill_switch_active(cfg, conn, "ws-pilot-1", "ga4") == (True, "adapter_kill_switch")
    assert is_kill_switch_active(cfg, conn, "ws-pilot-1", "local") == (False, "ok")

    conn.execute(
        """INSERT INTO growth_audit_log
           (event_id, workspace_id, event_name, provider, decision, reason_code, created_at)
           VALUES ('gev_old', 'ws-pilot-1', 'page_viewed', 'local', 'sent', 'ok', '2026-11-01T00:00:00Z')"""
    )
    conn.commit()
    purged = purge_expired_records(conn, now="2027-01-01T00:00:00Z", audit_ttl_days=30)
    assert purged["audit_deleted"] == 1


def test_workspace_config_schema_validates_growth_block():
    errs = validate(
        {
            "schema_version": 1,
            "growth": {
                "enabled": False,
                "kill_switch": False,
                "pilot_mode": True,
                "salt_env": "GROWTH_HASH_SALT",
                "queue_ttl_days": 7,
            },
        },
        WORKSPACE_SCHEMA,
    )
    assert errs == []
    bad_errs = validate({"schema_version": 1, "growth": {"enabled": "yes"}}, WORKSPACE_SCHEMA)
    assert any("growth.enabled" in e for e in bad_errs)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_consent.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.consent'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/migrations/m0069_growth_instrumentation.py` defining:
   - `growth_consent_state(workspace_id, subject_hash, scope, status, expires_at, updated_at, PRIMARY KEY (workspace_id, subject_hash, scope))`
   - `growth_erasure_log(workspace_id, subject_hash, erased_at, PRIMARY KEY (workspace_id, subject_hash))`
   - `growth_event_queue(event_id, workspace_id, provider, subject_hash, payload_json, attempt_count, max_attempts, next_attempt_at, created_at, PRIMARY KEY (event_id, provider))`
   - `growth_dead_letters(event_id, workspace_id, provider, subject_hash, reason_code, failed_at, PRIMARY KEY (event_id, provider))` (notice: no raw payload stored in DLQ!)
   - `growth_audit_log(id PK, event_id, workspace_id, event_name, provider, decision, reason_code, created_at)` (no payload column!)
   - `growth_metrics_snapshots(id PK, workspace_id, metric_name, provider, value_num, labels_json, recorded_at)`
   - `growth_kill_switches(scope_key PK, active INTEGER, reason, updated_at)`
2. Register `M0069` in `synlynk/migrations/runner.py` (in `MIGRATIONS` and the atomic transaction set) and mirror DDL in `synlynk/db_schema.py`.
3. Implement `synlynk/growth/consent.py` with:
   - `check_consent` verifying `growth_erasure_log` first (`subject_erased`), then `growth_consent_state` (`consent_missing`, `consent_revoked`, `consent_expired`, `granted`).
   - `revoke_consent` updating state to `revoked` and deleting queued rows for `(workspace_id, subject_hash)`.
   - `erase_subject` inserting into `growth_erasure_log` and deleting rows across `growth_event_queue`, `growth_dead_letters`, `growth_consent_state`.
   - `purge_expired_records` deleting rows older than `queue_ttl_days` / `audit_ttl_days` using ISO-8601 UTC comparisons.
   - `is_kill_switch_active` checking config (`growth.enabled` false -> `workspace_disabled`, `growth.kill_switch` true -> `workspace_kill_switch`, `providers[provider].kill_switch` true -> `adapter_kill_switch`) and `growth_kill_switches` DB overrides.
4. Update `synlynk/config_schema.py` `WORKSPACE_SCHEMA["fields"]` with `"growth"` validation dict (`enabled`, `kill_switch`, `pilot_mode`, `salt_env`, `queue_ttl_days`, `audit_ttl_days`, `providers`, `routing`, `daemon_sync`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_consent.py tests/test_doctor_config_schema.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/migrations/m0069_growth_instrumentation.py synlynk/migrations/runner.py synlynk/db_schema.py synlynk/config_schema.py synlynk/growth/consent.py tests/test_growth_consent.py
git commit -m "feat(growth): add default-deny consent ledger, kill switches, and erasure hooks"
```

**Acceptance Criteria:**
- Migration 69 applies cleanly on fresh and existing SQLite DBs and is idempotent.
- Missing, expired, revoked, or erased consent fails closed; revocation and erasure purge queued events.
- Per-workspace and per-adapter kill switches resolve deterministically from config and DB overrides.

---

### Task 3: Provider-Neutral Pipeline, Selective Routing, Local Sink, Dry-Run & Day-1 Counters (Gate 1)

**Files:**
- Create: `synlynk/growth/providers.py`
- Create: `synlynk/growth/pipeline.py`
- Test: `tests/test_growth_pipeline.py`

**Interfaces:**
- Consumes: `synlynk.growth.schema.*`, `synlynk.growth.consent.*`
- Produces:
  - `class PipelineBypassError(RuntimeError)`
  - `class AnalyticsProvider(Protocol)`: `name: str`, `def allowed(self, event: GrowthEvent) -> bool`, `def send(self, event: GrowthEvent, *, auth_token: _PipelineAuthToken) -> ProviderResult`, `def health(self) -> dict[str, Any]`
  - `class LocalSinkProvider`: in-memory / local SQLite-safe sink implementing `AnalyticsProvider`; refuses direct `send()` calls without pipeline token (`PipelineBypassError`)
  - `class GrowthPipeline`:
    - `emit(conn, *, workspace_id: str, event_name: str, properties: dict, raw_subject_id: str | None = None, salt: str = "", occurred_at: str | None = None, session_id: str | None = None, trace_id: str | None = None, dedupe_key: str = "", dry_run: bool = False) -> EmitReport`
    - `flush_queue(conn, *, now: str | None = None, limit: int = 50) -> dict[str, int]` (rechecks consent + kill switch before every retry; moves exhausted attempts to `growth_dead_letters`)
    - `metrics_summary(conn, workspace_id: str) -> dict[str, float | int]` (returns `delivery_failures`, `rejected_events`, `consent_drops`, `queue_lag_seconds`).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_pipeline.py`:

```python
import sqlite3
import pytest

from synlynk.growth.consent import revoke_consent, set_consent
from synlynk.growth.pipeline import GrowthPipeline
from synlynk.growth.providers import LocalSinkProvider, PipelineBypassError, ProviderResult
from synlynk.growth.schema import project_event
from synlynk.migrations.runner import run_pending_migrations


class _FlakyProvider:
    name = "ga4"

    def __init__(self, fail_times: int = 1):
        self.fail_times = fail_times
        self.sent = []

    def allowed(self, event):
        return event.event_name != "internal_funnel_sensitive"

    def send(self, event, *, auth_token):
        if getattr(auth_token, "_is_growth_pipeline_token", False) is not True:
            raise PipelineBypassError("direct adapter call forbidden")
        if self.fail_times > 0:
            self.fail_times -= 1
            return ProviderResult(ok=False, reason_code="http_503", retryable=True)
        self.sent.append(event.event_id)
        return ProviderResult(ok=True, reason_code="ok", retryable=False)

    def health(self):
        return {"ok": True}


def _setup_db(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)
    return conn


def test_direct_adapter_call_blocked_and_dry_run_renders_outbound_without_sending(tmp_path):
    sink = LocalSinkProvider()
    evt, _ = project_event(
        workspace_id="ws-pilot-1",
        event_name="page_viewed",
        properties={"page_slug": "/docs"},
    )
    with pytest.raises(PipelineBypassError):
        sink.send(evt, auth_token=object())

    conn = _setup_db(tmp_path)
    set_consent(conn, "ws-pilot-1", evt.subject_hash or "anon", "analytics", granted=True)
    cfg = {"growth": {"enabled": True, "routing": {"page_viewed": ["local"]}}}
    pipe = GrowthPipeline(config=cfg, providers={"local": sink})
    report = pipe.emit(
        conn,
        workspace_id="ws-pilot-1",
        event_name="page_viewed",
        properties={"page_slug": "/docs"},
        dry_run=True,
    )
    assert len(sink.events) == 0
    assert report.dry_run_payloads[0]["provider"] == "local"
    audit = conn.execute("SELECT decision FROM growth_audit_log").fetchone()[0]
    assert audit == "dry_run"


def test_queued_retry_rechecks_revoked_consent_and_records_day1_counters(tmp_path):
    conn = _setup_db(tmp_path)
    flaky = _FlakyProvider(fail_times=2)
    cfg = {
        "growth": {
            "enabled": True,
            "routing": {"activation_completed": ["local", "ga4"]},
            "max_retry_attempts": 2,
        }
    }
    sink = LocalSinkProvider()
    pipe = GrowthPipeline(config=cfg, providers={"local": sink, "ga4": flaky})
    # Compute subject_hash via emit with consent granted first
    evt, _ = project_event(
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-1",
        salt="salt-1",
        occurred_at="2027-01-01T10:00:00Z",
        properties={"funnel_step": "init", "duration_ms": 100},
    )
    set_consent(conn, "ws-pilot-1", evt.subject_hash, "analytics", granted=True)

    rep = pipe.emit(
        conn,
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-1",
        salt="salt-1",
        occurred_at="2027-01-01T10:00:00Z",
        properties={"funnel_step": "init", "duration_ms": 100},
    )
    assert rep.queued_providers == ["ga4"]
    assert pipe.metrics_summary(conn, "ws-pilot-1")["delivery_failures"] >= 1

    # Revoke consent before retry runs -> retry must drop, not send to flaky ga4
    revoke_consent(conn, "ws-pilot-1", evt.subject_hash, "analytics")
    flush = pipe.flush_queue(conn, now="2027-01-01T10:05:00Z")
    assert flush["dropped_consent"] == 1
    assert flaky.sent == []


def test_selective_routing_never_sends_internal_event_to_external_provider(tmp_path):
    conn = _setup_db(tmp_path)
    sink = LocalSinkProvider()
    ga = _FlakyProvider(fail_times=0)
    cfg = {"growth": {"enabled": True, "routing": {"internal_funnel_sensitive": ["local", "ga4"]}}}
    pipe = GrowthPipeline(config=cfg, providers={"local": sink, "ga4": ga})
    rep = pipe.emit(
        conn,
        workspace_id="ws-pilot-1",
        event_name="internal_funnel_sensitive",
        properties={"stage": "queue", "count": 3},
    )
    assert rep.sent_providers == ["local"]
    assert ga.sent == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_pipeline.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.providers'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/growth/providers.py` defining:
   - `_PipelineAuthToken` (internal sentinel class; `require_pipeline_token(auth_token)` raises `PipelineBypassError` if missing/invalid).
   - `ProviderResult(ok: bool, reason_code: str, retryable: bool, payload_preview: dict | None = None)`.
   - `AnalyticsProvider` protocol (`name`, `allowed(event)`, `send(event, *, auth_token)`, `health()`).
   - `LocalSinkProvider` implementing `AnalyticsProvider` with `require_pipeline_token` enforcement.
2. Create `synlynk/growth/pipeline.py` implementing `GrowthPipeline`:
   - Evaluates `project_event()` first; on `SchemaValidationError`, increments `rejected_events` in `growth_metrics_snapshots`, writes payload-free `growth_audit_log` (`decision='rejected'`), and returns `EmitReport` without raising unless strict mode is requested.
   - Checks consent at pipeline boundary: if `subject_hash` is present (or workspace requires explicit anonymous opt-in), calls `check_consent(conn, workspace_id, subject_hash or "__anonymous__", "analytics")`; on deny, increments `consent_drops`, records payload-free audit `decision='dropped'`, and exits before routing.
   - Computes target providers as intersection of `ALLOWED_EVENTS[event_name].default_providers`, workspace `growth.routing.get(event_name)` allow-list, and `provider.allowed(event)`.
   - Checks `is_kill_switch_active(config, conn, workspace_id, provider_name)` before `dry_run` or `send`.
   - If `dry_run=True`, collects exact serialized outbound payload in `dry_run_payloads` and writes audit `decision='dry_run'`.
   - On `send()` failure with `retryable=True`, enqueues in `growth_event_queue` and records `delivery_failures` + `queue_lag_seconds` in `growth_metrics_snapshots`; on `flush_queue()`, rechecks consent, erasure, and kill switches before calling `provider.send()`, moving rows reaching `max_retry_attempts` to `growth_dead_letters`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_pipeline.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/growth/providers.py synlynk/growth/pipeline.py tests/test_growth_pipeline.py
git commit -m "feat(growth): add provider-neutral pipeline, selective routing, dry-run, and day-1 metrics"
```

**Acceptance Criteria (Gate 1 — Phase 0 Gate):**
- Direct adapter calls outside `GrowthPipeline` raise `PipelineBypassError`.
- Revoked or missing consent drops events at boundary and during retry queue flush.
- Audit log and metrics snapshots contain zero raw event payloads or rejected field values.
- Selective routing prevents `internal_funnel_sensitive` from reaching `ga4` even if misconfigured in workspace routing.

---

### Task 4: Google Analytics 4 Adapter (Behind Opt-In Flag) & Growth CLI

**Files:**
- Create: `synlynk/growth/adapters/__init__.py`
- Create: `synlynk/growth/adapters/ga4.py`
- Create: `synlynk/growth/cli.py`
- Modify: `synlynk/cli.py` (add `"growth"` to `_TOP_LEVEL_COMMANDS`, add `growth` subparser and dispatch)
- Modify: `synlynk/taxonomy.py` (register `growth dry-run`, `growth status`, `growth erase`, `growth pilot-check`)
- Modify: `docs/reference/commands.md`, `README.md` (via `python3 scripts/generate_command_docs.py`)
- Test: `tests/test_growth_ga4.py`

**Interfaces:**
- Consumes: `synlynk.growth.providers.*`, `synlynk.growth.pipeline.GrowthPipeline`, `synlynk.growth.consent.erase_subject`
- Produces:
  - `class GA4Adapter`: implements `AnalyticsProvider`, `name = "ga4"`, validates `measurement_id` (`^G-[A-Z0-9]{6,16}$`), reads secret only from configured env-var name (`api_secret_env`), builds Measurement Protocol JSON (`client_id` = `subject_hash` or deterministic anonymous session digest, `events` = `[{"name": event.event_name, "params": {..., "engagement_time_msec": 1}}]`), blocks sending unless `enabled=True`, verifies URL/query has no PII (`client_id`, email, raw IDs never in query string), uses injectable `transport(url, body_bytes, headers, timeout)` defaulting to `urllib.request.urlopen`.
  - CLI commands: `synlynk growth dry-run --workspace ID --event NAME --props JSON`, `synlynk growth status --workspace ID [--json]`, `synlynk growth erase --workspace ID --subject-hash HASH`, `synlynk growth pilot-check --workspace ID [--json]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_ga4.py`:

```python
import json
import sqlite3
import pytest

import synlynk
from synlynk.growth.adapters.ga4 import GA4Adapter, GA4ConfigError
from synlynk.growth.consent import set_consent
from synlynk.growth.pipeline import GrowthPipeline
from synlynk.growth.providers import PipelineBypassError
from synlynk.growth.schema import project_event
from synlynk.migrations.runner import run_pending_migrations


def test_ga4_adapter_blocks_direct_call_and_formats_pii_free_payload(monkeypatch, tmp_path):
    monkeypatch.setenv("TEST_GA4_API_SECRET", "synthetic-secret-value")
    captured = []

    def fake_transport(url, body_bytes, headers, timeout):
        captured.append((url, json.loads(body_bytes.decode("utf-8")), headers, timeout))
        return 204, b""

    adapter = GA4Adapter(
        measurement_id="G-TEST000001",
        api_secret_env="TEST_GA4_API_SECRET",
        endpoint="https://analytics.example.invalid/mp/collect",
        transport=fake_transport,
    )
    evt, _ = project_event(
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-99",
        salt="salt-1",
        properties={"funnel_step": "first_dispatch", "duration_ms": 420},
    )
    with pytest.raises(PipelineBypassError):
        adapter.send(evt, auth_token=object())

    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)
    set_consent(conn, "ws-pilot-1", evt.subject_hash, "analytics", granted=True)
    pipe = GrowthPipeline(
        config={"growth": {"enabled": True, "routing": {"activation_completed": ["ga4"]}}},
        providers={"ga4": adapter},
    )
    rep = pipe.emit(
        conn,
        workspace_id="ws-pilot-1",
        event_name="activation_completed",
        raw_subject_id="user-99",
        salt="salt-1",
        properties={"funnel_step": "first_dispatch", "duration_ms": 420},
    )
    assert rep.sent_providers == ["ga4"]
    assert len(captured) == 1
    url, body, _, _ = captured[0]
    assert "user-99" not in url
    assert "sub_" not in url
    assert body["client_id"] == evt.subject_hash
    assert body["events"][0]["name"] == "activation_completed"
    assert body["events"][0]["params"]["event_id"] == evt.event_id


def test_ga4_rejects_invalid_measurement_id():
    with pytest.raises(GA4ConfigError):
        GA4Adapter(measurement_id="UA-12345-1", api_secret_env="TEST_GA4_API_SECRET")


def test_growth_cli_dry_run_and_docs_sync(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    conn = synlynk._get_db()
    conn.close()

    with pytest.raises(SystemExit) as exc:
        synlynk.main([
            "growth", "dry-run",
            "--workspace", "ws-pilot-1",
            "--event", "page_viewed",
            "--props", '{"page_slug": "/quickstart"}',
            "--json",
        ])
    assert exc.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert "decision" in out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_ga4.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.adapters'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/growth/adapters/__init__.py` and `synlynk/growth/adapters/ga4.py`:
   - Enforce `^G-[A-Z0-9]{6,16}$` for `measurement_id` (`GA4ConfigError` otherwise).
   - `send()` enforces `require_pipeline_token`, verifies endpoint is HTTPS, reads API secret from `os.environ.get(api_secret_env)` (returning `ProviderResult(ok=False, reason_code="missing_api_secret", retryable=False)` if unset), sends `POST` with `measurement_id` & `api_secret` query params and PII-free JSON payload (`client_id`, `events`), never logs secret or URL query string.
   - `build_outbound_payload(event)` shared by both `dry_run` preview and live `send()`.
2. Create `synlynk/growth/cli.py`, wire `"growth"` in `synlynk/cli.py` (`_TOP_LEVEL_COMMANDS`, parser, dispatch) and `synlynk/taxonomy.py`, then regenerate docs via `python3 scripts/generate_command_docs.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_ga4.py tests/test_docs_sync.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/growth/adapters/__init__.py synlynk/growth/adapters/ga4.py synlynk/growth/cli.py synlynk/cli.py synlynk/taxonomy.py docs/reference/commands.md README.md tests/test_growth_ga4.py
git commit -m "feat(growth): add GA4 measurement protocol adapter and growth CLI"
```

**Acceptance Criteria:**
- GA4 adapter cannot be called directly without pipeline auth token, rejects non-GA4 IDs, and never sends network requests during `dry-run` or offline tests.
- No PII or subject identifiers appear in GA4 request URLs or logs.
- `tests/test_docs_sync.py` passes with generated `docs/reference/commands.md` and `README.md`.

---

### Task 5: Synthetic Pilot Verification Harness (Gate 2)

**Files:**
- Create: `synlynk/growth/pilot.py`
- Modify: `synlynk/growth/cli.py`, `synlynk/cli.py`, `synlynk/taxonomy.py` and regenerate command docs for `pilot-check`
- Test: `tests/test_growth_pilot.py`

**Interfaces:**
- Consumes: `synlynk.growth.pipeline.GrowthPipeline`, `synlynk.growth.adapters.ga4.GA4Adapter`
- Produces:
  - `PILOT_THRESHOLDS = {"min_dedup_rate": 1.0, "max_p95_lag_seconds": 5.0, "max_valid_rejection_rate": 0.0, "min_blocked_unconsented_rate": 1.0}`
  - `run_synthetic_pilot(conn, *, workspace_id: str = "ws-pilot-1", measurement_id: str = "G-TEST000001") -> PilotReport` (runs synthetic acquisition -> activation funnel with duplicates, unconsented events, free-text PII probe, revocation mid-queue, erasure, and kill switch using mock GA4 transport; asserts all `PILOT_THRESHOLDS`)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_pilot.py`:

```python
import sqlite3
from synlynk.growth.pilot import (
    run_synthetic_pilot,
)
from synlynk.migrations.runner import run_pending_migrations


def test_synthetic_pilot_passes_all_gate2_thresholds(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_GA4_API_SECRET", "synthetic-secret")
    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)

    report = run_synthetic_pilot(conn, workspace_id="ws-pilot-1", measurement_id="G-TEST000001")
    assert report.passed is True
    assert report.dedup_rate == 1.0
    assert report.p95_lag_seconds <= 5.0
    assert report.valid_rejection_rate == 0.0
    assert report.blocked_unconsented_rate == 1.0
    assert report.kill_switch_verified is True


```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_pilot.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.pilot'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/growth/pilot.py` with:
   - `run_synthetic_pilot()` exercising end-to-end acquisition -> activation synthetic events, duplicate suppression, consent denial, mid-queue revocation, erasure, free-text PII rejection, and adapter kill switch against an injected mock GA4 transport.
2. Hook `synlynk growth pilot-check` in `synlynk/growth/cli.py` to call `run_synthetic_pilot()` and exit non-zero if `report.passed` is False.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_pilot.py tests/test_docs_sync.py`
Expected: PASS.

- [ ] **Step 5: Verify both Gate 2 stages**

  - **2A (offline):** Run the synthetic funnel with injected transport. Assert the gate-table thresholds, rejected route and campaign identifiers, zero PII in captured URLs/logs/payloads, and attribution continuity across the acquisition and activation events.
  - **2B (dedicated test property):** Inspect dry-run payloads and use an explicit synthetic-only CLI mode locked to the dedicated test property. Validate both events via `/debug/mp/collect`, then submit them to the collection endpoint and confirm HTTP `200`/`204`, zero validation messages, zero delivery failures and DLQ rows, and receipt within 5 seconds in DebugView/Realtime. Confirm matching salted `client_id`, `session_id`, and controlled campaign values across the funnel. Verify revocation and the kill switch each stop subsequent delivery. Record only aggregate results and pass/fail evidence.
  - Block Tasks 6 and 7 until both stages pass. Keep live workspace collection disabled until both stages pass and the workspace owner approves the narrow live pilot.

- [ ] **Step 6: Commit**

```bash
git add synlynk/growth/pilot.py synlynk/growth/cli.py synlynk/cli.py synlynk/taxonomy.py docs/reference/commands.md README.md tests/test_growth_pilot.py
git commit -m "feat(growth): add synthetic pilot verification gate"
```

**Acceptance Criteria (Gate 2):**
- Synthetic pilot verifies 100% deduplication, bounded delivery lag, 0% unexpected rejection, 100% unconsented drop, and immediate kill-switch halt offline. Dedicated test-property delivery and attribution evidence is recorded before starting Task 6.

---

### Task 6: OpenTelemetry Operational Telemetry & PII Attribute Guard

**Prerequisite:** Both Gate 2 stages pass in Task 5.

**Files:**
- Create: `synlynk/growth/telemetry.py`
- Create: `synlynk/growth/adapters/otel.py`
- Test: `tests/test_growth_otel.py`

**Interfaces:**
- Consumes: `synlynk.growth.pipeline.GrowthPipeline`, `synlynk.growth.providers.require_pipeline_token`
- Produces:
  - `OTEL_ALLOWED_ATTRIBUTES = frozenset({"workspace_id", "provider", "event_name", "decision", "reason_code", "schema_version", "trace_id", "session_id", "status"})`
  - `class TelemetryPIIError(ValueError)`
  - `class OTelTelemetryRecorder`:
    - `record_counter(name: str, value: int | float, attributes: dict[str, Any]) -> dict` (validates all attribute keys in `OTEL_ALLOWED_ATTRIBUTES` and rejects values containing `@`, `://`, query strings, or length > 64)
    - `record_span(name: str, *, trace_id: str, session_id: str | None, attributes: dict[str, Any], duration_ms: float) -> dict`
    - `flush() -> list[dict]`
  - `class OTelExporter`: zero-dep OTLP/JSON HTTP/file exporter with `sample_rate: float` (`0.0..1.0`), `max_records_per_minute: int`, and injectable `transport`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_otel.py`:

```python
import json
import pytest

from synlynk.growth.adapters.otel import OTelExporter
from synlynk.growth.telemetry import OTelTelemetryRecorder, TelemetryPIIError


def test_otel_rejects_disallowed_attributes_and_pii_values():
    rec = OTelTelemetryRecorder()
    with pytest.raises(TelemetryPIIError, match="attribute"):
        rec.record_counter("growth.delivery_failures", 1, {"user_email": "a@b.com"})
    with pytest.raises(TelemetryPIIError, match="identifying"):
        rec.record_counter("growth.delivery_failures", 1, {"reason_code": "https://example.invalid/?email=a@b.com"})

    span = rec.record_span(
        "growth.pipeline.emit",
        trace_id="trace-001",
        session_id="sess-001",
        attributes={"workspace_id": "ws-pilot-1", "provider": "ga4", "decision": "sent"},
        duration_ms=12.5,
    )
    assert span["trace_id"] == "trace-001"
    assert span["session_id"] == "sess-001"


def test_otel_exporter_sampling_and_rate_limit():
    sent = []

    def fake_transport(url, body_bytes, headers, timeout):
        sent.append(json.loads(body_bytes.decode("utf-8")))
        return 200, b"{}"

    exporter = OTelExporter(
        endpoint="https://otel.example.invalid/v1/metrics",
        sample_rate=1.0,
        max_records_per_minute=2,
        transport=fake_transport,
    )
    rec = OTelTelemetryRecorder()
    for idx in range(4):
        rec.record_counter("growth.delivery_failures", 1, {"workspace_id": "ws-pilot-1", "reason_code": f"err_{idx}"})
    result = exporter.export(rec.flush(), now_minute=100)
    assert result["exported"] == 2
    assert result["rate_limited"] == 2
    assert len(sent) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_otel.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.telemetry'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/growth/telemetry.py` with `OTEL_ALLOWED_ATTRIBUTES`, `sanitize_otel_attributes()` (rejecting any key outside the allow-list and any value matching emails, URLs/query strings, or free text > 64 chars with `TelemetryPIIError`), and `OTelTelemetryRecorder` linking operational metrics/spans to business events via `trace_id` and `session_id` without ever embedding event payloads.
2. Create `synlynk/growth/adapters/otel.py` implementing `OTelExporter` with deterministic sampling (`sample_rate`), per-minute token/count rate limiting, and injectable HTTP transport (zero external OTel SDK dependency).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_otel.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/growth/telemetry.py synlynk/growth/adapters/otel.py tests/test_growth_otel.py
git commit -m "feat(growth): add zero-dep OpenTelemetry operational telemetry and PII attribute guard"
```

**Acceptance Criteria:**
- Business event payloads never enter OTel spans or metrics; `trace_id`/`session_id` link operational telemetry to growth events.
- Disallowed attribute keys or PII-shaped attribute values fail closed with `TelemetryPIIError`.
- Sampling and per-minute rate caps prevent runaway collector export.

---

### Task 7: Goals-with-Metrics (#6472 Approach A) & Read-Only Ad-Platform Pulls (Gate 3)

**Prerequisites:** Both Gate 2 stages pass in Task 5 and Task 6 is complete.

**Files:**
- Create: `synlynk/migrations/m0070_goals_metrics_and_ad_pulls.py`
- Modify: `synlynk/migrations/runner.py` (register `M0070`)
- Modify: `synlynk/db_schema.py` (mirror new `goals` metric columns and `growth_ad_metrics` table)
- Modify: `synlynk/db.py` (`cmd_goal_create`, `cmd_goal_update`, `cmd_goal_list`)
- Modify: `synlynk/cli.py`, `synlynk/taxonomy.py`, `docs/reference/commands.md`, `README.md` (`goal` metric flags + `growth pull-ads`)
- Create: `synlynk/growth/pulls/__init__.py`
- Create: `synlynk/growth/pulls/base.py`
- Create: `synlynk/growth/pulls/ads.py`
- Modify: `synlynk/growth/cli.py` (add `cmd_growth_pull_ads`)
- Test: `tests/test_growth_ad_pulls.py`

**Interfaces:**
- Consumes: `synlynk.db`, `synlynk.migrations.Migration`, `synlynk.growth.telemetry.OTelTelemetryRecorder`
- Produces:
  - Migration 70 extending `goals` with `metric_name TEXT`, `metric_target REAL`, `metric_current REAL`, `metric_unit TEXT`, `review_date TEXT`, `loop_owner TEXT`, plus table `growth_ad_metrics(workspace_id, platform, account_id, campaign_id, metric_date, goal_id, spend_usd_micros, impressions, clicks, conversions, currency, source_timezone, attribution_window, pulled_at, PRIMARY KEY (workspace_id, platform, account_id, campaign_id, metric_date))`
  - `class AdScopeError(PermissionError)` and `class AdBudgetCapError(RuntimeError)`
  - `validate_readonly_scopes(platform: str, granted_scopes: Sequence[str]) -> None` (refuses any write/admin/audience scope)
  - `reconcile_ad_row(row: dict, *, fx_rates_to_usd: dict[str, float], target_timezone: str, expected_attribution_window: str) -> ReconciledAdMetric`
  - `pull_ad_metrics(conn, *, workspace_id: str, client: AdPullClient, start_date: str, end_date: str, max_window_days: int = 31, max_daily_requests: int = 20, max_daily_cost_usd: float = 0.50, goal_id: str | None = None, now_date: str = ...) -> dict[str, int]` (idempotent upsert into `growth_ad_metrics`, updates linked goal's `metric_current` when `goal_id` is supplied, logs usage to `cost_entries` or `growth_metrics_snapshots`).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_ad_pulls.py`:

```python
import sqlite3
import pytest

from synlynk.growth.pulls.ads import GoogleAdsReadOnlyClient, MetaAdsReadOnlyClient, pull_ad_metrics
from synlynk.growth.pulls.base import AdBudgetCapError, AdScopeError, reconcile_ad_row, validate_readonly_scopes
from synlynk.migrations.runner import run_pending_migrations


def _db(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)
    conn.execute(
        """INSERT INTO goals (goal_id, outcome, criterion, kind, metric_name, metric_target, metric_unit, review_date, loop_owner)
           VALUES ('goal-acq-1', 'Grow active workspaces', '50 qualified activations', 'loop', 'conversions', 50.0, 'count', '2027-02-01', 'owner-handle')"""
    )
    conn.commit()
    return conn


def test_refuses_write_scopes_and_enforces_query_and_cost_caps(tmp_path):
    with pytest.raises(AdScopeError):
        validate_readonly_scopes("google_ads", ["adwords", "adwords.write"])
    with pytest.raises(AdScopeError):
        validate_readonly_scopes("meta_ads", ["ads_read", "ads_management"])

    conn = _db(tmp_path)
    client = GoogleAdsReadOnlyClient(
        account_id="acct-ads-test-1",
        granted_scopes=("adwords.readonly",),
        fetcher=lambda *a, **kw: [],
    )
    with pytest.raises(AdBudgetCapError, match="window"):
        pull_ad_metrics(
            conn,
            workspace_id="ws-pilot-1",
            client=client,
            start_date="2026-11-01",
            end_date="2027-01-01",
            max_window_days=31,
        )


def test_reconciles_currency_timezone_attribution_and_updates_goal_idempotently(tmp_path):
    conn = _db(tmp_path)
    rec = reconcile_ad_row(
        {
            "campaign_id": "cmp-1",
            "metric_date": "2027-01-01",
            "spend": 100.0,
            "currency": "EUR",
            "timezone": "UTC",
            "attribution_window": "7d_click",
            "impressions": 1000,
            "clicks": 50,
            "conversions": 5.0,
        },
        fx_rates_to_usd={"EUR": 1.10, "USD": 1.0},
        target_timezone="UTC",
        expected_attribution_window="7d_click",
    )
    assert rec.spend_usd_micros == 110_000_000

    client = MetaAdsReadOnlyClient(
        account_id="acct-meta-test-1",
        granted_scopes=("ads_read",),
        fetcher=lambda start, end: [
            {
                "campaign_id": "cmp-1",
                "metric_date": "2027-01-01",
                "spend": 25.0,
                "currency": "USD",
                "timezone": "UTC",
                "attribution_window": "7d_click",
                "impressions": 500,
                "clicks": 20,
                "conversions": 3.0,
            }
        ],
    )
    # Run twice to verify idempotence
    pull_ad_metrics(
        conn, workspace_id="ws-pilot-1", client=client,
        start_date="2027-01-01", end_date="2027-01-01", goal_id="goal-acq-1",
    )
    pull_ad_metrics(
        conn, workspace_id="ws-pilot-1", client=client,
        start_date="2027-01-01", end_date="2027-01-01", goal_id="goal-acq-1",
    )
    count = conn.execute("SELECT COUNT(*) FROM growth_ad_metrics").fetchone()[0]
    current = conn.execute("SELECT metric_current FROM goals WHERE goal_id='goal-acq-1'").fetchone()[0]
    assert count == 1
    assert current == 3.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_growth_ad_pulls.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.growth.pulls'`.

- [ ] **Step 3: Write minimal implementation**

1. Create `synlynk/migrations/m0070_goals_metrics_and_ad_pulls.py`, register `M0070` in `synlynk/migrations/runner.py`, and mirror in `synlynk/db_schema.py`.
2. Update `synlynk/db.py` (`cmd_goal_create`, `cmd_goal_update`, `cmd_goal_list`), `synlynk/cli.py`, `synlynk/taxonomy.py`, and regenerate command docs for `--metric-name`, `--metric-target`, `--metric-unit`, `--review-date`, `--loop-owner`, and `synlynk growth pull-ads`.
3. Create `synlynk/growth/pulls/base.py` and `synlynk/growth/pulls/ads.py`:
   - `READONLY_SCOPES = {"google_ads": frozenset({"adwords.readonly"}), "meta_ads": frozenset({"ads_read", "read_insights"})}` — any extra or write scope raises `AdScopeError`.
   - `pull_ad_metrics` checks `(end_date - start_date).days + 1 <= max_window_days`, tracks daily pull count and estimated API cost against `max_daily_requests` / `max_daily_cost_usd` (`AdBudgetCapError`), validates currency FX, timezone match, and attribution window consistency before `INSERT ... ON CONFLICT DO UPDATE`, and recomputes `goals.metric_current` when `goal_id` is linked.
   - Neither `GoogleAdsReadOnlyClient` nor `MetaAdsReadOnlyClient` implements campaign creation, budget mutation, or audience upload methods.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_growth_ad_pulls.py tests/test_docs_sync.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/migrations/m0070_goals_metrics_and_ad_pulls.py synlynk/migrations/runner.py synlynk/db_schema.py synlynk/db.py synlynk/cli.py synlynk/taxonomy.py docs/reference/commands.md README.md synlynk/growth/pulls/ synlynk/growth/cli.py tests/test_growth_ad_pulls.py
git commit -m "feat(growth): add goals-with-metrics fields and capped read-only ad pulls"
```

**Acceptance Criteria (Gate 3):**
- Write scopes on ad credentials fail closed before any query runs.
- Oversized date windows or exhausted daily request/cost caps raise `AdBudgetCapError`.
- Repeated pulls are idempotent in `growth_ad_metrics` and accurately reconcile currency, time zone, attribution window, and goal `metric_current`.

---

### Task 8: Opt-In Daemon Sync & Experimentation Readiness (Gate 4)

**Prerequisites:** Task 7 is complete and Gate 3 passes.

**Files:**
- Create: `synlynk/growth/experiments_gate.py`
- Modify: `synlynk/daemon_tick.py`
- Test: `tests/test_growth_experiment_gate.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_growth_experiment_gate.py` with the following readiness test and a daemon test using an enabled daemon and injected growth callbacks. Assert neither callback runs unless both growth flags are explicitly true. With both flags true, assert an exhausted ad cap prevents dispatch of any ad request.

```python
import sqlite3

from synlynk.growth.experiments_gate import (
    FUTURE_TOOLS_CATALOG,
    evaluate_experiment_milestone_readiness,
)
from synlynk.migrations.runner import run_pending_migrations


def test_experiment_gate_blocks_until_baseline_traffic_is_sufficient(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    run_pending_migrations(conn)
    gate = evaluate_experiment_milestone_readiness(conn, workspace_id="ws-pilot-1")
    assert gate["ready"] is False
    assert "insufficient_baseline_events" in gate["shortfalls"]
    assert any(item["category"] == "feature_flags" for item in FUTURE_TOOLS_CATALOG)

```

- [ ] **Step 2: Run the tests before implementation**

Run: `pytest -q tests/test_growth_experiment_gate.py`
Expected: FAIL because `synlynk.growth.experiments_gate` does not exist.

- [ ] **Step 3: Implement the readiness check and daemon hook**

1. Implement `evaluate_experiment_milestone_readiness(conn, *, workspace_id, min_baseline_events=500, min_days_stable=14)`. Return `ready=False` and shortfall codes unless baseline volume, funnel integrity and stability meet the thresholds and there are zero unresolved dead-letter failures. Record the deferred #6473 Item 3 integrations in `FUTURE_TOOLS_CATALOG` as structured metadata.
2. Wire bounded growth retry flushing and the Task 7 read-only ad pull into the existing daemon tick only when `growth.enabled` and `growth.daemon_sync.enabled` are explicitly true. Reuse the Task 7 query and cost caps before every scheduled ad pull.

- [ ] **Step 4: Verify and commit**

Run: `pytest -q tests/test_growth_experiment_gate.py tests/test_daemon_tick.py`
Expected: PASS.

```bash
git add synlynk/growth/experiments_gate.py synlynk/daemon_tick.py tests/test_growth_experiment_gate.py
git commit -m "feat(growth): gate experiment readiness and opt-in daemon sync"
```

**Acceptance Criteria (Gate 4):**
- Readiness fails closed when baseline integrity, traffic, or stability is insufficient.
- Daemon growth work requires explicit opt-in and scheduled ad pulls enforce Task 7 caps.
- Task 8 delivers a readiness check. Experiment execution remains in the follow-on milestone.

---

## Follow-On Milestone Scope (Deferred Beyond This Plan)

The following items from `#6473` and `#6472` stay outside implementation in Tasks 1–8 and require their own approved spec/plan once Gates 1–4 pass:
1. **A/B Experimentation (`synlynk/experiments/`):** Separate package from `synlynk/growth/` analytics delivery. Requires deterministic variant assignment, exposure + outcome events emitted through `GrowthPipeline`, pre-registered hypothesis, primary metric, mandatory counter-metrics (`churn`, `complaints`), minimum sample size, stopping rule, and per-action owner approval for any user-facing, paid, or personal-data change.
2. **Ad-Platform Write Actions:** Campaign creation, budget edits, and audience uploads (each requiring a named human owner, hard budget cap, test-mode campaign first, consent/lawful-basis verification, and per-action owner approval).
3. **Future Tools Evaluation (#6473 Item 3):** Self-hosted product analytics (funnels/cohorts), warehouse + BI metrics layer, privacy-gated error/performance monitoring, consent- and frequency-capped email/push delivery, mobile measurement/attribution, feature-flag service, consent management platform, and support/app-store review intake.

---

## Self-Review Checklist

- [x] **Spec coverage (#6473 A/A/A & #6472 A):** Build order A (Tasks 1–3 core -> Task 4 GA4 -> Task 5 synthetic pilot (both Gate 2 stages) -> Task 6 OTel -> Task 7 goals-with-metrics + read-only ad pulls -> Task 8 daemon sync + experimentation readiness); Module A (`synlynk/growth/` + per-workspace opt-in config); Pilot A (`ws-pilot-1` synthetic funnel + test property).
- [x] **Panel conditions as gates:** Default-deny consent at boundary + retry recheck, allow-list field projection + free-text rejection, URL/log/OTel PII tests, read-only ad credentials + query/cost caps + currency/TZ/attribution reconciliation, per-workspace & per-adapter kill switches, deterministic event IDs, dry-run mode, schema versioning, dead-letter & retention/erasure hooks, day-1 delivery/lag/rejection counters, and deferred experiments.
- [x] **No placeholders / offline-testable:** Every task provides concrete file paths, interfaces, tests, `pytest -q` commands, and synthetic placeholders with zero customer/host/key/personal details.
