<!-- generated - source of truth is state.db -->
---
decision_id: dec-894f7e67
topic: "Growth instrumentation plan (issue 6473): provider-neutral event pipeline with consent and PII filter, Google Analytics first adapter, read-only ad-platform pulls, A/B experimentation and OpenTelemetry. Assess build order, module placement, pilot workspace, risks (consent, spend, PII) and missing essentials."
date: 2027-01-01
panel: [codex, agy, muse]
status: approved
---

## Topic
Growth instrumentation plan (issue 6473): provider-neutral event pipeline with consent and PII filter, Google Analytics first adapter, read-only ad-platform pulls, A/B experimentation and OpenTelemetry. Assess build order, module placement, pilot workspace, risks (consent, spend, PII) and missing essentials.

## Panel Inputs

### codex
[model=default; version=codex-cli 0.179.0]

**Build order.** Start with a versioned event schema, server-side consent enforcement, field allowlists, and a local test sink. Add Google Analytics as the first external adapter and verify one acquisition-to-activation funnel end to end, including campaign attribution. Instrument delivery failures and queue lag with OpenTelemetry (OTel) from the start, then expand operational tracing once the pipeline works. Add read-only ad reporting next, and start A/B tests once exposure and outcome data are reliable and the workspace has enough traffic to support a decision. [Issue #6473](https://github.com/nikhilsoman/synlynk/issues/6473)

**Module and pilot.** Put the shared schema, policy checks, routing, and delivery logic in a dedicated Synlynk instrumentation module. Keep provider credentials, consent rules, and event destinations scoped to each workspace. Keep business events in the analytics pipeline and operational signals in OTel. Pilot in the newest idea-stage workspace with synthetic events and a dedicated GA test property. Follow with a narrowly scoped, owner-approved production pilot to validate real attribution, consent behavior, and reporting latency.

**Controls and gaps.** Block export when consent is unknown and recheck it before retrying queued events. Treat hashed identifiers as potentially identifying. Test URLs, free text, logs, and trace attributes for PII leakage. Audit routing decisions without retaining payloads, and define retention, deletion, and revocation behavior before live collection. For ad pulls, use least-privilege credentials, cap query volume and ingestion costs, and reconcile currency, time zones, and attribution windows. Keep campaign changes and spend behind separate human approval. Give the pilot explicit acceptance criteria for deduplication, delivery lag, rejected events, and the export kill switch. For experiments, require stable assignment, exposure logging, a sample-size target, and a stopping rule.

**My position is to approve A/A/A for the plan.** Make consent enforcement and PII tests gates for external export, require the synthetic pilot to pass before production collection, and defer experiments until the measurement is reliable and traffic is sufficient.

### agy
[model=default; version=1.6.6]

**Build Order**
Ship the foundation before any external adapter: (1) provider-neutral event schema + immutable consent/PII filter + local sink, (2) OpenTelemetry export (so internal observability, tracing, and cost/latency telemetry work immediately without third-party risk), (3) Google Analytics adapter behind a feature flag, (4) read-only ad-platform pulls (scheduled, idempotent ingestion with no write scopes), and (5) A/B experimentation last—only after event volume and attribution baselines are trustworthy. Building A/B or ad pulls before the consent gate creates rework and compliance debt.

**Module Placement**
Keep `synlynk/` clean by isolating growth logic in a new package `synlynk/growth/` rather than bloating [events.py](synlynk/events.py) or [marketing.py](synlynk/marketing.py). Organize it into `schema.py`, `consent.py` (fail-closed filter), `pipeline.py`, `adapters/ga4.py`, `adapters/otel.py`, `pulls/` (read-only ad clients), and `experiments.py`. Reuse existing [connectors.py](synlynk/connectors.py) conventions and register optional adapters so core CLI users incur zero extra dependencies or startup cost.

**Pilot Workspace**
Pilot in a single internal or low-traffic owned workspace (e.g., synlynk’s own docs/marketing site or a dedicated dogfood workspace) with synthetic traffic tests first, before exposing it to external or client workspaces.

**Risks**
- **Consent:** Default-deny. Missing, expired, or ambiguous consent must drop external forwarding at the pipeline boundary—never in the adapter.
- **PII:** Use allowlist field projection instead of regex-only redaction. Reject free-text payloads, hash/salt any pseudonymous IDs, and log only drop counts, not rejected values.
- **Spend:** Enforce strict rate limits, query-window caps, and read-only credentials on ad-platform pulls. Log estimated/actual API usage in `project-docs/costs.md`.

**Missing Essentials**
Add: (1) schema versioning and dead-letter handling, (2) data retention/deletion (GDPR/CCPA erasure) hooks, (3) deterministic event IDs for deduplication, (4) dry-run/audit mode showing exact outbound payloads, and (5) kill-switch config per workspace and adapter.

**Position**
Approve issue #6473 *conditionally* with the phased order above: build the fail-closed `synlynk/growth/` core, PII allowlist, and OpenTelemetry sink first; add GA4 and read-only ad pulls only after a clean dry-run audit in one dogfood workspace; and defer A/B experimentation to a separate follow-on milestone once baseline event integrity is verified.

### muse
[model=default; version=Muse Code 1.5.5 (1.5.5-R11585.1)]

Analysis of #6473 Growth Instrumentation Plan:

**Build Order:** The proposed sequence is sound but needs strict gating. Consent + PII filter must be Phase 0 and ship as a blocking middleware — no event leaves the pipeline without a consent check. The correct order is: 1) Provider-neutral core (schema, `EventBus` interface, validation), 2) Consent service + PII scrubber (allowlist-based), 3) Google Analytics adapter as first proof, 4) OpenTelemetry instrumentation, 5) A/B experimentation, 6) Read-only ad-platform pulls last. OTEL and ad pulls should not be parallelized early because they multiply PII and cost surface before the filter is proven.

