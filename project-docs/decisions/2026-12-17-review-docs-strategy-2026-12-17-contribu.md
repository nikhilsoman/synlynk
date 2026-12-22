<!-- generated - source of truth is state.db -->
---
decision_id: dec-b42d3bd0
topic: "Review docs/strategy/2026-12-17-contributor-lanes-and-central-lanes-strategy.md (read the file first). Decide: (D1) ceeborg owns Domain Pack Creator, j8fuel owns Native Skill; (D2) three-plane model: plan and build autonomous inside an approved goal envelope, integrate and release central; (D3) repo organization: stay one repo with contracts/ and services/ seams and namespaced tags, extract on stated triggers, packs in their own repo with versioned axes plus composition locks; (D4) pilot pooled gateway reviewers (OpenRouter) in observe mode and an ephemeral Hetzner/Fly release node. Challenge especially: whether a gateway reviewer satisfies the cross-harness+model rule, whether ephemeral infra is worth it beyond the release lane, whether the pack versioning scheme avoids combinatorial explosion, and what is missing for two Agy-only contributors to stay independent."
date: 2026-12-17
panel: [claude, agy, codex, muse]
status: approved
---

## Topic
Review docs/strategy/2026-12-17-contributor-lanes-and-central-lanes-strategy.md (read the file first). Decide: (D1) ceeborg owns Domain Pack Creator, j8fuel owns Native Skill; (D2) three-plane model: plan and build autonomous inside an approved goal envelope, integrate and release central; (D3) repo organization: stay one repo with contracts/ and services/ seams and namespaced tags, extract on stated triggers, packs in their own repo with versioned axes plus composition locks; (D4) pilot pooled gateway reviewers (OpenRouter) in observe mode and an ephemeral Hetzner/Fly release node. Challenge especially: whether a gateway reviewer satisfies the cross-harness+model rule, whether ephemeral infra is worth it beyond the release lane, whether the pack versioning scheme avoids combinatorial explosion, and what is missing for two Agy-only contributors to stay independent.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Analysis**

**D1 (lane ownership): approve.** The doc's own risk list says it: Native Skill touches `instruction_sync`, `fencing`, `worktree_sparse` and `roadmap_studio`, which are core files. j8fuel is effectively on Track B. Declare those files shared in the registry up front, and give j8fuel a "changes to shared files go through the queue" rule. Don't pretend the lane is independent.

**D2 (three planes): approve.** The envelope is the right abstraction. It needs one addition: a defined breach response. If a lane exceeds its footprint or spend ceiling, it should stop mechanically, not just file a proposal. It also needs a freeze exception path for security fixes.

**D3 (repo): approve with caveats.** One repo with `contracts/` and `services/`, namespaced tags, and stated extraction triggers is sound. The pack plan is the weak point. Versioning the axes and composing them with locks does avoid per-combination versions. But the combinatorial cost moves to **compatibility testing**: N axes means a composition matrix that someone must validate. Require that a lock is only valid if it passes a fixture suite at lock time, and cap the allowed composition depth. Defer creating `synlynk-packs` until a first pack exists, as proposed.

**D4 (pilot): approve observe mode, with challenges.**
- *Gateway reviewer vs the cross-harness+model rule.* It satisfies the **model** half and not the **harness** half. Don't quietly reinterpret the rule. Define "gateway" as a distinct harness kind in policy, with a named model-family difference from the implementer. That is an owner-approved amendment, not an inference. The rule is in `observe` mode today and the pilot is non-binding, so this is safe to defer. Binding status needs the five-sample bar and a risk-class limit.
- *Ephemeral infra.* Worth it only for the release lane: it isolates credentials and gives a reproducible build. For review, a clean checkout helps, but a hosted API-only reviewer avoids the need. For merge it adds nothing over GitHub's queue. Keep the pilot scoped to one release. The driver code is scaffold-grade, and orphaned-node cleanup and secret injection are the real work.

**What is missing for two Agy-only contributors:**
1. Quota is unknown. Without it, spend ceilings are guesses.
2. Review SLA. If review waits in a central queue, "independent" really means "independent until blocked". Set a target turnaround and a fallback reviewer.
3. A CI path that doesn't need `state.db`, since that is host-local.
4. A conflict signal before work starts, because reservation and overlap are only in `observe`.
5. A rule for what they do when Agy has an outage or quota exhaustion, other than stall.
6. A defined path for them to propose changes to core contracts.

