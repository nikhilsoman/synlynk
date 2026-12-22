<!-- generated - source of truth is state.db -->
---
decision_id: dec-f337c143
topic: "Reliable execution across harnesses, gateways and models. Direction: (1) a conformance probe per harness x model x route gates routing, (2) role and routing policy is enforced in code at dispatch preflight and removed from per-harness instruction prose, (3) gateways (OpenRouter for Personal, OpenRouter plus Bifrost for Team and Enterprise) are a model-transport layer distinct from harnesses and are reached through gateway-capable harnesses (Aider, Codex first) rather than a new synlynk-owned tool runner. Is this the right first deliverable, and is deferring a synlynk tool-runner correct?"
date: 2026-12-18
panel: [codex, grok, agy]
status: approved
---

## Topic
Reliable execution across harnesses, gateways and models. Direction: (1) a conformance probe per harness x model x route gates routing, (2) role and routing policy is enforced in code at dispatch preflight and removed from per-harness instruction prose, (3) gateways (OpenRouter for Personal, OpenRouter plus Bifrost for Team and Enterprise) are a model-transport layer distinct from harnesses and are reached through gateway-capable harnesses (Aider, Codex first) rather than a new synlynk-owned tool runner. Is this the right first deliverable, and is deferring a synlynk tool-runner correct?

## Panel Inputs

### codex
[model=default; version=codex-cli 0.174.0]

The first milestone should prove that Synlynk can select a route that is both authorized for the job and verified to execute it. Synlynk already has dispatch preflight and capability-based ranking. Put role, task, and permission eligibility in preflight, then rank only candidates with fresh conformance evidence. Apply the same checks to explicit selections and fallbacks. Remove duplicated routing rules from harness instructions once those paths are covered, and keep harness-specific operating guidance.

Probe the actual harness, model, and route from end to end. A successful model response establishes connectivity. For a tool-capable route, require a harmless tool call, delivery of its result back to the model, and a final response that demonstrates the result was used. Verify that required permissions and job telemetry survive the trip. Bind results to the harness version, model identifier, and relevant gateway configuration, and expire them so upgrades and routing changes trigger revalidation. Track transient outages separately from conformance failures so routing can respond appropriately to each.

Start with a small set of representative routes. Qualify OpenRouter for Personal and OpenRouter plus Bifrost for Team and Enterprise, with Aider and Codex as the first harness candidates. Admit each combination on its own evidence. If a gateway can switch upstream providers, constrain failover to qualified targets within the same policy boundary. A passing probe through one upstream should carry authority only for the path it actually exercised.

**I support this as the first deliverable and would defer a Synlynk-owned tool runner.** Centralize authorization and route qualification in Synlynk, and keep execution in the harnesses. Revisit runner ownership only when a required workflow repeatedly fails qualification because of a harness limitation that an adapter cannot resolve.

### grok
[model=default; version=grok 1.0.112 (87734434fd21) [stable]]

I'll ground this in how synlynk currently routes harnesses and encodes policy, then give a clear panel recommendation.

## Decision panel: reliable execution across harnesses, gateways, and models

**Analysis.** Synlynk already treats harnesses as swappable execution backends and scores them with live capability/cost data (`LiveQueryRouter`, `capability_probe`, Invariant 3 fail-closed probing). What still breaks reliability is three-way drift: (a) prose in CLAUDE.md / AGENTS.md / sibling instruction files still claims role and routing authority that policy and preflight also claim; (b) routing often knows *which harness* is eligible but not whether a specific *harness × model × route* actually works today; (c) “gateway” work has repeatedly been deferred or re-scoped as a synlynk-owned runner, which would duplicate what Aider/Codex already do as tool loops over remote models.

A **conformance probe** that gates dispatch on harness × model × route is the right first deliverable because it turns reliability into a measured admission control, not another heuristic table. It extends the existing probe/preflight path instead of inventing a parallel reliability story. Scope it tightly: smoke contracts (non-interactive start, tool/shell grant surface, model reachability, receipt shape), cached with short TTL, fail-closed with healthy fallback—same pattern as CAP_* probes.

**Code-enforced policy at preflight, prose removed** is necessary companion work. Without it, probes will be ignored the same way empirical routing was undermined by duplicated instruction tables. Keep instruction files for identity, headless contract flags, and domain ownership; move eligibility, merge authority, and GH-write routing solely into `policy.json` + dispatch preflight.

