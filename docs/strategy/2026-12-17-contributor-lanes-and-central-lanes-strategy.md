# Contributor lanes, repo organization and central capacity

**December 17, 2026 · Revision 2 (decide panel amendments folded in, section 10) · Proposal only, awaiting owner approval**

## 1. Purpose and decisions requested

Synlynk now has more work than one conductor can plan, build, review, merge and release. This document proposes how to let contributors plan and build independently while the owner keeps merge and release authority central. It answers four questions the owner raised on 2026-12-17:

1. What do large open-source projects do, and what scales down to us?
2. How do ceeborg and j8fuel work independently, each on their own Agy quota?
3. How should the repos be organized for the distributable runtime, independently evolving hosted services, and many versioned packs?
4. Would a pooled model gateway and ephemeral infrastructure for the central review, merge and release lanes materially help?

Decisions requested of the owner:

- **D1.** ceeborg owns the Domain Pack Creator lane; j8fuel owns the Native Skill lane (owner stated this on 2026-12-17).
- **D2.** Adopt the three-plane model in section 4 (plan and build are autonomous; integrate and release are central).
- **D3.** Adopt the repo organization in section 6, including the extraction triggers.
- **D4.** Pilot the pooled review capacity in section 7 in observe mode only.

## 2. Verified starting facts

Checked against the repository on 2026-12-17.

