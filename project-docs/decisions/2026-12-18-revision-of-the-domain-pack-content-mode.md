<!-- generated - source of truth is state.db -->
---
decision_id: dec-698ee51c
topic: "REVISION of the domain-pack content model (supersedes the human-oriented adoption-kit result in decision 2026-12-18-what-should-a-synlynk-domain-pack-contai; gh:#5339, #5974, #5982).

Owner feedback: the previous result (profiles, onboarding ramp for human operators, role/charter deltas) is designed to help a human. Redesign it as a GUIDEBOOK TO A TOPIC FOR AN LLM TO BE GROUNDED IN, delivered through synlynk-generated prompts. Goal: the best and most efficient way to get a model (and its human driver, who may not be best at interpreting the domain) to adopt the best practices of a domain. Required elements from the owner: (1) efficient distribution via graphify knowledge graphs of the topic, stored as a local pack and used as the PRIMARY discovery mechanism; (2) authoritative links organised in sectioned blocks that help at different stages of work (e.g. orient, design, build, test, ship, operate); (3) tools and practices included; (4) every item has a SECONDARY reference link (authoritative source), but is primarily discovered through the local graphify pack, not by browsing links.

Existing context: synlynk already has graphify skills (.synlynk/skills/graphify-*), a Core prompt budget (~1.5K tokens for packs), pack schema v2/v3 (stacks, competencies, rules, anti_patterns, functions, workflows, tasks with verify commands), digest-pinned review records, and a Creator/Updater plan. mobile_applications 1.0.0 is 2 competencies and was judged insufficient (14 uncovered topics + 4 runtime defects).

Decide: (a) pack anatomy for LLM grounding: node and edge types in the graph (concept, practice, pattern, anti-pattern, tool, decision, stage, source), what is stored in the graph vs retrieved vs linked; (b) how synlynk-generated prompts query the local graph per stage/task so the model gets only the relevant subgraph within a token budget (retrieval interface, stage routing, ranking, citation format); (c) link block structure per stage and the secondary-reference rule (fields, expiry, verification, offline behaviour); (d) how tools and practices are represented so the model can act (commands, versions, verify steps); (e) how a human driver benefits too (explanations of why, not an onboarding ramp) without making that the design centre; (f) how to measure grounding effectiveness (answer quality with/without pack, retrieval precision/recall, tokens per task) and the minimum gate; (g) what changes in schema, the Creator/Updater plan and the content pipeline (draft, fact-check, gold key); (h) a minimal viable mobile_applications 1.1 as a graph. Give a concrete recommendation."
date: 2026-12-18
panel: [claude, codex, agy, grok]
status: approved
---

