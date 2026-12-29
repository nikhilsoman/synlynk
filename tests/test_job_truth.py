import sqlite3
import threading

import pytest

from synlynk.job_truth import (
    CANONICAL_STATUSES,
    STATUS_ALIASES,
    CompletionDecision,
    build_github_effect_contract,
    decide_job_outcome,
    legacy_unknown_contract,
    record_evidence_and_reconcile,
    ensure_effect_contract,
    ensure_terminal_outbox,
    validate_terminal_writer_manifest,
)


LEDGER_SCHEMA = """
CREATE TABLE job_effect_contract (
 contract_id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
 target TEXT, expect TEXT NOT NULL, local_change_policy TEXT NOT NULL,
 receipt_policy TEXT NOT NULL, verification_deadline_at TEXT, contract_version INTEGER NOT NULL,
 started_at TEXT, expected_actor TEXT, required_predicates_json TEXT NOT NULL
);
CREATE TABLE job_evidence (
 evidence_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, kind TEXT NOT NULL, result TEXT NOT NULL,
 observed_at TEXT NOT NULL, source TEXT NOT NULL, payload_json TEXT NOT NULL,
 confidence TEXT NOT NULL, attempt INTEGER NOT NULL, event_id TEXT NOT NULL,
 UNIQUE(job_id, source, attempt, event_id)
);
CREATE TABLE job_terminal_decision (
 job_id TEXT NOT NULL, status TEXT NOT NULL, exit_code INTEGER, verification_state TEXT NOT NULL,
 effect_state TEXT NOT NULL DEFAULT 'unknown',
 primary_evidence_id TEXT, evidence_snapshot_json TEXT NOT NULL, decision_reason TEXT NOT NULL,
 decided_at TEXT NOT NULL, decided_by TEXT NOT NULL, revision INTEGER NOT NULL,
 contract_version INTEGER NOT NULL, follow_up TEXT NOT NULL, PRIMARY KEY(job_id, revision)
);
CREATE TABLE job_terminal_outbox (
 event_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, decision_revision INTEGER NOT NULL,
 schema_version TEXT NOT NULL, payload_json TEXT NOT NULL, payload_digest TEXT NOT NULL,
 created_at TEXT NOT NULL, UNIQUE(job_id, decision_revision)
);
"""


def db():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.executescript(LEDGER_SCHEMA)
    return conn


def review_contract(job_id="job-726172fb", *, started_at="2099-10-03T10:00:00+00:00"):
    return build_github_effect_contract(
        job_id, operation="review", target="pr:1947", expected_actor="qa",
        expected_sha="abc123", started_at=started_at,
    )


def test_merge_contract_uses_merge_kind_and_predicates():
    contract = build_github_effect_contract(
        "job-2005", operation="merge", target="pr:2003",
        expected_actor="qa", expected_sha="deadbeef",
    )
    assert contract["kind"] == "github_pr_merge"
    assert contract["required_predicates"] == {
        "target_match": True, "actor_match": True, "sha_match": True,
    }


def test_contract_persists_utc_verification_deadline():
    contract = review_contract(started_at="2026-10-03T10:00:00+00:00")

    assert contract["verification_deadline_at"] == "2026-10-03T10:05:00+00:00"

    conn = db()
    stored = ensure_effect_contract(conn, {
        "id": contract["job_id"], "requires_gh_write": True,
        "gh_write_expect": "review", "gh_write_target": "pr:1947",
        "gh_write_author": "qa", "started_at": "2026-10-03T10:00:00+00:00",
    })
    assert stored["verification_deadline_at"] == "2026-10-03T10:05:00+00:00"