- `.synlynk/policy.json` `merge_authority`: only `qa` can merge; non-author review required; `cross_harness_review_required` is `true` but its mode is `observe`.
- `release_authority`: only `pm` can cut or split releases; human approval required; `approval_gate_mode` is `enforce`; the single approver is `nikhilsoman`.
- `synlynk/gateway.py` implements OpenRouter dispatch and connectivity probes. LiteLLM appears only in a comment in `synlynk/models.py:905` about probing OpenAI-compatible endpoints. There is no LiteLLM integration.
- `synlynk/runners/hetzner.py` (284 lines) and `synlynk/runners/fly.py` (69 lines) are runner drivers. Their design spec (`2026-09-02-ephemeral-swarm-cloud-runners-design.md`) is marked In Review. The drivers are scaffolds for swarm fan-out, not a proven review or release runtime.
- `packages/` already holds six standalone packages (harness-spec, preflight-mcp, token-breaker, tokenprice, tokentrail, worktree-lease), so the repo is already a monorepo of separable parts.
- The hosted-services policy (`2026-12-12-hosted-services-policy-design.md`) is a draft for owner approval. It already proposes one monorepo holding schemas, fixtures, clients and an independently deployed producer, with a versioned service registry and an admission policy.
- PM Sweep stage two (ceeborg and j8fuel as hosts) was scoped by the owner to start only after the single-host pilot passes (devlog 2026-12-13). Their Herdr hosts are provisioned; `synlynk identity join` is tracked as gh:#5883.
- Unknown today: each contributor's real Agy quota. `synlynk quota` shows no data.
- Review is the measured bottleneck. Review dispatches have failed silently (#5876, #5917), and one Codex review job was killed by the circuit breaker after its review had posted.

## 3. What open-source projects do

Sourced:

- **Linux** ([process](https://docs.kernel.org/process/2.Process.html)): subsystem maintainers own their trees; one integrator merges into mainline; releases are time-based (two to three months); the merge window closes at -rc1 and only fixes follow.
- **Kubernetes** ([enhancements](https://kubernetes.io/blog/2025/01/21/sig-architecture-enhancements/), [release phases](https://git.k8s.io/sig-release/releases/release_phases.md)): special interest groups own areas via OWNERS files; a design proposal (KEP) is required only for significant changes; each group opts features into a release; an enhancement freeze drops anything not ready.

From general knowledge, not verified in this session: Rust uses an RFC with a final comment period and a bors merge queue that tests the merged result; Python uses PEPs and a steering council.

What scales down to a project with a handful of contributors:

| Practice | Adopt as |
|---|---|
| Area ownership | Ownership registry (already planned for v0.42.0); each lane has one owner |
| Proposal only for cross-area change | Spec required for new lanes and interface changes; none for in-lane work |
| One integrator | The central review, merge and release lanes |
| Merge queue testing the merged result | GitHub merge queue, or an equivalent serialized check |
| Release train with a freeze | Named releases already exist; add a freeze window before each |

What does not scale down: standing committees, an RFC for every change, per-subsystem integration trees.

## 4. Operating model: three planes

| Plane | Who | Autonomy |
|---|---|---|
| **Plan and build** | Lane owner, on their own host and quota | Autonomous inside an approved goal envelope: spec, plan, stories, implementation, small PRs |
| **Integrate** | Central: review, CI, merge | Deterministic policy gates; review judgment from the central pool |
| **Release** | Central: owner approval gate | Owner approves; train cadence with a freeze |

A **goal envelope** is what the owner approves once per lane: the goal, the file footprint the lane may touch, the interface contracts it must not break, a spend ceiling, and exit criteria. Inside the envelope the lane owner needs no further approval to plan or build. Touching a file outside the footprint, or an interface contract, requires a proposal to the central lane.

### Track A: independent features (Native Skill, Domain Pack Creator)

- Own directory footprint; the owner is the area maintainer for it.
- Spec and plan are written by the lane owner, then go through the decide panel.
- Small PRs to main behind an `experimental` marker, so unfinished work never blocks the train. A long-lived lane branch is the fallback for work that cannot be flagged.
- Interface contract with core is frozen at the start; weekly sync only.
- The lane joins a release when its exit criteria pass, not on a calendar.
- Known overlap: Native Skill touches `instruction_sync`, `fencing`, `worktree_sparse` and `roadmap_studio`, which are core. Those files are declared as shared in the registry, and changes to them take the Track B path.

### Track B: core capabilities

- Area owners listed in the registry; the central lane is the integrator.
- Small PRs straight to main through the serialized queue.
- A proposal is required only for cross-area or public-interface changes.
- Conflict avoidance uses the reservation and overlap modes from the PM Sweep plan (currently `observe`).
- Always on the train; nothing merges into core during a freeze except fixes.

### Contributors: ceeborg and j8fuel

| | ceeborg | j8fuel |
|---|---|---|
| Lane | Domain Pack Creator (local) | Native Skill |
| Footprint | `synlynk/packs/`, taxonomy, scan, repo_classifier, pack schema and loader | `skills/synlynk/`, `instruction_sync`, `fencing`, `worktree_sparse`, `roadmap_studio` (shared files per Track A) |
| Compute | Own host and Agy quota | Own host and Agy quota |
| Hosted creator | Blocked until the local creator exists and the owner approves the hosted-services policy | n/a |

How they stay independent of the central velocity:

- **Pull, not dispatch.** They claim stories from their own goal; the central lane does not schedule them.
- **GitHub is the contract.** `state.db` is host-local, so GitHub issues, milestones and PRs are the only shared state. Each contributor's goal and stories are projected there (`synlynk gh sync-roadmap`).
- **Budget per lane.** Spend ceilings are per lane, not shared with central work.
- **Review does not come from their own host.** Both have only Agy, so the cross-harness rule cannot be met locally (the gap recorded in gh:#5355). Their PRs wait in the central queue, and the pooled review capacity in section 7 is what keeps that queue from becoming the bottleneck. Waiting does not block their next PR, because work stays small and flagged.
- **Identity.** Each contributor uses role tokens through `synlynk identity join`. Nobody uses a personal token.

## 5. Governance invariants (never relaxed by anything in this document)

1. No `--admin`, no dismissed reviews, no guardrail bypass.
2. Reviewer differs from the implementer in harness and model, and the merge happens inside the reviewer's own dispatch.
3. Merge and release actions are performed by deterministic code that checks policy, never by a model deciding whether policy applies.
4. Release approval stays with the owner.
5. A harness or model influences routing only after at least five merged-job samples, per the Empirical Capability Assessment Policy.
6. Every PR links to a GOVERNS goal.

## 6. Repository organization

Three kinds of artifact have different release rhythms, access needs and trust levels:

| Artifact | Nature | Cadence | Trust |
|---|---|---|---|
| Distributable runtime (core CLI, `packages/*`) | Code, shipped to users | Named releases on the train | Public |
| Hosted-service producers | Code and curated data run by Synlynk, holding signing keys | Independent, per service | Private operations |
| Packs | Data (and some tool definitions), many, each versioned | Independent, per pack | Public Lite, restricted Deep |

### Recommendation

**Stage 1 (now): stay one repo, with hard seams.**

```
synlynk/               runtime (as today)
packages/*             standalone packages (as today)
contracts/             versioned schemas shared by runtime and services (new)
services/<service-id>/ hosted producers, each with its own CI, version and tag namespace (new)
```

- Tags are namespaced per component: `vX.Y.Z` for core, `svc/<id>/vX.Y.Z` for a service, `pack/<id>@X.Y.Z` for a pack.
- CI and release jobs are path-filtered, so a service change never triggers a core release.
- CODEOWNERS-style ownership is enforced from the registry.
- `contracts/` is the only thing runtime and services share. Neither imports the other's code.

**Stage 2 (extract when a trigger fires): split the producers and packs out.**
Extract a service or the pack tree into its own repository when any one is true:

- It must hold secrets or signing keys that contributors with core access should not reach.
- Its release cadence differs from core's often enough that path filtering is a daily nuisance.
- It gains an owner or team that does not work in core.
- Its license or visibility must differ.

Because `contracts/` is already a seam and tags are already namespaced, extraction is mechanical.

### Packs

The Domain Pack Creator and Updater will produce many packs across industry, domain, competency, skill and tool combinations. Versioning every combination does not scale. Instead:

- **Version the axes, compose the combinations.** Publish a base pack per industry, domain, competency or tool set, each with its own semantic version. A combination is a composition lock, a small file that pins the versions it uses. The v2 schema and the hosted-services policy already call for dependency locks and for pinning knowledge layers and capability or tool layers separately.
- **Own repository for pack content** (`synlynk-packs`) with a directory per pack, a signed `index.json`, and per-pack tags. Packs are data, so they do not ride the core train.
- **Compatibility range per pack.** Each pack declares the minimum and maximum core contract version it works with. Core refuses an incompatible pack at load time.
- **Tiered merge policy.** A content-only update with fixtures passing and no schema change can be merged by the deterministic gate, with a sampled human audit. A new pack, a schema change, or any Deep (restricted) pack always needs human review.
- **Updater PRs are batched** by source register, so a nightly refresh produces a handful of PRs, not hundreds.

Open question for the panel: whether `synlynk-packs` should be created now (before the creator exists) or only when ceeborg's lane first produces a publishable pack. The recommendation is the latter.

## 7. Central capacity: pooled models and ephemeral infrastructure

**Verdict: yes, both help materially, but unevenly and only on stated conditions.** The pooled gateway addresses the actual bottleneck (review). Ephemeral infrastructure is most valuable for the release lane and least for merge.

### 7.1 Pooled model capacity for review, merge and release

What it fixes:

- **Review throughput and the model-diversity rule.** A gateway routes a review to any model in a large library, so the "different harness and model" requirement can be met for contributors who only have Agy. It also removes dependence on a single quota-limited harness.
- **Silent no-ops.** Review dispatches through interactive harnesses have failed without posting. An API-only reviewer that reads the diff and posts through the GitHub API has fewer moving parts. Earlier experience shows API-only review briefs work where tool-using sandboxes failed to check out the branch.
- **Cost transparency.** A single gateway gives one place to meter and cap spend.

What it does not fix, and the risks:

- **"Different harness" is not automatically satisfied.** A gateway reviewer is a new harness kind. The policy must define it, or the rule must be restated as "different model family from the implementer". This needs an explicit decision.
- **Unmeasured quality.** No model in the library has review samples. Under the empirical policy it cannot influence routing until it has five merged-job samples per task type.
- **Correlated blind spots.** Two models from the same family can share errors. Prefer a different family from the implementer.
- **Merge and release stay deterministic.** The earlier denial of an already-authorized `gh pr merge` by a model guardrail is the reason: judgment (review) may be a model; the gate and the action (merge, tag, publish) must be code.
- **Scaffold status.** OpenRouter dispatch exists; LiteLLM does not. LiteLLM would add load balancing, budgets and fallbacks, but is an additional dependency and a service to run. OpenRouter alone may be enough for the pilot.

**Pilot (observe mode only):**

1. A review runner posts a non-binding review comment, labelled as shadow, on a sample of PRs that also get a normal review.
2. Compare against the normal review: agreement on approve or request-changes, findings missed, findings the normal review missed, cost per review, latency.
3. After at least five samples per task type (docs, code, spec), decide whether to let it satisfy the review requirement for low-risk classes only, with the owner's approval.

### 7.2 Ephemeral infrastructure (Hetzner, Fly.io) for the central lanes

Where it helps:

- **Release lane (strongest case).** Publishing credentials (PyPI, VS Code Marketplace, signing keys) should not live on contributor hosts or the owner's laptop. A clean, short-lived node holding only the release secrets, started by the approved release action and destroyed after, shrinks the credential surface and gives a reproducible build. This also matches the open #5948 item: publishing has not yet been proven on a real tag push.
- **Review lane.** A runner with a clean checkout avoids the sparse-checkout and sandbox problems seen in dispatch worktrees, so a tool-using reviewer can actually run tests.
- **Merge lane (weakest case).** GitHub's own merge queue and Actions already serialize and test merged results. Ephemeral nodes add little here unless CI becomes slow or too costly.

Risks and costs:

- The drivers are scaffolds and their spec is still in review. They have not carried a real review or release job.
- Secrets injection, network egress, node cleanup on failure and cost caps all need to be designed and tested. A leaked or orphaned node is a real cost and a real security exposure.
- Compute is cheap; the engineering and security work is not. Start with GitHub Actions for CI and use ephemeral nodes only for the release lane and for tool-using review.

**Pilot:** run the next real tag-push release on an ephemeral node with only the release secrets mounted, under the existing approval gate, and record cost, duration and cleanup success. Do not move planning or implementation off contributor hosts.

### 7.3 Combined effect

| Constraint today | Relief |
|---|---|
| Review queue is the bottleneck | Pooled review capacity, once measured |
| Contributors cannot satisfy cross-harness review | Gateway reviewer, once the rule is restated |
| Release credentials live on operator machines | Ephemeral release node |
| Quota data is empty | Gateway metering gives the first real cost data |

## 8. Sequencing

1. Approve D1 to D4 (this document, after the decide panel).
2. Place goal-483f99a3 (Native Skill) on the roadmap and stage the v0.43.0 proposal. Start Domain Pack Creator's brainstorm and spec under ceeborg.
3. Write the ownership registry entries for both lanes and the shared-file list for Native Skill.
4. Restate the review rule for gateway reviewers; decide the label. Run the shadow-review pilot.
5. Run the ephemeral release-node pilot on the next tag-push release.
6. Revisit the repo extraction triggers after the first pack is published and after the hosted-services policy is approved.

## 9. Risks and open questions

- Contributor capacity and quota are unknown; lane ceilings cannot be set until `synlynk quota` has data.
- Native Skill's overlap with core files may make it behave like Track B in practice.
- Muse is uncalibrated and its shadow review is held; the panel includes it per the standing instruction, but its verdict should be read as unmeasured.
- This proposal adds a gateway reviewer harness kind and a release-node runtime; each needs its own spec before implementation.
- The hosted-services policy is still a draft, so the Stage 2 extraction of producers depends on it.

## 10. Revision 2: decide panel amendments

The panel (claude, agy, codex, muse; record `project-docs/decisions/2026-12-17-review-docs-strategy-2026-12-17-contribu.md`) approved D1 to D4 with the amendments below. Where they conflict with sections 1 to 9, this section governs. Muse is uncalibrated, so its vote is unmeasured.

**D1. Lanes.** ceeborg owns Domain Pack Creator; j8fuel owns Native Skill. Native Skill's shared core files (`instruction_sync`, `fencing`, `worktree_sparse`, `roadmap_studio`) are declared in the ownership registry and handled as Track B before either lane starts.

**D2. Envelope completeness.** An envelope is frozen before work begins and contains: file footprint, interface contract, spend ceiling, exit criteria, a mechanical stop when the lane breaches its footprint, and an exception that lets security fixes bypass the freeze.

**D3. Repos and packs.**
- One repo with `contracts/` and `services/` seams, path-filtered CI, namespaced tags and the extraction triggers in section 6.
- Versioned axes shift the combinatorial cost into compatibility testing, so packs also require: a deterministic resolver with explicit precedence rules; digest-pinned composition locks that pass a fixture suite at lock time; load-time compatibility checks; and a bounded set of supported compositions.
- `synlynk-packs` is created only when the first pack is publishable.

**D4. Two separate observe-only pilots.**
1. *Shadow review through OpenRouter.* Non-binding. A gateway reviewer satisfies the model half of the cross-harness rule, not the harness half. It cannot count as review until the owner amends policy to register `gateway` as a distinct harness kind, record the resolved model family (including fallbacks) and cap its risk class, and five merged samples per task type exist.
2. *Ephemeral Hetzner or Fly node for the release lane only.* Credential scoping and teardown-on-failure must be rehearsed before any real tag push. CI and merge stay on GitHub; review stays API-only unless checkout or test execution is shown to be a measured bottleneck.

**Prerequisites before ceeborg and j8fuel start.**
1. Quota data: `synlynk quota` is empty, so spend ceilings are guesses.
2. A review turnaround target with a named backup reviewer.
3. A GitHub-based backlog of ready and blocked stories, because `state.db` is host-local.

**Further gaps to close.**
- `synlynk identity join` (gh:#5883) and role-token onboarding are unfinished on both hosts.
- Reservation and overlap checks run only in `observe`, so there is no conflict signal before work starts.
- No fallback exists for an Agy outage or quota exhaustion.
- No path exists for a contributor to propose a change to a core contract.
