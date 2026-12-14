# Two-Minute Routing Demo and Seat/Fleet Pricing Narrative

Status: sales-demo proposal; prices are hypotheses for design-partner testing, not a published offer.

## The one-sentence story

Synlynk is the neutral, local-first control plane that routes engineering work to the best available coding harness, verifies the result through a different reviewer, and keeps one attributable cost and capability ledger.

## Audience and outcome

The primary viewer is an engineering lead already paying for two or more coding-agent products. In two minutes, the viewer should understand three things:

1. Synlynk does not replace Claude, Codex, Agy, Grok, or local models; it chooses among them.
2. The choice is based on task fit, observed results, policy, and available capacity rather than a permanent vendor preference.
3. The commercial unit is the human team plus the fleet capacity it governs, not a tax on every spawned agent.

The demo succeeds when the viewer asks, "Can we run this against our own repo and subscriptions?"

## Recording setup

Use a real sample repository with one small, deterministic task: add a health-check command and regression tests. Seed or retain at least five verified samples for the relevant task class so the capability report is evidence-backed. Prepare three terminal panes:

- **Evidence:** `synlynk capability report`
- **Dispatch:** the dry run and live job
- **Proof:** job status, PR checks, and the cost/capability ledger

Record a genuine end-to-end run before filming. During the two-minute take, time-compress only the harness execution and CI wait. Mark compressed footage on screen. Do not fabricate a routing score, cost, PR, review, or merge.

The three-harness comparison is historical calibration evidence, not three simultaneous production implementations. The production dispatch selects one author and routes review to a non-author. This avoids spending three times for every task merely to create a demo.

## Two-minute script and shot list

| Time | Screen/action | Voiceover |
|:---|:---|:---|
| 0:00-0:10 | Title over three installed harnesses: **One task. Three vendors. One verified result.** | "Your team already has capable coding agents. The problem is deciding which one should do each job, keeping them inside policy, and proving what actually happened." |
| 0:10-0:25 | Run `synlynk capability report`. Highlight the relevant task class, sample counts, quality, cost, and current allocation. | "Synlynk keeps a local record of verified outcomes by harness and task type. This fleet has run the same calibration task through three harnesses. The ledger has enough samples to recommend a route; below the evidence floor, Synlynk says so and uses the configured fallback." |
| 0:25-0:40 | Type the safe preview:<br><br>`synlynk dispatch auto --as-agent dev --task "Add a health-check command and regression tests" --dry-run`<br><br>Highlight the resolved harness, task digest, and that no worktree or cost entry was created. | "I describe the outcome once and ask for auto routing. The preview resolves the author from capability evidence, required tools, policy, and available capacity without starting a job." |
| 0:40-0:55 | Run the same command without `--dry-run`. Show the isolated worktree and job ID. | "Now Synlynk creates an isolated worktree, injects only the relevant project context, attributes the job to the developer role, and starts the selected harness." |
| 0:55-1:10 | Compressed footage: code change, focused tests, receipt marker, PR creation. Overlay **Execution compressed — 6m 18s actual** using the real duration. | "The chosen agent implements and tests the change. Synlynk records the task receipt, execution result, token use, and cost instead of trusting a chat message that says 'done.'" |
| 1:10-1:27 | Switch to the non-author review job. Run `synlynk pr check` in the PR worktree and show the passing checks. | "The author does not grade its own work. Review routes to a different eligible harness, and the PR must pass the repository's deterministic checks before it can merge." |
| 1:27-1:40 | Show the merged PR, then the ledger entry with author, reviewer, model, task class, verified outcome, and cost. | "One task becomes one attributable trail: why this harness was chosen, what it changed, who reviewed it, whether the checks passed, and what the run cost." |
| 1:40-1:52 | Simple diagram: **Your models and subscriptions → Synlynk control plane → isolated jobs and verified PRs**. Add **code and state stay on your infrastructure**. | "Synlynk sits above the tools you already buy. It is vendor-neutral and host-local; your source code and project ledger do not need to move into another agent cloud." |
| 1:52-2:00 | Pricing card: **Free Personal · Team seats + shared fleet capacity · Enterprise controls** and CTA **Bring one repo and three recent tasks.** | "Personal stays free. Teams pay for the people who share governance and for the fleet capacity Synlynk coordinates—not for every temporary bot. Bring one repo and three tasks, and we will show the route with your evidence." |

## Presenter fallback if the live route differs

Do not force the rehearsed winner. Say: "The route changed because the live evidence or capacity changed; that is the point of using a control plane instead of a hard-coded vendor." Then show the reason and continue. If the report lacks the minimum sample size, say: "This workspace is not calibrated yet, so Synlynk is using the declared baseline. It will not dress a guess up as empirical routing."

If the live job cannot finish inside the recording window, cut to the pre-recorded run at the same job ID and display the actual elapsed time. Never imply that implementation and CI took seconds.

## Pricing architecture

### Principle

Charge for coordination value, not synthetic headcount. Human seats represent collaboration, permissions, shared budgets, and accountability. Fleet capacity represents concurrent controlled work and the operational load of shared coordination. Agent identities, local harnesses, model calls, and tokens are not seats.

