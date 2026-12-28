---
status: implemented
---

# Goals v2 reader and writer audit

**Governing Goal(s):** goal-56847b82

Audited source at `262144c7`. The [merged design](../specs/2026-12-19-goals-v2-design.md)
entered main at `5b3e5937`. The owner selected A on all four decisions on
2026-12-19. Keep `kind` and add `lifespan` (feature → deliverable, loop and
strategic → standing), require a metric for standing goals with manual sources
allowed, sequence as the IBPD Phase 3 foundation after P3/P8 and Domain Pack v4,
and keep `arc_version` as the current pointer alongside many-to-many
placements. [Decision record](https://github.com/nikhilsoman/synlynk/issues/6030)

## Why roadmap add leaves one goal per arc

`synlynk/cli.py:1972` parses `--goal-id` and the handler at
`synlynk/cli.py:3868` passes it to `cmd_roadmap_add`. For an existing arc
without a phase argument, `synlynk/db.py:4840` reads the representative
`roadmap_arcs.goal_id`. If it differs from the supplied ID, the command ensures
the supplied goal exists, clears `arc_version` and sets
`placement_status='unplaced'` for **every other goal** sharing that version
(`synlynk/db.py:4849`), then places the supplied goal (`synlynk/db.py:4854`).
That clears phase goals too. If the supplied goal already represents the arc,
the branch is a no-op for placement. New arcs go through the view's insert
trigger, which inserts or updates the requested goal by unique `goal_id`.
The view groups by `arc_version` and exposes one representative goal ID.
The database already supports multiple goals sharing the same arc version.

The minimal fix is to remove the peer-clearing UPDATE and perform the existing
ensure-and-place operations on the requested goal only. The representative
lookup and inequality guard can go as well, so repeating an add simply
reasserts the same goal's placement. Preserve the existing status, anchor,
new-arc and phase paths for the narrow fix. Verify by adding two goals to an
existing arc with a phase, repeating both adds, and checking all three rows
remain placed and the arc still appears once. Moving the same goal to another
arc still replaces its current pointer until `goal_placements` lands.

## Migration and behavior implications

| Addition | Required integration |
| --- | --- |
| `goals.lifespan` | Backfill independently of kind. Preserve kind-specific loop and master selection. Review every active/terminal filter for standing goals, including `met` as reversible and `retired` as terminal. Arc/phase status triggers and release publish currently operate on groups of goals and can close standing goals on delivery. |
| `goals.parent_goal_id` | Use nullable goal identity with cycle, depth and workspace validation at creation/reparenting. Keep primary story ownership and contribution links intact. Record child creation and completion without completing the parent. Define deletion and supersession behavior before enabling FK enforcement on existing arc deletion paths. |
| `goal_events` | Record committed lifecycle, intent, decision, contribution, story completion, measurement and placement actions idempotently. Backfill from goal creation, effective contribution edges, story completion times, decisions and intent associations with backfill provenance. Keep goal status authoritative in goals. |
| `goal_metrics` | Enforce at creation and conversion of standing goals. Include implicit creators such as decision recording, roadmap triggers and GOVERNS. Introduce observe-mode drift checks for legacy standing goals before enforcement. |
| `goal_measurements` | Append attributed readings against a goal's metric. Evaluate targets and update standing progress and its event in the same transaction. A release or story completing provides distinct evidence from a measurement. |
| `goal_placements` | Seed from existing placed rows after legacy normalization. Update membership and the current pointer in one transaction, including merge/relabel/move operations. Define deterministic latest placement and deduplicate by goal and arc before aggregation. Preserve view shape and stable arc/phase identities. Review single representative consumers and arc-wide update/delete triggers before changing the view. |

## Indirect callers and projections

| File and line | Access | Columns touched | Goals v2 impact |
| --- | --- | --- | --- |
| `synlynk/intent.py:46`, `:128` | Reader | goals.goal_id, outcome, criterion via dynamic SELECT | Candidate matching sees goal prose. Capture persists proposed associations in intent_captures. Emit intent_linked at committed resolution with a stable intent reference. |
| `synlynk/team.py:904`, `synlynk/db.py:4570`, `:4607` | Writer | goal_id, outcome, criterion, kind, arc_version, phase_title, roadmap_priority, placement_status | Decide may mint a loop goal and place it. Integrate standing metric validation and preserve decision and placement history. |
| `synlynk/dispatch.py:6237`, `synlynk/context.py:230` | Reader | goal_id, outcome, criterion, deadline, status, created_at | Dispatch generates context from a single latest active goal where the DB fallback is used. Add bounded ledger/measurement context with explicit goal selection and review visibility of met goals. |
| `synlynk/viz/data.py:334`, `:1018`, `synlynk/vizor_daemon.py:1120` | Reader | scoped goal fields with goal_id aliased to id, active filter | Goals JSON and timeline currently inherit scoped_goals. Add new fields deliberately and preserve existing keys and workspace isolation. |
| `synlynk/uxcore.py:337`, `synlynk/viz/gantt.py:439` | Reader | goal_id, outcome, criterion, status via the active goal payload, plus contribution and arc projections | Goal lanes and badges need membership-aware rendering for multiple goals per arc. Define how hierarchy and standing progress appear without duplicating story lanes. |
| `synlynk/status.py:364` | Reader | Harness and runtime status fields | The CLI status JSON formatter has no direct goal-table projection. The goal status command and Vizor goals JSON have their own projections. |
| `synlynk/cli.py:4238`, `synlynk/coldstart.py:146`, `:766` | Writer | Delegates to goal create, link, update and roadmap add helpers | Centralize lifecycle and placement rules in the storage-facing helpers so normal CLI and bootstrap share them. |
| `synlynk/migrations/m0052_todo_projection_indexes.py:10` | Writer | goals.arc_version, goals.status, goal_contributions.story_id and goal_id | Preserve existing indexes for compatibility and index membership lookups separately. |

## SQL inventory

The table covers application queries, schema/view/trigger definitions, legacy
migrations and self-test fixtures under `synlynk/`. Writer rows can also read
rows as part of a mutation or definition. Column lists include predicates,
projections and assignments. Dynamic SQL shapes and the main indirect callers
are called out separately above. Phase view access is included because the
view reads and writes the underlying goal rows.

| File and line | Access | Columns touched | Goals v2 impact |
| --- | --- | --- | --- |
| `synlynk/backlog.py:266` `_load_active_goals` | Reader | goals: goal_id, outcome, criterion, status | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/backlog.py:810` `link_backlog_item_to_goal` | Writer | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/backlog.py:823` `link_backlog_item_to_goal` | Writer | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/board.py:124` `_build_goal_cards` | Reader | goals: dynamic projection or predicate | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/context.py:231` `_generate_context_from_db` | Reader | goals: goal_id, outcome, criterion, deadline, status, created_at | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/db.py:1186` `_migrate_governs_tenancy` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:1188` `_migrate_governs_tenancy` | Writer | goals: product_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1190` `_migrate_governs_tenancy` | Reader | goal_contributions: row existence or schema metadata | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:1192` `_migrate_governs_tenancy` | Writer | goal_contributions: resolution_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:1194` `_migrate_governs_tenancy` | Writer | goal_contributions: resolved_at | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:1197` `_migrate_governs_tenancy` | Writer | goals: id, goal_id, product_id, created_at | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1218` `_migrate_governs_tenancy` | Writer | goals: product_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1235` `_migrate_governs_tenancy` | Reader | goals: product_id, goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:1244` `_migrate_governs_tenancy` | Writer | goals: status, criterion, outcome, goal_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:1417` `_run_legacy_migration_and_repairs` | Writer | goals: goal_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1475` `_run_legacy_migration_and_repairs` | Reader | goal_contributions: row existence or schema metadata | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:1479` `_run_legacy_migration_and_repairs` | Writer | goal_contributions: link_status | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:1485` `_run_legacy_migration_and_repairs` | Writer | goal_contributions: skip_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:1489` `_run_legacy_migration_and_repairs` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:1492` `_run_legacy_migration_and_repairs` | Writer | goals: kind | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1498` `_run_legacy_migration_and_repairs` | Writer | goals: goal_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:1964` `_run_legacy_migration_and_repairs` | Writer | roadmap_arcs: id, version, title, status, target_date, notes | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:1972` `_run_legacy_migration_and_repairs` | Writer | roadmap_arcs, roadmap_phases: id, arc_version, version, phase_title, status, priority, story_id, notes | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:2022` `_run_legacy_migration_and_repairs` | Writer | goals: id, goal_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:2035` `_run_legacy_migration_and_repairs` | Writer | goals: status, goal_id, story_id, created_at | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:2072` `_run_legacy_migration_and_repairs` | Writer | goals: goal_id | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:2084` `_run_legacy_migration_and_repairs` | Reader | roadmap_arcs: row existence or schema metadata | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:2087` `_run_legacy_migration_and_repairs` | Writer | goals, roadmap_arcs: goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:2631` `_rebuild_table_strip_roadmap_fks` | Writer | roadmap_phases: row existence or schema metadata | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:2631` `_rebuild_table_strip_roadmap_fks` | Writer | roadmap_arcs: row existence or schema metadata | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:2939` `_insert_cost_row` | Reader | roadmap_phases: id, arc_version, story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:2945` `_insert_cost_row` | Reader | roadmap_arcs: id, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:3248` `_migrate_import` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:3255` `_migrate_import` | Writer | roadmap_arcs: version, title, status, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:3258` `_migrate_import` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:3266` `_migrate_import` | Reader | roadmap_phases: arc_version, phase_title | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:3274` `_migrate_import` | Writer | roadmap_phases: arc_version, phase_title, status, priority | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:3278` `_migrate_import` | Reader | roadmap_phases: arc_version, phase_title | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:3898` `_generate_todo_md` | Reader | goal_contributions, goals, roadmap_arcs, roadmap_phases: story_id, title, status, created_at, version, arc_version, goal_id, placement_status, kind | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:4172` `_generate_roadmap_md` | Reader | roadmap_arcs: version, title, status, target_date, release_anchor, arc_uid, notes, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4177` `_generate_roadmap_md` | Reader | roadmap_phases: arc_version, phase_title, status, priority, story_id, notes, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4224` `_try_sync_arc_by_version` | Reader | roadmap_arcs: arc_uid, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4250` `_try_sync_story` | Reader | roadmap_arcs: arc_uid, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4570` `cmd_decision_record` | Writer | goals: goal_id, outcome, criterion, kind | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:4607` `cmd_decision_record` | Writer | goals: arc_version, phase_title, roadmap_priority, placement_status, goal_id, id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4832` `cmd_roadmap_add` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4838` `cmd_roadmap_add` | Writer | roadmap_arcs: status, version | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4841` `cmd_roadmap_add` | Reader | roadmap_arcs: goal_id, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4845` `cmd_roadmap_add` | Writer | goals: goal_id, outcome, criterion, kind | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:4849` `cmd_roadmap_add` | Writer | goals: arc_version, placement_status, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4854` `cmd_roadmap_add` | Writer | goals: arc_version, placement_status, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4858` `cmd_roadmap_add` | Writer | goals: arc_release_anchor, arc_version, placement_status | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4861` `cmd_roadmap_add` | Writer | roadmap_arcs: version, title, status, target_date, release_anchor, notes, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4870` `cmd_roadmap_add` | Writer | roadmap_phases: arc_version, phase_title, status, priority, story_id, notes | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4934` `cmd_roadmap_update` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4939` `cmd_roadmap_update` | Writer | goals: arc_release_anchor, arc_version, placement_status | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:4960` `cmd_roadmap_update` | Reader | roadmap_phases: id, arc_version, phase_title, status, priority, story_id, notes | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4965` `cmd_roadmap_update` | Reader | roadmap_phases: id, arc_version, phase_title, status, priority, story_id, notes | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4978` `cmd_roadmap_update` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:4999` `cmd_roadmap_update` | Writer | roadmap_phases: arc_version, phase_title, status, priority, story_id, notes, id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:5074` `cmd_story_ready` | Writer | roadmap_phases: status, story_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:5092` `cmd_story_ready` | Writer | roadmap_phases: status, story_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:5096` `cmd_story_ready` | Reader | goals: story_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5116` `_record_goal_link_status` | Reader | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:5120` `_record_goal_link_status` | Writer | goal_contributions: goal_id, story_id, link_status | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5136` `_record_goal_link_status` | Writer | goal_contributions: goal_id, story_id, link_status, skip_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5183` `cmd_story_done` | Writer | roadmap_phases: status, story_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/db.py:5187` `cmd_story_done` | Reader | goals: story_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5198` `cmd_story_done` | Reader | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:5544` `cmd_goal_create` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5547` `cmd_goal_create` | Writer | goals: goal_id, outcome, criterion, deadline, kind | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:5552` `cmd_goal_create` | Writer | goals: goal_id, outcome, criterion, deadline | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:5564` `cmd_goal_list` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5567` `cmd_goal_list` | Reader | goals: goal_id, outcome, criterion, deadline, status, kind, created_at | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/db.py:5570` `cmd_goal_list` | Reader | goals: goal_id, outcome, criterion, deadline, status, kind, created_at | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/db.py:5610` `cmd_goal_update` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5613` `cmd_goal_update` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5631` `cmd_goal_update` | Writer | goals: goal_id, dynamic projection or predicate | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/db.py:5646` `cmd_goal_update` | Reader | goal_contributions: story_id, goal_id, link_status, status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:5660` `cmd_goal_update` | Reader | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:5664` `cmd_goal_update` | Reader | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:5668` `cmd_goal_update` | Writer | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5673` `cmd_goal_update` | Writer | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5837` `cmd_goal_link` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/db.py:5848` `cmd_goal_link` | Writer | goal_contributions: story_id, goal_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5852` `cmd_goal_link` | Writer | goal_contributions: goal_id, story_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5858` `cmd_goal_link` | Writer | goal_contributions: story_id, goal_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/db.py:5871` `cmd_goal_status` | Reader | goals: goal_id, outcome, deadline, status, created_at | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/db.py:5886` `cmd_goal_status` | Reader | roadmap_arcs: version, goal_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/db.py:6526` `cmd_pr_check` | Reader | goal_contributions: story_id, goal_id, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:6534` `cmd_pr_check` | Reader | goal_contributions: story_id, goal_id, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db.py:6542` `cmd_pr_check` | Reader | goal_contributions: story_id, goal_id, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/db_schema.py:490` `schema` | Writer | goals: id, goal_id, product_id, outcome, criterion, deadline, status, kind, phase_id, placement_status, placement_reason, created_at | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:505` `schema` | Writer | goal_contributions, goals: id, goal_id, story_id, resolution_reason, resolved_at | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/db_schema.py:514` `schema` | Writer | goals: id, goal_id, product_id, created_at | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/db_schema.py:524` `schema` | Writer | goals: id, title, goal_id, status | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/db_schema.py:709` `schema` | Writer | roadmap_arcs: arc_version, id, version, outcome, phase_title, title, status, computed_status, deadline, target_date, arc_release_anchor, release_anchor, goal_id, is_milestone_eligible, arc_uid, notes, placement_status | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:748` `schema` | Writer | roadmap_phases: arc_version, phase_title, id, status, computed_status, roadmap_priority, priority, story_id, phase_uid, notes, goal_id, placement_status | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:785` `schema` | Writer | goals: goal_id, outcome, criterion, status, arc_version, arc_release_anchor, placement_status, title, version, release_anchor | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:807` `schema` | Writer | goals: status, arc_release_anchor, release_anchor, arc_version, version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:816` `schema` | Writer | goals: arc_version, version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:822` `schema` | Writer | goals: goal_id, outcome, criterion, status, arc_version, phase_title, roadmap_priority, story_id, notes, placement_status, priority | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:840` `schema` | Writer | goals: status, arc_version, phase_title, roadmap_priority, priority, story_id, notes, phase_id, id | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:856` `schema` | Writer | goals: arc_version, phase_title | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:863` `schema` | Writer | goals: placement_status, arc_version, arc_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:876` `schema` | Writer | goals: placement_status, arc_version, arc_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:888` `schema` | Writer | goals: placement_status, arc_version, phase_title, phase_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:901` `schema` | Writer | goals: placement_status, arc_version, phase_title, phase_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1006` `ensure_derived_roadmap_views` | Reader | goals: row existence or schema metadata | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/db_schema.py:1020` `ensure_derived_roadmap_views` | Writer | goals: dynamic projection or predicate | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/db_schema.py:1041` `ensure_derived_roadmap_views` | Writer | goals: arc_version, version, id, phase_id, phase_title, placement_status | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1049` `ensure_derived_roadmap_views` | Writer | goals: goal_id, outcome, criterion, kind, arc_version, placement_status, status, title, version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1056` `ensure_derived_roadmap_views` | Writer | goals: goal_id, outcome, criterion, kind, arc_version, phase_title, placement_status, status | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1081` `ensure_derived_roadmap_views` | Writer | roadmap_arcs: row existence or schema metadata | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1082` `ensure_derived_roadmap_views` | Writer | roadmap_arcs: row existence or schema metadata | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1084` `ensure_derived_roadmap_views` | Writer | roadmap_phases: row existence or schema metadata | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/db_schema.py:1085` `ensure_derived_roadmap_views` | Writer | roadmap_phases: row existence or schema metadata | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/doctor.py:558` `_roadmap_merge_drift_rows` | Reader | roadmap_phases: id, status, phase_title, notes, title, story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/doctor.py:608` `repair_roadmap_merge_parity` | Writer | roadmap_phases: status, id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/doctor.py:653` `_hc_roadmap_uid_consistency` | Reader | goals: arc_version, placement_status, arc_uid | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/doctor.py:658` `_hc_roadmap_uid_consistency` | Reader | goals: arc_version, phase_title, placement_status, phase_uid | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/doctor.py:688` `_hc_roadmap_uid_consistency` | Reader | goals: goal_id, arc_uid, arc_version, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:73` `story_arc_version` | Reader | goal_contributions, goals: arc_version, goal_id, story_id | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/gh_sync.py:98` `story_arc_version` | Reader | roadmap_phases: arc_version, story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:108` `_render_arc_description` | Reader | roadmap_arcs: notes, arc_uid | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:113` `_render_arc_description` | Reader | roadmap_arcs, roadmap_phases: phase_title, status, arc_version, version, arc_uid, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:136` `_arc_sync_fields` | Reader | roadmap_arcs: row existence or schema metadata | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:141` `_arc_sync_fields` | Reader | roadmap_arcs: version, title, status, target_date, arc_uid, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:180` `sync_arc` | Reader | roadmap_arcs: version, status, is_milestone_eligible, arc_uid | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync.py:286` `_cost_rollup_for_arc` | Reader | roadmap_arcs: id, arc_uid | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync_backfill.py:15` `run_backfill` | Reader | roadmap_arcs: arc_uid, is_milestone_eligible, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync_backfill.py:35` `run_backfill` | Reader | roadmap_arcs: arc_uid, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/gh_sync_cli.py:20` `cmd_sync_roadmap` | Reader | roadmap_arcs: arc_uid, is_milestone_eligible, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:30` `detect_goal_bucket_drift` | Reader | goals: goal_id, story_id, status, kind | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/governs_cli.py:95` `cmd_governs_start` | Writer | goals: goal_id, outcome, criterion, deadline, kind, placement_status, placement_reason | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:100` `cmd_governs_start` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:102` `cmd_governs_start` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/governs_cli.py:105` `cmd_governs_start` | Writer | goals: goal_id, outcome, criterion, deadline, kind, placement_status, arc_version, phase_title | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:110` `cmd_governs_start` | Reader | roadmap_phases: id, arc_version, phase_title | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:115` `cmd_governs_start` | Writer | goals: phase_id, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:120` `cmd_governs_start` | Writer | roadmap_phases: arc_version, phase_title, status, priority, notes | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:126` `cmd_governs_start` | Writer | goals: goal_id, outcome, criterion, deadline, kind, phase_id, placement_status | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:154` `cmd_governs_audit` | Reader | goals: placement_status, phase_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:158` `cmd_governs_audit` | Reader | goals: placement_status, phase_id, placement_reason | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:162` `cmd_governs_audit` | Reader | roadmap_phases: story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:172` `cmd_governs_audit` | Reader | goals: goal_id, status, superseded_by, phase_id, placement_status | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:236` `cmd_governs_reconcile_unplaced` | Reader | goals: goal_id, status, story_id, placement_status, phase_id, placement_reason | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:257` `cmd_governs_reconcile_unplaced` | Writer | goals: placement_status, placement_reason, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:284` `cmd_governs_rephase` | Reader | goals: phase_id, goal_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:287` `cmd_governs_rephase` | Reader | roadmap_phases: id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/governs_cli.py:292` `cmd_governs_rephase` | Writer | goals: phase_id, placement_status, placement_reason, goal_id | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/governs_cli.py:381` `cmd_governs_sweep` | Writer | goal_contributions: story_id, goal_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_cli.py:389` `cmd_governs_sweep` | Writer | goal_contributions: goal_id, story_id, link_status, skip_reason, resolution_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:86` `scoped_goals` | Reader | goals: goal_id, product_id, outcome, criterion, deadline, status, kind | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/governs_engine.py:96` `scoped_goals` | Reader | goals: goal_id, product_id, outcome, criterion, deadline, status, kind | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/governs_engine.py:126` `_ensure_resolution_columns` | Reader | goal_contributions: row existence or schema metadata | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/governs_engine.py:128` `_ensure_resolution_columns` | Writer | goal_contributions: link_status | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:130` `_ensure_resolution_columns` | Writer | goal_contributions: skip_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:132` `_ensure_resolution_columns` | Writer | goal_contributions: resolution_reason | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:134` `_ensure_resolution_columns` | Writer | goal_contributions: resolved_at | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:232` `associate_story` | Reader | goal_contributions: goal_id, link_status, story_id, resolved_at | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/governs_engine.py:243` `associate_story` | Reader | goals: status, goal_id | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/governs_engine.py:254` `associate_story` | Writer | goal_contributions: goal_id, story_id, link_status, resolution_reason, resolved_at | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:264` `associate_story` | Writer | goal_contributions: goal_id, story_id, link_status, skip_reason, resolution_reason, resolved_at | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:270` `associate_story` | Writer | goal_contributions: story_id, goal_id | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_engine.py:272` `associate_story` | Writer | goal_contributions: goal_id, story_id, link_status, skip_reason, resolution_reason, resolved_at | Preserve story-edge and skip semantics. Emit ledger events for real link changes only. |
| `synlynk/governs_gate.py:34` `story_governs_linkage` | Reader | goals: goal_id, dynamic projection or predicate | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/governs_gate.py:48` `story_governs_linkage` | Reader | goal_contributions: goal_id, story_id, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/governs_gate.py:57` `story_governs_linkage` | Reader | goals: phase_id, placement_status, goal_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/maintainer.py:1002` `_load_active_goals_for_sla` | Reader | goals: goal_id, created_at, status | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:30` `_up` | Writer | roadmap_arcs: id, version, title, status, target_date, notes | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:39` `_up` | Reader | roadmap_arcs: row existence or schema metadata | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:42` `_up` | Writer | roadmap_arcs: is_milestone_eligible | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:48` `_up` | Writer | roadmap_arcs: is_milestone_eligible, version, dynamic projection or predicate | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:54` `_up` | Reader | roadmap_arcs: id, version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:57` `_up` | Reader | roadmap_arcs: id, version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:64` `_up` | Writer | roadmap_phases: arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0029_roadmap_arcs_milestone_eligibility.py:68` `_up` | Writer | roadmap_arcs: id | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:40` `_up` | Reader | goals: row existence or schema metadata | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:43` `_up` | Writer | goals: dynamic projection or predicate | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:48` `_up` | Reader | goals: arc_version, placement_status, arc_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:56` `_up` | Writer | goals: arc_uid, placement_status, arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:62` `_up` | Reader | goals: arc_version, phase_title, placement_status, phase_uid | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0037_goals_arc_phase_uid.py:69` `_up` | Writer | goals: phase_uid, placement_status, arc_version, phase_title | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0038_github_sync_map_uid_cutover.py:38` `_up` | Reader | goals: arc_uid, placement_status, arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:20` `_up` | Reader | goals: row existence or schema metadata | Preserve existing identifiers and indexes when adding hierarchy and ledger relations. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:25` `_up` | Writer | goals: arc_release_anchor | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:28` `_up` | Writer | goals: arc_release_anchor, arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:35` `_up` | Reader | goals: arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:45` `_up` | Reader | goals: arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/migrations/m0043_roadmap_arc_relabel.py:54` `_up` | Writer | goals: arc_version | Recheck schema and upgrade order. Seed placements after legacy normalization, preserve view columns and review trigger side effects. |
| `synlynk/pr_staleness.py:242` `_roadmap_placement` | Reader | goal_contributions, goals, roadmap_phases: story_id, goal_id, dynamic projection or predicate | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/release_publish.py:28` `_closeout_release_arc` | Reader | roadmap_arcs: row existence or schema metadata | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/release_publish.py:32` `_closeout_release_arc` | Reader | roadmap_arcs: version, release_anchor | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/release_publish.py:38` `_closeout_release_arc` | Reader | roadmap_arcs: version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/release_publish.py:53` `_closeout_release_arc` | Reader | goals: arc_version, placement_status, status | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/release_publish.py:60` `_closeout_release_arc` | Writer | roadmap_arcs: status, version | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/release_sop.py:490` `mark_milestone_shipped_in_db` | Writer | roadmap_phases: status, version | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/roadmap_drift.py:103` `find_spec_goal_drift` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/roadmap_drift.py:137` `find_spec_goal_drift` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/roadmap_drift.py:183` `find_roadmap_drift` | Reader | goals: goal_id, placement_status, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/roadmap_drift.py:204` `find_roadmap_drift` | Reader | goals, roadmap_arcs: version, goal_id, status, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/roadmap_drift.py:227` `find_roadmap_drift` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/roadmap_identity.py:80` `merge_arcs` | Writer | goals: arc_uid | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/roadmap_identity.py:106` `split_arc` | Writer | goals: arc_uid, goal_id, dynamic projection or predicate | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/roadmap_identity.py:127` `move_phase` | Writer | goals: arc_version, phase_uid | Update current placement and placement history atomically. Review broad mutations before including standing goals. |
| `synlynk/roadmap_migration.py:49` `backfill_cost_entries_goals` | Reader | goals: id, arc_version, phase_title | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/selftest.py:859` `_scenario_migrate` | Writer | goals: goal_id, outcome, criterion, status | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/selftest.py:902` `_scenario_migrate` | Reader | roadmap_arcs: version, title, status, goal_id, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/selftest.py:905` `_scenario_migrate` | Reader | roadmap_phases: arc_version, phase_title, status, priority, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/selftest.py:1017` `_scenario_migrate_failure_injection` | Writer | goals: goal_id, outcome, criterion, status | Preserve kind and existing defaults. Route lifecycle changes through validation and ledger writes where applicable. |
| `synlynk/spec_lint.py:105` `load_known_goal_ids` | Reader | goals: goal_id | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/story_governance.py:26` `verify_story_four_point_attribution` | Reader | goal_contributions: goal_id, story_id, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/story_governance.py:39` `verify_story_four_point_attribution` | Reader | roadmap_phases: arc_version, phase_title, story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/story_governance.py:51` `verify_story_four_point_attribution` | Reader | roadmap_phases: arc_version, story_id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:81` `find_unstaffed_loop_goals` | Reader | goals: goal_id, outcome, kind, status | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/tpm_sweep.py:1038` `_derive_dynamic_bookends` | Reader | roadmap_arcs: title, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1207` `_resolve_packaging_target` | Reader | roadmap_arcs: row existence or schema metadata | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1208` `_resolve_packaging_target` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/tpm_sweep.py:1222` `_resolve_packaging_target` | Reader | roadmap_arcs: version, title, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1232` `_resolve_packaging_target` | Reader | goals: goal_id, phase_title, outcome, id, arc_version, status | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1250` `_resolve_packaging_target` | Reader | roadmap_arcs: version, title, status, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1263` `_resolve_packaging_target` | Reader | goals: goal_id, phase_title, outcome, id, arc_version, status | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1284` `_resolve_packaging_target` | Reader | goals: goal_id, id, outcome, status, dynamic projection or predicate | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/tpm_sweep.py:1319` `_resolve_packaging_target` | Reader | goals: arc_version, goal_id, id, dynamic projection or predicate | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1345` `_resolve_roadmap_metadata` | Reader | roadmap_arcs: title, version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1352` `_resolve_roadmap_metadata` | Reader | roadmap_arcs: version, title, status, id | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1363` `_resolve_roadmap_metadata` | Reader | goals: outcome, phase_title, arc_version | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/tpm_sweep.py:1410` `package_next_release_proposal` | Reader | goals: row existence or schema metadata | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/tpm_sweep.py:1421` `package_next_release_proposal` | Reader | goals: outcome, goal_id, id, dynamic projection or predicate | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/tpm_sweep.py:1613` `package_next_release_proposal` | Reader | goals: story_id, title, goal_id, id, status, priority, dynamic projection or predicate | Keep kind semantics. Audit active and terminal filters for met, paused and retired standing goals. |
| `synlynk/uxcore.py:208` `_goal_edges` | Reader | goal_contributions: row existence or schema metadata | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/uxcore.py:211` `_goal_edges` | Reader | goal_contributions: goal_id, story_id, dynamic projection or predicate | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/uxcore.py:222` `_goal_edges` | Reader | goal_contributions: story_id, skip_reason, link_status | Preserve story-edge and skip semantics. Keep story edges distinct from child goals and arc placements. |
| `synlynk/uxcore.py:237` `_gantt_projection` | Reader | roadmap_arcs: row existence or schema metadata | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/uxcore.py:244` `_gantt_projection` | Reader | roadmap_phases: id, arc_version, phase_title, status, priority, story_id, notes | Keep current pointer semantics where expected. Use membership for arc-wide queries and review representative goal assumptions. |
| `synlynk/uxcore.py:258` `_gantt_projection` | Reader | goals: goal_id, outcome | Existing projection remains compatible. Preserve stable goal identity. |
| `synlynk/workspace_agent.py:34` `cmd_workspace_agent_run` | Reader | goals: outcome, goal_id | Existing projection remains compatible. Preserve stable goal identity. |
