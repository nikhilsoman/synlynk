# CLI, constitution, and IBPD coverage against the skill portfolio

**Date:** 2026-12-09
**Skill portfolio under review:** `docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md` (`dec-c2381de2`)
**Command inventory:** the union of `_TOP_LEVEL_COMMANDS` (100 names) and top-level `subparsers.add_parser` registrations (8 more: `bearings`, `edition`, `gc`, `hook`, `ibpd`, `maintainer`, `new`, `registry`) in `synlynk/cli.py` on `b7faa3a8`. 108 names. This is the shipped surface as it stands, not a replay of every historical commit.
**Related:** the 2026-12-06 modular-providers addendum, and Agy's 2026-12-09 interfaces gap analysis.

A command is **covered** when a skill names the procedure. **Partial** when a skill is adjacent but omits the verb or the failure rule. **Excluded** when the surface spec says the pack does not teach it. **Gap** when no skill owns it and the spec did not exclude it.

## 1. Is the fenced harness block still required?

Yes. Skills replace the duplicated operating manual. They do not replace the fence.

The fence is `<!-- synlynk:harness -->` … `<!-- /synlynk:harness -->`, written by `synlynk/parity.py` and `synlynk/probe.py`. Its body is not one static essay. Probe merges generated sections into it:

| Section | Source | Why a skill file cannot hold it |
|---|---|---|
| Headless execution contract | `HARNESS_CAPABILITY_BASELINES` or the `harness_records` row (`probe.py` `_build_fence_body_from_record`) | Execution mode, non-interactive flag, and stdout flush differ by harness and by the last probe. |
| Active dispatch flags | Same record: valid flags and invalid flags | A skill that names `--dangerously-skip-permissions` for every host will break the hosts that reject it. |
| Capability table | `_repair_capability_allocation_sop`, built from `.synlynk/config.json` roles | The table is this repo's staffing, not the product's default. |
| Repo hygiene branch line | `_repair_repo_hygiene_sop` | The branch convention is per repo. |
| Your Role | `synlynk roles --fix` writes a separate role fence into the same marker | The role list is config, and it changes without a skill release. |
| Codebase scan card | `_write_scan_fences` writes a `scan-<date>` body into the same marker | Language, entry points, and test layout are this checkout. |

What skills can take out of the fence is `SOP_BLOCKS`: the long policy prose. Per-turn harnesses (`agy`, `grok`) already receive only the SOP index, with the bodies left in `AI_INSTRUCTIONS.md`. That index is the thing `using-synlynk` replaces.

What must stay, even after the skill pack ships:

- The marker itself. `instructions status|update|ack`, `roles --fix`, and the instruction-receipt merge check are keyed on `<!-- synlynk:harness -->`. A second marker, `<!-- synlynk:instruction-pointer:* -->`, collides with that machinery. The 2026-12-06 addendum is right about this.
- The generated contract card above. Pointer text may say "load `using-synlynk`". It may not delete the contract card.
- Always-on rules stay gates in the CLI. "Do not commit to main" cannot depend on the model opening a skill. The fence may remind. The hook enforces.

So the skills-first model shrinks the fence to a per-harness, per-repo contract card plus a pointer. It does not retire the fence.

## 2. Are all runtime CLI capabilities in the portfolio?

No. Of the 108 top-level names, the portfolio covers the daily engineering loop and explicitly excludes a small experimental set. A large remainder is unnamed: install lifecycle, recovery, identity provisioning, models and gateways, the daemon, multi-repo workspace, release, editions, and the IBPD commercial tier.

Counts against the 108 names:

| Verdict | Count | Meaning |
|---|---|---|
| Covered | 40 | The skill names the verb. Includes `new` and `bearings`, which are registered parsers outside the allowlist tuple. |
| Partial | 28 | A skill is the right home, and the verb or the rule is missing. Includes `maintainer` and `gc`. |
| Excluded | 14 | Left out on purpose. |
| Gap | 26 | No owner. Includes `edition`, `ibpd`, `registry`, and `hook`. |

Covered does not mean shipped. The five new skills are specified, not present under `skills/synlynk/` today.

## 3. Command check-off

### Covered