**Position:** Approve D1–D3 with the amendments above (shared-file declaration, breach response, composition-lock validation). Approve D4 as two separate pilots, both observe-only: a shadow gateway review, plus an ephemeral node for the release lane alone. Do not let a gateway reviewer satisfy the review rule until the owner explicitly amends the rule and the sample-size bar is met.

### agy
[model=default; version=1.5.29]

In reviewing [2026-12-17-contributor-lanes-and-central-lanes-strategy.md](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs+contributor-lanes-strategy/docs/strategy/2026-12-17-contributor-lanes-and-central-lanes-strategy.md), four key challenges stand out:

1. **Gateway reviewer vs. cross-harness+model rule:** Routing OpenRouter to a non-Gemini model family addresses model diversity, but an API-only diff reader does not automatically satisfy *cross-harness* diversity. Without tool execution, it cannot run tests or verify workspace state, trading one blind spot for another. Before any promotion beyond shadow mode, the policy must explicitly define the gateway runner as a distinct harness kind and restrict it to low-risk changes after ≥5 empirical samples.
2. **Ephemeral infra beyond the release lane:** Isolating release credentials on a short-lived node is justified, but extending Hetzner/Fly runners to review or merge is not worth the engineering and security overhead today. `hetzner.py` and `fly.py` are unverified scaffolds with an unapproved spec, and leaked or orphaned nodes create real exposure. GitHub Actions already covers serialized merge-queue CI and tool-using checks without custom lifecycle plumbing.
3. **Pack versioning vs. combinatorial explosion:** Versioning orthogonal axes with composition locks prevents *artifact* explosion, but shifts risk to *lock proliferation and untested combinations* if axis contracts drift. Deferring the `synlynk-packs` repo until ceeborg produces a first publishable pack is sound, provided core strictly enforces min/max contract bounds at load time.
4. **Missing pieces for Agy-only contributor independence:** Three gaps remain: (a) `synlynk quota` has no data, making lane spend ceilings guesswork; (b) `synlynk identity join` (gh:#5883) and Stage-2 PM Sweep host validation are incomplete; and (c) Native Skill's overlap with shared core files (`instruction_sync`, `fencing`, `worktree_sparse`, `roadmap_studio`) will force j8fuel into Track B contention unless those interfaces are stabilized first.

**Position:** **Approve D1** (lane ownership) and **D2** (three-plane model, treating Native Skill's shared core files strictly as Track B). **Approve D3** (single-repo seams with extraction triggers and deferred `synlynk-packs`). **Approve D4 with scope limits:** run the OpenRouter shadow-review pilot in observe mode only (deferring policy relaxation until empirical data exists), and limit the ephemeral Hetzner/Fly pilot strictly to the **release lane**, keeping CI and merge on GitHub Actions.

### codex
[model=default; version=codex-cli 0.174.0]

**D1 and D2.** Give ceeborg the Domain Pack Creator lane and j8fuel the Native Skill lane. Approve each goal envelope once and keep integration and release central. Clarify whether the Track A decide panel advises on in-envelope specs and plans or can block them. For two Agy-only contributors, separate hosts and budgets are only the starting point. Verify role-token onboarding and quota on both hosts, publish a GitHub backlog with ready and blocked stories, and assign a central review owner and backup with a turnaround target. Give Native Skill fixture-backed interfaces and an explicit handoff for shared-core changes. Small PRs keep work moving only while there are independent stories to pull.

**D3.** Keep runtime and services together with `contracts/`, `services/`, path-filtered CI, and namespaced tags. Use the stated extraction triggers and create `synlynk-packs` when the first pack is publishable. Versioned axes avoid publishing every combination, but compatibility testing can still grow combinatorially. Define deterministic resolution, explicit conflict and precedence rules, and digest-pinned locks. Test each axis against supported core contracts and test a bounded set of supported compositions end to end. Clarify that automated content checks still feed the authorized merge path.

**D4.** OpenRouter supplies model access. A reviewer should count toward cross-harness review only after policy recognizes its execution harness and records both harness and resolved model family, including fallbacks. Keep shadow reviews non-binding and use adjudicated findings, latency, and cost to assess them. Treat five merged samples per task type as the routing eligibility floor. For the release node, rehearse credential scoping and teardown on failure before a real tag push, and compare the result with the existing CI path. Extend ephemeral compute to tool-using review only if checkout or test execution remains a measured bottleneck.

My vote is **yes on D1 and D2** with explicit lane handoffs and review coverage, **yes on D3** with a bounded compatibility policy, and **yes on D4** for shadow review and a release-only infrastructure pilot under the existing owner approval gate. Binding gateway reviews require a separate policy decision.

### muse
[model=default; version=Muse Code 1.5.0 (1.5.0-R11039.1)]

Analysis — contributor lanes and central lanes strategy (2026-12-17):

**D1 — Lane ownership:** Approve. ceeborg → Domain Pack Creator and j8fuel → Native Skill gives clear area ownership and matches the Linux/Kubernetes pattern without over-formalizing. Risk is Native Skill's footprint; it touches core files (`instruction_sync`, `fencing`, etc.) so it won't stay purely Track A and needs the shared-file registry and Track B escalation path now, not later.

**D2 — Three-plane model:** Approve with one amendment. Plan/build autonomous inside a goal envelope is the right way to let Agy-only contributors move without dispatch scheduling, and keeping integrate/release central preserves the invariants (no admin, deterministic merge, owner release gate). But envelopes must be concrete before autonomy starts: file footprint, frozen interface contract, spend ceiling, and exit criteria, plus the rule that envelope breach requires a central proposal.

**D3 — Repo organization:** Approve Stage 1 (one repo, hard seams). `contracts/` as sole share, path-filtered CI, and namespaced tags (`vX`, `svc/<id>/vX`, `pack/<id>@X`) are correct and keep extraction mechanical. Extraction triggers are well stated — secrets, cadence friction, distinct owner, license/visibility. For packs, versioning axes + composition locks is the only scalable choice; per-combination versioning would explode. It avoids explosion only if you also ship a resolver, lock validation in CI, compatibility ranges checked at load time, and a signed `index.json` — without that the locks just move complexity to consumers. Defer `synlynk-packs` creation until first publishable pack, as proposed.

**D4 — Pooled gateway and ephemeral infra:** Approve as *observe-only* pilots. 

*Gateway reviewer:* As written it does **not** satisfy `cross_harness+model` — `policy.json` requires reviewer differs in harness *and* model inside the dispatcher's dispatch. A gateway is a new harness kind, so you must explicitly restate the rule as "different model family" and register the gateway kind, then collect ≥5 merged samples per task type before it counts. Prefer different family from implementer to avoid correlated blind spots. API-only posting does help silent no-ops.

*Ephemeral infra:* Worth it for release only — isolating PyPI/marketplace signing keys on a short-lived node is a clear security win. For merge, GitHub queue already suffices; for review, only if tool-using review needs a clean checkout. Drivers are still scaffolds and cost is engineering/security, not compute.

*What's missing for two Agy-only contributors:* Quota visibility (today unknown), per-lane budgets, GitHub issues/milestones as sole shared state (`state.db` is local), `synlynk identity join` role tokens, reservation/overlap in `observe` mode graduated to enforce, and small flagged PRs so queue wait doesn't block next build.

**Position:** I vote **Approve D1, D2, D3-Stage-1, and D4 pilots in shadow/observe mode, with two blocking amendments before either pilot counts toward policy:** restate the cross-harness rule for gateway reviewers and freeze both lane envelopes (including shared-file list and ceilings) before ceeborg/j8fuel start building. Don't let gateway reviews satisfy the gate or move planning onto ephemeral nodes until the five-sample bar is met.

## Synthesis
**Synthesis.** All four panelists approve D1–D4. They differ on the amendments each needs. Several themes recur:

- **Shared-file reality (D1/D2).** Native Skill touches `instruction_sync`, `fencing`, `worktree_sparse` and `roadmap_studio`, which are core files. j8fuel is effectively on Track B for those files. The shared-file registry has to exist before either lane starts, not later.
- **Envelope completeness (D2).** An envelope needs a file footprint, a frozen interface contract, a spend ceiling, exit criteria, a mechanical breach response and a security-fix freeze exception. Claude and Muse both asked for these.
- **Pack versioning (D3).** Versioned axes with composition locks avoid per-combination artifacts. They move the combinatorial cost into compatibility testing. All four agree on the fix:
  - Deterministic resolver with explicit precedence rules.
  - Digest-pinned locks that must pass a fixture suite at lock time.
  - Compatibility ranges checked at load time.
  - A bounded set of supported compositions.
  - `synlynk-packs` is created only when the first pack is publishable.
- **Gateway reviewer vs. the rule (D4).** All four agree a gateway reviewer satisfies the model half of the rule and not the harness half.
  - Policy must register "gateway" as a distinct harness kind. It must record the resolved model family, including fallbacks.
  - That change is an owner-approved amendment, not an inference.
  - Until then, shadow reviews are non-binding. Binding status also needs the five-merged-sample bar and a risk-class limit.
- **Ephemeral infra (D4).** It is justified only for the release lane (credential isolation, reproducible build). Merge stays on GitHub's queue. Review stays API-only unless checkout or test execution is a measured bottleneck. The Hetzner and Fly drivers are scaffold-grade, so credential scoping and teardown-on-failure must be rehearsed before any real tag push.
- **Gaps for two Agy-only contributors.**
  - Quota data is empty, so spend ceilings are guesses.
  - `state.db` is host-local, so CI and shared state must come from GitHub.
  - `synlynk identity join` (gh:#5883) and role-token onboarding are not finished on both hosts.
  - Reservation and overlap checks are only in `observe`, so there is no conflict signal before work starts.
  - There is no review turnaround target or backup reviewer.
  - There is no Agy outage or quota-exhaustion fallback.
  - There is no path for proposing core contract changes.

**Decision:** Approve D1: ceeborg owns Domain Pack Creator and j8fuel owns Native Skill. Native Skill's shared core files are declared in the registry and handled as Track B before either lane starts. Approve D2: the three-plane model, with planning and building autonomous inside an approved goal envelope and integration and release central. Each envelope must be frozen before work begins, with a file footprint, interface contract, spend ceiling, exit criteria, mechanical breach stop and a security-fix freeze exception. Approve D3: stay in one repo with `contracts/` and `services/` seams, path-filtered CI, namespaced tags and the stated extraction triggers. Packs use versioned axes and digest-pinned composition locks with a resolver, load-time compatibility checks and a bounded set of supported compositions that must pass a fixture suite. `synlynk-packs` is created only when the first pack is publishable. Approve D4 as two separate observe-only pilots. The first is an OpenRouter shadow-review pilot. It is non-binding and does not satisfy the cross-harness+model rule until the owner amends policy to register gateway as a distinct harness kind, record the resolved model family and cap its risk class, and five merged samples per task type exist. The second is an ephemeral Hetzner/Fly node for the release lane only. It needs rehearsed credential scoping and teardown-on-failure first. CI and merge stay on GitHub, and review stays API-only. Before the contributors start, three things are required: quota data, a review SLA with a backup reviewer, and a GitHub-based backlog with ready and blocked stories, since `state.db` is host-local.

## Decision
**Decision:** Approve D1: ceeborg owns Domain Pack Creator and j8fuel owns Native Skill. Native Skill's shared core files are declared in the registry and handled as Track B before either lane starts. Approve D2: the three-plane model, with planning and building autonomous inside an approved goal envelope and integration and release central. Each envelope must be frozen before work begins, with a file footprint, interface contract, spend ceiling, exit criteria, mechanical breach stop and a security-fix freeze exception. Approve D3: stay in one repo with `contracts/` and `services/` seams, path-filtered CI, namespaced tags and the stated extraction triggers. Packs use versioned axes and digest-pinned composition locks with a resolver, load-time compatibility checks and a bounded set of supported compositions that must pass a fixture suite. `synlynk-packs` is created only when the first pack is publishable. Approve D4 as two separate observe-only pilots. The first is an OpenRouter shadow-review pilot. It is non-binding and does not satisfy the cross-harness+model rule until the owner amends policy to register gateway as a distinct harness kind, record the resolved model family and cap its risk class, and five merged samples per task type exist. The second is an ephemeral Hetzner/Fly node for the release lane only. It needs rehearsed credential scoping and teardown-on-failure first. CI and merge stay on GitHub, and review stays API-only. Before the contributors start, three things are required: quota data, a review SLA with a backup reviewer, and a GitHub-based backlog with ready and blocked stories, since `state.db` is host-local.

> Signatures: see 2026-12-17-review-docs-strategy-2026-12-17-contribu.json
