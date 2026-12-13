# PM-led planning and multi-harness work

December 13, 2026. Strategy for review.

Claude and Muse recommended amending the design before approval. The panel identified gaps in atomic ownership, external write fencing, and authority. [Panel synthesis](2026-12-13-pm-sweep-claude-muse-panel.md)

Synlynk should let an operator think, plan, and initiate work from any interactive harness. A single admission policy per workspace coordinates what can execute. Tracked implementation and review use headless dispatch whether initiated from an interactive session, the PM, TPM or Maintainer sweep, or another authorized agent. Interactive investigation and disposable local experiments remain available.

The PM sweep is custodian of the roadmap and keeps goals, epics, specs and plans linked and current. It reconciles duplicate intake and commissions the Architect when design or technical planning is needed. The Architect develops design, dependencies, evidence and implementation scope. TPM stages approved work and assembles release proposals. Maintainer tends operational health and performs authorized maintenance and release actions. Independent QA and the human release owner retain their existing gates.

A strategic objective can organize several durable goals. A goal commits to an outcome and criterion and may span releases. Feature goals close against their own evidence. Loop goals represent ongoing responsibilities. Targets, phases and stories break down the work. An epic organizes delivery and can delegate distinct stories. Synlynk currently supports primary and secondary story-to-goal links. This strategy does not require goal nesting or automatic roll-up closure.

Roadmap priority decides what starts next. A durable write reservation decides which change goes first when two admitted scopes overlap. Reprioritization can reorder unstarted work. An explicit handoff is required to displace an earlier conflicting reservation. One owner per canonical item prevents duplicate planning or implementation, while delegation and independent review support parallel work.

The roadmap supplies intent, priorities and dependencies to release assembly. TPM owns the release proposal and its approved execution envelope. The Merged Baseline inventories a pinned candidate against the last published artifact. The Governed Autonomy Proof selects the slices needed for a cross-arc outcome. Publication and goal completion retain separate evidence and authority. A roadmap update feeds future proposals unless an authorized change updates the current envelope. [Release operating proposal](2026-12-12-autonomy-release-operating-proposal.md)

Pilot with one existing epic. Make registered work visible, prove atomic claims, then have PM commission an Architect plan and TPM dispatch approved child stories. Observe overlapping scopes before enforcing their ordering. The pilot succeeds when an interactive request and a sweep request deduplicate, independent work runs concurrently, and overlapping changes land in reservation order without altering an approved release. [Draft design](../superpowers/specs/2026-12-13-pm-sweep-and-work-coordination-design.md)