| Command | Skill |
|---|---|
| `init`, `new`, `start`, `quickstart`, `onboard`, `scan`, `doctor` | `setting-up-synlynk` |
| `pack`, `impact`, `context`, `domain` | `using-context` |
| `decide` | `brainstorming` |
| `goal`, `intent`, `story`, `backlog`, `roadmap`, `governs` | `managing-work-items` |
| `fleet`, `agent`, `roles`, `charters`, `charter` | `using-agent-studio` |
| `gh`, `pr`, `policy` | `using-github` |
| `dispatch`, `jobs`, `logs`, `swarm` | `dispatching-work` |
| `capability`, `score`, `cost`, `quota`, `status` | `using-capability-and-cost` |
| `home`, `viz`, `help`, `bearings` | `using-synlynk` (viz is only the open gesture) |
| `worktree` | `using-git-worktrees` |

### Partial

| Command | Nearest skill | What is missing |
|---|---|---|
| `upgrade`, `uninstall`, `join`, `repair`, `tool` | `setting-up-synlynk` | Install lifecycle and recommended-tool install are not in the skill. |
| `probe` | `setting-up-synlynk` | Probe writes the contract card. The skill treats probe as doctor. |
| `watch` | `dispatching-work` | Live supervision is unnamed. Jobs and logs are named. |
| `checkpoint`, `session` | `using-memory-and-devlogs` and `using-synlynk` | Session open, close, and the work envelope are not named. Bearings are. |
| `events` | `managing-work-items` | The GOVERNS event tail is not named. |
| `heal`, `sentinel` | `systematic-debugging` | Live Issues SOP is required. `heal` and `sentinel` are not. |
| `tpm`, `pm`, `maintainer`, `board`, `release-split` | `using-proposal-studio` | Wake and triage are named. `pm wake`, `board`, and release-split are not. The approve/hold/revise/drop/reorder/pin verbs have no CLI command yet. |
| `autonomy` | `using-agent-studio` | The L1–L3 ladder is not in the skill text. |
| `local`, `models`, `gateway` | `using-capability-and-cost` | The matrix skill reads ratings and cost. It does not say how a model is registered, discovered, or reached through a gateway. |
| `identity`, `whoami`, `provenance` | `using-github` | Personal-token refusal is there. Role identity init, whoami, and legacy provenance are not. |
| `instructions` | the fence, not a skill | This command is the fence writer. See section 1. |
| `gc` | `finishing-a-development-branch` | Worktree cleanup is a ceremony. Shard garbage collection is not. |
| `spec` | `brainstorming` / `writing-plans` | Spec lint against the constitution is not named. |
| `backfill-capability-ratings` | `using-capability-and-cost` | The report is named. Historical backfill is not. |

### Excluded on purpose

`testbed`, `media`, `spike`, `marketing`, `relay`, `team`, `mesh`, `connector`, `concierge`, `addon`, `notify`, `tui`, `backup`, `credit`. Fourteen commands. `edition` and `ibpd` are not in this list. They are gaps.

### Gap

| Command | Why it matters |
|---|---|
| `exec` | The original sheath. Skills assume `dispatch`. `exec` still injects context into a foreground CLI. |
| `run`, `launch`, `open` | Trio protocol, unattended milestone run, and opening a harness. No skill. |
| `daemon` | Always-on context daemon. Dispatch and watch assume it. |
| `config`, `configure`, `sync` | Policy and config writes. Skills read policy. They do not say who may change it. |
| `state`, `rollback`, `migrate` | Ledger recovery. `backup` is excluded on purpose. These three are the same family and were not named. |
| `workspace` | Multi-repo product workspace. The pack is single-repo. |
| `type` | Product identity types, distinct from GitHub role identity. |
| `harness` | Autopilot harness add/run/onboard. Not the same as `fleet apply`. |
| `schedule` | Replayed schedules. The cost skill does not mention double-reservation. |
| `release` | Named release cut. Proposal approve was called the release gesture. `synlynk release` is a different command. |
| `ops`, `selftest`, `report`, `audit-docs` | Operator and doctor-adjacent reports with no skill. |
| `gateway` | Counted partial above for the read path. Dispatch through OpenRouter (`gateway dispatch`) has no skill. |
| `exit` | Shell control, ignore. |
| `edition` | Registered parser, not in the allowlist tuple. Which capabilities are on. |
| `ibpd` | Registered parser. `status`, `tiers`, `quote`. The commercial ladder. |
| `registry` | Product registry. No skill. |
| `hook` | Session hook dispatcher for external agents. This is delivery machinery, beside the fence, not a procedure skill. |