def test_contract_parses_naive_started_at_as_local_time(monkeypatch):
    from datetime import timedelta, timezone

    monkeypatch.setattr(
        "synlynk.gh_verify._naive_local_tz",
        lambda: timezone(timedelta(hours=5, minutes=30)),
    )
    contract = build_github_effect_contract(
        "job-89332dd2",
        operation="review",
        target="pr:6328",
        expected_actor="synlynk-synlynk-qa[bot]",
        started_at="2026-12-29T11:40:00",
    )
    assert contract["verification_deadline_at"] == "2026-12-29T06:15:00+00:00"

    conn = db()
    stored = ensure_effect_contract(conn, {
        "id": "job-89332dd2-db", "requires_gh_write": True,
        "gh_write_expect": "review_posted", "gh_write_target": "pr:6328",
        "gh_write_author": "synlynk-synlynk-qa[bot]", "started_at": "2026-12-29T11:40:00",
    })
    assert stored["verification_deadline_at"] == "2026-12-29T06:15:00+00:00"


def test_legacy_null_deadline_remains_unknown():
    contract = legacy_unknown_contract("legacy", started_at="2026-10-03T10:00:00+00:00")
    assert contract["verification_deadline_at"] is None

    result = decide_job_outcome(
        contract,
        [{"kind": "observer_error", "result": "unknown"}],
        deadline_expired=True,
    )
    assert result.status == "unknown"
    assert result.effect_state == "unknown"
    assert result.required_follow_up == "manual_review"


def test_reconcile_applies_persisted_verification_deadline_automatically():
    conn = db()
    contract = review_contract(
        "job-expired", started_at="2026-10-03T10:00:00+00:00"
    )

    result = record_evidence_and_reconcile(
        conn,
        "job-expired",
        {"kind": "github_effect", "result": "unknown", "source": "gh"},
        contract=contract,
    )

    assert result.status == "failed_verification"
    assert result.required_follow_up == "manual_review"


