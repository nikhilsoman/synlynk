# Team Edition master agenda

This is the running pre-brainstorm record for Team Edition. Append dated entries for new topics, decisions, and external research. For research, record the question, answer, sources, and implications. Link decisions to their evidence and record who approved them.

- GOVERNS goal: `goal-d20ea0e5`
- Status: Pre-brainstorm. The GOVERNS goal is unplaced pending design review.
- Intended outcome: An owner-approved design for upgrading Personal to a paid multi-member workspace, with a decision on whether to run a three-node, three-mode pilot.

## 2026-12-13 — Existing support, design questions, and pilot

### Why now

Nikhil, `ceeborg`, and `j8fuel` have independent nodes available. The first discussion centered on work ownership across those nodes, a relay any member can host, and a managed relay that can stay available while individual nodes are offline.

### What exists

| Area | Evidence and gap |
|---|---|
| Edition and team setup | Team-mode onboarding and local edition presets exist. The Team preset enables the hosted relay key in local config. The config is advisory. The approved boundary design calls for multi-seat licensing and a bundled relay, with billing authority supplied by the platform account model. [Edition code](../../../synlynk/editions.py) · [Approved boundary spec](../../superpowers/specs/2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md) |
| Member-hosted relay | Local peer registration and forwarding exist. The Workgroup Relay design describes any member hosting, with signed handover, reconnect acknowledgments, and degraded-mode alerts. Implementation of the full handover and abrupt host-loss recovery has yet to be verified. [Relay code](../../../synlynk/relay.py) · [Workgroup Relay design](../../superpowers/specs/2026-06-21-synlynk-roadmap-realignment-design.md#v093--workgroup-relay-week-4) |
| Durable relay | The self-hostable NATS JetStream hub has scoped device credentials, durable replay, deduplication, retention-gap detection, and document previews. The managed connect command stores settings. The documented path lacks managed provisioning, managed connectivity, billing, and entitlement enforcement. [Relay guide](../../personal-hosted-relay.md) · [Integration evidence](../../../project-docs/personal-hosted-relay-progress.md) |
| Story claims and leases | Local acquisition, renewal, release, expiry, and reclamation exist. The relay design discusses replaying claim events. A shared lease authority across independent databases remains unverified. Replay can catch up offline readers, while simultaneous claims require a decision before either conflicting dispatch can start. [Lease implementation](../../../synlynk/jobs.py) · [Hosted relay design](../../superpowers/specs/2026-10-12-personal-hosted-relay-design.md) |

### Existing specs, GOVERNS, and roadmap

- The approved [Platform Vision](../../superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md) covers accounts, plans, billing, and multi-tenant relay. The [December hosted services draft](../../superpowers/specs/2026-12-12-hosted-services-policy-design.md) proposes separate rollout flags, grants, customer activation, and pricing. The [Companion design](../../superpowers/specs/2026-10-31-companion-v2-design.md#61-edition-tiering) proposes a shared Discord guild and member-scoped live sessions.
- Canonical ledger snapshot on December 13: Editions Registry `story-8684a183` is done under `goal-ecffdaaf` (unplaced). Platform Vision `story-2cabd5ae` ([#2873](https://github.com/nikhilsoman/synlynk/issues/2873)) is in progress under `goal-56bfbfa1` (unresolved placement). Personal Hosted Relay `goal-f4ce526a` is done with unresolved placement.
- The [December roadmap](../../strategy/2026-12-04-autonomous-product-os-roadmap-draft.md) puts Team on the post-launch ladder after identity and monetization, hosted relay, and wallets. The `v0.47+` label indicates sequence. Release number and date are open. This agenda tracks discovery under a dedicated goal ahead of an integrated design.

### Open topics for the brainstorm

- **Personal-to-Team upgrade.** Preserve the local Personal workflow and the existing Personal hosted-relay add-on. Define which shared services justify Team: workspace membership and device administration, coordinated claims, shared Vizor, and team usage and budgets. The roadmap also proposes shared runners and collaborative Roadmap Studio. Decide what belongs in the first release and what follows.
- **Full paywall.** Define server-side plan, seat, workspace, membership, and device enforcement. Cover checkout, invites, seat changes, renewal, payment failure, cancellation, downgrade, and export. Decide whether Team includes managed relay or offers a self-hosted plan as well.
- **Relay hosting and authority.** Explore one authoritative lease decision per workspace across hosting modes. Define planned handover, abrupt host loss, reconnect and catch-up, partition behavior, and rules for resuming shared work. Decide who operates the authority in each mode.
- **External research queue.** Compare hosted and self-hosted seat licensing, entitlement grace and downgrade policies, and how comparable collaboration systems handle lease fencing and host failover. Add answers and source links as dated entries.

### Possible pilot for design approval

Proposed interpretation of three modes, pending confirmation: member-hosted on a private network, member-hosted through a tunnel or private mesh, and an always-on managed relay. The original relay design names LAN, tunnel, and VPS; the pilot would use the managed service for the always-on slot. Use all three independent nodes against one shared repository.

- Race two claims for one story and observe that only one dispatch starts.
- Reconnect an offline node and verify it sees the current owner and lease status.
- Transfer the member host and exercise abrupt host loss. Verify lease ownership remains unambiguous and the degraded state is visible.
- Repeat the coordination checks against the always-on endpoint with the original member host offline.
- Revoke a member or pilot grant and verify loss of protected access. Pilot grants could test the service boundary before collecting payments.

The main goal is an effective design for owner approval. The pilot is a candidate outcome. Its execution, hosting costs, and release placement require a separate decision.
