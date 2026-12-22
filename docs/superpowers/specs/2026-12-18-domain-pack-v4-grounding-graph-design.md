# Domain Pack v4: Graph-First LLM Grounding Guidebook

Status: Proposed, pending owner review (assigned to the workspace owner)
Decision record: `project-docs/decisions/2026-12-18-revision-of-the-domain-pack-content-mode.md`
Related: gh:#5339, #5974, #5982, #5960, #5969. Amends the Creator/Updater spec
(`2026-12-17-domain-pack-creator-updater-design.md`) and plan (#5969).

## 1. Problem and intent

`mobile_applications` 1.0.0 was judged insufficient (#5981): two competencies,
four runtime defects and fourteen uncovered critical topics. The deeper issue is
that the pack was shaped as a small rule list. Owner intent (2026-12-18): a
domain pack is a **guidebook to a topic that grounds an LLM**, delivered through
synlynk-generated prompts, so a model and its human driver can adopt a domain's
best practices even where neither is expert. It must be efficient to distribute,
discovered locally and primarily through a graphify graph, and backed by
authoritative secondary links, tools and practices.

## 2. Design

### Anatomy
- **Nodes:** `concept`, `practice`, `pattern`, `anti_pattern`, `tool`,
  `decision`, `stage`, `source`. Stable IDs such as `mobile:p-offline-queue`.
- **Edges (weighted):** `applies_at(stage)`, `requires`, `conflicts_with`,
  `mitigates(anti_pattern)`, `implemented_by(tool)`, `decided_by`, `supersedes`,
  `cites(source)`.
- **Always in the graph (50-120 tokens per node):** imperative `claim` (1-3
  lines), `why`, `applies_when`/`not_when`, `stage`, `stack` tags, `confidence`,
  optional `verify`, and a `cites` edge.
- **Retrieved on demand:** card bodies (steps, recipes, examples, tradeoffs) in
  local records keyed by node ID.
- **Linked only:** external documents, reachable through `source` nodes and never
  browsed during a task.
- **Invariant:** a node with no `cites` edge cannot merge.

### Retrieval interface
`synlynk pack query --domain D --stage S --task T [--stack K] [--budget N]`,
called by prompt generation.
- Stage from the workflow, then stack from manifest detection, then inference
  from task text.
- Seed from stage plus task tags, expand 1-2 hops. Rank by stage fit x stack and
  version fit x confidence x edge weight x criticality.
- Applicable anti-patterns and `verify` nodes are always included; prerequisites
  precede optional neighbours.
- Budget: 1.5K tokens per task including follow-ups; a Tier-0 spine of about 800
  tokens (index plus top rules) is always present.
- Citation format: `[mobile:p-offline-queue -> s12§3] claim - why`.

### Link blocks and the secondary-reference rule
- `link_blocks[]` derive from graph edges, one per stage (orient, design, build,
  test, ship, operate).
- Source fields: `id, title, url, publisher, anchor, applicable_versions,
  retrieved, expires` (90-180 days), `content_hash`, `status`.
- Every node cites at least one source; discovery is always local. A link is
  opened only to verify a claim or when evidence has expired.
- Updater checks reachability, hash drift and that the cited passage supports the
  claim. Expired or drifted sources fail Updater QA and open a diff for review.
- Offline: the graph answers fully; sources are marked `unverified` and the
  result is flagged. Offline never blocks work; steps needing current policy
  (such as store rules) are deferred.

### Tools and practices
- `tool`: `bin`, `install`, `version_range`, `platform`, `commands[]` (template,
  working directory), `verify_cmd` with `expected_exit`.
- `practice` and `pattern`: ordered steps, `implemented_by -> tool`, and a
  `verify` reusing the v3 task schema.

### Human driver
`why`, tradeoff and `not_when` appear on every retrieved decision, practice and
anti-pattern. `synlynk pack explain <node>` renders them. There is no onboarding
ramp, profile system or role/charter delta in this design.

### Schema v4 and compatibility
Adds `graph{nodes, edges}`, `link_blocks`, `tools` and a gold-key reference.
v2/v3 `stacks`, `workflows` and `tasks` still load; `competencies` freeze as
nodes. A v3 export is kept for compatibility.

## 3. Content pipeline and gate

Pipeline: `graphify extract` draft, fact-check (each claim against its pinned
source, every `verify_cmd` executed), gold key written before merge (panel
proposes, owner approves contested items, frozen and hashed), eval gate,
digest-pinned review record. Authoring is harness-drafted from cited sources with
independent cross-harness review and owner sign-off. Built-in packs get no
exemption from this gate.

Release gate (blind, same model, with versus without pack, graded against the
gold key):
- Rubric gain >= +10 points, or >= 20% pass-rate lift, and >= 60% blind win rate.
- Decision bank >= 10/12, at most 1 harmful answer (see
  `2026-12-18-what-eval-should-gate-whether-a-domain-p`).
- Retrieval recall >= 0.90 on critical nodes and >= 0.80 overall, precision >=
  0.60, zero critical misses.
- Every task within 1.5K tokens; 100% node citation coverage; all probes pass.

The gate reruns on any digest change. Spend caps stay $5 per pack version and
$25 per week. Freshness: citation expiry, source-change checks and a quarterly
re-eval.

## 4. Invariants
1. No node without a source; no activation without a passing gate and a
   digest-pinned review record.
2. Retrieval never exceeds the budget; the graph answers offline.
3. The gold key is hidden from the draft stage; only its hash is visible.
4. Existing v2/v3 packs keep loading unchanged.

## 5. Stories (proposed footprints)

| Story | Footprint | Depends on |
| --- | --- | --- |
| G0. Fix four mobile runtime defects (iOS test task, extension indexing for `kotlin`/`swift`, `*.xcodeproj` bundles, misfiled anti-pattern) | `synlynk/packs/mobile_applications.json`, `synlynk/domaingraph.py`, `tests/` | none |
| G1. Schema v4 graph, link blocks, tools | `synlynk/domain_pack_schema.py`, tests | G0 not required |
| G2. `pack query` retrieval and prompt integration | `synlynk/pack.py`, `synlynk/domain_pack_query.py`, tests | G1 |
| G3. Content pipeline and gold key tooling | `synlynk/domain_pack_content.py`, tests | G1 |
| G4. Eval gate (blind A/B, retrieval metrics) | `synlynk/domain_pack_eval.py`, tests | G2, G3 |
| G5. Creator/Updater rework onto the above | `synlynk/domain_pack_creator.py`, `domain_pack_updater.py` | G1-G4 |
| G6. `mobile_applications` 1.1 pilot (40-60 nodes, 14 topics) | `synlynk/packs/mobile_applications.json`, review record | G0-G5 |

The Creator plan's T1-T4 proceed against G1/G5; T5 (reference pack release
evidence) is replaced by G6.

## 6. Owner decisions (2026-12-18, ticked on PR #6006)

1. **Pilot acceptance:** sufficient. One end-to-end prompt run per platform to a signed internal build plus crash triage is the G6 acceptance test.
2. **Gold key owner:** confirmed. The owner reviews contested items only; the panel carries the rest.
3. **Roadmap placement:** goal-19738500 at v0.44.0.
4. **Dispatch:** approved. After this spec merges, create GOVERNS-linked stories G0-G6 and dispatch in dependency order, within the per-job and per-day cost caps and quota pacing.