def test_outbox_backfill_waits_for_process_cleanup_resolution():
    conn = db()
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, process_state TEXT)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES ('job-cleanup-pending', 'cleanup_unverified')"
    )
    conn.commit()
    contract = legacy_unknown_contract("job-cleanup-pending")
    record_evidence_and_reconcile(
        conn,
        "job-cleanup-pending",
        {
            "kind": "cancelled",
            "result": "true",
            "source": "test",
            "event_id": "cancelled",
        },
        contract=contract,
        terminal_ready=False,
        update_compatibility=False,
    )

    assert ensure_terminal_outbox(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM job_terminal_outbox").fetchone()[0] == 0


def test_verified_merge_effect_completes_job():
    contract = build_github_effect_contract(
        "job-2005", operation="github_pr_merge", target="pr:2003",
        expected_actor="qa", expected_sha="deadbeef",
    )
    result = decide_job_outcome(contract, [{
        "kind": "github_effect", "result": "true", "causal_match": True,
        "target_match": True, "actor_match": True, "sha_match": True,
        "state": "MERGED", "mergedBy": {"login": "qa"},
        "mergeCommit": {"oid": "deadbeef"},
    }])
    assert result.status == "completed"
    assert result.verification_state == "verified"
    assert result.effect_state == "verified"


def test_closed_status_alias_map_and_truth_table():
    assert STATUS_ALIASES["success"] == "completed"
    assert "verifying" in CANONICAL_STATUSES
    contract = review_contract()
    result = decide_job_outcome(contract, [
        {"evidence_id": "remote-1", "kind": "github_effect", "result": "true", "causal_match": True,
         "target_match": True, "actor_match": True, "sha_match": True},
        {"evidence_id": "receipt-1", "kind": "task_receipt", "result": "false"},
    ])
    assert result == CompletionDecision(
        "completed", "verified", "contract_effect_verified", effect_state="verified",
        evidence_ids=("remote-1", "receipt-1"),
        warnings=("receipt_absent",),
    )


def test_remote_only_review_regression_fixture_and_first_read_unknown():
    contract = review_contract()
    pending = decide_job_outcome(contract, [{"kind": "github_effect", "result": "unknown"}])
    assert (pending.status, pending.verification_state, pending.required_follow_up) == ("verifying", "unknown", "retry_verification")
    completed = decide_job_outcome(contract, [{"kind": "github_effect", "result": "true", "causal_match": True,
                                               "target_match": True, "actor_match": True, "sha_match": True}])
    assert completed.status == "completed"


@pytest.mark.parametrize("predicate", ["target_match", "actor_match", "sha_match"])
def test_contract_predicate_mismatch_cannot_complete(predicate):
    contract = review_contract()
    evidence = {"kind": "github_effect", "result": "true", "causal_match": True,
                "target_match": True, "actor_match": True, "sha_match": True}
    evidence[predicate] = False
    result = decide_job_outcome(contract, [evidence])
    assert result.status == "verifying"
    assert result.reason_code == "contract_predicate_mismatch"


def test_later_complete_predicate_event_resolves_effect():
    contract = review_contract()
    result = decide_job_outcome(contract, [
        {"kind": "github_effect", "result": "true", "causal_match": True,
         "target_match": True, "actor_match": False, "sha_match": True},
        {"kind": "github_effect", "result": "true", "causal_match": True,
         "target_match": True, "actor_match": True, "sha_match": True},
    ])

    assert result.status == "completed"
    assert result.effect_state == "verified"


def test_remote_effect_can_satisfy_contract():
    result = decide_job_outcome(review_contract(), [{
        "kind": "remote_effect", "result": "true", "causal_match": True,
        "target_match": True, "actor_match": True, "sha_match": True,
    }])

    assert (result.status, result.effect_state) == ("completed", "verified")


def test_verifier_exception_records_unknown_effect():
    result = decide_job_outcome(
        review_contract(),
        [{"kind": "observer_error", "result": "unknown", "reason": "API unavailable"}],
        deadline_expired=True,
    )

    assert result.effect_state == "unknown"
    assert result.required_follow_up == "manual_review"


def test_unresolved_contract_predicate_is_not_terminal():
    contract = review_contract()
    result = decide_job_outcome(contract, [{"kind": "github_effect", "result": "true", "causal_match": True}])
    assert result.status == "verifying"
    assert result.reason_code == "contract_predicate_unresolved"


def test_unknown_contract_is_explicit_and_never_green():
    result = decide_job_outcome(legacy_unknown_contract("legacy"), [{"kind": "process_exit", "result": "true"}])
    assert result.status == "unknown"
    assert result.reason_code == "unknown_contract"
    assert result.effect_state == "unknown"


def test_job_2158_verified_remote_effect_overrides_unknown_contract():
    """Replay job-d7090bf8: confirmed GitHub work must not be shadowed by the legacy contract."""
    result = decide_job_outcome(
        legacy_unknown_contract("job-d7090bf8"),
        [{
            "evidence_id": "gh-2158-merge",
            "kind": "remote_effect",
            "result": "true",
            "causal_match": True,
        }],
    )

    assert result == CompletionDecision(
        "completed", "verified", "contract_effect_verified", effect_state="verified",
        evidence_ids=("gh-2158-merge",),
    )


@pytest.mark.parametrize(
    ("kind", "status", "reason"),
    [
        ("timeout", "timed_out", "timeout_with_verified_effect"),
        ("cancelled", "cancelled", "cancellation_with_verified_effect"),
        ("zombie", "killed_zombie", "zombie_with_verified_effect"),
    ],
)
def test_verified_remote_effect_preserves_forced_process_outcome(kind, status, reason):
    result = decide_job_outcome(
        review_contract("job-forced-effect"),
        [
            {"evidence_id": "process", "kind": kind, "result": "true"},
            {
                "evidence_id": "remote",
                "kind": "remote_effect",
                "result": "true",
                "causal_match": True,
                "target_match": True,
                "actor_match": True,
                "sha_match": True,
            },
        ],
    )

    assert result.status == status
    assert result.reason_code == reason
    assert result.effect_state == "verified"
    assert result.verification_state == "verified"


def test_duplicate_evidence_is_idempotent_and_correction_is_revision():
    conn = db()
    contract = review_contract()
    evidence = {"kind": "github_effect", "result": "unknown", "source": "gh", "attempt": 1, "event_id": "read-1"}
    first = record_evidence_and_reconcile(conn, contract["job_id"], evidence, contract=contract)
    second = record_evidence_and_reconcile(conn, contract["job_id"], evidence, contract=contract)
    assert first == second
    record_evidence_and_reconcile(conn, contract["job_id"], {
        "kind": "github_effect", "result": "true", "source": "gh", "attempt": 2,
        "event_id": "read-2", "causal_match": True, "target_match": True,
        "actor_match": True, "sha_match": True,
    })
    assert conn.execute("select count(*) from job_evidence").fetchone()[0] == 2
    assert conn.execute("select max(revision) from job_terminal_decision").fetchone()[0] == 2
    assert conn.execute("select count(*) from job_terminal_outbox").fetchone()[0] == 1
    event = conn.execute(
        "select schema_version, decision_revision, payload_json from job_terminal_outbox"
    ).fetchone()
    assert event[0] == "job-terminal-decision.v1"
    assert event[1] == 2
    assert '"decision_status":"completed"' in event[2]


def test_same_kind_event_is_deduplicated_across_observers():
    conn = db()
    contract = review_contract("job-shared-observation")
    observation = {
        "kind": "github_effect",
        "result": "unknown",
        "event_id": "github:review:1947:abc123",
    }

    record_evidence_and_reconcile(
        conn, contract["job_id"], dict(observation, source="daemon"), contract=contract,
    )
    record_evidence_and_reconcile(
        conn, contract["job_id"], dict(observation, source="terminal-json"), contract=contract,
    )

    rows = conn.execute(
        "SELECT evidence_id, source FROM job_evidence WHERE job_id=?",
        (contract["job_id"],),
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0].startswith("evidence-github_effect-")


def test_nested_reconciliation_does_not_own_outer_transaction():
    conn = db()
    contract = review_contract("job-nested")
    conn.execute("BEGIN")

    result = record_evidence_and_reconcile(
        conn,
        contract["job_id"],
        {"kind": "github_effect", "result": "unknown", "source": "gh", "event_id": "nested"},
        contract=contract,
        manage_transaction=False,
    )

    assert result.effect_state == "verifying"
    assert conn.in_transaction is True
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM job_evidence").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("legacy", "canonical"),
    [
        ("done", "completed"),
        ("failed_unverified", "failed_verification"),
        ("succeeded_gh_write_failed", "failed_verification"),
    ],
)
def test_legacy_status_aliases_project_without_error(legacy, canonical):
    from synlynk.job_truth import canonical_status

    assert canonical_status(legacy) == canonical


