# Managed Execution Nodes and Swarms — Product Boundary Design

**Status:** Draft for Nikhil review; not approved for planning or implementation
**Date:** 2026-12-03
**Issue:** [gh:#2108](https://github.com/nikhilsoman/synlynk/issues/2108)
**Role:** Architect
**Story:** `story-6e0ecd2d`

## 1. Decision in one sentence

Synlynk should support a managed execution product, but its first admissible form is a fresh, single-tenant, scale-to-zero VM lease operated by Synlynk through the same runner protocol as customer-owned fleets; shared execution hosts, a P2P compute market, and an always-on opaque "swarm service" are rejected.

This document decides the product and trust boundary. It does not approve a plan, implementation ticket, provider account, price, or launch.

## 2. Intent and user moment

The user has already described the desired strategic direction as a managed autonomous service that can operate projects, fleets, and swarms for enterprises and founders. The concrete operational moment is narrower: an operator has an approved milestone with parallel work available, but does not want a laptop, a personally administered VPS, or a GitHub Actions runner to stay online while the work executes. They want to authorize a bounded outcome, see its progress and maximum cost, receive verified artifacts, and have the execution environment disappear.

The product is not "more agents" by itself. A managed swarm is a responsibility transfer. Synlynk accepts responsibility for provisioning and destroying compute, enforcing the approved execution envelope, metering infrastructure use, preserving evidence, and responding to an execution incident. The customer retains authority over the work objective, repository scope, irreversible actions, budget, and acceptance of results.

Success means the managed path removes infrastructure operation without weakening the sovereignty and evidence properties of the customer-owned path.

## 3. Current evidence and constraints

This brainstorm starts from the current repository rather than the 2026-10-07 handoff alone.

- Issue #2108 deliberately separates managed execution from the broader swarm mechanics in #1326 and from team governance in #1403.
- The approved 2026-11-18 Hetzner swarm design and the shipped `synlynk swarm lease` path establish ephemeral VM leasing, scale-to-zero teardown, runner receipts, and a FinOps event seam for customer-owned infrastructure.
- The editions boundary classifies local/customer-owned swarm execution as Core and Synlynk-funded cloud provisioning as Hosted. Managed execution is therefore an optional hosted capability, not an edition entitlement.
- The relay is transport and presence. It can carry commands, telemetry, and artifacts, but operating a relay does not mean Synlynk is executing customer code. Conversely, a managed node remains managed execution even when it connects through a customer-operated relay.
- The canonical project ledger remains on the operator's workstation or hosted workstation. A runner receives a bounded projection and returns evidence; it does not become a second canonical `state.db`.
- Law 0 requires tenant isolation and secret protection. Law 1 preserves human authority and attributed app identities. Law 2 requires independently verifiable effects. Law 3 requires budget bounds and cost traceability.

## 4. Goals, non-goals, and anti-goals

### Goals

1. Let a customer execute a bounded milestone without owning or supervising the worker infrastructure.
2. Preserve protocol parity between local, customer-owned remote, and Synlynk-operated nodes so workload placement is a policy choice rather than a forked product.
3. Make trust, data movement, cost ceiling, retention, and teardown visible before execution.
4. Isolate every customer lease at a VM boundary and scale it to zero after completion, cancellation, timeout, or loss of control-plane contact.
5. Return signed, attributable receipts for execution, verification, cost, artifact provenance, and destruction.
6. Allow customer-owned remote fleets to remain a first-class alternative with no artificial capability penalty.

### Non-goals

- Designing the task decomposition or agent-coordination algorithm covered by #1326.
- Replacing the relay, hosted workstation, GitHub, or the local canonical ledger.
- Selecting a cloud provider or committing to Hetzner for the hosted commercial service.
- Defining final prices, margins, tax handling, credits, or refund policy.
- Supporting arbitrary long-lived production workloads, GPU training, customer traffic, or general-purpose hosting.
- Building an open marketplace where third parties sell compute to Synlynk users.

### Anti-goals

The design fails even if jobs run successfully when any of the following is true:

- two customer leases share a kernel, mutable filesystem, credential namespace, or warm worker;
- a user cannot tell whether compute is customer-owned or Synlynk-operated before dispatch;
- Synlynk can exceed a customer-approved maximum charge through retries or orphaned resources;
- model or Git credentials are copied into general telemetry, retained by default, or reused across leases;
- the hosted path gains proprietary orchestration semantics that make customer-owned fleets second-class;
- a relay subscription is presented as permission to execute code;
- a successful worker self-report is accepted as proof of merge, release, deployment, or destruction.

## 5. Options considered

### A. Customer-owned nodes only

Synlynk provides orchestration while the customer owns the cloud account, credentials, runner, and bill. This is the strongest sovereignty posture and is already the baseline. It does not solve the user moment for people who do not want to administer infrastructure or keep a controller online.

**Disposition:** Keep as a first-class product path, but not the only path.

### B. Synlynk-operated, single-tenant ephemeral leases

Synlynk provisions a fresh VM for one workspace lease, delivers a signed execution envelope, observes it through a control channel, collects bounded outputs, and destroys the VM. The same worker contract is deployable in a customer account.

**Disposition:** Recommended managed product boundary.

### C. Shared warm execution pool

Multiple tenants run as containers or processes on long-lived hosts. This reduces cold-start latency and may improve utilization, but expands the isolation surface, creates data-remanence and noisy-neighbor risk, and requires a stateful bin-packing service before demand has been demonstrated.

**Disposition:** Rejected. A future reconsideration requires its own security design and measured demand that cannot be served economically by single-tenant leases.

### D. Third-party or P2P compute marketplace

Untrusted operators provide nodes and Synlynk brokers settlement. This adds operator provenance, abuse response, artifact confidentiality, jurisdiction, supply quality, and dispute resolution to the core execution problem.

**Disposition:** Rejected for the foreseeable roadmap. Infrastructure partnerships may exist behind Synlynk's accountable service boundary, but customers are never silently placed on peer-operated machines.

### E. No managed compute; infrastructure partner referral only

Synlynk could stop at templates and affiliate links. This avoids operational liability but leaves the responsibility transfer—and therefore the managed autonomous-project proposition—unsolved.

**Disposition:** Valid fallback if discovery or launch gates fail; not the target design.

## 6. Product model

### 6.1 Three explicit placement modes

Every execution request resolves to one of three named placements:

| Placement | Compute owner | Control-plane operator | Infrastructure bill | Product capability |
|---|---|---|---|---|
| `local` | Customer | Customer | Customer/local | Core |
| `customer_remote` | Customer | Customer, optionally through relay | Customer/provider | Core |
| `synlynk_managed` | Synlynk | Synlynk under customer envelope | Synlynk, re-billed to customer | Hosted add-on |

The selection is explicit in the authorization surface and in every receipt. `auto` routing may recommend a placement but cannot cross from customer-owned to Synlynk-managed compute without a stored workspace policy and a per-lease authorization that includes the maximum charge and data classes.

### 6.2 Node, lease, and swarm

- A **node** is one isolated execution VM with a unique identity and destruction lifecycle.
- A **lease** is the customer-authorized contract binding one execution envelope to one or more nodes, a deadline, a budget, and a retention policy.
- A **swarm** is a lease whose task graph permits concurrent workers. It is not a billing unit or an infrastructure type.
- A **managed swarm** means Synlynk owns the lease lifecycle and incident obligation. It does not mean every agent, model, relay, or repository is hosted by Synlynk.

The default topology remains one vertically sized VM with isolated worktrees. Multiple VMs are allowed only where the task graph or resource profile justifies them; each remains single-tenant to the lease and is individually metered and destroyed.

## 7. Execution envelope and lifecycle

Before provisioning, the customer signs or explicitly approves an immutable execution envelope containing:

- workspace and repository identity;
- goal, story, and task-graph digest;
- source commit and permitted branch/ref destinations;
- allowed roles, harnesses, model/provider classes, tools, and network destinations;
- read/write path scopes and prohibited secret classes;
- requested placement and region constraints;
- maximum node count, wall time, retries, model spend, infrastructure spend, and total customer charge;
- artifact and log retention policy;
- permitted terminal effects and reserved approval gates;
- cancellation and destruction deadline.

The lifecycle is:

1. **Quote:** return placement, region, resource ceiling, estimated range, maximum charge, data classes, and retention without provisioning.
2. **Authorize:** validate workspace policy, payment capacity, identity, repository access, and signed envelope.
3. **Provision:** create fresh lease-scoped VM identities and arm provider-side and node-side expiry controls.
4. **Attest:** record image digest, worker version, policy digest, node identity, and boot timestamp before source or credentials are released.
5. **Execute:** provide only the task slice and short-lived capabilities; stream structured progress and incremental metering.
6. **Verify:** run the declared checks and independently observe external effects such as PR state through authoritative APIs.
7. **Return:** deliver commits, patches, test evidence, cost record, and provenance to the canonical workspace.
8. **Destroy:** revoke capabilities, delete provider resources, and record provider-observed deletion. A node's own shutdown message is not sufficient proof.
9. **Reconcile:** compare quote, usage, charge, outputs, and destruction evidence; surface any discrepancy as an incident, not as a completed lease.

Cancellation stops new work immediately, revokes lease capabilities, and destroys nodes. Completed artifacts already returned remain governed by the customer's retention choice.

The execution envelope is content-addressed and signed by the submitting workspace identity. Human approval is a separate, non-replayable authorization receipt that binds the envelope digest, quote digest, maximum charge, placement, and expiry. Stage 0 uses the existing GitHub App/workspace membership model as its trust root; later enterprise identity providers may issue equivalent workspace identities without changing the envelope. Revocation prevents new admission and cancels active authorizations according to workspace policy, but it does not erase audit evidence for a lease already attempted.

## 8. Isolation, secrets, and data handling

### 8.1 Tenant boundary

One lease receives fresh VMs and a lease-scoped network policy. No host, writable cache, memory space, home directory, worktree, queue consumer identity, or credential namespace is reused across customers. Provider images may be prebuilt, but runtime disks are fresh and image provenance is recorded.

### 8.2 Capability delivery

Prefer capabilities over copied secrets:

- short-lived GitHub App installation tokens scoped to the repository and required operations;
- provider/model credentials supplied through a lease-scoped broker or customer-owned gateway where supported;
- workload identity for Synlynk-owned cloud APIs;
- relay credentials restricted to lease-specific subjects;
- no personal GitHub tokens and no raw long-lived cloud keys in prompts, command lines, logs, or bundles.

Customer-supplied model credentials remain an optional mode, not a prerequisite for the managed product. Synlynk-billed model access, where offered, is a separate metered line item with its own provider and retention disclosure.

### 8.3 Network and data classes

Default egress is deny-by-default plus the destinations declared in the envelope. The quote classifies transferred data at least as source, Git history, tests/fixtures, generated artifacts, secrets/capabilities, prompts/transcripts, telemetry, and billing metadata. Customers may prohibit individual classes; an unsatisfiable execution must be refused rather than silently broadening transfer.

Source and credentials are deleted with the node. Control-plane records retain only the minimum metadata necessary for billing, abuse response, and audit. Transcript and artifact retention defaults to no hosted retention after verified delivery; any diagnostic retention is opt-in, time-bounded, encrypted, and visible in the quote.

The managed service needs a narrow encrypted result mailbox because the motivating workflow allows the canonical workstation to be offline. Returned artifacts and receipts are content-addressed, encrypted for the workspace, and held only until the canonical workspace acknowledges their complete verified download or the quoted recovery window expires. Delivery means digest verification followed by a durable acknowledgement from the canonical workspace; publishing an event or attempting a download is not delivery. Expiry deletes the mailbox object and records deletion evidence. This mailbox is transport recovery, not a hosted canonical ledger.

Stage 0 supports one source-ingress path: the node performs a shallow clone using a short-lived, repository-scoped GitHub App installation token after attestation. Encrypted source bundles and source transit through a Synlynk-operated relay remain later product choices; they are not required to plan or prove Stage 0.

## 9. Billing and metering

The managed lease has a pre-authorized maximum customer charge. Admission reserves that amount; execution cannot create resources or retries that exceed it.

Metering separates:

1. raw infrastructure usage by provider resource and active interval;
2. model/API usage by provider, model, and request attribution;
3. Synlynk service fee or margin;
4. taxes or payment fees where applicable;
5. credits, refunds, and operator-caused failure adjustments.

Meters are append-only events tied to the lease and node identities. Provider invoices are reconciliation evidence, not the real-time control mechanism. The control plane enforces node-count, time, retry, token, and currency circuit breakers from live usage. If reliable metering is unavailable, the lease fails closed before provisioning or before the affected spend class is used.

Customers are not charged Synlynk service margin for an operator-caused failure that produces no accepted deliverable. The precise refund schedule is a commercial policy left to implementation planning, but the ledger must preserve enough evidence to apply it deterministically.

## 10. Relay versus execution

The relay provides authenticated transport, presence, delivery, replay, and telemetry. It may be customer-operated or Synlynk-operated. It never grants execution authority by itself.

Managed execution begins only when Synlynk accepts an authorized lease and provisions or takes operational responsibility for a node. These products can be purchased and operated independently:

- hosted relay + customer-owned node;
- customer relay + Synlynk-managed node;
- both hosted;
- neither hosted.

The UI, API, receipts, and billing must keep those combinations legible. Relay availability may be an execution dependency, but relay subscription status is neither consent nor payment authorization for compute.

## 11. Control plane and protocol boundary

The existing runner abstraction is the portability seam. A managed control plane may add admission, quote, authorization, payment reservation, tenancy, and incident operations around it, but the worker protocol remains portable.

Required protocol artifacts are provider-neutral:

- signed execution envelope;
- quote and authorization receipt;
- node attestation;
- structured progress and meter events;
- verification and external-effect evidence;
- artifact manifest with content digests;
- capability-revocation record;
- provider-observed destruction receipt;
- final reconciliation receipt.

Customer-owned runners may produce the same artifacts. Hosted-only code owns commercial admission and Synlynk provider credentials; it does not own task decomposition, harness invocation, verification contracts, or artifact formats.

## 12. Failure and incident semantics

- **Control channel lost:** node continues only until the shorter of its envelope deadline or offline grace period, then stops and self-destructs; the provider supervisor remains authoritative.
- **Meter delayed or inconsistent:** stop spend-bearing operations and reconcile. Never estimate upward during execution to justify additional spend.
- **Verification failure:** return evidence and artifacts only if policy permits; do not retry beyond the envelope.
- **Artifact delivery failure:** retain encrypted artifacts only for the quoted recovery window, then delete and issue evidence.
- **Destruction unconfirmed:** lease status is `destruction_pending` or `incident`, never `complete`; escalate to provider control and freeze further tenant placement on the affected pool/account if required.
- **Provider region unavailable:** offer a new quote. Do not move data across region constraints automatically.
- **Suspected tenant escape or credential exposure:** revoke capabilities, destroy affected nodes, preserve minimal forensic evidence under incident policy, notify the customer, and suspend the affected execution path.

“Destroyed” is closed over every lease-scoped resource: VMs, attached disks and snapshots, temporary IPs and firewall/security-group bindings, workload identities, Git/model/relay capabilities, queue consumers and pending lease messages, and encrypted result-mailbox objects after acknowledgement or expiry. The destruction receipt lists each resource class and provider-observed terminal state. Placement remains frozen after an unconfirmed destruction until reconciliation proves every resource terminal or an incident owner records an approved containment decision; a worker shutdown or VM-delete request alone cannot lift the freeze.

## 13. Launch gates and staged scope

### Stage 0 — protocol parity and internal dogfood

Demonstrate that the same envelope and receipt formats work on local, customer-owned Hetzner, and a Synlynk-owned test account. No external paid service.

Stage 0 extends the shipped Hetzner driver and uses a Synlynk-owned Hetzner test account; it does not build a second cloud adapter. This is an implementation constraint for the first plan, not a permanent provider commitment. The first plan ends at Stage 0 and may parameterize preview-only commercial choices without implementing them.

Exit evidence:

- reliable provider-observed teardown under success, cancellation, crash, and control-plane loss;
- no long-lived customer credential delivered to a node;
- charge reconciliation within an agreed tolerance across representative leases;
- completed incident runbooks and an on-call owner;
- policy tests proving managed placement cannot be selected implicitly.

### Stage 1 — private single-tenant preview

Invite a small set of customers with explicit data-processing terms, fixed regions, bounded repository sizes, CPU-only workloads, and conservative node/time ceilings. Require human approval for every lease.

Exit evidence:

- repeated customer demand specifically for responsibility transfer rather than merely easier BYOC setup;
- zero cross-tenant or orphan-resource incidents;
- measured completion, failure, cancellation, support, and gross-margin data;
- successful deletion and billing disputes resolved from receipts rather than manual reconstruction.

### Stage 2 — generally available managed leases

Automated admission is allowed only for previously approved workspace policies and bounded lease classes. New data classes, regions, provider types, GPUs, production deployment, or destructive effects remain separate approval gates.

Shared hosts and a compute marketplace are not later stages of this design.

## 14. Validation and acceptance criteria

The design is ready for planning only after Nikhil approves it and the following can be turned into executable acceptance tests:

1. An operator can compare all three placement modes before authorizing work.
2. A managed lease cannot provision without a signed envelope, charge ceiling, region, data classification, and retention policy.
3. Policy prevents cross-tenant host reuse and managed-placement escalation.
4. Cancellation, timeout, worker crash, and controller loss all converge on provider-observed destruction.
5. The final receipt reconciles quote, infrastructure use, model use, service fee, artifacts, verification, capability revocation, and destruction.
6. Customer-owned and Synlynk-managed nodes accept the same portable worker contract.
7. Relay authorization alone cannot create or authorize a lease.
8. External effects are verified through authoritative services rather than worker claims.

## 15. Decisions left to the builder after approval

A subsequent plan may choose schemas, APIs, state machines, provider adapters, payment provider, encryption implementation, and observability tooling, provided it preserves the boundaries above. It must inventory which elements already exist in the shipped Hetzner driver and swarm CLI before proposing new components.

The following require new product approval rather than builder discretion before a Stage 1 preview plan: launch region, customer segment, default retention/recovery period, customer-paid versus Synlynk-paid model access, price/margin/tax policy, and whether source may transit a Synlynk-operated relay. They do not block a Stage 0 plan, which uses internal workloads, the existing test-account region, customer-owned model credentials or an internal test allowance, no customer charge, and an explicitly configured short recovery window.

## 16. Recommendation

Approve the single-tenant managed lease boundary for planning, while keeping service launch conditional on Stage 0 evidence and explicit commercial decisions. Continue investing in customer-owned remote fleets because they are both the sovereignty-preserving alternative and the protocol proving ground for the hosted product. Close the door on shared warm pools and peer marketplaces until a new, evidence-backed design deliberately reopens them.