## 4. Constitution

Laws 0–3 and the intent invariant are enforced in the runtime. The portfolio cites outcomes in `using-synlynk` and scatters the rest.

| Constitutional rule | Where the portfolio puts it | Not captured |
|---|---|---|
| Law 0, secrets and system integrity | Nowhere as a procedure. | No skill tells a harness what the gate refuses, or what to do when a command would print a credential. The fence and the CLI gate remain the enforcement. |
| Law 1, human sovereignty and attribution | `using-github` refuses the personal token. | Role identity (`identity init`, `whoami`), the commit trailer, and "your role is X" stay in the fence. A skill that does not read the fence will attribute work to the wrong actor. |
| Law 2, evidence over assertions | `verification-before-completion` requires an effect check. | `provenance` for legacy jobs, and `spec` lint of constitutional frontmatter, are unowned. |
| Law 3, metered self-preservation | `using-capability-and-cost` names the ceiling and the breaker. | Quota headroom is named. Billing true-up, reprice, and the credit ledger are not. A harness can obey the breaker and still invent an invoice. |
| Intent invariant | `dispatching-work` fail-closes when enforce mode has no linked goal. `managing-work-items` captures intent. | The bearings card is the session reminder. Citation drift (`instructions`, constitution tags in specs) has no skill. `spec lint` is the command. |
| Bearings | `using-synlynk` injects `synlynk bearings`. | Covered. |

The constitution stays off skill titles, which is correct. The gap is Law 0 and the attribution card: both are always-on, so they belong in the shrunk fence and in CLI gates, not in a new skill. Spec lint belongs as a subsection of `writing-plans` or `brainstorming`, the same way `decide` was added.

## 5. Intent-based product development

Two documents use the name. The portfolio covers the internal mechanism and misses the commercial ladder and the activity protocol.

**Internal mechanism** (`managing-work-items`, `dispatching-work`): capture intent, link a goal, decompose to stories, dispatch, verify. That is the dogfood path. It is specified.

**IBPD as a service** (`docs/superpowers/specs/2026-11-13-intent-based-product-development-design.md`, command `synlynk ibpd`):

| Capability | In the portfolio? |
|---|---|
| Tier 1, the customer drives their own fleet | Implicit. Never named as a tier. |
| Tier 2, charter playbooks plus billable `decide` sessions | `decide` is a ceremony. It is not described as a sold assisted engagement. Charter templates as a product are not in `using-agent-studio`. |
| Tier 3, customer only approves, synlynk's fleet executes under synlynk policy | `using-proposal-studio` is the closest gesture. It does not say the customer is not the driver, or that policy is the operator's. |
| `ibpd status`, `tiers`, `quote` | No skill. |
| Outcome billing versus the cost ledger | Cost skill records spend. It does not distinguish a customer quote from `cost_entries`. |
| Pilot before platform (1–3 managed engagements, no new tenant stack) | Not in any skill. |
| Editions gate (`edition show/set`) that decides whether GOVERNS and Agent Studio are even on | No skill. A personal workspace in observe mode and a managed workspace in enforce mode are the same skills with different temperatures, and nothing tells the harness to read `edition`. |

**IB-PMEO** (`docs/superpowers/specs/2026-11-14-ib-pmeo-activity-taxonomy-and-archetype-classification-design.md`): intent is classified into typed activity blocks, owned by an archetype, then dispatched and consolidated. `managing-work-items` stops at goals and stories. It does not name activity types, archetype assignment, or consolidation after the fleet returns. That protocol is a missing section of `managing-work-items`, not a new skill, until a command exists that is not `intent` / `goal` / `story`.

## 6. What this changes in the surface design

No new skill is justified by this sweep. The changes are sections and one fence rule:

