"""SQLite schema DDL for the synlynk state database.

Extracted from synlynk/__init__.py (R12, 2026-09-29) — pure SQL strings,
no logic. Consumed by synlynk/db.py and synlynk/__init__.py's own DB
connection helpers via a re-export in __init__.py.
"""

ONBOARDING_SESSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS onboarding_sessions (
    session_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    current_stage TEXT NOT NULL DEFAULT 'S1_Orientation',
    topology_status TEXT NOT NULL DEFAULT 'pending',
    topology_candidate TEXT,
    topology_confirmed TEXT,
    harness_probes TEXT,
    dependency_checks TEXT,
    first_win_meta TEXT,
    completed_at TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_onboarding_product ON onboarding_sessions(product_id);
"""

GREENFIELD_SESSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS greenfield_sessions (
    session_id TEXT PRIMARY KEY,
    project_name TEXT NOT NULL,
    raw_intent TEXT NOT NULL,
    github_repo TEXT,
    current_stage TEXT NOT NULL DEFAULT 'S0_FLEET',
    fast_forwarded INTEGER DEFAULT 0,
    dilemma_topic TEXT,
    dilemma_decision_id TEXT,
    daily_sync_channels TEXT,
    daily_sync_hour INTEGER DEFAULT 9,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_greenfield_project ON greenfield_sessions(project_name);
"""

SWEEP_RUNS_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS sweep_runs (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        role         TEXT NOT NULL,
        archetype    TEXT,
        sfia_code    TEXT,
        cycle_id     TEXT NOT NULL,
        started_at   TEXT NOT NULL,
        finished_at  TEXT,
        outcome      TEXT NOT NULL,
        effect_count INTEGER NOT NULL DEFAULT 0,
        error        TEXT,
        findings     TEXT
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS idx_sweep_runs_role_cycle
        ON sweep_runs(role, cycle_id)""",
    """CREATE INDEX IF NOT EXISTS idx_sweep_runs_role_started
        ON sweep_runs(role, started_at)""",
)

COORDINATOR_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS coordinator_meta (
        key TEXT PRIMARY KEY NOT NULL,
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS work_items (
        work_item_id TEXT PRIMARY KEY NOT NULL,
        product_id TEXT,
        repository TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS work_item_aliases (
        alias TEXT NOT NULL,
        kind TEXT NOT NULL,
        work_item_id TEXT NOT NULL REFERENCES work_items(work_item_id),
        PRIMARY KEY (alias, kind, work_item_id)
    )""",
    """CREATE TABLE IF NOT EXISTS attempts (
        attempt_id TEXT PRIMARY KEY NOT NULL,
        work_item_id TEXT NOT NULL REFERENCES work_items(work_item_id),
        purpose TEXT NOT NULL,
        incarnation TEXT NOT NULL,
        seq INTEGER NOT NULL UNIQUE,
        token TEXT NOT NULL UNIQUE,
        owner_session TEXT NOT NULL,
        request_key TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL,
        branch TEXT,
        harness TEXT,
        pid INTEGER,
        heartbeat_at TEXT,
        expires_at TEXT
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS ux_attempts_active
        ON attempts(work_item_id, purpose) WHERE status = 'active'""",
)


_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id      TEXT NOT NULL UNIQUE,
    title         TEXT,
    estimated_tokens INTEGER,
    actual_tokens INTEGER,
    engg_domain   TEXT NOT NULL DEFAULT 'backend',
    discipline    TEXT NOT NULL DEFAULT 'backend',
    org_domain    TEXT NOT NULL DEFAULT 'platform',
    role          TEXT NOT NULL DEFAULT 'dev',
    stage         TEXT NOT NULL DEFAULT 'open',
    org_domain_tags TEXT DEFAULT '[]',
    stack_tags    TEXT DEFAULT '[]',
    industry      TEXT DEFAULT 'unknown',
    phase         TEXT DEFAULT 'build',
    legacy_unmapped INTEGER NOT NULL DEFAULT 0,
    priority      INTEGER NOT NULL DEFAULT 5,
    readiness     TEXT NOT NULL DEFAULT 'draft',
    fingerprint   TEXT UNIQUE,
    source_type   TEXT,
    source_ref    TEXT,
    governs_stage TEXT DEFAULT 'open',
    gh_issue      TEXT,
    archived_at   TIMESTAMP,
    superseded_by TEXT DEFAULT NULL,
    repo_id       TEXT,
    type_id       TEXT,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS backlog_items (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id             TEXT UNIQUE,
    title               TEXT NOT NULL,
    body                TEXT,
    issue_number        INTEGER,
    gh_issue            TEXT,
    author              TEXT,
    labels              TEXT DEFAULT '[]',
    fingerprint         TEXT UNIQUE,
    role                TEXT NOT NULL DEFAULT 'dev',
    stage               TEXT NOT NULL DEFAULT 'open',
    governs_stage       TEXT NOT NULL DEFAULT 'open',
    complexity_tier     INTEGER DEFAULT 2,
    priority            INTEGER DEFAULT 5,
    goal_id             TEXT,
    acceptance_criteria TEXT DEFAULT '[]',
    status              TEXT NOT NULL DEFAULT 'staged',
    story_id            TEXT,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS model_families (
    family_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    context_geometry TEXT NOT NULL DEFAULT '{}',
    native_features TEXT NOT NULL DEFAULT '[]',
    prompt_adapter TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS models (
    model_id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL REFERENCES model_families(family_id),
    harness_binding TEXT NOT NULL,
    locality TEXT NOT NULL DEFAULT 'remote_api',
    quantization TEXT,
    rates TEXT NOT NULL DEFAULT '{}',
    entitlement_tier TEXT NOT NULL,
    context_geometry TEXT,
    native_features TEXT NOT NULL DEFAULT '[]',
    discovered INTEGER NOT NULL DEFAULT 0,
    discovery_source TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_models_family ON models(family_id);
CREATE INDEX IF NOT EXISTS idx_models_harness ON models(harness_binding);

CREATE TABLE IF NOT EXISTS capability_ratings (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id              TEXT NOT NULL REFERENCES stories(story_id),
    agent                 TEXT NOT NULL,
    model_version         TEXT NOT NULL DEFAULT 'unknown',
    model_at_dispatch     TEXT,
    model_at_completion   TEXT,
    split_model           INTEGER DEFAULT 0,
    engg_domain           TEXT NOT NULL DEFAULT 'backend',
    discipline            TEXT NOT NULL DEFAULT 'backend',
    org_domain            TEXT NOT NULL DEFAULT 'platform',
    role                  TEXT NOT NULL DEFAULT 'dev',
    stage                 TEXT NOT NULL DEFAULT 'open',
    org_domain_tags       TEXT DEFAULT '[]',
    stack_tags            TEXT DEFAULT '[]',
    industry              TEXT NOT NULL DEFAULT 'unknown',
    phase                 TEXT NOT NULL DEFAULT 'build',
    legacy_unmapped       INTEGER NOT NULL DEFAULT 0,
    signal_source         TEXT NOT NULL DEFAULT 'auto',
    quality               REAL NOT NULL DEFAULT 0.0,
    quality_auto          REAL,
    verifier_agent        TEXT,
    verifier_model        TEXT,
    test_pass_rate        REAL,
    build_success         INTEGER,
    dispatch_rework       INTEGER DEFAULT 0,
    micro_rework          INTEGER DEFAULT 0,
    pr_review_cycles      INTEGER DEFAULT 0,
    duration_vs_estimate  REAL,
    verified_by_ci        INTEGER,
    correct               INTEGER DEFAULT 1,
    note                  TEXT,
    pr_number             INTEGER,
    ed25519_sig           TEXT,
    requested_harness     TEXT,
    task_type             TEXT,
    gateway               TEXT NOT NULL DEFAULT 'native',
    ts                    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_timing_metrics (
    job_id             TEXT PRIMARY KEY REFERENCES daemon_jobs(job_id),
    harness            TEXT,
    model              TEXT,
    role               TEXT,
    mode               TEXT CHECK (mode IS NULL OR mode IN ('home', 'headless')),
    queue_seconds      REAL,
    active_seconds     REAL,
    ci_review_seconds  REAL,
    human_wait_seconds REAL,
    self_reported_json TEXT,
    cross_check_status TEXT CHECK (
        cross_check_status IS NULL OR
        cross_check_status IN ('agree', 'disagree', 'absent')
    ),
    recorded_at        TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pr_multiplier_applied (
    pr_number  INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_symbols (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    head_sha    TEXT NOT NULL,
    file        TEXT NOT NULL,
    language    TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    symbol_type TEXT NOT NULL,
    line        INTEGER,
    scanned_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_source_symbols_head ON source_symbols(head_sha);
CREATE INDEX IF NOT EXISTS idx_source_symbols_file ON source_symbols(file);

CREATE TABLE IF NOT EXISTS autopilot_runs (
    id            TEXT PRIMARY KEY,
    harness_name    TEXT NOT NULL,
    signal_type   TEXT NOT NULL,
    signal_hash   TEXT NOT NULL,
    severity      TEXT NOT NULL,
    summary       TEXT NOT NULL,
    status        TEXT NOT NULL,
    gh_issue_url  TEXT,
    pr_url        TEXT,
    story_id      TEXT,
    ts            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_autopilot_runs_hash ON autopilot_runs(signal_hash, ts);

CREATE TABLE IF NOT EXISTS daemon_jobs (
    job_id       TEXT PRIMARY KEY,
    agent        TEXT NOT NULL,
    harness      TEXT,
    role         TEXT,
    task         TEXT NOT NULL,
    story_id     TEXT,
    type_id      TEXT,
    status       TEXT NOT NULL DEFAULT 'queued',
    priority     INTEGER NOT NULL DEFAULT 5,
    depends_on   TEXT NOT NULL DEFAULT '[]',
    pid          INTEGER,
    pid_identity TEXT,
    termination_domain_json TEXT,
    parent_job_id TEXT,
    cleanup_deadline_at TEXT,
    process_state TEXT NOT NULL DEFAULT 'unknown' CHECK (
        process_state IN (
            'unknown', 'running', 'stop_requested', 'stopped_verified',
            'cleanup_unverified', 'cleanup_overridden'
        )
    ),
    enqueued_at  TEXT NOT NULL,
    started_at   TEXT,
    completed_at TEXT,
    exit_code    INTEGER,
    log_path     TEXT,
    log_file_durable TEXT,
    worktree_path TEXT,
    worktree_branch TEXT,
    terminal_claim_token TEXT,
    handoff_count INTEGER NOT NULL DEFAULT 0,
    previous_agents TEXT,
    dispatch_context TEXT,
    blocked_reason TEXT,
    context_mode TEXT,
    context_bytes INTEGER,
    model_tier TEXT,
    impact_score INTEGER DEFAULT 0,
    requested_model TEXT,
    resolved_model TEXT,
    task_type TEXT,
    task_type_explicit INTEGER,
    purpose TEXT CHECK (purpose IS NULL OR purpose IN ('implementation', 'review', 'other', 'shadow_review')),
    requested_harness TEXT,
    actual_harness TEXT,
    fallback_reason TEXT,
    session_id TEXT REFERENCES sessions(session_id),
    superseded_by TEXT DEFAULT NULL,
    lineage_root TEXT DEFAULT NULL,
    gh_write_evidence TEXT,
    gh_write_verification_attempts INTEGER NOT NULL DEFAULT 0,
    terminal_evidence_strength TEXT NOT NULL DEFAULT 'unknown',
    reconcile_terminal_skipped INTEGER NOT NULL DEFAULT 0,
    cost_missing_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_daemon_jobs_status ON daemon_jobs(status);

CREATE TABLE IF NOT EXISTS job_effect_contract (
    contract_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    target TEXT,
    expect TEXT NOT NULL,
    local_change_policy TEXT NOT NULL,
    receipt_policy TEXT NOT NULL,
    verification_deadline_at TEXT,
    contract_version INTEGER NOT NULL,
    started_at TEXT,
    expected_actor TEXT,
    required_predicates_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS job_evidence (
    evidence_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    result TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    source TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    confidence TEXT NOT NULL DEFAULT 'medium',
    attempt INTEGER NOT NULL DEFAULT 1,
    event_id TEXT NOT NULL,
    UNIQUE(job_id, source, attempt, event_id)
);
CREATE INDEX IF NOT EXISTS idx_job_evidence_job ON job_evidence(job_id, observed_at);
CREATE TABLE IF NOT EXISTS job_terminal_decision (
    job_id TEXT NOT NULL,
    status TEXT NOT NULL,
    exit_code INTEGER,
    verification_state TEXT NOT NULL,
    effect_state TEXT NOT NULL DEFAULT 'unknown',
    primary_evidence_id TEXT,
    evidence_snapshot_json TEXT NOT NULL DEFAULT '[]',
    decision_reason TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    revision INTEGER NOT NULL,
    contract_version INTEGER NOT NULL,
    follow_up TEXT NOT NULL DEFAULT 'none',
    PRIMARY KEY(job_id, revision),
    UNIQUE(job_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_job_terminal_decision_latest
    ON job_terminal_decision(job_id, revision DESC);
CREATE TABLE IF NOT EXISTS job_terminal_outbox (
    event_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    decision_revision INTEGER NOT NULL,
    schema_version TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(job_id, decision_revision)
);
CREATE INDEX IF NOT EXISTS idx_job_terminal_outbox_pending
    ON job_terminal_outbox(created_at);
CREATE TABLE IF NOT EXISTS cost_audit_source_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_kind TEXT NOT NULL,
    source_account TEXT NOT NULL DEFAULT '',
    source_record_id TEXT NOT NULL,
    job_id TEXT,
    decision_revision INTEGER,
    request_id TEXT,
    measure TEXT NOT NULL DEFAULT 'estimated',
    provider TEXT,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_tokens INTEGER,
    amount_decimal TEXT,
    currency TEXT,
    usage_start TEXT,
    usage_end TEXT,
    confidence TEXT NOT NULL DEFAULT 'medium',
    payload_digest TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    imported_at TEXT NOT NULL,
    UNIQUE(source_kind, source_account, source_record_id)
);
CREATE INDEX IF NOT EXISTS idx_cost_audit_source_job
    ON cost_audit_source_record(job_id, decision_revision);
CREATE INDEX IF NOT EXISTS idx_cost_audit_source_request
    ON cost_audit_source_record(request_id);
CREATE TABLE IF NOT EXISTS cost_audit_source_supersession (
    source_kind TEXT NOT NULL,
    source_account TEXT NOT NULL DEFAULT '',
    superseded_record_id TEXT NOT NULL,
    replacement_record_id TEXT NOT NULL,
    correction_event_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(source_kind, source_account, superseded_record_id),
    UNIQUE(source_kind, source_account, replacement_record_id)
);
CREATE TABLE IF NOT EXISTS cost_audit_event (
    event_id TEXT PRIMARY KEY,
    audit_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    decision_revision INTEGER NOT NULL,
    schema_version TEXT NOT NULL,
    event_type TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    source_kind TEXT,
    source_id TEXT,
    payload_digest TEXT NOT NULL,
    supersedes_event_id TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_cost_audit_event_revision
    ON cost_audit_event(job_id, decision_revision, recorded_at);
CREATE TABLE IF NOT EXISTS cost_audit_link (
    job_id TEXT NOT NULL,
    decision_revision INTEGER NOT NULL,
    state TEXT NOT NULL,
    reason_code TEXT,
    source_ids_json TEXT NOT NULL DEFAULT '[]',
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_tokens INTEGER,
    estimated_amount_decimal TEXT,
    billed_amount_decimal TEXT,
    paid_amount_decimal TEXT,
    currency TEXT,
    confidence TEXT NOT NULL DEFAULT 'unknown',
    pricing_basis_json TEXT NOT NULL DEFAULT '{}',
    reconciled_at TEXT NOT NULL,
    latest_event_id TEXT NOT NULL,
    PRIMARY KEY(job_id, decision_revision),
    CHECK(state IN ('linked', 'missing', 'pending', 'conflict'))
);
CREATE TABLE IF NOT EXISTS cost_audit_run (
    run_id TEXT PRIMARY KEY,
    run_kind TEXT NOT NULL,
    source_kind TEXT,
    input_digest TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    accepted_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS job_status_shadow (
    job_id TEXT PRIMARY KEY,
    legacy_status TEXT,
    oracle_status TEXT,
    reason_code TEXT NOT NULL,
    disagreement INTEGER NOT NULL DEFAULT 0,
    harness TEXT,
    effect_kind TEXT,
    observed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_job_status_shadow_reason ON job_status_shadow(reason_code);

CREATE TABLE IF NOT EXISTS job_lifecycle_event (
    event_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    contract_id TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    harness TEXT NOT NULL,
    role TEXT NOT NULL,
    process_result_json TEXT NOT NULL DEFAULT '{}',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    occurred_at TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    compatibility INTEGER NOT NULL DEFAULT 0,
    accepted INTEGER NOT NULL DEFAULT 1,
    rejection_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_job_lifecycle_job_sequence
    ON job_lifecycle_event(job_id, sequence);

CREATE TABLE IF NOT EXISTS goals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id     TEXT NOT NULL UNIQUE,
    product_id  TEXT,
    outcome     TEXT NOT NULL,
    criterion   TEXT NOT NULL,
    deadline    TEXT,
    status      TEXT NOT NULL DEFAULT 'active',
    kind        TEXT NOT NULL DEFAULT 'feature',
    phase_id    INTEGER,
    placement_status TEXT NOT NULL DEFAULT 'unplaced',
    placement_reason TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS goal_contributions (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id            TEXT NOT NULL REFERENCES goals(goal_id),
    story_id           TEXT NOT NULL REFERENCES stories(story_id),
    resolution_reason  TEXT,
    resolved_at        TIMESTAMP,
    UNIQUE(goal_id, story_id)
);

CREATE TABLE IF NOT EXISTS goal_aliases (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id    TEXT NOT NULL REFERENCES goals(goal_id),
    pattern    TEXT NOT NULL,
    product_id TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(goal_id, pattern)
);
CREATE INDEX IF NOT EXISTS idx_goal_aliases_product ON goal_aliases(product_id);

CREATE TABLE IF NOT EXISTS sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       TEXT NOT NULL UNIQUE,
    title            TEXT NOT NULL,
    goal_id          TEXT REFERENCES goals(goal_id),
    status           TEXT NOT NULL DEFAULT 'open',
    disposition      TEXT,
    opened_at        TEXT NOT NULL,
    closed_at        TEXT,
    last_checkpoint_at TEXT,
    closing_summary  TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type      TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    emitted_by      TEXT NOT NULL,
    parent_event_id INTEGER,
    authority_scope TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type, id);

CREATE TABLE IF NOT EXISTS approval_tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id      TEXT NOT NULL,
    action        TEXT NOT NULL,
    issue_url     TEXT NOT NULL UNIQUE,
    status        TEXT NOT NULL DEFAULT 'open',
    opened_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at   TIMESTAMP,
    consumed_at   TIMESTAMP,
    constituent_story_ids TEXT,
    theme         TEXT,
    goal_id       TEXT,
    part_index    INTEGER DEFAULT 1,
    total_parts   INTEGER DEFAULT 1,
    continuation_ticket_url TEXT,
    split_reason  TEXT
);
CREATE INDEX IF NOT EXISTS idx_approval_tickets_story_action ON approval_tickets(story_id, action, status);

CREATE TABLE IF NOT EXISTS subscriptions (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    harness_name         TEXT NOT NULL,
    event_type         TEXT NOT NULL,
    last_seen_event_id INTEGER NOT NULL DEFAULT 0,
    UNIQUE(harness_name, event_type)
);

-- Per-harness plan quotas (tokens or requests). quota_type is plan-driven:
-- different harnesses reset on different windows (5h Claude plan, hourly,
-- daily, weekly, monthly). headroom is computed as limit_tokens - used_tokens
-- (columns named *_tokens historically; unit column disambiguates).
CREATE TABLE IF NOT EXISTS harness_quotas (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    harness      TEXT NOT NULL,
    gateway      TEXT NOT NULL DEFAULT 'native',
    track        TEXT NOT NULL DEFAULT 'default',
    model        TEXT NOT NULL DEFAULT 'unknown',
    quota_type   TEXT NOT NULL,
    unit         TEXT NOT NULL DEFAULT 'tokens',
    limit_tokens INTEGER NOT NULL,
    used_tokens  INTEGER NOT NULL DEFAULT 0,
    reset_at     TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(harness, track, model, quota_type, unit)
);
CREATE INDEX IF NOT EXISTS idx_harness_quotas_harness ON harness_quotas(harness);

-- Reservation ledger: an open row represents tokens committed against a
-- harness before real usage lands in harness_quotas via telemetry (#XXX
-- quota-aware dispatch reservation). Released once the matching daemon_jobs
-- row settles (done/failed/timed_out) and real usage has been recorded.
-- Reservations older than 24h are treated as expired at READ time (lazy
-- expiry, see _open_reservations_sum) rather than physically deleted.
CREATE TABLE IF NOT EXISTS harness_reservations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    harness        TEXT NOT NULL,
    tokens         INTEGER NOT NULL,
    scope          TEXT NOT NULL,
    scope_id       TEXT,
    job_id         TEXT,
    status         TEXT NOT NULL DEFAULT 'open',
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    released_at    TIMESTAMP,
    track          TEXT
);
CREATE INDEX IF NOT EXISTS idx_harness_reservations_harness ON harness_reservations(harness, status);

CREATE TABLE IF NOT EXISTS quota_burn_rate_weights (
    harness       TEXT NOT NULL,
    model         TEXT NOT NULL,
    multiplier    REAL NOT NULL DEFAULT 1.0,
    sample_count  INTEGER NOT NULL DEFAULT 0,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (harness, model)
);

CREATE TABLE IF NOT EXISTS credit_grants (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    agent           TEXT NOT NULL,
    face_value_usd  REAL NOT NULL,
    remaining_usd   REAL NOT NULL,
    granted_at      TEXT NOT NULL,
    expires_at      TEXT,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS remediation_actions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT NOT NULL,
    agent       TEXT NOT NULL,
    target_file TEXT NOT NULL,
    exact_diff  TEXT NOT NULL,
    operator    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remediation_actions_timestamp
    ON remediation_actions(timestamp);

CREATE TABLE IF NOT EXISTS fleet_matrix_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    tier INTEGER NOT NULL,
    home TEXT NOT NULL,
    cell TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT,
    cost_usd REAL NOT NULL DEFAULT 0,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fleet_matrix_runs_lookup
    ON fleet_matrix_runs(home, cell, tier, ts);

CREATE TABLE IF NOT EXISTS task_leases (
    lease_id           TEXT PRIMARY KEY,
    story_id           TEXT NOT NULL,
    leased_by          TEXT NOT NULL,
    pid                INTEGER,
    harness            TEXT,
    acquired_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    heartbeat_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at         TIMESTAMP NOT NULL,
    status             TEXT NOT NULL DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_task_leases_story ON task_leases(story_id, status);

CREATE TABLE IF NOT EXISTS worktree_leases (
    worktree_id    TEXT PRIMARY KEY,
    job_id         TEXT,
    worktree_path  TEXT NOT NULL,
    leased_by      TEXT NOT NULL,
    pid            INTEGER NOT NULL,
    acquired_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    heartbeat_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at     TIMESTAMP NOT NULL,
    status         TEXT NOT NULL DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_worktree_leases_status ON worktree_leases(status, expires_at);
CREATE INDEX IF NOT EXISTS idx_worktree_leases_path ON worktree_leases(worktree_path, status);
"""

_DB_SCORES_VIEW = """
CREATE VIEW IF NOT EXISTS capability_scores AS
SELECT
    agent,
    model_version,
    discipline,
    engg_domain,
    org_domain,
    role,
    stage,
    industry,
    phase,
    SUM(quality * pow(0.85, CAST((julianday('now') - julianday(ts)) / 7 AS INTEGER))) /
      SUM(pow(0.85, CAST((julianday('now') - julianday(ts)) / 7 AS INTEGER)))
      AS weighted_score,
    COUNT(*) AS sample_count,
    MAX(ts) AS last_seen
FROM capability_ratings
WHERE split_model = 0
GROUP BY agent, model_version, discipline, engg_domain, org_domain, role, stage, industry, phase;
"""

_ROADMAP_ARC_RELEASES_TABLE = """
CREATE TABLE IF NOT EXISTS roadmap_arc_releases (
  arc_version     TEXT PRIMARY KEY,
  release_version TEXT NOT NULL,
  title           TEXT,
  shipped_at      TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

_ROADMAP_ARCS_VIEW = """
CREATE VIEW roadmap_arcs AS
WITH base AS (
SELECT
  arc_version AS version,
  COALESCE(
    (SELECT outcome FROM goals g WHERE g.arc_version = goals.arc_version AND g.phase_title IS NULL ORDER BY g.id LIMIT 1),
    MIN(outcome),
    arc_version
  ) AS title,
  CASE
    WHEN MAX(CASE WHEN status NOT IN ('done', 'shipped') THEN 1 ELSE 0 END) = 0 THEN 'shipped'
    WHEN MAX(CASE WHEN status = 'active' THEN 1 ELSE 0 END) = 1 THEN 'in_progress'
    ELSE 'planned'
  END AS base_status,
  CASE
    WHEN MAX(CASE WHEN status NOT IN ('done', 'shipped') THEN 1 ELSE 0 END) = 0 THEN 'shipped'
    WHEN MAX(CASE WHEN status = 'active' THEN 1 ELSE 0 END) = 1 THEN 'in_progress'
    ELSE 'planned'
  END AS base_computed,
  MIN(deadline) AS target_date,
  MAX(arc_release_anchor) AS base_anchor,
  COALESCE(
    (SELECT goal_id FROM goals g WHERE g.arc_version = goals.arc_version AND g.phase_title IS NULL ORDER BY g.id LIMIT 1),
    MIN(goal_id)
  ) AS goal_id,
  CASE WHEN COUNT(DISTINCT arc_uid) = 1 THEN MIN(arc_uid) ELSE NULL END AS arc_uid,
  (SELECT GROUP_CONCAT(d.decision_text, ' / ')
     FROM decisions d WHERE d.goal_id IN (
       SELECT CAST(id AS TEXT) FROM goals g2 WHERE g2.arc_version = goals.arc_version
       UNION
       SELECT goal_id FROM goals g2 WHERE g2.arc_version = goals.arc_version
     )) AS notes
FROM goals
WHERE placement_status = 'placed' AND arc_version IS NOT NULL
GROUP BY arc_version
),
all_arcs AS (
  SELECT version AS arc_version FROM base
  UNION
  SELECT arc_version FROM roadmap_arc_releases
)
SELECT
  ROW_NUMBER() OVER (ORDER BY all_arcs.arc_version) AS id,
  all_arcs.arc_version AS version,
  COALESCE(base.title, rel.title, all_arcs.arc_version) AS title,
  CASE WHEN rel.arc_version IS NOT NULL THEN 'shipped' ELSE base.base_status END AS status,
  CASE WHEN rel.arc_version IS NOT NULL THEN 'shipped' ELSE base.base_computed END AS computed_status,
  base.target_date AS target_date,
  COALESCE(base.base_anchor, rel.release_version) AS release_anchor,
  base.goal_id AS goal_id,
  1 AS is_milestone_eligible,
  base.arc_uid AS arc_uid,
  COALESCE(base.notes, rel.title) AS notes
FROM all_arcs
LEFT JOIN base ON base.version = all_arcs.arc_version
LEFT JOIN roadmap_arc_releases rel ON rel.arc_version = all_arcs.arc_version
"""

_ROADMAP_PHASES_VIEW = """
CREATE VIEW roadmap_phases AS
SELECT
  ROW_NUMBER() OVER (ORDER BY arc_version, phase_title) AS id,
  arc_version,
  phase_title,
  CASE
    WHEN MAX(CASE WHEN status NOT IN ('done', 'shipped') THEN 1 ELSE 0 END) = 0 THEN 'done'
    WHEN MAX(CASE WHEN status = 'active' THEN 1 ELSE 0 END) = 1 THEN 'in_progress'
    WHEN MAX(CASE WHEN status = 'deferred' THEN 1 ELSE 0 END) = 1 THEN 'deferred'
    ELSE 'planned'
  END AS status,
  CASE
    WHEN MAX(CASE WHEN status NOT IN ('done', 'shipped') THEN 1 ELSE 0 END) = 0 THEN 'shipped'
    WHEN MAX(CASE WHEN status = 'active' THEN 1 ELSE 0 END) = 1 THEN 'in_progress'
    WHEN MAX(CASE WHEN status = 'deferred' THEN 1 ELSE 0 END) = 1 THEN 'deferred'
    ELSE 'planned'
  END AS computed_status,
  COALESCE(MIN(roadmap_priority), 'P0') AS priority,
  MIN(story_id) AS story_id,
  CASE WHEN COUNT(DISTINCT phase_uid) = 1 THEN MIN(phase_uid) ELSE NULL END AS phase_uid,
  COALESCE(
    MIN(notes),
    (SELECT GROUP_CONCAT(d.decision_text, ' / ')
       FROM decisions d WHERE d.goal_id IN (
         SELECT CAST(id AS TEXT) FROM goals g2
         WHERE g2.arc_version = goals.arc_version AND g2.phase_title = goals.phase_title
         UNION
         SELECT goal_id FROM goals g2
         WHERE g2.arc_version = goals.arc_version AND g2.phase_title = goals.phase_title
       ))
  ) AS notes
FROM goals
WHERE placement_status = 'placed' AND arc_version IS NOT NULL AND phase_title IS NOT NULL
GROUP BY arc_version, phase_title
"""

_ROADMAP_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS trg_roadmap_arcs_insert
INSTEAD OF INSERT ON roadmap_arcs
BEGIN
  INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, arc_release_anchor, placement_status)
  VALUES (
    COALESCE(NEW.goal_id, 'arc-goal-' || hex(randomblob(4))),
    COALESCE(NEW.title, NEW.version),
    'Outcome for ' || NEW.version,
    CASE WHEN NEW.status = 'in_progress' THEN 'active' ELSE COALESCE(NEW.status, 'active') END,
    NEW.version,
    NEW.release_anchor,
    'placed'
  )
  ON CONFLICT(goal_id) DO UPDATE SET
    arc_version = excluded.arc_version,
    arc_release_anchor = excluded.arc_release_anchor,
    placement_status = 'placed',
    status = excluded.status,
    outcome = CASE WHEN excluded.outcome != excluded.arc_version THEN excluded.outcome ELSE goals.outcome END;
END;

CREATE TRIGGER IF NOT EXISTS trg_roadmap_arcs_update
INSTEAD OF UPDATE ON roadmap_arcs
BEGIN
  UPDATE goals
  SET status = CASE WHEN NEW.status = 'in_progress' THEN 'active' ELSE NEW.status END,
      arc_release_anchor = COALESCE(NEW.release_anchor, arc_release_anchor)
  WHERE arc_version = OLD.version;
END;

CREATE TRIGGER IF NOT EXISTS trg_roadmap_arcs_delete
INSTEAD OF DELETE ON roadmap_arcs
BEGIN
  DELETE FROM goals WHERE arc_version = OLD.version;
END;

CREATE TRIGGER IF NOT EXISTS trg_roadmap_phases_insert
INSTEAD OF INSERT ON roadmap_phases
BEGIN
  INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, phase_title, roadmap_priority, story_id, notes, placement_status)
  VALUES (
    'phase-goal-' || hex(randomblob(4)),
    NEW.phase_title,
    'Outcome for ' || NEW.phase_title,
    CASE WHEN NEW.status = 'in_progress' THEN 'active' ELSE COALESCE(NEW.status, 'active') END,
    NEW.arc_version,
    NEW.phase_title,
    COALESCE(NEW.priority, 'P0'),
    NEW.story_id,
    NEW.notes,
    'placed'
  );
END;

CREATE TRIGGER IF NOT EXISTS trg_roadmap_phases_update
INSTEAD OF UPDATE ON roadmap_phases
BEGIN
  UPDATE goals
  SET status = CASE WHEN NEW.status = 'done' THEN 'done' WHEN NEW.status = 'in_progress' THEN 'active' ELSE NEW.status END,
      arc_version = NEW.arc_version,
      phase_title = NEW.phase_title,
      roadmap_priority = COALESCE(NEW.priority, OLD.priority, 'P0'),
      story_id = NEW.story_id,
      notes = NEW.notes
  WHERE (arc_version = OLD.arc_version AND phase_title = OLD.phase_title)
     OR (OLD.story_id IS NOT NULL AND story_id = OLD.story_id)
     OR (NEW.story_id IS NOT NULL AND story_id = NEW.story_id)
     OR (phase_id = OLD.id);
END;

CREATE TRIGGER IF NOT EXISTS trg_roadmap_phases_delete
INSTEAD OF DELETE ON roadmap_phases
BEGIN
  DELETE FROM goals WHERE arc_version = OLD.arc_version AND phase_title = OLD.phase_title;
END;
"""

_GOALS_UID_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS trg_goals_assign_arc_uid_insert
AFTER INSERT ON goals
WHEN NEW.placement_status = 'placed' AND NEW.arc_version IS NOT NULL AND NEW.arc_uid IS NULL
BEGIN
  UPDATE goals SET arc_uid = COALESCE(
    (SELECT arc_uid FROM goals
     WHERE arc_version = NEW.arc_version AND arc_uid IS NOT NULL
     ORDER BY rowid LIMIT 1),
    'arc-' || lower(hex(randomblob(6)))
  ) WHERE rowid = NEW.rowid;
END;

CREATE TRIGGER IF NOT EXISTS trg_goals_assign_arc_uid_update
AFTER UPDATE ON goals
WHEN NEW.placement_status = 'placed' AND NEW.arc_version IS NOT NULL AND NEW.arc_uid IS NULL
BEGIN
  UPDATE goals SET arc_uid = COALESCE(
    (SELECT arc_uid FROM goals
     WHERE arc_version = NEW.arc_version AND arc_uid IS NOT NULL AND rowid != NEW.rowid
     ORDER BY rowid LIMIT 1),
    'arc-' || lower(hex(randomblob(6)))
  ) WHERE rowid = NEW.rowid;
END;

CREATE TRIGGER IF NOT EXISTS trg_goals_assign_phase_uid_insert
AFTER INSERT ON goals
WHEN NEW.placement_status = 'placed' AND NEW.arc_version IS NOT NULL
     AND NEW.phase_title IS NOT NULL AND NEW.phase_uid IS NULL
BEGIN
  UPDATE goals SET phase_uid = COALESCE(
    (SELECT phase_uid FROM goals
     WHERE arc_version = NEW.arc_version AND phase_title = NEW.phase_title AND phase_uid IS NOT NULL
     ORDER BY rowid LIMIT 1),
    'phase-' || lower(hex(randomblob(6)))
  ) WHERE rowid = NEW.rowid;
END;

CREATE TRIGGER IF NOT EXISTS trg_goals_assign_phase_uid_update
AFTER UPDATE ON goals
WHEN NEW.placement_status = 'placed' AND NEW.arc_version IS NOT NULL
     AND NEW.phase_title IS NOT NULL AND NEW.phase_uid IS NULL
BEGIN
  UPDATE goals SET phase_uid = COALESCE(
    (SELECT phase_uid FROM goals
     WHERE arc_version = NEW.arc_version AND phase_title = NEW.phase_title AND phase_uid IS NOT NULL AND rowid != NEW.rowid
     ORDER BY rowid LIMIT 1),
    'phase-' || lower(hex(randomblob(6)))
  ) WHERE rowid = NEW.rowid;
END;
"""

_ROADMAP_TRIGGER_NAMES = (
    "trg_roadmap_arcs_insert",
    "trg_roadmap_arcs_update",
    "trg_roadmap_arcs_delete",
    "trg_roadmap_phases_insert",
    "trg_roadmap_phases_update",
    "trg_roadmap_phases_delete",
    "trg_goals_assign_arc_uid_insert",
    "trg_goals_assign_arc_uid_update",
    "trg_goals_assign_phase_uid_insert",
    "trg_goals_assign_phase_uid_update",
)


def _view_matches(conn, name: str, expected_sql: str) -> bool:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'view' AND name = ?",
        (name,),
    ).fetchone()
    return bool(row) and row[0] == expected_sql.strip()


def _triggers_installed(conn, trigger_names) -> bool:
    for name in trigger_names:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?",
            (name,),
        ).fetchone()
        if not row:
            return False
    return True


def _has_roadmap_foreign_keys(conn) -> bool:
    for table in ("goals", "cost_entries"):
        for row in conn.execute(f"PRAGMA foreign_key_list({table})"):
            if row[2] in {"roadmap_arcs", "roadmap_phases"}:
                return True
    return False


def _execute_script_statements(conn, script: str) -> None:
    """Execute a trigger script without sqlite3.executescript's implicit commit."""
    import sqlite3

    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""

    if statement.strip():
        raise sqlite3.OperationalError("incomplete SQL statement in trigger script")


def ensure_cost_entries_effective_view(conn) -> None:
    """Ensure cost_entries_effective view exists whenever cost_entries table exists."""
    import sqlite3
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cost_entries'"
    ).fetchone()
    if has_table:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
        condition = "WHERE COALESCE(estimate_basis, '') != 'superseded_by_transcript'" if "estimate_basis" in cols else ""
        view_sql = f"SELECT * FROM cost_entries {condition}".strip()
        try:
            conn.execute(f"CREATE VIEW IF NOT EXISTS cost_entries_effective AS {view_sql}")
        except sqlite3.OperationalError as exc:
            if "already exists" in str(exc).lower():
                return
            # If the database is opened in read-only mode, persistent CREATE VIEW fails.
            # Create a TEMP VIEW in the in-memory temp schema instead.
            try:
                conn.execute(f"CREATE TEMP VIEW IF NOT EXISTS cost_entries_effective AS {view_sql}")
            except sqlite3.OperationalError:
                pass


def ensure_derived_roadmap_views(conn) -> None:
    """Ensure goals table has placement columns and instantiate derived roadmap views."""
    import sqlite3

    if _has_roadmap_foreign_keys(conn):
        try:
            from synlynk.db import _migrate_remove_roadmap_foreign_keys
            _migrate_remove_roadmap_foreign_keys(conn)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Failed to remove roadmap foreign keys: %s", exc)

    cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    for col, defn in (
        ("arc_version", "TEXT"),
        ("arc_release_anchor", "TEXT"),
        ("phase_title", "TEXT"),
        ("placement_status", "TEXT"),
        ("arc_uid", "TEXT"),
        ("phase_uid", "TEXT"),
        ("roadmap_priority", "TEXT"),
        ("story_id", "TEXT"),
        ("notes", "TEXT"),
    ):
        if col not in cols:
            try:
                conn.execute(f"ALTER TABLE goals ADD COLUMN {col} {defn}")
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    # If roadmap_arcs or roadmap_phases exist as tables, safely migrate and drop
    conn.commit()
    fk_res = conn.execute("PRAGMA foreign_keys").fetchone()
    fk_on = bool(fk_res and fk_res[0])
    if fk_on:
        conn.execute("PRAGMA foreign_keys = OFF")

    try:
        for tbl in ("roadmap_arcs", "roadmap_phases"):
            cur = conn.execute("SELECT type FROM sqlite_master WHERE name = ?", (tbl,))
            row = cur.fetchone()
            if row and row[0] == "table":
                if tbl in ("roadmap_arcs", "roadmap_phases"):
                    # Preserve unlinked/standalone legacy arcs and phases before table drop
                    try:
                        # 1. Update goals with legacy arc_version through phase_id
                        conn.execute("""
                            UPDATE goals
                            SET arc_version = (SELECT ra.version FROM roadmap_arcs ra JOIN roadmap_phases rp ON rp.arc_version = ra.version WHERE rp.id = goals.phase_id),
                                phase_title = (SELECT rp.phase_title FROM roadmap_phases rp WHERE rp.id = goals.phase_id),
                                placement_status = 'placed'
                            WHERE phase_id IS NOT NULL AND arc_version IS NULL
                        """)
                        # 2. Insert any standalone legacy arcs into goals to ensure zero data loss
                        conn.execute("""
                            INSERT OR IGNORE INTO goals (goal_id, outcome, criterion, kind, arc_version, placement_status, status)
                            SELECT 'goal-legacy-arc-' || hex(randomblob(4)), COALESCE(title, version), 'Migrated legacy arc', 'feature', version, 'placed', status
                            FROM roadmap_arcs ra
                            WHERE NOT EXISTS (SELECT 1 FROM goals g WHERE g.arc_version = ra.version)
                        """)
                        # 3. Insert any standalone legacy phases into goals to ensure zero data loss
                        conn.execute("""
                            INSERT OR IGNORE INTO goals (goal_id, outcome, criterion, kind, arc_version, phase_title, placement_status, status)
                            SELECT 'goal-legacy-phase-' || hex(randomblob(4)), phase_title, 'Migrated legacy phase', 'feature', arc_version, phase_title, 'placed', status
                            FROM roadmap_phases rp
                            WHERE NOT EXISTS (SELECT 1 FROM goals g WHERE g.arc_version = rp.arc_version AND g.phase_title = rp.phase_title)
                        """)
                    except Exception:
                        pass
                try:
                    conn.execute(f"DROP TABLE IF EXISTS {tbl}")
                except Exception:
                    pass

        conn.commit()
        conn.execute(_ROADMAP_ARC_RELEASES_TABLE)
        conn.commit()
        arcs_current = _view_matches(conn, "roadmap_arcs", _ROADMAP_ARCS_VIEW)
        phases_current = _view_matches(conn, "roadmap_phases", _ROADMAP_PHASES_VIEW)
        triggers_current = _triggers_installed(conn, _ROADMAP_TRIGGER_NAMES)

        if not (arcs_current and phases_current and triggers_current):
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(_ROADMAP_ARC_RELEASES_TABLE)
                arcs_current = _view_matches(conn, "roadmap_arcs", _ROADMAP_ARCS_VIEW)
                phases_current = _view_matches(conn, "roadmap_phases", _ROADMAP_PHASES_VIEW)
                triggers_current = _triggers_installed(conn, _ROADMAP_TRIGGER_NAMES)
                if not (arcs_current and phases_current and triggers_current):
                    conn.execute("DROP VIEW IF EXISTS roadmap_arcs")
                    conn.execute("DROP TABLE IF EXISTS roadmap_arcs")
                    conn.execute(_ROADMAP_ARCS_VIEW)
                    conn.execute("DROP VIEW IF EXISTS roadmap_phases")
                    conn.execute("DROP TABLE IF EXISTS roadmap_phases")
                    conn.execute(_ROADMAP_PHASES_VIEW)
                    _execute_script_statements(conn, _ROADMAP_TRIGGERS)
                    _execute_script_statements(conn, _GOALS_UID_TRIGGERS)
                conn.commit()
            except sqlite3.OperationalError:
                conn.rollback()
                raise
    except sqlite3.OperationalError as exc:
        import logging
        logging.getLogger(__name__).warning("Error ensuring derived roadmap views: %s", exc)
    finally:
        if fk_on:
            conn.execute("PRAGMA foreign_keys = ON")