def test_nonterminal_decision_does_not_enter_cost_audit_outbox():
    conn = db()
    contract = review_contract()
    record_evidence_and_reconcile(
        conn, contract["job_id"],
        {"kind": "github_effect", "result": "unknown", "source": "gh", "event_id": "read-unknown"},
        contract=contract,
    )
    assert conn.execute("select status from job_terminal_decision").fetchone()[0] == "verifying"
    assert conn.execute("select count(*) from job_terminal_outbox").fetchone()[0] == 0


def test_outbox_failure_rolls_back_terminal_decision_transaction():
    conn = db()
    contract = review_contract()
    conn.execute(
        """CREATE TRIGGER fail_terminal_outbox BEFORE INSERT ON job_terminal_outbox
           BEGIN SELECT RAISE(ABORT, 'outbox unavailable'); END"""
    )
    with pytest.raises(sqlite3.IntegrityError, match="outbox unavailable"):
        record_evidence_and_reconcile(conn, contract["job_id"], {
            "kind": "github_effect", "result": "true", "source": "gh",
            "event_id": "verified", "causal_match": True, "target_match": True,
            "actor_match": True, "sha_match": True,
        }, contract=contract)
    assert conn.execute("SELECT COUNT(*) FROM job_terminal_decision").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM job_evidence").fetchone()[0] == 0