**Module Placement:** Core pipeline belongs in `synlynk/analytics/` or `synlynk/telemetry/` as domain code, not in `dispatch.py` or CLI plumbing. Adapters (`ga4.py`, `ad_pull/`) must live behind a `providers/` boundary with a common `AnalyticsAdapter` protocol. Consent should not be a flag on each adapter; it must be a single pipeline interceptor. Place experimentation (`synlynk/experiments/`) separately from analytics to avoid coupling feature flags to event delivery.

**Pilot Workspace:** Must be an internal dogfood workspace with synthetic/low-PII data and existing GA property, never a customer production workspace. Require opt-in workspace-level setting, default off.

**Risks:**
*   **Consent:** Risk of opt-out events leaking if GA adapter can be called directly. Mitigation: make adapter non-importable except via pipeline, and audit logging.
*   **PII:** Blocklist filtering will fail — aliases and free-form fields will leak. Must be allowlist + fail-closed on unknown fields.
*   **Spend:** Read-only pulls still incur API quota/cost and create pressure to make them writable. Keep strictly read-only with explicit rate limits and spend caps.

**Missing Essentials:** No data retention/TTL, no DSR/deletion story, no schema registry/governance, no sampling/rate limiting for OTEL, no cost observability dashboard, and no legal review of consent granularity (GDPR/CCPA).

**Position:** I recommend **conditional approval — build after rework**. Do not approve GA adapter or ad pulls until Phase 0 (allowlist PII filter + consent gate with tests proving blocked leakage) is merged and reviewed. With that gating and an internal pilot, the provider-neutral design is the right long-term bet; without it, the plan ships PII and consent liability.

## Synthesis
Build the provider-neutral event pipeline first. Put the versioned schema, validation, server-side consent checks, field allowlists, and a local test sink in `synlynk/growth/`. Keep GA4 behind a provider interface and make the pipeline the only application path to external event delivery. Add OpenTelemetry counters for delivery failures, rejected events, and queue lag from the start, using approved attributes and excluding event payloads. Keep experiment assignment separate from event delivery.

Pilot in one internal dogfood workspace with synthetic traffic and a dedicated GA4 test property. Before enabling GA4, verify that missing, expired, or revoked consent blocks export, including retries. Use field allowlists, reject free text, and test URLs, pseudonymous IDs, logs, and trace attributes for leakage. Define retention, deletion, and revocation behavior, including what happens to queued events. Require stable event IDs, bounded retries, payload-free audit records, and workspace- and adapter-level kill switches. Set measurable pilot thresholds for deduplication, delivery lag, and rejected events, then verify one acquisition-to-activation funnel with campaign attribution before any owner-approved live pilot.

Add scheduled, idempotent ad reporting with read-only credentials, query-window and rate limits, and explicit ingestion budgets. Reconcile currencies, time zones, and attribution windows before using the reports to make decisions. Keep campaign changes and spend outside this scope. Defer A/B testing until exposure and outcome data are reliable and traffic can support a decision. Require stable assignment, exposure logging, a sample-size target, and a stopping rule.

Decision: Conditionally approve issue #6473. Authorize the pipeline foundation and internal observability now. Gate GA4 export on reviewed consent and PII tests, and gate live collection on a passing synthetic pilot and workspace-owner approval. Follow with read-only ad reporting, and keep A/B experimentation as a separate milestone gated on measurement quality and sufficient traffic.

## Decision
Decision: Conditionally approve issue #6473. Authorize the pipeline foundation and internal observability now. Gate GA4 export on reviewed consent and PII tests, and gate live collection on a passing synthetic pilot and workspace-owner approval. Follow with read-only ad reporting, and keep A/B experimentation as a separate milestone gated on measurement quality and sufficient traffic.

> Signatures: see 2027-01-01-growth-instrumentation-plan-issue-6473-p.json
