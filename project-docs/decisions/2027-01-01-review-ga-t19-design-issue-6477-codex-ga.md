<!-- generated - source of truth is state.db -->
---
decision_id: dec-d8f60205
topic: "Review GA T19 design issue 6477: Codex gateway dispatch with native codex_direct fallback. Assess Approach A vs B vs C, the child-environment handling, fallback-before-first-byte rule, telemetry identity, offline gate, and rollback. Give a clear position."
date: 2027-01-01
panel: [codex, agy, muse]
status: approved
---

## Topic
Review GA T19 design issue 6477: Codex gateway dispatch with native codex_direct fallback. Assess Approach A vs B vs C, the child-environment handling, fallback-before-first-byte rule, telemetry identity, offline gate, and rollback. Give a clear position.

## Panel Inputs

### codex
[model=default; version=codex-cli 0.179.0]

Approach A is the right boundary for GA T19. Consuming T18’s typed resolution at the Codex launch boundary keeps `LiveQueryRouter` responsible for harness selection and scopes model selection to the chosen workspace profile. B has the smallest runtime change, but it defers gateway dispatch and leaves the T18 consumer contract unexercised. C could support broader provider failover, at the cost of coupling harness selection to retry and ordering policy beyond T19’s scope. [Design issue #6477](https://github.com/nikhilsoman/synlynk/issues/6477)

The child environment is a release-critical invariant. Copy the fully assembled baseline, apply `clear_env` before `env_overrides`, and use that copy for both authenticated and intentionally unauthenticated gateway launches. Native fallback must rebuild from the baseline and reselect the native model. Keep credentials and endpoint details out of diagnostics. For runtime failures, allow one retry under `codex_direct` only with positive evidence of a classified gateway failure before the first upstream byte and before any job side effects. Reap the gateway child first. Empty CLI output proves neither condition, and unknown byte visibility must surface the failure.

Attribute each attempt independently. Use `target_key(harness, profile_name, model)` and profile provenance for the gateway attempt, and native identity for the fallback attempt. Charge cost, capability, and quota to the attempt that produced them. The network-disabled gate should verify environment isolation, model and policy behavior, retry boundaries, redaction, attribution, and rollback. Disabling the workspace profile should restore native dispatch under `codex_direct`. Under `fail`, operators must explicitly select native dispatch or change the policy.

**I vote to approve Approach A.** Require the offline gate to pass before shipping as **offline-verified, live-unverified**. If the transport cannot establish the byte and side-effect boundary, surface the gateway failure. Keep gateway-backed Claude outside GA support.

### agy
[model=default; version=1.6.6]

**Assessment of GA T19 Design (Issue #6477)**

**Approaches (A vs B vs C):** Approach **A** is the right choice. Consuming `HarnessEnvResolution` at the Codex launch boundary keeps `LiveQueryRouter` focused on harness picking, exercises the T18 provider contract (#6453), and isolates environment mutations to a single child attempt. Approach **B** leaves T18 unverified and defers gateway routing entirely. Approach **C** introduces cross-harness failover coupling and retry complexity that exceeds GA scope.

**Child-environment handling:** The copy → `clear_env` → `env_overrides` sequence is sound and prevents parent process contamination. Reconstructing native fallback from a fresh baseline with zero gateway-derived overrides is essential to avoid leaking gateway auth or endpoints into native Codex. Redacting credentials and endpoint details from logs and telemetry closes the remaining exposure vector.

**Fallback-before-first-byte rule:** This is the highest-risk boundary in the design, and the proposed guardrails are appropriately strict: at most one native `codex_direct` retry, only with positive evidence of a classified gateway failure *before* the first upstream response byte and any job side effects, after canceling and reaping the first attempt. Explicitly forbidding empty CLI stdout/stderr as proof of the byte boundary is a critical safeguard—when byte visibility is unknown, failing closed avoids duplicate work. The main implementation risk is ensuring Codex CLI actually exposes reliable pre-byte failure evidence; otherwise, `codex_direct` runtime fallback will rarely trigger in practice, which is acceptable for an offline-verified, live-unverified ship.

**Telemetry identity:** Using `target_key(harness, profile_name, model)` with `gateway=<profile_name>` provenance, attributing cost/capability/quota per attempt, and keeping native fallback on native identity prevents cross-route contamination of live routing metrics. Recording a sanitized fallback reason preserves auditability.

**Offline gate & rollback:** Running synthetic fixtures with outbound networking disabled across both usable statuses, validation/missing-credential paths, unsupported Claude, pre/post/unknown-byte failures, clear-then-override precedence, redaction, and rollback gives strong contract coverage before live verification (#6273/#6276). Gating gateway launch on explicit workspace profile enablement provides a clean, reversible rollback to `codex_direct` (while `fail` appropriately requires explicit operator intervention).

**Position:** I recommend **approving Approach A as written** for GA T19, shipping as offline-verified, live-unverified. Before closing implementation, ensure the test suite explicitly proves that unknown-byte failures never trigger a second attempt and that native fallback strips every gateway-derived key.

### muse
[model=default; version=Muse Code 1.5.5 (1.5.5-R11585.1)]

**Panel Analysis: T19-6477 Codex Gateway + codex_direct Fallback**

Gateway dispatch should be primary for GA T19 for policy, auth and audit centralization. Native `codex_direct` must remain only as a cold fallback, not a parallel path.

| Dimension | A: Gateway-only | B: Gateway-primary + cold codex_direct fallback | C: Dual-write / optimistic direct |
|---|---|---|---|
| **Availability** | Fails closed on gateway outage | High - recovers edge cases | High but complex |
| **Correctness Risk** | Low | Low if gated | High - split-brain, double execution |
| **Ops Cost** | Low | Medium | High |

**Assessment:**

1.  **Child-environment handling:** Must be isolated. Gateway-injected env (API keys, proxy, sandbox flags) must not leak into the `codex_direct` child. B/C require explicit allowlist + clean `env -i` reconstruction. A avoids this but is not sufficient for GA availability. Recommendation: isolated child env with allowlist is mandatory for any fallback.

2.  **Fallback-before-first-byte rule:** Non-negotiable. Fallback after streaming start creates unrecoverable double-spend / duplicated tool calls and corrupted UX. Fallback decision must be made on pre-flight / connection error or on non-2xx before first byte flushed. Any mid-stream error must fail visibly, not silently switch transports.

3.  **Telemetry identity:** Identity must be stable across transports. Same `session_id / trace_id / principal` must propagate to `codex_direct` so audit and cost attribution do not fork. C breaks this; B can preserve it if fallback is annotated as `fallback_reason=gateway_unavailable` with identical identity headers.

4.  **Offline gate:** Fallback must be gated `offline == false` AND gateway explicitly unreachable. If device is offline, `codex_direct` will also fail and masks the root cause with noisy retries. Gate it off when connectivity check fails.

5.  **Rollback:** Requires instant kill-switch. Gateway-primary must be feature-flagged (`gateway.enabled`) with no binary rollout. Fallback ratio must be flag-controlled (0% -> 100%) per-tenant.

**Position:** Panel recommends **Approach B - Gateway-primary with strict, gated cold fallback to codex_direct - with amendments.** Reject A as insufficiently available for GA, and reject C as too risky for correctness at GA quality bar. Ship B only with: (a) isolated allowlisted child env, (b) hard fallback-before-first-byte enforcement, (c) unified telemetry identity, (d) offline gate enabled, and (e) instant flag-based rollback.

## Synthesis
The panel agrees on gateway-first Codex dispatch with a single, strictly gated native fallback. Muse calls that shape “B,” but it corresponds to **Approach A** in issue #6477. A consumes T18’s typed resolution at the Codex launch boundary and leaves harness selection with `LiveQueryRouter`. The issue’s B defers gateway dispatch and leaves the T18 consumer contract unexercised. C expands cross-harness routing into retry policy beyond T19’s scope. [Design issue #6477](https://github.com/nikhilsoman/synlynk/issues/6477)

- **Child environment.** Copy the fully assembled baseline for each gateway child, apply `clear_env` before `env_overrides`, and use the same sequence for authenticated and intentionally unauthenticated profiles. Build the native fallback from the untouched baseline and reselect the native model. Keep credentials and endpoint details out of diagnostics and telemetry.
- **Runtime fallback.** Under `codex_direct`, allow one native retry only with positive evidence that a classified gateway failure occurred before the first upstream response byte and before any job side effect. Cancel and reap the gateway child before retrying. Empty CLI output and an HTTP error status alone do not establish those conditions. Surface the failure when either boundary is unknown or has been crossed.
- **Telemetry.** Keep both attempts correlated to the same job or trace. Attribute the gateway attempt to `target_key(harness, profile_name, model)` with profile provenance, and the native attempt to its native identity. Record a sanitized fallback reason and attribute cost, capability, and quota to the attempt that produced them.
- **Offline gate and rollback.** Require network-disabled fixtures to verify both usable gateway statuses, environment precedence and isolation, model and policy selection, missing credentials and validation failures, pre-byte and post-byte failures, unknown byte visibility, side-effect gating, redaction, attempt attribution, and rollback. Verify that disabling the workspace profile restores native dispatch under `codex_direct`. Under `fail`, operators must explicitly select native dispatch or change the policy.

Decision: Approve Approach A for GA T19. Ship as **offline-verified, live-unverified** only after the network-disabled gate passes. Enable runtime fallback only where the transport can prove both the byte and side-effect boundaries. Keep gateway-backed Claude outside GA support.

## Decision
Decision: Approve Approach A for GA T19. Ship as **offline-verified, live-unverified** only after the network-disabled gate passes. Enable runtime fallback only where the transport can prove both the byte and side-effect boundaries. Keep gateway-backed Claude outside GA support.