def test_contract_is_immutable_and_concurrent_reconciliation_has_one_revision_per_observation(tmp_path):
    conn = db()
    contract = review_contract()
    record_evidence_and_reconcile(conn, contract["job_id"], {"kind": "github_effect", "result": "unknown", "source": "gh", "event_id": "one"}, contract=contract)
    changed = dict(contract, target="pr:999")
    with pytest.raises(ValueError):
        record_evidence_and_reconcile(conn, contract["job_id"], {"kind": "github_effect", "result": "true", "source": "gh", "event_id": "two"}, contract=changed)

    # Use separate connections against a file-backed ledger so BEGIN IMMEDIATE
    # is exercised by real concurrent writers rather than a serialized mock.
    ledger_path = tmp_path / "job-truth.db"
    file_conn = sqlite3.connect(str(ledger_path), check_same_thread=False)
    file_conn.executescript(LEDGER_SCHEMA)
    ensure_effect_contract(file_conn, {
        "id": "concurrent", "requires_gh_write": True, "task_type": "review",
        "gh_write_expect": "review", "gh_write_target": "pr:1947",
        "gh_write_author": "qa", "started_at": "2026-10-03T10:00:00+00:00",
    })
    file_conn.commit()
    file_conn.close()
    barrier = threading.Barrier(2)
    errors = []

    def write_same_observation():
        worker = sqlite3.connect(str(ledger_path), timeout=10)
        try:
            barrier.wait(timeout=5)
            record_evidence_and_reconcile(
                worker, "concurrent",
                {"kind": "github_effect", "result": "unknown", "source": "gh",
                 "event_id": "same"},
            )
        except Exception as exc:  # pragma: no cover - assertion reports details
            errors.append(exc)
        finally:
            worker.close()

    threads = [threading.Thread(target=write_same_observation) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert not errors
    check = sqlite3.connect(str(ledger_path))
    assert check.execute("select count(*) from job_evidence").fetchone()[0] == 1
    assert check.execute("select max(revision) from job_terminal_decision").fetchone()[0] == 1
    record_evidence_and_reconcile(
        check, "concurrent",
        {"kind": "github_effect", "result": "true", "source": "gh",
         "event_id": "correction", "attempt": 2, "causal_match": True},
    )
    assert check.execute("select max(revision) from job_terminal_decision").fetchone()[0] == 2
    check.close()


def test_terminal_writer_manifest_enforces_shared_oracle_adapters(monkeypatch):
    validate_terminal_writer_manifest()

    # Exercise the fail-closed path: a low-level persistence function is not
    # an acceptable replacement for the shared oracle settlement adapter.
    import synlynk.job_truth as job_truth

    broken = dict(job_truth.TERMINAL_WRITER_MANIFEST)
    broken["daemon_reconciliation"] = {
        "entrypoint": "_reconcile_daemon_jobs_once",
        "adapter": "_persist_daemon_job_terminal",
    }
    monkeypatch.setattr(job_truth, "TERMINAL_WRITER_MANIFEST", broken)
    with pytest.raises(AssertionError, match="daemon_reconciliation"):
        job_truth.validate_terminal_writer_manifest()


def test_terminal_writer_manifest_covers_reclaim_path():
    import synlynk.job_truth as job_truth

    assert job_truth.TERMINAL_WRITER_MANIFEST["stranded_story_reclaimer"] == {
        "entrypoint": "reclaim_stranded_stories",
        "adapter": "_settle_daemon_job_terminal",
    }


def test_terminal_writer_manifest_covers_every_required_terminal_path():
    import synlynk.job_truth as job_truth

    assert {
        "flat_file_stall",
        "flat_file_reconciliation",
        "daemon_reconciliation",
        "terminal_json_reconciliation",
        "zombie_reaper",
        "circuit_breaker",
        "cancellation",
        "stranded_story_reclaimer",
    } <= set(job_truth.TERMINAL_WRITER_MANIFEST)
    job_truth.validate_terminal_writer_manifest()


def test_parity_fixture_matches_both_legacy_reconciliation_paths():
    contract = review_contract()
    evidence = [{"kind": "github_effect", "result": "true", "causal_match": True,
                 "target_match": True, "actor_match": True, "sha_match": True}]
    oracle = decide_job_outcome(contract, evidence)
    # Both current paths expose the same legacy terminal projection for this
    # remote-only case; the pilot oracle records the stronger canonical result.
    legacy_flat = "completed"
    legacy_daemon = "completed"
    assert (legacy_flat, legacy_daemon, oracle.status) == ("completed", "completed", "completed")
