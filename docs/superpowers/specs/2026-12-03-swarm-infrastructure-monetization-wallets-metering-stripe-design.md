# Swarm Infrastructure Monetization: Workspace Wallets, Metering, and Stripe Rails

**Status:** Proposed for Nikhil approval

**Date:** 2026-12-03

**Issue:** [gh:#5359](https://github.com/nikhilsoman/synlynk/issues/5359)

**Governing goal:** `goal-9897a44d`

**Story:** `story-5c655f73`

**Role:** Architect

## 1. Intent

Synlynk needs a commercial boundary around managed swarm infrastructure. A Workspace must be able to fund execution, see a price before a lease starts, enforce a hard spend ceiling while it runs, and reconcile the final charge to both the runner receipt and the payment processor. Synlynk must retain enough margin to operate the service without turning local or bring-your-own infrastructure into a billed dependency.

This design joins two already-approved seams:

- the Account -> Org -> Workspace -> Repo hierarchy and Stripe adapter from the [platform vision](2026-10-23-synlynk-com-platform-vision-design.md); and
- the `milestone_lease_completed` receipt emitted by the [Hetzner swarm runner design](2026-11-18-swarm-execution-infrastructure-and-hetzner-runner-design.md).

It defines the money state machine between them. It does not authorize implementation; Nikhil's approval and a committed implementation plan remain required.

## 2. Goals, non-goals, and anti-goals

### Goals

1. Give every managed Workspace a USD-denominated wallet under its owning Account.
2. Quote and reserve the maximum retail charge atomically before provisioning compute.
3. Meter immutable provider usage and settle a lease exactly once, releasing unused reservation.
4. Support prepaid pay-as-you-go by default and controlled postpaid invoicing without two billing engines.
5. Keep retail pricing deterministic, versioned, auditable, and above an explicit margin floor.
6. Use Stripe Checkout, Billing Portal, Tax, and Invoicing as replaceable payment-rail adapters.
7. Reconcile customer charges, provider cost, Stripe cash movement, and existing internal `cost_entries` without conflating them.
8. Fail closed on insufficient funds, duplicate events, stale meters, or unavailable billing authority.

### Non-goals

- Charging for local execution, BYO Hetzner credentials, or subscription/API costs already tracked by `cost_entries`.
- Building a general bank, transferable currency, peer-to-peer payments, or cash withdrawal system.
- Storing card details or implementing tax calculation and tax-document rules ourselves.
- Real-time spot-market pricing, per-customer price negotiation, crypto rails, or multi-currency wallets in v1.
- Replacing local-first `state.db` with a network dependency for ordinary Synlynk CLI work.
- Defining SaaS plan packaging beyond the included promotional compute grant.

### Anti-goals

- A mutable `balance` column that can diverge from transaction history.
- Provisioning first and checking funds later.
- Charging from self-reported agent tokens or task counts when provider lifecycle evidence exists.
- Letting Stripe Customer Balance become Synlynk's operational source of truth.
- Repricing an active lease after a catalog or foreign-exchange update.
- Treating a generated PDF as tax compliant without Stripe Tax/Invoicing and jurisdictional review.

## 3. Decisions and alternatives

### 3.1 Prepaid-first with a shared postpaid path

Three models were considered:

| Model | Benefit | Failure mode | Decision |
|---|---|---|---|
| Prepaid only | Lowest credit risk and simplest hard caps | Procurement friction for larger customers | Default |
| Postpaid only | Familiar enterprise invoicing | Credit risk and delayed runaway-cost detection | Rejected as default |
| Prepaid plus approved postpaid | Safe self-serve path and enterprise flexibility | Requires credit-limit accounting | Adopted |

Self-serve Accounts fund a wallet before managed execution. An approved Account may have `billing_mode=postpaid` and a USD credit limit. Both modes call the same quote, reservation, meter, and settlement services. For prepaid, available funds are ledger credits minus debits and open reservations. For postpaid, availability is the approved credit limit minus unsettled usage, open reservations, and unpaid receivables.

### 3.2 Internal ledger, external payment rail

The Synlynk billing control plane owns an append-only, double-entry subledger. Stripe owns payment collection, refunds, tax calculation, invoices, and payment-method lifecycle. A Checkout success page never credits funds; only a verified, replay-safe Stripe webhook posts the corresponding ledger transaction.

This separation is required because a compute reservation must be atomic with Synlynk's own concurrency controls, while Stripe events are asynchronous and can be duplicated or delivered out of order.

### 3.3 Integer USD micros

All money is stored as signed integer micro-US-dollars (`1 USD = 1_000_000 micros`), never binary floating point. Provider invoices in another currency retain their original amount and currency alongside the normalized USD amount. A daily FX snapshot produces the normalized amount and records source, timestamp, and rate ID.

V1 wallets are USD-only. Checkout may display another presentment currency later, but Stripe settlement converts it before a USD wallet credit is posted. This avoids exchange gains/losses changing an already-visible wallet balance.

## 4. Ownership and source-of-truth boundaries

The wallet belongs to a Workspace for policy and reporting, while the Account remains the legal billing root. Account Owners can fund all owned Workspaces. Delegated Workspace Admins may spend within limits but cannot alter payment methods, post manual credits, or raise Account credit limits.

A Workspace re-parent is a billing transition, not an in-place mutation of financial ownership. Re-parenting is blocked while the current wallet has an open reservation, pending refund/dispute, or unreconciled settlement. The old Account receives a final statement; refundable paid cash is refunded or reallocated to another wallet owned by that same Account, promotional lots are reversed, and the old wallet is archived. A new wallet under the new Account is then opened for the same stable Workspace ID. Historical quotes, settlements, invoices, and `cost_entries` retain their original Account and wallet IDs. This prevents a parent-edge change from transferring cash liability or receivables between legal billing roots.

| Record | Authoritative system | Purpose |
|---|---|---|
| Wallet transactions and reservations | Hosted billing control plane | Customer monetary truth |
| Price catalog and quote | Hosted billing control plane | Retail contract for a lease |
| Runner lifecycle receipt | Runner manager/provider adapter | Billable infrastructure evidence |
| Provider invoice/import | Cost audit adapter | Actual infrastructure cost |
| Stripe event/payment/invoice IDs | Stripe adapter plus local event inbox | Cash and tax reconciliation |
| `cost_entries_effective` | Local/enterprise FinOps ledger | Agent/API cost attribution, not wallet balance |

Existing `cost_entries` remain useful for total job economics. A managed lease settlement writes a linked cost entry with `cost_source=managed_infrastructure`, but customer money is never derived by summing `cost_entries`; the immutable wallet ledger is authoritative.

## 5. Domain model

The hosted relational store adds these conceptual tables. Names are contracts; exact indexes and migration syntax belong in the plan.

### `billing_accounts`

One per Account: Stripe customer ID, billing mode, currency, postpaid credit limit, tax status, and lifecycle state. Stripe IDs are unique but are not primary keys.

### `workspace_wallets`

One active USD wallet per Workspace: stable wallet ID, Account ID, Workspace ID, currency, state (`active`, `spend_frozen`, `closed`), and timestamps. No mutable balance field is authoritative; balance is a transaction projection.

### `wallet_transactions` and `wallet_postings`

An immutable transaction header plus at least two balanced postings. Transaction kinds include `cash_topup`, `promo_grant`, `lease_settlement`, `refund`, `chargeback`, `manual_adjustment`, and `postpaid_payment`. Every external event and every lease settlement has a unique idempotency key. Posted transactions are corrected only by reversal transactions.

Logical accounts include customer cash liability, promotional-credit liability, accounts receivable, infrastructure revenue, tax payable, Stripe clearing, and refunds/chargebacks. Accounting review must approve the final chart before production.

### `credit_lots`

Tracks the remaining amount and expiry of each cash or promotional grant. Promotional grants are non-refundable, non-transferable, expire at period end, and are consumed before paid cash using earliest-expiry-first. Paid cash does not expire. A monthly free allowance, initially configurable to `$5.00`, is a promotional lot rather than a fake Stripe payment.

Paid cash may be reallocated only by the Account Owner between active wallets under the same Account, as one balanced ledger transaction. It cannot cross Accounts or follow a Workspace re-parent. Closing a Workspace requires the same finalization workflow as re-parenting.

The v1 promotional allowance is an Account plan benefit, not an unlimited per-Workspace faucet. The plan sets `monthly_promo_usd` and `promo_workspace_limit`; self-serve defaults to `$5.00` total and one eligible Workspace. The Owner selects the eligible Workspace, with the first Workspace selected automatically at onboarding. Team/Enterprise plans may raise the limit explicitly. A scheduler grants each eligible wallet once per UTC billing period under a unique `(account_id, workspace_id, period)` key. Unused promotional credit expires and cannot be transferred, refunded, or recreated by deleting a Workspace.

### `price_catalog_versions` and `price_components`

Immutable published catalog versions. A component identifies provider, region, server family, provider billing quantum/minimum, raw-cost currency, normalized cost, retail rate, margin floor, and effective interval. Publishing validates:

`gross_margin = (retail_price - normalized_variable_cost) / retail_price`

The initial target is 90%; a catalog cannot publish below the configured 85% floor without an explicit, audited override. Support, payment fees, credits, and tax are reported separately so a superficially high compute margin cannot conceal negative contribution margin.

### `lease_quotes`

A short-lived quote binds Workspace, workload shape, catalog version, FX snapshot, retail unit rate, provider billing quantum, maximum duration, estimated charge, maximum charge, tax treatment, and expiry. The quoted catalog and FX rate remain locked through settlement. Synlynk bears provider-price/FX movement during that lease; the next quote uses the new catalog.

### `wallet_reservations`

An authorization hold for a quote: wallet ID, lease ID, maximum charge, funding-lot allocation, state, expiry, and monotonically increasing version. An open reservation reduces spendable balance but is not revenue and is not a posted debit.

### `usage_meters` and `lease_settlements`

`usage_meters` retain immutable normalized runner observations and their evidence hash. A settlement links one lease, quote, reservation, usage meter, final retail charge, raw estimated cost, later provider-invoice actual cost, released amount, and state. There is exactly one effective settlement per lease; corrections are versioned reversals and replacements.

### `payment_events` and `reconciliation_runs`

`payment_events` is the durable Stripe webhook inbox keyed by Stripe event ID, with signature verification result and processing state. `reconciliation_runs` records comparisons among Stripe objects, ledger postings, lease settlements, and provider invoice lines, including discrepancies and operator resolution.

## 6. Quote, reserve, meter, settle

```text
Client -> Billing: request quote(workspace, shape, max_duration)
Billing -> Client: signed quote Q with maximum_charge and expiry
Client -> Billing: accept Q with idempotency key
Billing: atomic authorization + reservation R
Billing -> Runner manager: grant lease only after R is committed
Runner -> Meter inbox: signed lifecycle observations / completion receipt
Billing: normalize usage under Q's locked catalog and billing quantum
Billing: atomic settlement S, consume credit lots, release remainder
Billing -> Client/Stripe: receipt now; monthly statement or postpaid invoice later
```

### 6.1 Admission and reservation

The maximum charge is the quoted retail cost at the requested hard TTL, including provider minimum billing units and explicitly priced add-ons. The reservation transaction locks the wallet row, recomputes spendable funds, allocates credit lots, and inserts the reservation under a unique `(wallet_id, idempotency_key)` constraint. Only then may the runner manager provision.

That same transaction appends a `provision_lease` command to a durable outbox and moves the lease to `authorized`; the API does not call the provider inline. A worker claims the command, moves the lease through `provisioning` to `provisioned`, and uses the lease ID as both provider idempotency identity and provider resource label. Before every create retry it queries the provider by lease label, adopting an existing resource instead of creating a duplicate. Commands are at-least-once; state transitions and provider discovery make their effects exactly-once. A recovery sweep republishes stranded outbox commands and examines `authorized`/`provisioning` leases. An unclaimed reservation may be released only after its quote/authorization expiry and a provider lookup proves no resource exists.

If provisioning fails before a provider resource is created, the reservation is voided. If creation is uncertain, it remains held until provider reconciliation proves absence or the resource is found and destroyed. Expiry never blindly releases a hold while the provider still reports a live resource.

### 6.2 Meter authority

Billable duration begins at the provider's `provisioned_at` (or first billable state) and ends at provider-confirmed destruction, rounded exactly as the locked price component specifies. Agent exit time is not sufficient because infrastructure may continue running after the process exits. Receipts carry lease ID, provider resource ID, timestamps, shape, region, nonce, and evidence hash; the control plane rejects mismatched or replayed receipts.

While running, each runner emits a cumulative meter at least every 15 seconds over authenticated HTTPS/NATS: lease ID, provider resource ID, monotonically increasing sequence, cumulative billable seconds, observed task state, runner monotonic-clock value, and sent time. A lease-scoped HMAC key minted with the authorization and injected only into that runner signs the canonical event body; keys expire at terminal settlement. The control plane uses receipt time plus the cumulative counter for 80/95/100% enforcement, tolerates reordered/duplicate sequences, and marks a meter stale after 60 seconds. A recovered runner resumes with a higher sequence and cumulative value, so missed deltas do not lose usage. Provider lifecycle timestamps remain authoritative for final settlement; runner wall-clock time never does. Production hardening may replace HMAC with attested asymmetric runner identity without changing the envelope.

Provider invoice imports later replace estimated raw cost for margin reporting but do not change the customer charge unless the original meter was wrong. Customer corrections use an explicit reversal/refund workflow.

### 6.3 Settlement

Settlement is one database transaction:

1. validate the receipt and reservation state;
2. calculate charge with the quote's catalog and billing quantum, capped at the authorized maximum;
3. post balanced wallet entries and consume the preallocated credit lots;
4. release the unused authorization;
5. mark reservation and settlement final; and
6. append an outbox event for receipts, FinOps projection, and Stripe invoicing.

Repeated completion receipts return the existing settlement. A crash before commit changes nothing; a crash after commit is recovered by the outbox. No cross-system distributed transaction is required.

## 7. Spend controls and active-run exhaustion

Full-TTL reservation is the primary overdraft control. Workspaces also have per-lease, daily, and monthly hard limits plus configurable alerts. Limits apply to simultaneous open reservations as well as settled spend.

At 80% of a lease reservation, Synlynk emits an alert and refuses workload expansion. At 95%, the runner enters drain mode: no new tasks start, but active tasks may finish within the remaining authorization. At 100%, or when meter freshness exceeds the allowed interval, the supervisor issues provider destroy and freezes further managed leases until reconciliation completes. There is no unpriced grace window in self-serve mode.

An approved postpaid Account may configure a separately audited emergency buffer inside its credit limit. It is still a reservation, not an implicit overdraft. Provider deletion retries continue under the existing three-watchdog infrastructure contract; failure raises a billing/infra incident because powered-off is not equivalent to deleted for every provider.

Alerts are durable outbox events delivered to dashboard, email, and configured webhook. Delivery failure cannot disable the underlying hard limit.

## 8. Stripe rails

### 8.1 Prepaid top-up

1. Owner requests a top-up for an allowed amount.
2. Server creates a Stripe Checkout Session with Account, wallet, currency, and internal intent ID in metadata and an idempotency key.
3. Stripe collects payment and tax/address data as configured.
4. A verified `checkout.session.completed` / successful PaymentIntent webhook is inserted into `payment_events`.
5. The webhook worker posts one `cash_topup` transaction and acknowledges processing.

Success redirects are display-only. Delayed methods credit only after the payment is final. Chargebacks freeze equivalent funds; if already spent, the Account enters collections/spend-frozen state rather than silently making the ledger disappear.

### 8.2 Portal, refunds, and postpaid invoices

Stripe Billing Portal manages payment methods and Stripe-hosted invoice access. Refund requests first create a `refund_pending` record and freeze the corresponding refundable paid-cash amount, then call Stripe with the internal refund ID as idempotency key. Only a verified successful Stripe refund webhook posts the linked Synlynk reversal and releases the freeze as finalized. A rejected refund releases the freeze; an ambiguous timeout remains pending and is resolved by fetching the Stripe object/reconciliation rather than retrying with a new key. Promotional credit is never cashed out.

For postpaid Accounts, finalized lease settlements accumulate as receivables and become Stripe invoice items in a monthly close. A deterministic period key prevents duplicate invoice items. Stripe Tax/Invoicing owns tax calculation, numbering, and PDF artifacts. Prepaid customers receive Stripe payment receipts for top-ups plus a monthly Synlynk usage statement; whether consumption itself requires an invoice or top-ups are taxable depends on jurisdiction and must be confirmed before launch.

### 8.3 Webhook security

Verify signatures against the raw request body, enforce timestamp tolerance, store the Stripe event ID before side effects, rotate webhook secrets, and process asynchronously. Handlers tolerate duplicates and out-of-order events by fetching the referenced Stripe object when necessary. No secret, card data, or full webhook payload enters `state.db`, logs, runner images, or NATS subjects.

## 9. Reconciliation and FinOps alignment

Four ledgers must agree without being collapsed:

1. **Usage:** runner/provider lifecycle evidence.
2. **Customer:** wallet transactions, reservations, and receivables.
3. **Cash/tax:** Stripe payments, refunds, disputes, invoices, and payouts.
4. **Cost:** provider invoice lines plus existing agent/API `cost_entries`.

An automated daily reconciliation checks:

- every live provider resource has one open reservation and lease;
- every final usage meter has one effective settlement;
- every Stripe success/refund/dispute has one corresponding ledger transaction;
- every postpaid settlement appears on exactly one invoice period;
- provider invoice resources map to leases; and
- catalog-estimated versus invoiced raw cost stays within tolerance.

Discrepancies never auto-edit posted transactions. They open a reconciliation exception, freeze affected spending when exposure is material, and require a reversal/adjustment with actor, reason, and evidence.

The local CLI receives a non-authoritative projection of lease ID, Workspace ID, retail charge, raw compute cost, currency, catalog version, and settlement ID into `cost_entries_effective`. This supports total-cost and margin dashboards while preserving the hosted ledger as monetary truth.

## 10. Availability, security, and privacy

- Managed provisioning fails closed if the billing authority cannot atomically reserve funds. Existing active leases keep their hard TTL and provider watchdogs.
- Local and BYO-provider execution remains available offline and bypasses commercial billing.
- All hosted mutations require Account/Workspace authorization; only Owners manage payment rails, while Workspace Admins may spend within delegated caps.
- Ledger, quote, and webhook changes emit immutable audit records with actor and correlation IDs.
- Encrypt Stripe customer IDs, billing addresses, and tax identifiers at rest; keep them out of runner payloads.
- Use least-privilege service identities: quote/reserve, webhook ingest, settlement, reconciliation, and manual adjustment are separate capabilities.
- Manual credits/debits require a reason and dual approval above a configured threshold.
- Retention, deletion, invoice immutability, and regional tax rules require legal/accounting sign-off before production launch.

## 11. API and event contracts

The hosted API exposes versioned operations equivalent to:

- `POST /v1/workspaces/{id}/lease-quotes`
- `POST /v1/lease-quotes/{id}/accept`
- `GET /v1/workspaces/{id}/wallet`
- `GET /v1/workspaces/{id}/wallet/transactions`
- `POST /v1/workspaces/{id}/topups/checkout`
- `POST /v1/accounts/{id}/billing-portal`
- `POST /v1/stripe/webhooks`
- internal `POST /v1/leases/{id}/meter-events`

Money fields are decimal strings at the public boundary and integer micros internally. Every mutation accepts an idempotency key. Responses carry stable quote/reservation/transaction IDs, never provider or Stripe secrets.

Events use a versioned envelope with event ID, type, schema version, occurred time, Account/Workspace/lease correlation IDs, and payload hash. Required events are `wallet.funded`, `wallet.low`, `lease.authorized`, `lease.drain_required`, `lease.settled`, `lease.termination_required`, `payment.disputed`, and `reconciliation.exception_opened`.

## 12. Delivery stages

1. **Ledger foundation:** hosted schema, integer-money types, double-entry invariants, wallet projection, promotional lots, and audit controls.
2. **Quote and reservation:** versioned catalogs, margin validation, spend policies, idempotent authorization, and a fake provider adapter.
3. **Runner settlement:** signed meter ingestion, provider-state confirmation, settlement/outbox, `cost_entries` projection, and forced-termination controls.
4. **Stripe prepaid rails:** Checkout, verified webhook inbox, Portal, refunds, disputes, and reconciliation.
5. **Postpaid and tax:** credit approval workflow, receivables, Stripe invoice-item close, Stripe Tax, PDFs, and accounting/legal launch review.
6. **Production hardening:** chaos tests, provider invoice import, alert delivery, runbooks, dashboards, and limited-customer rollout.

Prepaid must reach reconciliation and forced-termination readiness before any postpaid customer is enabled.

## 13. Verification and acceptance criteria

### Ledger invariants

- Every posted transaction balances to zero in integer micros.
- Replaying any API request, Stripe event, meter event, or completion receipt produces no additional monetary posting.
- Concurrent reservations cannot make spendable prepaid balance negative or exceed a postpaid credit limit.
- Expired promotional lots cannot fund a new reservation; paid lots never expire.
- Reversals preserve history and projections equal the sum of postings.

### Lease invariants

- No managed provider resource is provisioned without a committed reservation.
- Customer charge uses the accepted quote's catalog/FX version and never exceeds its authorized maximum.
- Duplicate or reordered lifecycle observations settle once using provider-confirmed billable time and quantum.
- At 95% authorization no new task starts; at 100% or stale metering, provider termination is requested and observable.
- Failed/uncertain provisioning retains funds until provider absence is proven.

### Stripe and reconciliation invariants

- Redirect-only Checkout completion never credits a wallet.
- Valid duplicate webhooks are no-ops after the first posting; invalid signatures cause no side effect.
- Refunds and disputes create linked reversals/freeze actions and reconcile to Stripe.
- Every postpaid settlement maps to one invoice period and cannot create duplicate invoice items.
- Daily reconciliation detects orphan resources, unmetered settlements, unmatched cash events, and provider-cost variance.

### Required test layers

- Property-based unit tests for ledger balance, lot allocation, rounding, concurrency, and idempotency.
- State-machine tests across quote -> reserve -> provision -> meter -> settle -> reverse.
- Stripe adapter contract tests using Stripe test mode/fixtures without live credentials in CI.
- Provider adapter tests for billing quantum, uncertain create/delete, delayed receipts, and invoice reconciliation.
- End-to-end sandbox test proving top-up -> lease -> partial reservation release -> receipt/statement.
- Failure injection at every transaction/outbox boundary and a load test for concurrent lease admission on one wallet.

## 14. Launch gates and open external decisions

The architecture is complete enough to plan, but production launch remains gated on:

1. Accounting approval of the double-entry chart and revenue-recognition treatment.
2. Legal/tax determination of prepaid-credit, expiry, refund, invoice, and unclaimed-property obligations in launch jurisdictions.
3. Finance approval of the 90% target / 85% floor using fully loaded contribution margin, not raw VM cost alone.
4. Security review of webhook handling, service identities, audit retention, and runner receipt signing.
5. An operator runbook and tested kill switch for orphan resources, Stripe outage, provider outage, reconciliation drift, and mass disputes.

Defaults chosen by the architect for this proposal are USD-only wallets, prepaid self-serve, `$5.00` configurable monthly promotional credit, earliest-expiry-first consumption, 90% target gross margin with an 85% publishing floor, and 80/95/100% alert-drain-terminate thresholds. These are explicit product/finance defaults for Nikhil to approve or change; they are not claims of prior agreement.
