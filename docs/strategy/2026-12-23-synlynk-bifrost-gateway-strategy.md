> **Status: PROPOSAL, not approved.** Strategy draft dated 2026-12-23, shared by the owner on gh:#6096. Not approved for spec, plan or dispatch. Phase 0 answers from the customer gateway owners are still outstanding.

# Synlynk Bifrost Gateway Integration Strategy

**Status:** Draft strategy for architecture and implementation planning  
**Date:** 2026-12-23  
**Related feature request:** [Synlynk #5961](https://github.com/nikhilsoman/synlynk/issues/5961)  
**Initial environment:** a customer's internal Bifrost deployment (identity withheld; this repo is public)  
**Purpose:** Define a portable, enterprise-safe design for integrating Synlynk with Bifrost-based model gateways, MCP gateways, and skill/domain-pack distribution.

## 1. Executive summary

Synlynk should support Bifrost as an enterprise AI gateway while preserving Synlynk as the coordination and execution control plane. The gateway supplies access to models and tools under the enterprise’s identity, policy, budget, and credential controls. Synlynk supplies workflow orchestration, context assembly, harness selection, state, project governance, and its own domain knowledge.

The design rests on four separations:

1. **Harness/runtime and inference provider are different axes.** A harness such as Codex or Claude Code runs an agent. A direct provider or gateway supplies inference to a compatible caller. A gateway may also expose tools, but that does not make it a harness.
2. **Model family and enterprise model route are different identities.** A route can be a tenant-specific alias, a gateway-resolved deployment, or a fallback chain. Capability and cost decisions need route-level scope and provenance.
3. **Synlynk is canonical for Synlynk content; Bifrost can be a delivery channel.** Domain Packs and the native Synlynk skill should remain versioned at their source of truth and may be mirrored to a Bifrost Skills Repository when the target deployment supports it.
4. **Gateway configuration grants no implicit tool authority.** MCP authentication and permissions remain explicit enterprise policy decisions, independent of installing a skill or Domain Pack.

For the first customer, their internal Bifrost deployment is the first deployment profile. Personal virtual keys are for individual development; project virtual keys are for owned, shared workloads. The customer's usage guide separately directs user-facing production services to an approved direct provider account key request path. Do not override that policy by assumption.

## 2. Product goals and non-goals

### Goals

- Give Synlynk a provider abstraction that can represent direct model APIs and gateway-managed inference without conflating either with the harness runtime.
- Support a generic Bifrost connection profile, with a customer gateway example that contains no key material.
- Make model discovery, capability selection, cost estimates, routing, and capability learning aware of gateway aliases, tenant scope, and resolved routes where observable.
- Connect approved MCP servers through the gateway, preserving shared-credential and per-user OAuth behavior.
- Define how Synlynk Domain Packs and the Synlynk native skill can be versioned and optionally distributed through Bifrost’s skill marketplace.
- Make the integration portable to other Bifrost users and extensible to other gateways through provider adapters.
- Make unknown, stale, or inaccessible metadata visible rather than silently substituting a public model catalog or guessed price.

### Non-goals for the first release

- Replacing Codex, Claude Code, or another execution harness with a Synlynk-owned agent runtime.
- Assuming every harness can route its own internal model calls through Bifrost. Each harness has separate endpoint, model, and authentication support that must be validated.
- Assuming Bifrost’s exact API paths, headers, price metadata, marketplace support, or access controls match the customer deployment without checking it.
- Moving enterprise secrets, OAuth tokens, policy, or private Domain Pack material into a public package or source repository.
- Building a generic model marketplace or changing upstream provider prices.

## 3. Current evidence and confidence

### Customer usage guide (internal wiki, details withheld)

The guide states, in summary:

- Portal access requires the corporate VPN and SSO.
- The LLM proxy endpoint is `https://<gateway-host>` (withheld; recorded only in the customer's private deployment profile).
- Personal virtual keys are for individual exploration, development, prototypes, local tools, and SDK experiments. They must not be shared or used for production services.
- Project virtual keys are for team-owned, shared, service-integrated, staging, or production-oriented work that needs higher limits and clear attribution. Project key creation is restricted to eligible roles, with an initial budget cap and a manager-approved escalation process (specifics withheld; keep them in the private profile).
- The gateway makes models available across several providers. The exact live model IDs and unit rates are shown through the portal/mapping UI and are not machine-readable in the guide text reviewed.
- The MCP Registry/Gateway has approved integrations; write/update/delete tools are disabled by default. Integration names are withheld.
- MCP auth varies: shared service credentials are hidden behind the gateway; OAuth MCPs require each user to authorize through a browser. Some integrations need an additional SSO authorization.
- The guide says user-facing production services should request and use the approved direct provider account key rather than assuming a gateway virtual key is approved for that purpose.

The guide does **not** establish the deployed Bifrost version/edition, exact inference paths and auth header, catalog/pricing API availability, whether resolved upstream routes are visible, or whether Skills Repository/marketplace is enabled in customer.

### Bifrost product documentation (public docs reviewed 2026-12-17)

Bifrost docs describe a Skills Repository with immutable versioned Agent Skills, supporting files, and marketplace registration for compatible clients including Claude Code and Codex. Marketplace serving requires a configured external client URL and Git on the Bifrost server. The docs also describe gateway features such as virtual keys, scoped model lists, aliases, per-key/model pricing overrides, governance, project budgets, and MCP controls. Those product capabilities are not proof that the customer deployment exposes or enables each one; deployment/version/license validation remains required.

### Existing Synlynk design context

This strategy extends rather than replaces existing Synlynk concepts:

- [Harness² architecture mapping](https://github.com/nikhilsoman/synlynk/blob/main/docs/architecture/harness-squared-mapping.md) separates harness configuration, agent runtime, context assembly, task spec, verification, and telemetry. The gateway belongs in provider configuration/identity and telemetry interfaces, not in the definition of a harness.
- [BS-7 skill-pack interoperability design](https://github.com/nikhilsoman/synlynk/blob/main/docs/superpowers/specs/2026-06-27-bs7-skill-pack-interoperability-design.md) treats Synlynk as the process/state layer and skill packs as application/domain expertise modules. It calls for instruction coexistence and scoped context injection.
- [Model-aware capability scoring design](https://github.com/nikhilsoman/synlynk/blob/main/docs/superpowers/specs/2026-06-14-model-aware-capability-scoring-design.md) anchors capability evidence to a model version and domain coordinate. Gateway support should extend its identity chain with gateway and route provenance.
- [Generalized Domain Framework brainstorm](https://github.com/nikhilsoman/synlynk/blob/main/docs/brainstorm/2026-11-28-generalized-domain-framework.md) envisions versioned Domain Packs and a Domain Graph. Gateway capability requirements and MCP prerequisites can become pack metadata, while actual authorization remains with the enterprise gateway.

## 4. Terminology and identity model

Use separate identifiers for separate responsibilities.

| Concept | Meaning | Example |
|---|---|---|
| Harness/runtime | Program in which an agent session executes | Codex CLI, Claude Code |
| Inference provider | Direct API or gateway that serves model inference | OpenAI API, Customer Bifrost |
| Gateway deployment | A concrete gateway installation and tenant boundary | Customer Bifrost dev environment |
| Gateway credential scope | Identity/budget boundary for calls | Personal VK, project VK, workload identity |
| Requested model ID | Name sent by the client | `example-code-fast` (illustrative alias) |
| Resolved route | Provider/model/deployment actually selected, if exposed | Bedrock deployment A (illustrative only) |
| Model family/version | Upstream model identity when known | `provider/model-version`; unknown if not exposed |
| MCP server/tool | Capability exposed to an agent by a gateway | Chat MCP / read channel history |
| Domain Pack | Versioned domain expertise and references for Synlynk | `media/transcoding` |
| Agent Skill | Harness-readable procedural instructions | Synlynk native skill or a Domain Pack skill wrapper |

Do not use one model string as all of: harness name, requested alias, upstream family, and effective route. Store these as different fields with provenance.

## 5. Target architecture

```mermaid
flowchart LR
  H[Agent harness / client] --> S[Synlynk coordination layer]
  S --> C[Provider and route selection]
  C -->|direct API| D[Direct provider adapter]
  C -->|gateway API| G[Bifrost gateway adapter]
  G --> M[Enterprise model catalog and policy]
  G --> U[Upstream providers / deployments]
  H -->|MCP protocol| MG[Bifrost MCP Gateway]
  MG --> T[Approved MCP servers]
  P[Synlynk Domain Pack source] -->|versioned publish / mirror| R[Bifrost Skills Repository]
  P -->|install/cache| W[Workspace Domain Graph]
  S --> TEL[Usage, cost, quality, and route telemetry]
  G --> TEL
```

The gateway adapter should encapsulate endpoint conventions, auth references, catalog retrieval, route metadata, and gateway-specific usage fields. A shared provider interface should expose the common behavior Synlynk needs. Direct providers and gateway-specific functionality remain separate adapters so Synlynk does not mistake an OpenAI-compatible HTTP surface for proof of feature parity.

### Integration modes

**Mode A — Synlynk-owned model calls through Bifrost.** Synlynk or one of its own services uses a compatible SDK configured with the gateway endpoint, key, and selected model/alias. This is the most controllable initial inference integration, subject to confirming customer endpoint path and auth.

**Mode B — Harness-owned model calls through Bifrost.** A harness is configured to use a custom endpoint, model, and credential. This must be opt-in and verified separately for each harness and Bifrost route. OpenAI-compatible proxying does not guarantee that a proprietary harness supports custom endpoints, or that all its features work through that route.

**Mode C — MCP access through Bifrost.** The harness/client connects to the gateway’s MCP surface using the configuration block provided by customer gateway. The gateway may use a shared upstream credential or an OAuth identity bound to the individual user. This mode is independent of inference routing.

**Mode D — Skill/Domain Pack installation.** A skill-aware client installs a Synlynk skill or Domain Pack from the canonical source or an optional Bifrost Skills Repository marketplace. This does not configure inference or authorize MCP tools by itself.

## 6. Synlynk provider and gateway abstractions

### Provider taxonomy

Use a `provider_kind` or equivalent discriminator:

- `direct`: frontier/vendor API with vendor-owned endpoint/auth/model IDs.
- `gateway`: enterprise or hosted router with its own endpoint, credentials, catalog scope, policy, routing, and usage attribution.

Then model gateway product identity separately, such as `gateway_type: bifrost`. Other adapters (LiteLLM, OpenRouter, or future gateways) can implement the common contract, while declaring only the capabilities they actually expose.

The harness registry remains distinct. A harness may use its native subscription, a direct API key, or a gateway endpoint if that harness supports it. Model dispatch must not silently change the runtime executable.

### Proposed provider contract

A provider adapter should offer capability methods conceptually equivalent to:

- `probe()` — reachability and auth health, without logging secrets.
- `list_models(scope)` — models available to the current credential/project, if supported.
- `get_model_details(model_id, scope)` — capability and price metadata, with provenance.
- `resolve_route(requested_model, task, scope)` — route/alias metadata if the gateway exposes it; otherwise return unresolved.
- `invoke(request)` — perform an inference call with normalized response and usage metadata.
- `normalize_usage(response, headers, trace)` — report token, cache, image/audio, or other units accurately.
- `get_usage_window(scope)` — optional usage/budget visibility if an authorized API exists.

A missing method or inaccessible endpoint should return `unsupported` or `unknown`, not synthetic success or a guessed value.

### Example configuration (illustrative schema only)

Exact keys and CLI are proposed, not existing Synlynk interfaces:

```yaml
providers:
  customer_bifrost:
    kind: gateway
    gateway_type: bifrost
    base_url: https://<gateway-host>
    auth:
      type: bearer_virtual_key
      key_env: BIFROST_VIRTUAL_KEY
    catalog:
      mode: live_if_available
      scope_ref: personal
    model_aliases:
      coding_fast: <alias copied from the authorized customer model mapping>
    usage:
      pricing_source: gateway_if_available
      fallback: unknown
```

The key is supplied through environment injection or an approved secret store. It must never appear in `.synlynk/config.json`, source control, shell transcripts, diagnostic bundles, or logs. A project deployment uses a separate project key/secret reference and explicit project scope. Do not commit real model names/rates until verified in the customer portal.

## 7. customer gateway onboarding, authentication, and key use

### Human onboarding

1. Connect to the corporate VPN.
2. Log in to the customer gateway portal through SSO.
3. Confirm the user's customer gateway role grants personal key and MCP access; project-key permissions are separately restricted.
4. Create/copy a virtual key in the portal. Save it in local approved secret storage or the team's approved service secret manager.
5. Configure Synlynk/client with the endpoint, model alias, and secret reference; run a health probe.
6. Confirm usage appears under the expected personal or project attribution in the portal.

### Personal virtual key

Use for an individual engineer's local experimentation, prototypes, tool/SDK development, and evaluation. The owner remains the human. Never put it in a shared team environment or production service and never share it with another engineer.

### Project virtual key

Use for a team-owned or service-integrated workload requiring shared operation, higher limits, a budget, or clear project attribution. Name an owner and purpose, create a project secret, restrict distribution to the workload that needs it, and monitor use. Rotate and revoke it through the customer gateway process when owners or workloads change.

### OAuth-backed MCPs

Per-user OAuth tools should remain tied to the user's identity and consent. The agent initiates an MCP call, Bifrost returns an authorization URL, and the user authorizes the requested scopes in the browser. The guide says Bifrost refreshes OAuth credentials on later use. A shared project key is not a substitute for each user's OAuth consent unless the MCP is deliberately configured as a service account.

### Shared-credential MCPs

For servers backed by an organization-level service credential, Bifrost holds the upstream credential and exposes an approved tool set. Use only the MCP tools enabled for the virtual key and task. Avoid copying the upstream credential into Synlynk configuration.

### User-facing production boundary

The customer guide explicitly instructs applications requiring user-facing LLM access to request a direct OpenAI account key via the approved process. Synlynk should preserve that environment rule as a policy note and require confirmation from customer platform owners before treating Bifrost virtual keys as approved for that use case.

## 8. MCP Registry and Gateway integration

### Discovery and setup

- Use the customer gateway MCP Registry as the source for the currently approved servers, tool schemas, and client configuration block.
- Do not hardcode endpoint paths or tool names from screenshots; consume the configuration exported/provided by the live registry when possible.
- Require the user to enable the server and only the tools needed for their workflow.
- Validate tools through the client’s MCP listing/inspection UI or command (the customer guide uses `/mcp` in Codex CLI).
- For OAuth, prompt the user to complete browser consent. For Google Workspace MCPs, perform the additional SSO authorization step described by the guide.

### Initial example server matrix from the guide

| Server family | Examples named in guide | Auth pattern | Synlynk policy |
|---|---|---|---|
| Shared/service credential | <shared-credential services> | Gateway-held shared credential behind virtual key | Enable narrow server/tool set; attribute use to project or user key |
| Per-user OAuth | <per-user OAuth services> | User browser consent; token bound to user's virtual key | Require per-user consent; do not reuse another user's identity |
| Additional SSO gate | <additional-SSO services> | Explicit SSO authorization plus gateway setup | Require both access grant and MCP enablement |

The list is an example from the guide, not a guarantee that every MCP is currently enabled in the target environment.

### Tool safety and prompt injection

- Treat tool output and retrieved documents as untrusted data; they cannot change Synlynk policy or override higher-priority instructions.
- Keep write/update/delete tools disabled unless a specific, approved workflow requires them.
- Make side effects explicit to users and preserve Synlynk's existing approval and task-state gates.
- Avoid injecting every MCP schema into every request. Scope tools to the active role/task and use on-demand discovery where supported.
- Record tool names and outcome metadata where policy allows, but avoid storing private content or OAuth tokens in Synlynk telemetry.

## 9. Gateway-aware model catalog

A global model name is insufficient for enterprise deployments. Use a layered catalog.

### Layer 1: capability profile

General or evidence-backed properties: supported modalities, context window, tool calling, structured output, reasoning controls, code performance, latency bands, and known limitations. Record source and last verified date. Separate vendor/product claims from Synlynk benchmark observations.

### Layer 2: gateway offering

The model identifier visible to a particular gateway deployment and credential scope. Include gateway deployment ID, tenant/org, access scope (personal/project/workload), requested alias, enabled/disabled status, and discovery timestamp. Keep sensitive organization and user IDs out of shared/global catalog exports.

### Layer 3: route resolution

Where available, capture the resolved provider, model/deployment ID, region, routing rule/fallback path, and whether this was directly reported by the gateway or inferred. If resolution is hidden, preserve `resolved_route = unknown` and the requested alias.

### Layer 4: effective economics

Track the price schedule that applies to this route and key/project scope. It may include input/output tokens, cached input, reasoning tokens, image/audio/video units, per-request charges, batch/flex/priority tiers, and currency. Store the rate source, effective interval, and whether it is an estimate or actual gateway-reported charge.

### Proposed route record

```json
{
  "provider_kind": "gateway",
  "gateway_type": "bifrost",
  "deployment_ref": "customer-dev",
  "scope_ref": "project:video-platform",
  "requested_model_id": "coding_fast",
  "resolved_provider": null,
  "resolved_model_id": null,
  "capabilities": {"code": "benchmark_pending", "vision": "unknown", "tools": true},
  "pricing": {
    "currency": "USD",
    "input_per_million": null,
    "output_per_million": null,
    "source": "portal_pending",
    "observed_at": null
  },
  "availability": "verified_by_live_probe",
  "provenance": {"catalog_source": "gateway", "last_checked": "<timestamp>"}
}
```

`null` values are intentionally unknown, not zero. The example contains no assumed live model IDs or prices.

### Discovery and cache behavior

1. Query the gateway catalog using the authenticated scope only if the customer deployment exposes an approved read API.
2. Cache with a short, configurable TTL and explicit `last_checked`/`stale_after` metadata.
3. Keep a human-curated override for missing capabilities and prices; store who/what source confirmed it.
4. Never let a global catalog imply that an alias is enabled for a given key.
5. On auth or catalog failure, report stale/unknown state and allow only explicitly configured known-safe routes. Do not silently fall back to an unapproved provider.

## 10. Cost and unit economics

### Cost calculation

For token-priced dimensions, use:

`estimated_cost = Σ(quantity_i × effective_rate_i) + per_request_or_media_charges`

where each quantity/rate pair is specific to the route and applicable price schedule. Example only: if a verified route charges `r_in` per million input tokens and `r_out` per million output tokens, a request with `T_in` and `T_out` costs `(T_in × r_in + T_out × r_out) / 1,000,000`. Cached tokens and non-token modalities use their own dimensions. Do not add prices from an upstream vendor sheet to gateway usage when the gateway’s own rate is available; that would double-count or misstate the enterprise charge.

### Source precedence

1. Actual per-request charge reported by the gateway, if exposed and authoritative.
2. Effective route/key/project pricing returned by gateway configuration or portal.
3. Approved, dated enterprise rate card.
4. Public upstream list price as a clearly labeled comparison only, never as the customer charge.
5. If none exists: show unknown, not `$0` and not an inferred estimate.

### Separate usage, billed cost, and subscription cost

Synlynk’s existing measurement ledger tracks harness/model identity and cost. Extend it to distinguish:

- token/unit usage from a request;
- estimated API cost from a known rate schedule;
- actual gateway-reported billed amount, where available;
- personal/project budget consumption from the gateway portal;
- harness subscription amortization from API gateway charges.

Do not treat a user’s flat harness subscription as per-request API cost, or count a gateway-internal upstream charge and the enterprise gateway charge twice.

### Decision examples

- A local prototype under a personal key can compare cheaper eligible aliases and show an estimated cost, while still honoring that user’s model allowlist.
- A CI workflow uses a project key and project-scoped catalog. It may select a lower-cost route only if the route meets required capabilities and project policy.
- If the gateway alias routes to multiple upstreams and does not expose the resolved route, Synlynk can report the requested alias and gateway-reported usage, but must not attribute capability scores to an upstream model it cannot identify.

## 11. Capability scoring and routing implications

Extend the model-aware capability identity chain with gateway/route fields:

`harness + provider_kind + gateway_deployment + credential_scope + requested_model + resolved_route? + model_version? + domain coordinate + phase`

Keep the Synlynk score design’s model-at-dispatch/model-at-completion distinction. Add gateway-reported `requested_model_id`, `resolved_model_id`, and `route_policy_id` only where available. If routing can switch models mid-run or across requests, mark the sample as mixed-route and exclude it from narrow per-model comparisons unless the scoring design explicitly models mixtures.

Capability inheritance should be conservative:

- If gateway alias resolution is exact and stable, map to an upstream family/version when the gateway reports it.
- If only an alias is known, score the alias within that deployment/scope; do not borrow a frontier model’s score by name similarity.
- If an alias routes to a hidden or changing set, attach scores to the alias + policy revision and reduce confidence.
- Cold-start recommendations use explicit task requirements and cost limits, not fabricated benchmark history.

Routing selection should consider, in order: policy eligibility, capability requirements, empirical quality/confidence, effective cost, latency, and availability. A cheaper but unverified alias should not outrank a known route for a critical workflow solely due to estimated price.

## 12. Synlynk skills and Domain Packs

### Responsibility split

- **Synlynk native skill:** Explain Synlynk’s command/workflow semantics and coordination model. It is provider-neutral and may tell users how to invoke Synlynk capabilities.
- **Domain Pack:** Domain-specific workflows, concepts, references, schemas, tool prerequisites, and graph associations, following Synlynk’s generalized Domain Framework.
- **Bifrost setup guide/profile:** Explain/configure a Bifrost deployment: endpoint, model alias discovery, auth secret reference, MCP registry, and troubleshooting. customer details belong in a customer profile, not the generic skill.

Do not publish two skills merely because there are two technical layers. Publish a distinct Bifrost setup skill only if users have a standalone setup workflow. Otherwise ship Bifrost adapter docs/config with Synlynk and let Domain Packs declare optional gateway prerequisites.

### Domain Pack manifest (proposed)

```yaml
schema_version: 1
pack:
  id: media.transcoding
  version: 1.0.0
  title: Media Transcoding
  description: Domain expertise for encoding and delivery workflows
  compatibility:
    synlynk: ">=X.Y"
  content:
    skill: SKILL.md
    references: [references/]
  requirements:
    gateways: [bifrost]
    model_capabilities: [long_context, code]
    mcp_servers_optional: [<service-a>, github]
  permissions:
    requested_mcp_tools: ["<tool ids supplied by target registry>"]
```

This schema is illustrative. Pack requirements are advisory declarations. Installation must not auto-enable a model, MCP server, or privileged tool.

### Canonical source and mirrors

Keep source, review, and release tags in the Synlynk-controlled repository/registry. Publish immutable versions to other channels through a controlled release job. Bifrost Skills Repository can be an optional mirror/marketplace for enterprise clients that support it. Keep pack ID/version stable across channels, and record the source commit and release digest in metadata. A manual upload is acceptable for a pilot but not the long-term source of truth.

Bifrost’s public docs say marketplace and download URLs may be accessible without dashboard credentials. Before publishing, verify network reachability and access controls in the target deployment. Put only non-secret, approved content in the marketplace. Private enterprise packs require an access-control design that actually protects downloads, not only the dashboard editor.

## 13. Personal and project key use by Synlynk workflow

| Synlynk use | Recommended customer credential | Notes |
|---|---|---|
| `synlynk init`, local experiments, model evaluation by an engineer | Personal VK | Individual ownership; local secret manager; no sharing |
| Local agent calling personal OAuth MCP | Same user’s personal VK plus browser consent | Preserves per-user identity |
| Team demo or shared internal workflow | Project VK if the project owner approves | Named purpose, budget, owner; avoid depending on one engineer’s personal key |
| CI, scheduled automation, or service-integrated task | Project/service credential stored in approved secret manager | Verify service use is allowed, use least privilege, monitor budget and usage |
| User-facing production product | Follow customer guide: approved direct OpenAI key request path | Do not assume virtual key approval; confirm with customer owners |

The guide’s project-key initial budget cap and escalation process are environment-specific details. Keep those in the customer profile, with a last-verified date, rather than in generic Synlynk defaults.

## 14. Observability, privacy, and security

### Secret handling

- Configuration stores environment-variable or secret-manager references only.
- Redact authorization headers, keys, OAuth tokens, callback URLs containing secrets, and key-bearing error payloads.
- Do not write secrets into agent context, issue bodies, screenshots, logs, crash reports, cost ledgers, or Domain Packs.
- Provide key rotation and revocation guidance; never require a user to paste a key into a chat or ticket.

### Data handling

- Let the enterprise gateway enforce provider, data-retention, and content logging rules.
- Synlynk telemetry should retain minimum request metadata needed for attribution and capability scoring. Content capture should be explicitly configured and off by default unless the organization has approved it.
- Record gateway deployment and scope identifiers with privacy controls; do not export one enterprise’s model names, prices, logs, or performance samples into another tenant’s shared pack/catalog.

### Auditability

For each request, retain where allowed: provider/gateway type, deployment identifier, credential scope class (not secret), requested alias, resolved route if exposed, usage, cost source, request status, timestamps, and a correlation ID. Store key IDs only if approved and non-secret. Preserve enough evidence to distinguish gateway estimation from actual charge.

### Failure handling

- Auth denied: surface a safe error and link to the gateway SSO onboarding steps; do not retry with a different credential.
- Model unavailable: refresh live catalog or use only a pre-approved fallback route.
- Budget exhausted: stop or request an owner-approved budget increase; do not silently move to a personal key.
- MCP OAuth expired: trigger the user’s reauthorization flow; do not switch to a shared account.
- Gateway outage: apply only configured, policy-approved fallback. Report the provider actually used.
- Unknown price/capability: show unknown and avoid unsupported cost optimization claims.

## 15. Example end-to-end scenarios

### A. Engineer prototypes a Domain Pack locally

1. Engineer connects VPN and creates a personal VK in customer gateway.
2. Synlynk reads `BIFROST_VIRTUAL_KEY` from local secret storage and probes the configured endpoint.
3. The engineer checks the live model list available to that key and selects an alias suitable for coding.
4. The engineer optionally enables a registry service or GitHub MCP tools through the registry, checks the exposed tools, and completes OAuth if applicable.
5. Synlynk records requested model, gateway deployment, personal scope class, usage, and pricing provenance; it does not copy token content into the Domain Pack.

### B. Team runs a shared CI analysis

1. The project owner provisions a project VK and stores it in the approved CI secret manager.
2. The Synlynk project profile selects the project alias and budget scope; personal credentials are not used as fallback.
3. Only read-only MCP tools required for analysis are enabled.
4. The run records project attribution and gateway usage. If cost rates are unavailable, it reports token counts and marks monetary cost unknown.
5. Budget exhaustion fails clearly with the project owner escalation path.

### C. Publish a Domain Pack through Bifrost

1. Domain Pack changes are reviewed and versioned in the Synlynk canonical repository.
2. CI validates schema, links, secret scanning, and compatibility metadata.
3. An approved release job mirrors that immutable version into the target Bifrost Skills Repository if enabled.
4. Compatible clients install the pack from the internal marketplace.
5. The pack may name MCP prerequisites, but the gateway administrator/user separately enables servers and tools. No authorization is silently granted by installing the pack.

### D. Select between two gateway aliases

A task requires code reasoning and a maximum project budget. Synlynk filters out aliases unavailable to the project key, then compares verified capabilities and empirical Synlynk scores, then effective cost and latency. If one alias has unknown price or hidden fallback routing, Synlynk labels the uncertainty and does not call it the cheapest route. The recommendation records which scope and catalog snapshot it used.

## 16. Delivery plan

### Phase 0 — Environment discovery and owner validation

Obtain access to the live portal and verify endpoint path, auth header, supported API formats, catalog APIs, model identifiers, route resolution, pricing fields, usage export, project scope, MCP endpoint/config, OAuth behavior, and Skills Repository availability. Capture dated evidence without copying any keys.

### Phase 1 — Architecture and contracts

Approve the provider taxonomy and adapter contract. Define the catalog/route/cost schema and how it extends capability scoring. Define Domain Pack manifest compatibility with the generalized Domain Framework and skill-pack coexistence rules. Record decisions in a design spec before implementation planning.

### Codex gateway smoke test

Add a named profile to `.synlynk/workspace.json`:

```json
{
  "gateway_profiles": {
    "generic": {
      "base_url_env": "GATEWAY_BASE_URL",
      "api_key_env": "GATEWAY_API_KEY",
      "model": "your-gateway-model-alias"
    }
  }
}
```

Set the referenced environment variables before running
`synlynk doctor --gateway-smoke generic`. The base URL must point to the
gateway's OpenAI-compatible API root, where Codex can call the Responses API.
Omit `api_key_env` for a gateway that requires no authentication. The check
sends one short prompt, reports a warning with exit code 0 when the profile
is unconfigured or the gateway is unreachable, and exits 1 on other failures.

### Phase 2 — Read-only customer profile and local inference proof

Implement/configure health probe and live model-list discovery if supported. Test one non-sensitive inference call through the approved API surface using a personal VK. Validate usage attribution and error handling. Do not yet route all harnesses through it.

### Phase 3 — MCP client integration

Test one shared-credential MCP and one OAuth MCP, including SSO-gated Google Workspace only if authorized. Verify least-privilege tool filtering, reconnect/refresh, and user identity attribution. Document supported clients and limitations.

### Phase 4 — Cost and model-aware capability integration

Ingest effective price metadata if available; otherwise implement explicit unknown and curated override paths. Extend run telemetry and capability scoring with gateway/route identity. Validate alias change, route fallback, and stale catalog behavior.

### Phase 5 — Domain Pack publish pilot

Publish one non-sensitive Domain Pack version to a test Bifrost Skills Repository if available. Verify client marketplace install, version pin/update/rollback, private-network reachability, and access controls. Keep canonical Synlynk release as the source of truth.

### Phase 6 — Generalize and document

Extract endpoint/auth/catalog/MCP settings into a reusable Bifrost profile. Test a second non-customer Bifrost deployment or a mock fixture to verify no customer assumptions leak into core. Add other gateway adapters only as independently scoped work.

## 17. Acceptance criteria for implementation

1. Provider and harness identities are separate in configuration, telemetry, and docs.
2. The generic Bifrost adapter/profile contains no customer-specific secrets or fixed model IDs.
3. The customer profile captures endpoint, supported auth, key scope, model mapping, MCP setup, and customer-only policy with a verification date.
4. A health probe returns clear VPN/DNS/TLS/auth/API diagnostics while redacting sensitive values.
5. Catalog entries distinguish provider family, requested alias, deployment/route, scope, availability, and freshness; unknown fields remain unknown.
6. Cost estimates identify the rate source and dimensions; actual charge and estimate are separate; absent pricing does not become zero.
7. Capability scores are attributable to the correct harness, gateway deployment, requested alias, resolved route/model where available, domain, and execution phase.
8. MCP tools remain governed by gateway policy; OAuth consent is user-specific; install of a skill/pack grants no extra tools.
9. Personal keys are never shared or used as silent fallbacks for project/service workloads. Project key use has explicit owner, purpose, budget, and secure storage.
10. Domain Packs have a canonical Synlynk source/version and may publish to Bifrost as an optional distribution mirror.
11. Bifrost marketplace rollout validates deployment support, network reachability, download access control, and client compatibility.
12. Failure modes are tested for expired/revoked key, forbidden model, stale catalog, exhausted budget, MCP permission denied, expired OAuth, and gateway outage.
13. Documentation separates verified customer facts, generic Bifrost product behavior, and remaining deployment questions.

## 18. Open questions for customer gateway/Bifrost owners

### Inference and catalog

- What is the exact OpenAI-compatible base path and auth header expected by the live customer endpoint?
- Which API formats and request features are supported in the deployed version (Chat Completions, Responses, Anthropic-compatible, streaming, tools, structured output, embeddings, multimodal)?
- Is there a user-key-scoped model list/details endpoint? What permissions are required?
- Does the catalog expose model capabilities, aliases, upstream provider/model IDs, context lengths, and route/fallback identity?
- Are effective prices available per model/key/project, including cached and multimodal units? Are rates USD and do they reflect customer charge or upstream list price?
- Can usage records be queried/exported with user/project attribution and request correlation IDs?

### Keys, governance, and production use

- What is the precise supported flow for service workloads and secret rotation?
- Does a project VK preserve project-level budget and model allowlists in all API surfaces?
- Does customer permit project keys in CI and scheduled jobs, and are there environment-specific rate limits?
- Confirm the guide’s direct OpenAI key boundary for user-facing production systems and any approved exception process.

### MCP

- What is the canonical MCP gateway endpoint and client config format per supported client?
- Which MCP tools are available to each key class, and can Synlynk query the allowlist without administrative permissions?
- How do OAuth user identity, key ownership, refresh, revocation, and offboarding interact?
- Which additional SSO approval applies to Google Workspace MCPs?

### Skills Repository / marketplace

- Is the customer deployment version/license equipped with Bifrost Skills Repository and marketplace serving?
- Can an enterprise-only marketplace be placed behind VPN/SSO, and do download endpoints require authentication?
- Can CI publish immutable versions through an API with least-privilege credentials?
- Which clients have been tested against the customer marketplace URL?
- What content review, retention, and ownership rules apply to skills and Domain Packs?

## 19. Risks and mitigations

| Risk | Why it matters | Mitigation |
|---|---|---|
| Treating all gateways as equivalent | Catalog, pricing, alias, tool, and governance features vary | Shared provider contract plus explicit adapter capability flags |
| Assuming OpenAI compatibility means harness compatibility | Some harnesses do not allow custom endpoints or lose provider-specific features | Validate per harness; support Synlynk-owned calls first |
| Incorrect cost estimates | Gateway rates may differ from public upstream prices; aliases may route dynamically | Scope rates, store provenance, keep unknown as unknown, reconcile with actual usage |
| Misattributed capability scores | Hidden route/fallback causes model identity ambiguity | Store requested/resolved identity separately; mark mixed/unknown route and lower confidence |
| Credential leakage | Personal/project keys and OAuth tokens grant paid or data access | Secret references, redaction, scanner, no keys in packs/issues/context |
| Domain Pack grants mistaken for access | Installing guidance may be interpreted as enabling tools | Separate pack prerequisites from explicit MCP consent and gateway policy |
| Marketplace exposure | Bifrost skill downloads may be public/reachable independently of dashboard login | Verify deployment access controls; publish only approved non-secret content |
| customer-specific assumptions become core behavior | Prevents portability to other enterprises | Keep customer values in a dated deployment profile and test a second Bifrost deployment |
| Conflicting instruction surfaces | Synlynk and skill packs may issue competing authority | Extend BS-7 precedence/fencing, scope pack injection to task/domain |

## 20. Decisions recommended

1. **Adopt `GatewayProvider` as a provider type, separate from harness/runtime.** Add Bifrost as the first specialized adapter.
2. **Make gateway route identity first-class in model catalog, cost, and capability telemetry.** Keep requested alias and resolved route/model separate.
3. **Treat live gateway catalog and pricing as scoped evidence, not global truth.** Preserve explicit unknown/stale states.
4. **Keep Synlynk native skill provider-neutral.** Domain Packs carry domain knowledge; optional Bifrost setup guidance carries gateway setup.
5. **Use Bifrost Skills Repository as an optional distribution mirror, not the canonical source.** Confirm customer marketplace availability and download access controls before rollout.
6. **Preserve personal/project key boundaries and the customer production policy.** Never fall back from a project credential to a personal credential silently.
7. **Build in phases, beginning with discovery and a single local inference probe.** Do not route every agent harness through Bifrost until independently validated.

## 21. References

### Internal / Synlynk

- Customer usage guide (internal wiki; link withheld because this repo is public)
- [Synlynk feature request #5961](https://github.com/nikhilsoman/synlynk/issues/5961)
- [Harness² architecture mapping](https://github.com/nikhilsoman/synlynk/blob/main/docs/architecture/harness-squared-mapping.md)
- [BS-7 skill-pack interoperability design](https://github.com/nikhilsoman/synlynk/blob/main/docs/superpowers/specs/2026-06-27-bs7-skill-pack-interoperability-design.md)
- [Model-aware capability scoring design](https://github.com/nikhilsoman/synlynk/blob/main/docs/superpowers/specs/2026-06-14-model-aware-capability-scoring-design.md)
- [Generalized Domain Framework brainstorm](https://github.com/nikhilsoman/synlynk/blob/main/docs/brainstorm/2026-11-28-generalized-domain-framework.md)

### Bifrost

- [Bifrost documentation index](https://docs.getbifrost.ai/llms.txt)
- [Bifrost Skills Repository](https://docs.getbifrost.ai/features/skills-repository)
- [Bifrost v1.5.0 changelog](https://docs.getbifrost.ai/changelogs/v1.5.0) — examples of scoped catalogs, model aliases, pricing overrides, MCP permissions, and governance capabilities; verify deployment/version applicability.