## Topic
REVISION of the domain-pack content model (supersedes the human-oriented adoption-kit result in decision 2026-12-18-what-should-a-synlynk-domain-pack-contai; gh:#5339, #5974, #5982).

Owner feedback: the previous result (profiles, onboarding ramp for human operators, role/charter deltas) is designed to help a human. Redesign it as a GUIDEBOOK TO A TOPIC FOR AN LLM TO BE GROUNDED IN, delivered through synlynk-generated prompts. Goal: the best and most efficient way to get a model (and its human driver, who may not be best at interpreting the domain) to adopt the best practices of a domain. Required elements from the owner: (1) efficient distribution via graphify knowledge graphs of the topic, stored as a local pack and used as the PRIMARY discovery mechanism; (2) authoritative links organised in sectioned blocks that help at different stages of work (e.g. orient, design, build, test, ship, operate); (3) tools and practices included; (4) every item has a SECONDARY reference link (authoritative source), but is primarily discovered through the local graphify pack, not by browsing links.

Existing context: synlynk already has graphify skills (.synlynk/skills/graphify-*), a Core prompt budget (~1.5K tokens for packs), pack schema v2/v3 (stacks, competencies, rules, anti_patterns, functions, workflows, tasks with verify commands), digest-pinned review records, and a Creator/Updater plan. mobile_applications 1.0.0 is 2 competencies and was judged insufficient (14 uncovered topics + 4 runtime defects).

Decide: (a) pack anatomy for LLM grounding: node and edge types in the graph (concept, practice, pattern, anti-pattern, tool, decision, stage, source), what is stored in the graph vs retrieved vs linked; (b) how synlynk-generated prompts query the local graph per stage/task so the model gets only the relevant subgraph within a token budget (retrieval interface, stage routing, ranking, citation format); (c) link block structure per stage and the secondary-reference rule (fields, expiry, verification, offline behaviour); (d) how tools and practices are represented so the model can act (commands, versions, verify steps); (e) how a human driver benefits too (explanations of why, not an onboarding ramp) without making that the design centre; (f) how to measure grounding effectiveness (answer quality with/without pack, retrieval precision/recall, tokens per task) and the minimum gate; (g) what changes in schema, the Creator/Updater plan and the content pipeline (draft, fact-check, gold key); (h) a minimal viable mobile_applications 1.1 as a graph. Give a concrete recommendation.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Analysis**

The earlier result optimised for a human operator. The revision should treat the pack as a retrievable knowledge graph whose consumer is a prompt builder.

**(a) Anatomy.** Use graphify to hold a typed property graph with a few node types: `concept`, `practice`, `pattern`, `anti_pattern`, `tool`, `decision`, `stage`, `source`. The edges are `applies_in(stage)`, `requires`, `conflicts_with`, `mitigates(anti_pattern)`, `implemented_by(tool)`, `decided_by`, and `cites(source)`. Each node stores a 1–3 line imperative `claim`, a `why` line, an optional `verify` command and `confidence`. Longer text stays out of the graph and is fetched only on demand. Every node must have a `cites` edge, but prompts never browse sources.

**(b) Retrieval.** Add `synlynk pack query --stage S --task T --budget N`. The pack's `stage` nodes route the query. Seed nodes come from stage plus task keywords. Expand two hops over the typed edges and rank by edge weight, stage match and confidence. Cut off at the budget, defaulting to about 1.5K tokens. Output compact lines such as `[mobile:p-offline-queue] claim — why (src:s12)`, so a model can cite node IDs. Anti-patterns and `verify` commands are always included when they apply.

**(c) Link blocks.** Each stage gets a block: orient, design, build, test, ship, operate. Each `source` has `url`, `publisher`, `retrieved`, `expires` (90–180 days), `content_hash` and `status`. Verification is a cheap HEAD check plus hash drift in the Updater. Offline behaviour is that the graph still answers fully, and links are marked unverified and never block work.

**(d) Tools and practices.** A `tool` node carries `install`, `version_range`, `commands[]` and `verify`. A `practice` carries steps and a `verify` check, which reuses the schema v3 tasks.

**(e) Human benefit.** The `why` field and a rendered `pack explain <node>` view serve people. There's no onboarding ramp.

**(f) Measurement.** Run a fixed task set A/B (with vs without pack), graded against a gold key by a blind judge. Track retrieval precision@k and recall against gold node sets, plus tokens per task. The minimum gate is recall ≥0.8, precision ≥0.5, a quality win rate ≥60%, no more than 1.5K tokens, and zero uncited nodes.

**(g) Pipeline.** Schema v4 adds `nodes[]` and `edges[]` and keeps v3 as a compatibility export. The Creator drafts the graph, a fact-check pass verifies each claim against its source, and a gold key is written before merge. The Updater re-checks expiry and hashes and opens diffs against digest-pinned records.

**(h) mobile_applications 1.1.** Build about 60 nodes across 6 stages, covering the 14 uncovered topics, including offline sync, permissions, store review, crash reporting and release signing. Fix the 4 runtime defects first.

**Position:** Adopt a graph-first, stage-routed, budgeted-retrieval pack with mandatory secondary citations. Gate it on measured A/B lift, not on content volume, and ship mobile_applications 1.1 as the pilot.

### codex
[model=default; version=codex-cli 0.174.0]

Package a versioned Graphify graph locally and use it as the primary discovery mechanism. Give concepts, practices, patterns, anti-patterns, tools, decisions, stages, and sources stable IDs. Use typed edges such as `applies_at`, `requires`, `implements`, `avoids`, `verified_by`, and `supported_by`. Store concise guidance, applicability, and rationale on nodes, with longer recipes in local records retrieved on demand.

Have Synlynk’s prompt generator call `retrieve(pack, stage, task, stack, budget)`. Prefer explicit workflow stage and manifest-derived stack, then infer from task text when needed. Rank by task relevance, stage and version fit, and criticality. Include prerequisites and verification nodes before optional neighbors. Cap total pack context at 1,500 tokens per task, including follow-up retrieval. Cite `[pack@version#node → source-id]`. Surface the rationale and tradeoff alongside decisions so the human driver can judge the model’s recommendation.

Generate Orient, Design, Build, Test, Ship, and Operate reference blocks from graph edges. Require an authoritative URL for every item, with publisher, document anchor, applicable versions, last verification, and expiry. Check link reachability and whether the cited passage supports the claim. Offline, serve reviewed local guidance, flag stale evidence, and defer steps that require current policy. Tool and practice records should specify version ranges, prerequisites, command templates, working directory, expected results, and verification commands.

Add a v4 graph manifest that preserves v2/v3 workflow and task mappings. Have Creator compile source-backed drafts and report coverage gaps. Have Updater recheck changed or expiring claims and rerun evaluations before digest-pinned review. Use an independent gold key of expected nodes, actions, and failure conditions. My proposed release gate is a blinded comparison using the same model and tasks with and without the pack. Require a 10-point rubric gain, retrieval precision ≥80% and recall ≥90%, zero critical misses, and every task within budget.

I recommend adopting this graph-first model and piloting it with `mobile_applications` 1.1. Use shared concepts with Android/Kotlin and iOS/Swift branches. Cover architecture, DI, navigation, concurrency, persistence, networking, testing, accessibility, performance, security, CI, signing/release, crash/analytics, and deprecations. Require an end-to-end prompt run for each platform from design through signed internal build and crash triage, and clear all four known runtime defects before release.

### agy
[model=default; version=1.5.29]

**Status:** Last completed: `Roadmap drift: treat post_launch as placed (gh:#5962)` | Next: `DPC T5: Reviewed reference and release evidence (spec S5)`

**Analysis & Design**

**(a) Graph Anatomy:** Model the pack as a typed local knowledge graph with nodes `Concept`, `Practice`, `Pattern`, `AntiPattern`, `Tool`, `Decision`, `Stage` (`orient|design|build|test|ship|operate`), and `Source`. Edges: `APPLIES_AT` (→`Stage`), `RECOMMENDS`/`AVOIDS` (→`Practice`/`Pattern`/`AntiPattern`), `USES_TOOL` (→`Tool`), `DECIDES` (→`Decision`), `REQUIRES`/`CONFLICTS_WITH`, and `CITED_BY` (→`Source`). Store compact LLM-ready summaries (50–120 tokens), rationales, and commands in nodes; retrieve 1–2 hop subgraphs; keep full external docs only as linked `Source`s.

**(b) Prompt-Time Querying:** `synlynk` queries the local graph per task using active `Stage`, stack tags, and task keywords via `query_graph()`/`get_community()`, ranking by stage match, stack filter, and degree centrality. It injects the top-K subgraph strictly within the ~1.5K-token Core budget, formatted as compact `[node_id]` rules/commands with inline `[src:<id>]` citations.

**(c) Stage Link Blocks & Secondary Reference Rule:** Organize `Source` nodes into stage-keyed link blocks (`orient`..`operate`) with `{id, title, url, authority_tier, retrieved_at, ttl_days, digest, verified_status}`. Primary discovery is always local graph traversal; links are secondary—used only for deep-dive verification or when `ttl_days` expires. Offline runs use cached graph nodes and warn on stale digests without failing.

**(d) Executable Tools & Practices:** `Tool` nodes carry `{cmd_template, min_version, platform, verify_cmd, expected_exit}`. `Practice` nodes bind `USES_TOOL` to `Tool`s so the model can immediately run and verify actions rather than reading prose.

**(e) Human Driver Support:** Include a concise `why` field (trade-off or failure mode) and `[src:<id>]` citation on every `Practice`, `Pattern`, `AntiPattern`, and `Decision`. This keeps the design LLM-first while giving human drivers transparent rationale.

**(f) Grounding Metrics & Gate:** Measure A/B task pass/defect rates (with vs. without pack), subgraph retrieval precision/recall against a gold Q&A set, and injected tokens/task. Minimum release gate: ≥20% pass-rate lift (or zero regressions on target defects), ≥0.80 retrieval recall, and ≤1.5K tokens/task.

**(g) Schema & Pipeline Updates:** Extend pack schema (v4) with `graph` (nodes/edges) and stage-keyed `links` alongside existing `stacks`/`tasks`. Update the Creator/Updater pipeline to: `graphify extract --mode deep` → automated fact-check (URL/digest + `verify_cmd` execution) → gold-key eval gate → digest-pinned review record.

**(h) MVP `mobile_applications` 1.1:** Build a stage-indexed graph covering the 14 uncovered topics and 4 runtime defects—linking iOS/Android `Decision`s (`orient`), offline/auth `Pattern`s (`design`), lifecycle `AntiPattern`s + CLI `Tool`s (`build`/`test`), signing/store `Practice`s (`ship`), and telemetry `Source`s (`operate`).

**Position:** I recommend **adopting the v4 graph-first LLM Guidebook model immediately** and gating `mobile_applications` 1.1 on the ≥0.80 recall / ≥20% lift / ≤1.5K-token benchmark. Replacing human onboarding prose with stage-routed, citation-backed subgraphs and executable `Tool` nodes directly solves grounding efficiency for both the model and its human driver.

### grok
[model=default; version=grok 1.0.112 (87734434fd21) [stable]]

I'll ground this panel position in the existing domain-pack decision, graphify skills, and pack schema before recommending the LLM-first redesign.

## Panel analysis

The superseded decision centred on human onboarding. Owner feedback flips the consumer: the pack is a **guidebook for LLM grounding**, shipped through synlynk-generated prompts. Keep three-tier budgets, typed knowledge, citations, and outcome gates; drop profiles-as-onboarding-kit, day-0 ramps, and role/charter deltas as first-class design.

### (a) Graph anatomy
Ship the pack as a local **graphify knowledge graph** (primary discovery). Nodes: `concept`, `practice`, `pattern`, `anti_pattern`, `tool`, `decision`, `stage`, `source`. Edges: `requires`, `conflicts_with`, `implements`, `uses`, `applies_at`, `cites`, `supersedes`. **In-graph:** short claims, when/when-not, verify hints, ranked neighbours. **Retrieved:** card bodies (~40-word summary + actionable steps). **Linked only:** full docs via `source` nodes (secondary).

### (b) Stage-routed retrieval
Prompts call `synlynk pack retrieve --domain … --stage {orient|design|build|test|ship|operate} --task … --budget N`. Router seeds from stage + task tags, expands 1–2 hops, ranks by stage fit × confidence × recency, truncates to budget. Citation format: `[node_id → source_id§section]`. Offline: graph-only; links deferred.

### (c) Link blocks
Per stage: ordered `link_blocks[{stage, purpose, items[{title, url, section, version, accessed, expires, digest}]}]`. Every claim/node carries a secondary `source`; discovery stays local. Expired digests fail Updater QA.

### (d) Tools & practices
`tool` nodes: `bin`, `min_version`, `install_hint`, `verify_cmd`. `practice`/`pattern`: steps + `verify`. Model can act without browsing.

### (e) Human driver
Surface `why` and tradeoffs on retrieved nodes for the driver who is weak in-domain. No onboarding ramp as design centre.

### (f) Grounding gate
Align with the eval decision: citation coverage + decision-bank lift (≥10/12, ≥+10 pts, ≤1 harmful) every digest change; retrieval P/R on gold queries; tokens/task. Task A/B is release sample. Minimum: 100% critical topics in-graph, probes pass, mean retrieve ≤ Core slice.

### (g) Schema & pipeline
Schema **v4**: graph manifest + node/edge types; freeze string competencies → nodes; keep v2/v3 load. Creator drafts graph + evidence lock; Updater on expiry/digest; pipeline: draft → fact-check against pinned sources → gold-key probes.

### (h) `mobile_applications` 1.1 MVP graph
Fix 4 runtime defects. Seed ~40–60 nodes covering the 14 gaps across both stacks: architecture/DI, navigation, concurrency, networking, testing, perf, security, CI/signing, a11y, crash/analytics, deprecations; stage edges for orient→operate; tools (Gradle, adb, Xcode, Compose/SwiftUI); secondary Apple/Android/OWASP links. Tier-0 spine ≤800 tokens (index + top rules).

**Position:** Supersede the adoption-kit decision with an **LLM grounding guidebook**: local graphify pack as primary discovery, stage-routed subgraph retrieval inside the Core budget, secondary authoritative links per stage, actionable tool/practice nodes with verify commands, human `why` as a side effect, and probe+coverage gates before activation. Implement as schema v4; pilot on `mobile_applications` 1.1 as that graph.

## Synthesis
# Decision: domain pack as an LLM grounding graph (schema v4)

This supersedes `2026-12-18-what-should-a-synlynk-domain-pack-contai`. All four panelists agree on the core design. The differences were in gate thresholds and in a few details, which I resolve below.

## (a) Anatomy
- **Nodes:** `concept`, `practice`, `pattern`, `anti_pattern`, `tool`, `decision`, `stage`, `source`. Every node has a stable ID such as `mobile:p-offline-queue`.
- **Edges:** `applies_at(stage)`, `requires`, `conflicts_with`, `mitigates(anti_pattern)`, `implemented_by(tool)`, `decided_by`, `supersedes` and `cites(source)`. Each edge has a weight.
- **In the graph (always loaded):** a 1–3 line imperative `claim`, a `why` line, `applies_when`/`not_when`, `stage`, `stack` tags, `confidence`, an optional `verify`, and the `cites` edge. Each node is 50–120 tokens.
- **Retrieved on demand:** card bodies, with steps, recipes, examples and tradeoff detail, held in local records keyed by node ID.
- **Linked only:** full external documents, reachable through `source` nodes. They are never browsed during a task.
- **Invariant:** a node with no `cites` edge cannot merge.

## (b) Retrieval interface
- **Command:** `synlynk pack query --domain D --stage S --task T [--stack K] [--budget N]`. Prompt generation calls it.
- **Stage and stack:** the workflow stage comes first, then the stack from manifest detection, then inference from the task text.
- **Seeding and ranking:** seed from stage plus task tags, then expand 1–2 hops. Rank by stage fit × stack and version fit × confidence × edge weight × criticality.
- **Mandatory inclusions:** anti-patterns and `verify` nodes that apply are always included, and prerequisites come before optional neighbours.
- **Budget:** a 1.5K total cap per task, including follow-up retrieval. A Tier-0 spine of about 800 tokens (index plus top rules) is always present, and the retrieved subgraph fills the rest.
- **Citation format:** `[mobile:p-offline-queue → s12§3] claim — why`. Models cite node IDs, and the source ID resolves through the graph.

## (c) Link blocks and the secondary-reference rule
- **Blocks:** `link_blocks[]` are derived from graph edges, one per stage (orient, design, build, test, ship, operate).
- **Source fields:** `id, title, url, publisher, anchor, applicable_versions, retrieved, expires` (90–180 days), `content_hash` and `status`.
- **Rule:** every node cites at least one source, but discovery is always local. A link is opened only to verify a claim or when the evidence has expired.
- **Verification:** the Updater runs a reachability check, a hash-drift check, and a check that the cited passage supports the claim.
- **Expired or drifted sources:** these fail Updater QA, which opens a diff for review.
- **Offline:** the graph answers fully. Sources are marked `unverified` and the result is flagged. Offline never blocks work, and steps that need current policy (such as store rules) are deferred.

## (d) Tools and practices
- **`tool`:** `bin`, `install`, `version_range`, `platform`, `commands[]` (template and working directory) and `verify_cmd` with `expected_exit`.
- **`practice` and `pattern`:** ordered steps, `implemented_by → tool`, and a `verify` that reuses the v3 task schema.
- **Result:** the model can act and confirm without browsing.

## (e) Human driver
- The `why`, tradeoff and `not_when` fields appear on every retrieved decision, practice and anti-pattern. A `synlynk pack explain <node>` view renders them for a person.
- There are no profiles or onboarding ramps, and no role or charter deltas as design elements.

## (f) Measurement and minimum gate
**Method:** a fixed task set run blind, with the same model, with and without the pack. It is graded against an independent gold key of expected nodes, actions and failure conditions. Retrieval is scored on gold queries, and tokens per task are measured.

**Release gate**, which I chose from the panel's four proposals:
- Rubric gain ≥ +10 points, or a ≥20% pass-rate lift, and a ≥60% blind win rate.
- Decision bank ≥10/12 with at most 1 harmful answer. This matches the eval decision.
- Retrieval recall ≥0.90 on critical nodes and ≥0.80 overall. Precision ≥0.60, because the budget forces tradeoffs. Zero critical misses.
- Every task within 1.5K tokens.
- 100% node citation coverage, and all probes pass.

The same gate reruns whenever the digest changes.

## (g) Schema, Creator/Updater and content pipeline
- **Schema v4:** adds `graph{nodes, edges}`, `link_blocks`, `tools` and a gold-key reference. v2/v3 `stacks`, `workflows` and `tasks` still load, and `competencies` are frozen as nodes. A v3 export is kept for compatibility.
- **Pipeline:** `graphify extract` draft, then fact-check, then gold key written before merge, then the eval gate, then a digest-pinned review record.
- **Fact-check:** each claim is checked against its pinned source, and every `verify_cmd` is executed.
- **Creator:** compiles source-backed drafts and reports coverage gaps.
- **Updater:** rechecks expiring or changed sources and claims, reruns the eval, and opens diffs.

## (h) mobile_applications 1.1 (minimal viable graph)
- **Order of work:** fix the 4 runtime defects first. Then build about 40–60 nodes across the 6 stages, with shared concepts and Android/Kotlin and iOS/Swift branches.
- **Coverage:** the 14 uncovered topics (architecture/DI, navigation, concurrency, persistence/offline sync, networking, testing, accessibility, performance, security/permissions, CI, signing/release, store review, crash/analytics, deprecations).
- **Tools:** Gradle, adb, Xcode and the platform toolchains, each with a `verify_cmd`.
- **Sources:** secondary links to Apple, Android and OWASP.
- **Acceptance:** one end-to-end prompt run per platform, from design to a signed internal build and crash triage.

**Decision:** Adopt the graph-first LLM grounding guidebook as pack schema v4. The pack is a typed local graphify graph (concept, practice, pattern, anti-pattern, tool, decision, stage, source) and is the primary discovery mechanism. Synlynk-generated prompts call `synlynk pack query` by stage, stack and task. It returns a ranked 1–2 hop subgraph within the 1.5K-token Core budget, with `[node → source§section]` citations. Anti-patterns and `verify` commands are always included when they apply. Each stage has a link block, and every node carries at least one secondary authoritative source with `retrieved`, `expires`, `content_hash` and `status`. Offline, the graph answers fully and stale sources are only flagged. Tools carry versions, command templates and `verify_cmd`. Humans benefit through `why` and tradeoff fields, not an onboarding ramp. A pack activates only after the blind with/without A/B passes: ≥+10 rubric points, ≥10/12 decision bank, at most 1 harmful answer, recall ≥0.90 on critical nodes and ≥0.80 overall, precision ≥0.60, zero critical misses, and every task within 1.5K tokens. Creator and Updater follow draft, fact-check, gold key, eval gate, then a digest-pinned review. Pilot it as `mobile_applications` 1.1 after the 4 runtime defects are fixed.

## Decision
**Decision:** Adopt the graph-first LLM grounding guidebook as pack schema v4. The pack is a typed local graphify graph (concept, practice, pattern, anti-pattern, tool, decision, stage, source) and is the primary discovery mechanism. Synlynk-generated prompts call `synlynk pack query` by stage, stack and task. It returns a ranked 1–2 hop subgraph within the 1.5K-token Core budget, with `[node → source§section]` citations. Anti-patterns and `verify` commands are always included when they apply. Each stage has a link block, and every node carries at least one secondary authoritative source with `retrieved`, `expires`, `content_hash` and `status`. Offline, the graph answers fully and stale sources are only flagged. Tools carry versions, command templates and `verify_cmd`. Humans benefit through `why` and tradeoff fields, not an onboarding ramp. A pack activates only after the blind with/without A/B passes: ≥+10 rubric points, ≥10/12 decision bank, at most 1 harmful answer, recall ≥0.90 on critical nodes and ≥0.80 overall, precision ≥0.60, zero critical misses, and every task within 1.5K tokens. Creator and Updater follow draft, fact-check, gold key, eval gate, then a digest-pinned review. Pilot it as `mobile_applications` 1.1 after the 4 runtime defects are fixed.

> Signatures: see 2026-12-18-revision-of-the-domain-pack-content-mode.json