1. State that the harness fence survives as the contract card. Skills do not replace it.
2. Add the partial verbs in section 3 to the skills that already own the family, especially `heal`, `sentinel`, `autonomy`, `models`, `session`, and `spec` lint.
3. Add `edition show` to `using-synlynk`, so a harness knows which capabilities are on before it offers GOVERNS or a studio.
4. Add an IBPD subsection to `using-proposal-studio` and `using-capability-and-cost`: tier, who drives, and quote versus ledger. Do not add an `using-ibpd` skill until those commands are on the daily path.
5. Leave the gap rows in section 3 as CLI-only until one of them becomes a repeated task. `exec`, `daemon`, `release`, and ledger recovery are the ones most likely to be that task.

## 7. Lifecycle: ideate, build, operate, sustain

Three layers, and they do not cover the same moments.

- **Skills** tell the home harness what procedure to follow when it recognizes a task.
- **The fence** is the always-loaded contract card: role, flags, branch rule, scan facts. It does not walk a lifecycle.
- **The runtime** is the only layer that can refuse a command. A missing skill does not stop a bad merge. A missing gate does.

| Moment | Skills | Fence | Runtime | Gap |
|---|---|---|---|---|
| **Ideate.** Name the outcome, capture intent, choose a domain, decide a dilemma, classify the work. | `setting-up-synlynk` for an empty or existing repo. `using-context` for the domain slice and the scan. `brainstorming` records `synlynk decide`. `managing-work-items` captures intent and writes goals and stories. | Scan card and role line. No intent, no dilemma, no domain. | `new`, `init`, `scan`, `domain`, `intent`, `decide`, `goal`, `story`. | Activity types and archetypes from IB-PMEO are not in the skill. `edition` is not read, so ideate looks the same in observe mode and enforce mode. The fence cannot carry the thesis. |
| **Build.** Turn the decision into a plan, pack context, dispatch, test, review, prove the effect. | `writing-plans`, `using-context`, `dispatching-work`, `using-capability-and-cost`, `test-driven-development`, `requesting-code-review`, `verification-before-completion`, `using-github`. | Dispatch flags and the headless contract. The harness knows how it may be invoked. It does not know the pack ceiling or the effect rule unless a skill loads. | `pack`, `dispatch`, `jobs`, `logs`, `pr`, `policy`. Effect check and GOVERNS preflight are gates. | `exec` still injects context with no skill. Proposal approve has no CLI verb, so the human gate in the middle of build is a Vizor route. Swarm lease is a section of dispatch, and the ledger has not exercised it. |
| **Operate.** Keep the fleet running, watch spend, stop a runaway, see who is healthy. | `using-capability-and-cost` for the ceiling and the breaker. `dispatching-work` names `jobs` and `logs`. `watch` is not named. | Nothing operational. The fence is a session card, not a live reading. | `watch`, `status`, `daemon`, `sentinel`, `quota`, `swarm status`, `cost`. The breaker kills a runaway whether or not a skill is open. | This phase is the thin one. No skill owns the daemon, the live HUD, model discovery, or the gateway. A home harness that only follows skills will not supervise. |
| **Sustain.** Heal drift, clean worktrees, take a release, remember the decision, keep the product after the PR. | `systematic-debugging` has the Live Issues SOP and does not name `heal` or `sentinel`. `finishing-a-development-branch` and `using-git-worktrees` clean the branch. `using-memory-and-devlogs` keeps the devlog. `using-proposal-studio` calls approve the release gesture. | Repo hygiene (do not commit to main, branch name, trailer). That is the sustain rule that must be always loaded. | `heal`, `sentinel`, `gc`, `worktree`, `release`, `maintainer`, `checkpoint`, `rollback`, `state`. | `synlynk release` is not the studio gesture. Ledger recovery has no skill. Maintainer sweeps produce proposals the skill can read only after a CLI parity gap is closed. Marketing and the support loop are excluded. |

The journey the skills actually cover is ideate and build. Operate is a runtime with a cost skill beside it. Sustain is a fence rule plus a debugging ceremony, with the release and recovery commands left outside the pack.

What should not move. Operate's breaker and sustain's "not on main" rule stay in the runtime and the fence. Putting them only in a skill means they fire when the model remembers. Ideate and build procedures stay in skills, because they are long and task-shaped. The fence should not grow a lifecycle manual.