**Deferring a synlynk tool-runner is correct.** Gateways (OpenRouter Personal; OpenRouter + Bifrost for Team/Enterprise) should stay a **model-transport** layer. Reach them through gateway-capable harnesses (Aider, then Codex) so synlynk owns admission, identity, worktrees, receipts, and cost—not another agent runtime. A first-party runner would compete with those harnesses on tools/approvals/sandboxing and delay the reliability win.

**Caveats.** Probe matrix cost must be bounded (tiered: required routes first). Bifrost Team/Enterprise wiring can follow once Personal OpenRouter path is probe-gated. Do not wait for a full tool-runner to unlock gateway models.

**Position.** Yes—this is the right first deliverable. Ship conformance-gated routing plus code-enforced role/routing policy at preflight; treat gateways as transport behind Aider/Codex; defer a synlynk-owned tool-runner.

### agy
[model=default; version=1.5.29]

**Analysis**

1. **Conformance probes per `(harness, model, route)`:** This is the highest-leverage reliability primitive. Execution failures rarely stem from a model or harness in isolation; they occur at the intersection—such as a model that handles tool calls natively but breaks streaming, structured output, or auth headers when proxied through OpenRouter or Bifrost under a specific harness. Gating routing on an actual conformance matrix replaces brittle heuristics with falsifiable readiness. To avoid turning probes into a latency or cost tax, keep them minimal (verifying auth, non-interactive execution, and basic tool/edit round-trips), cache results with sensible TTLs, and invalidate on config or version changes.

2. **Code-enforced preflight over instruction prose:** Moving role and routing policy from per-harness markdown into dispatch preflight is overdue and strictly better. Prose rules are advisory, duplicate across harness files, consume context tokens, and drift out of sync with live routing code. Enforcing policy at preflight makes constraints fail-closed, single-source-of-truth, and unit-testable, while freeing harness instructions to focus solely on task execution.

3. **Gateways as transport via Aider/Codex, deferring a custom tool runner:** Treating OpenRouter and Bifrost as model-transport layers—distinct from agent harnesses—is clean architectural separation. Building a synlynk-owned tool runner now would force you to own file-patching formats, shell sandboxing, context compaction, and provider-specific tool-calling quirks, distracting from orchestration and governance. Routing through gateway-capable harnesses (Aider and Codex first) captures gateway benefits—unified billing, fallback, and enterprise policy—without taking on tool-loop maintenance. The main risk is subtle transport incompatibilities (e.g., custom headers, rate-limit retries), which the conformance probe directly mitigates.

**Position & Recommendation**

Yes—this is the right first deliverable, and deferring a synlynk-owned tool runner is the correct decision. Ship the preflight policy enforcement and lightweight `(harness, model, route)` conformance probe first, validate OpenRouter and Bifrost through Aider and Codex, and only reconsider a native tool runner later if concrete orchestration or sandboxing requirements emerge that existing harnesses cannot satisfy.

## Synthesis
The first deliverable should prove that Synlynk can select a route that is both authorized for the job and verified to execute it. Enforce role, task, and permission eligibility in dispatch preflight, then rank only eligible candidates with fresh conformance evidence. Apply the same checks to automatic routing, explicit selections, and fallbacks. Remove duplicated routing rules from harness instructions once enforcement covers those paths, and retain harness-specific operating guidance.

Qualify a small initial set of harness × model × route combinations end to end. Verify non-interactive startup, model connectivity, permission enforcement, and job receipts and telemetry. For tool-capable routes, require a harmless tool call and a final response that demonstrates the model used the tool result. Cache evidence against the harness version, model identifier, and relevant gateway configuration. Expire it, distinguish transient outages from conformance failures, and allow fallback only to independently qualified paths within the same policy boundary.

Use Aider and Codex as the first harness candidates, with OpenRouter for Personal and OpenRouter plus Bifrost for Team and Enterprise. Admit each combination on its own evidence, including any upstream path a gateway may select. Synlynk owns authorization, route qualification, and dispatch. The harness owns the tool loop, and the gateway handles model transport.

Decision: Ship conformance-gated routing and code-enforced dispatch preflight as the first deliverable. Qualify gateway routes through Aider and Codex, and defer a Synlynk-owned tool runner until a required workflow repeatedly fails qualification because of a harness limitation that an adapter cannot resolve.

## Decision
Decision: Ship conformance-gated routing and code-enforced dispatch preflight as the first deliverable. Qualify gateway routes through Aider and Codex, and defer a Synlynk-owned tool runner until a required workflow repeatedly fails qualification because of a harness limitation that an adapter cannot resolve.

> Signatures: see 2026-12-18-reliable-execution-across-harnesses-gate-2.json
