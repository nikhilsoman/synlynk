# Strategy: Where Cloudflare fits Synlynk

**Status:** Exploratory. Does not amend the approved platform stack.  
**Date:** 2026-12-02  
**Author:** Grok  
**Related:** [synlynk.com platform vision](../superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md) (approved 2026-10-23), [personal hosted relay](../personal-hosted-relay.md)

---

## 1. Intent

Synlynk is a local control plane for coding harnesses the operator already runs. Cloudflare is a connectivity cloud: application delivery, Zero Trust, network services, and a Workers developer platform. This note records where those products help Synlynk, and where they would fight the product.

It is not a design spec and not permission to build. The platform vision already locks Phase 0 hosting and the account datastore to AWS (S3, CloudFront, Lambda, Aurora Serverless v2, Fargate, EFS). That decision stands until a later spec amends it. The vision also requires auth, billing, and the provider under the account model to sit behind adapters. Those seams are the only place a Cloudflare choice can enter without rewriting dispatch.

## 2. The boundary

A dispatch job needs git, a worktree, a long-lived CLI (Claude, Codex, Agy, or Grok), and credentials. Workers are short-lived V8 isolates with no durable local disk. An isolate can be evicted, and two requests are not guaranteed to share one. That runtime cannot host a harness.

The machine for that work stays what the vision and the shipped swarm path already chose:

- A hosted workstation is a Fargate task with an EFS home directory and an idle timeout (Phase 2).
- A swarm node is an ephemeral VM. `synlynk swarm lease` already provisions Hetzner hosts and tears them down (v0.39.1).

Cloudflare belongs at the edge and on the relay. It does not replace the runner.

## 3. Where Cloudflare earns a place

Ranked by how little of the approved stack they disturb, and by how directly they serve a problem the product already has.

### 3.1 Tunnel and Access in front of the personal relay

Today's hub is a self-hosted NATS server (`synlynk/relay_hub.py`, `docs/personal-hosted-relay.md`). The ordinary `synlynk relay start` stays local. The hub extra bridges events through JetStream.

The generated hub config does not turn on TLS. Credentials are workspace-scoped, not per-device least privilege: any device can read and publish every subject in the workspace. `devices.json` on the administrator host holds every device secret. The relay doc already says remote access should be a private network or an authenticated tunnel to the loopback listener.

Cloudflare Tunnel is that path. `cloudflared` dials out, so the NATS port never faces the internet. Cloudflare Access can require a person or a service token before a device reaches the hub. That is also the Phase 3 problem: a hosted workstation reaching a laptop, a local model, or a local secret without a public port.

Tunnel does not replace JetStream. Category streams, durable cursors, replay, deduplication, and the 1 MB preview rule stay in NATS. The current hub still has no application-level outbound retry queue, and a slow hub can drop events that were only in the local bridge queue. Those limits are Synlynk's, and a tunnel does not fix them.

### 3.2 A public witness for job truth

A job's own report is not evidence that a pull request was opened, reviewed, or merged. Invariant 1 checks effects. A Worker is a good GitHub webhook receiver: verify the signature, record the pull-request state, and publish a `job` or `sentinel` event that the local ledger consumes through the relay.

The Worker holds no role token and cannot merge. It only records what GitHub said. That helps the local product before any hosted workstation exists. The canonical ledger stays on the workstation.

### 3.3 Live fan-out for Vizor

One Durable Object per workspace can hold device presence and push job, sentinel, and runner progress to a browser over WebSockets. Vizor's Gantt client already listens with `EventSource`. The Object is the hosted side of `RelayBroker`, not a second database.

Durable Objects are a poor store for the backlog of every past event. JetStream already keeps category streams and durable device cursors. Use the Object for who is online and what just happened. Keep replay on the hub.

### 3.4 The account API, only if Phase 1 is reopened

D1 is serverless SQLite, the same shape as `state.db`. Account, Org, Workspace, and Repo, with re-pointable parent edges, fit a small SQL schema. At Synlynk's current scale that database scales to zero without Aurora's cold resume.

The vision chose Aurora because the domain is relational and because the rest of the estate is AWS. Both reasons are real. D1 is the strongest argument for amending that choice, and the amendment has to be its own spec. Hyperdrive is the coexistence option: keep Aurora, and let a Worker reach it with pooling.

### 3.5 Phase 0 hosting, same caveat

synlynk.com is still a static Eleventy site. Workers static assets plus one Worker for the login shell is a smaller move than S3, CloudFront, and API Gateway. It reopens the same approved decision. Turnstile on the login form, and Email Service for invites, are worth adding whichever host wins.

### 3.6 R2 as an archive bucket

Flight-recorder bundles, bug-report bundles, and dormant workstation home directories are large blobs that a user later downloads. R2 charges no egress fee, which matches that traffic. The vision names S3 and Glacier for the 30-day archive. If the account stays in AWS, that remains the right bucket. This is a cost choice, not a product change.

## 4. Where Cloudflare should stay out

| Idea | Why it loses |
|---|---|
| Workers or Workers for Platforms as the dispatch runner | Harnesses are native CLIs, not customer JavaScript. A VM with a worktree is the right machine. Hetzner already leases one and tears it down. |
| Cloudflare Containers as the swarm node | A dispatch lasts minutes, writes a lot of git, and talks to GitHub and model APIs. A small VM matches that better than an edge container billed by duration. A container is reasonable later for one untrusted step beside the job, such as a browser check. |
| AI Gateway or Workers AI in the credential path | Each harness already holds its own vendor login. Synlynk routes a fleet the operator already pays for. OpenRouter BYOK is the existing zero-CLI fallback. A proxy in front of those tokens adds a second bill and a second place secrets can leak. |
| Replacing the ledger with KV | Goals, stories, and cost rows need SQL and read-after-write. KV is eventually consistent. It fits flags and route hints, not `state.db`. |
| Moving the maintainer wake cycle into Workflows | The wake cycle needs git, `gh`, and the canonical ledger. GitHub Actions already fires it on a schedule. A Workflow can schedule. It cannot be the actor. |

## 5. A composition that respects both designs

Keep dispatch, worktrees, and swarm leases on machines. Keep the canonical ledger on the workstation, local or hosted.

Put Cloudflare on three edges, none of which require amending the platform vision:

1. Tunnel plus Access in front of the NATS hub, so a hosted workstation can see a local model without a public port.
2. A Worker that receives GitHub webhooks and emits verified events.
3. A Durable Object that fans those events out to Vizor.

Phase 1's database and Phase 0's host stay on the approved AWS plan until a spec explicitly changes them. D1 and Workers static assets are the two proposals worth writing that spec for.

## 6. What this document does not decide

- It does not select a Cloudflare account, a zone, or a price plan.
- It does not move `synlynk dispatch`, `state.db`, or `synlynk swarm lease`.
- It does not replace NATS, JetStream, or the local `RelayBroker`.
- It does not authorize implementation. Each of the three edges in section 5 needs its own design and plan when someone picks it up.