## 8. Companion and the native-skill spec

Source: `docs/superpowers/specs/2026-10-31-companion-v2-design.md` (Companion v2.1, `dec-f34a2f5f`) and Stage 8 of `docs/superpowers/specs/2026-11-07-unified-onboarding-and-fenced-companion-design.md`.

Companion is not a skill and not a second runtime. It is the voice at the fence: the moment between tasks when synlynk speaks back through whatever surface the person is in. The original mechanism is `render_task_fence()` in `synlynk/fencing.py`. Companion v2.1 wraps that in a four-part message: signal, context, nudge, deep link. Stage 8 of onboarding says the companion is observe and assist. It does not execute writes.

The newer idea, a companion that manages communication because the home harness UI is not ours, fits the CLI fence and the MCP resource (`companion://current`). It does not require the Discord, Slack, mobile, and Warp matrix in that spec. Those channels are renderers of the same message. The home-harness path is one renderer: the fence hint, plus an MCP read so the harness can see the nudge without the person pasting it.

### Where the four topics meet the skills

| Companion topic | Skill that owns the procedure | What Companion may say | What Companion must not do |
|---|---|---|---|
| Governance and phase ceremonies | `managing-work-items`, `using-proposal-studio`, `using-github` | A gate is open, a review is missing, a proposal is waiting. The nudge is the CLI verb or the skill name. | Approve, merge, or rewrite policy. |
| Cost, quota, budget | `using-capability-and-cost` | Spent versus estimate, ceiling, breaker. | Pick a harness on a sample under 5, or invent a dollar figure. |
| Orchestration and health | `dispatching-work` | A job stalled, a sandbox blocked, a queue backed up. | Re-dispatch, set `BypassSandbox`, or lease a machine. The v2.1 sandbox example that tells the user to re-dispatch with bypass contradicts the fail-closed runtime. |
| Workflow and DevEx | `using-git-worktrees`, `finishing-a-development-branch`, `setting-up-synlynk` | A stale worktree, an unlinked spec, a doctor failure. | Prune or delete. The nudge names `synlynk worktree` and stops. |

Deep links in the companion spec point at Vizor (`localhost:33333`) and GitHub. The skill design demoted Vizor to a room the fence may open. If those links are the way a nudge becomes an action, Companion still depends on a UI the skill pack no longer treats as the door. For the home-harness path, the link target should be the command the skill would run, with Vizor as an optional second link.

### What the two specs currently do not share

- Companion stages (`onboarding`, `companionship`, `sounding_board`, `policy_maker`, `recruiter`, `champion`) are a relationship ladder inferred from telemetry. Skill triggers are task-shaped. FTUE is a third ladder, and the companion spec already says its stage is independent of FTUE. Nothing says which ladder wins when they disagree.
- Companion can emit a nudge for a verb the skill portfolio does not own (`worktree prune`, `BypassSandbox`, Vizor approve). That nudge becomes a second, unreviewed instruction channel.
- `using-synlynk` does not mention Companion. A harness that loads the meta-skill does not know the fence hint is the companion, or that it should read `companion://current` before inventing a next step.
- Companion remix mode dispatches a harness to write milestone prose. That spend belongs in `using-capability-and-cost` and is not named.
- The home harness still will not follow a skill it does not load. Companion is the compensation: a short nudge on every fence, whether or not the skill triggered. That only works if the nudge is generated from runtime state (the gate, the job row, the cost row) and not from a template that can drift from the skill.

### What to add to the native-skill spec

No companion skill. Four constraints:

1. `using-synlynk` states that the fence hint is Companion output: signal, context, nudge, link. The nudge names one command or one skill. It does not restate the procedure.
2. Companion may not dispatch, merge, approve, lease, or delete. Those stay in the skill plus the runtime gate. This matches Stage 8 and contradicts the v2.1 sandbox-bypass example, which should be dropped.
3. Nudge verbs are limited to commands a skill owns or the runtime exposes. A nudge for a gap command (`release`, `rollback`, `exec`) is allowed only after that command has an owner.
4. The home-harness renderer is the CLI fence plus the MCP resource. Other channels stay renderers. They are not part of the Stage 0 skill pack.