Customers continue paying model vendors or running local models. Synlynk should not add a percentage surcharge to model spend in the initial offer.

### Proposed packaging for design-partner tests

| Tier | Price hypothesis | Includes | Boundary |
|:---|:---|:---|:---|
| **Personal** | Free, forever | One human seat; unlimited local harness registrations; local routing, worktrees, ledger, and Vizor; BYOK/vendor subscriptions | No shared team state or hosted coordination |
| **Team** | **$39 per active human seat/month**, including **4 concurrent fleet slots per seat** | Shared policy and capability views, budgets, peer-review routing, relay/sync, and pooled concurrency | Additional pooled fleet capacity is separate; model usage remains BYOK |
| **Fleet capacity pack** | **$99/month per 10 additional concurrent job slots** per workspace | More simultaneous controlled jobs without inventing bot seats | Capacity, not a token allowance; idle registered agents are free |
| **Enterprise** | Design-partner contract; target anchor **from $99 per active human seat/month**, annual minimum to be validated | Team features plus SSO/SCIM, RBAC, audit retention/export, private networking, air-gap/VPC support, and support | Do not publish self-serve claims until these controls and service terms are real |

These numbers are deliberately simple test anchors. Test the Team seat price and capacity-pack price independently with 5-10 design partners before publishing a pricing page. Measure willingness to pay, expected peak concurrency, and whether pooled slots are easier to understand than workspace-wide fleet bands.

### Why both seats and fleet capacity

- **Seat-only pricing undercharges high-concurrency automation.** Two engineers coordinating forty simultaneous jobs create more operational value and load than two engineers running one job at a time.
- **Per-agent pricing punishes the product for working.** Agents are ephemeral, specialized, and may outnumber people by an order of magnitude.
- **Per-token or percentage-of-spend pricing obscures neutrality.** It rewards higher model spend and makes Synlynk look like a reseller.
- **Seats plus pooled concurrency align with the system.** Seats buy team governance; fleet capacity buys simultaneous orchestration. Neither meters thinking time or charges for an agent merely being configured.

### Examples for the sales conversation

| Team shape | Monthly Synlynk hypothesis | Explanation |
|:---|:---|:---|
| Solo developer with four configured harnesses | **$0** | One person can route across any number of local/BYOK harnesses in Personal. |
| Five-person team, typical peak of 12 jobs | **$195** | Five Team seats include a pooled 20-slot allowance; no capacity pack needed. |
| Five-person team, typical peak of 28 jobs | **$294** | Five Team seats plus one 10-slot fleet pack. |
| Twenty-person regulated team | **Design-partner quote** | Start from the enterprise seat anchor, then price private deployment and support explicitly rather than hiding them in agent usage. |

The included slots should be pooled at the workspace or organization level. They are a concurrency ceiling, not named agent licenses. A customer may register Claude, Codex, Agy, Grok, OpenRouter, and local models without increasing its seat count.

## Pricing talk track

**Thirty-second version**

"You already pay the model vendors, so Synlynk does not resell their tokens or charge for every bot it starts. Personal is free and complete for one developer. Teams pay per active human for shared policy, budgets, review routing, and the common ledger. Each seat contributes concurrent fleet capacity to a shared pool; teams with unusually high parallelism add capacity packs. That keeps the bill predictable while letting agents outnumber people."

**Objection: 'Is this another AI seat on top of all our AI seats?'**

"It is the control-plane seat that makes your existing seats operate as one governed fleet. We price the humans who share accountability, not every model or agent identity."

**Objection: 'Why charge for fleet slots if compute is ours?'**

"The slots price coordinated concurrency: shared scheduling, state, policy evaluation, event retention, and support. Your model usage remains your contract and your keys. For self-hosted deployments, the same unit gives procurement a predictable capacity boundary."

**Objection: 'Will routing choose the cheapest model and hurt quality?'**

"No. Cost is one input after capability, task requirements, policy, and verification. High-risk work can require a stronger model or a named role, and every route retains a non-author verification path."

**Objection: 'What happens when we exceed capacity?'**

"Jobs queue with a visible reason; Synlynk does not silently create overage charges. An administrator can raise the pool by adding a capacity pack."

## Claims discipline

Use only numbers captured from the recorded run. Avoid universal savings percentages, claims that the router always picks the objectively best model, or claims that a PR is verified merely because a harness exited successfully. Say **recommended from this workspace's verified evidence** rather than **best AI**.

Keep future Team and Enterprise capabilities in the pricing hypothesis until they are shipped and verified. A public pricing page should distinguish **available now**, **design partner**, and **planned** instead of presenting the table above as generally available product.

## Design-partner questions

After the demo, ask:

1. How many humans would need shared policy, budgets, or review visibility?
2. What is the highest number of agent jobs the team would intentionally run at once?
3. Would a pooled concurrency allowance be easier to budget than per-agent or usage pricing?
4. Which control would justify paying: routing evidence, non-author review, cost governance, or auditability?
5. At what Team seat price would approval move from an engineering manager to procurement?

Record the answers; do not change published anchors from one conversation. Revisit packaging after 5-10 interviews with comparable teams.
