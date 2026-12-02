# Managed Execution Nodes and Swarms: Decision

**Status:** Recommendation; no implementation authorization

**Date:** 2026-12-03

**GOVERNS goal:** `goal-256d17d6`

**Related issue:** [#2108](https://github.com/nikhilsoman/synlynk/issues/2108)

## Decision

Synlynk should operate the orchestration layer for swarms, but should not yet operate a general-purpose managed execution service on behalf of users.

The near-term product boundary is:

- Synlynk coordinates customer-owned or explicitly leased ephemeral nodes.
- Synlynk may provide scheduling, quota-aware routing, policy, evidence, and lifecycle control.
- Execution nodes remain customer-controlled or transparently isolated infrastructure leased for a bounded job.
- Synlynk does not take custody of customer source code, long-lived credentials, or arbitrary workloads as a default hosted service.
- Peer-to-peer compute is deferred; it adds an unproven operator-trust and settlement problem without evidence that it solves a current customer need.

This is a **proceed** decision for swarm orchestration and a **defer** decision for Synlynk-operated managed compute. It does not authorize implementation under this goal; any implementation still requires an approved plan.

## Why this is the right boundary

The repository has evidence for the execution problem, but not yet for the hosted-custody problem:

- The October dev-preview roadmap elevates swarm execution and public-model-quota utilization to a release-critical capability, while explicitly keeping the hosted managed-service dimension separate.
- The shipped swarm path already leases ephemeral Hetzner hosts and tears them down. The current Cloudflare fit analysis also concludes that dispatch, worktrees, and swarm leases belong on machines, not edge runtimes.
- The local-first and customer-operated paths preserve sovereignty, offline utility, and a smaller trust boundary.
- Existing roadmap gates require measured adoption, design-partner evidence, verified success, and support-load evidence before a company-operated hosted service is opened.
- No reviewed artifact supplies direct customer evidence that users will transfer source, credentials, and job custody to Synlynk rather than run their own remote nodes or use a partner.

Therefore, “users need more parallel execution” is supported; “Synlynk must own the execution infrastructure” is not.

## Options considered

| Option | Decision | Rationale |
|---|---|---|
| Customer-operated nodes | Proceed | Best fit for sovereignty, air-gapped use, customer credentials, and the existing local-first promise. Synlynk can add coordination without owning the data plane. |
| Synlynk-hosted execution | Defer | Potentially valuable for customers without infrastructure, but creates multi-tenant isolation, secrets, abuse, availability, billing, deletion, incident-response, and support obligations that current evidence does not justify. |
| Partner-provided compute | Explore later | Could reduce infrastructure ownership, but does not remove the need to validate custody, provenance, data deletion, contractual responsibility, and portability. A partner should be evaluated only against a concrete customer demand. |
| Peer-to-peer compute | Defer | Adds operator trust, confidential-code handling, artifact integrity, settlement, dispute, and abuse complexity before product-market evidence exists. |
| No swarm capability | Reject | Conflicts with the measured roadmap priority for concurrent execution and effective use of public model quotas. |

## Product and architecture boundary

The control plane may own:

- job decomposition and dispatch;
- capability and quota-aware routing;
- policy, merge authority, and effect verification;
- node registration, leases, teardown requests, and health signals;
- cost and evidence records in the canonical ledger.

The node owner or explicitly contracted infrastructure provider owns:

- the machine, OS image, network boundary, and credential injection mechanism;
- source checkout and build/test workspace during execution;
- artifact retention and deletion enforcement;
- infrastructure incident response.

The local path must remain useful without Synlynk-operated compute. Any future hosted tier must be an additive governance profile, not a forked execution architecture.

## Reopening criteria

Reopen the hosted-compute decision only when all of the following are evidenced:

1. At least five design partners or equivalent production users report a recurring job that customer-operated nodes cannot satisfy at acceptable cost or operational burden.
2. The demand is specifically for managed execution, not merely remote access, team coordination, quota scheduling, or a relay/control plane.
3. Measured swarm operation demonstrates reliable effect verification, quota circuit breakers, tenant isolation, teardown/deletion evidence, and support cost over a representative trial.
4. A threat model, data-processing boundary, pricing/margin model, and exit/portability plan are approved separately.
5. The company-level G3 adoption gate is met, or Nikhil explicitly approves reopening it with documented evidence.

Until then, the implementation priority is customer-operated and ephemeral swarm orchestration, not a hosted Synlynk execution fleet.

## Non-goals

This decision does not select a cloud provider, define pricing, create a multi-tenant service, authorize collection of customer code, or change existing dispatch behavior. It does not approve a partner integration or peer-to-peer marketplace.
