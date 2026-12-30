"""Task 4: shadow-review ratings projection.

A settled, verified shadow comparison projects exactly one advisory
``capability_ratings`` row. Those rows must never become binding evidence:
not a routing sample, not a quality score, not cost/provenance for a PR.
"""

import json
import sqlite3
from contextlib import closing
from statistics import median
from types import SimpleNamespace

import pytest

from synlynk import routing
from synlynk import shadow_review_projection as projection
from synlynk.db import _migrate_db
from synlynk.governs_gate import pr_governs_linkage_violations
from synlynk.shadow_review import (
    MAX_MEDIAN_COST,
    MIN_AGREEMENT,
    MIN_DISTINCT_PRS,
    MIN_REVIEWS,
    upgrade_decision,
)

REPOSITORY = "org/repo"
CANDIDATE_MODEL = "muse-spark-1"


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "state.db"


@pytest.fixture
def db(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        _migrate_db(conn)
        yield conn


def seed_binding_rating(conn, *, agent="muse", quality=10.0, engg_domain="backend",
                        task_type="review", ts=None, suffix=""):
    """Insert one ordinary (binding) capability rating, as a dispatch would."""
    story_id = f"story-binding-{agent}-{engg_domain}-{quality}-{suffix}"
    conn.execute(
        "INSERT OR IGNORE INTO stories (story_id, title, stage, readiness)"
        " VALUES (?, 'binding story', 'done', 'done')", (story_id,))
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, engg_domain,"
        " discipline, role, stage, phase, signal_source, task_type, quality, quality_auto,"
        " correct, ts) VALUES (?, ?, ?, ?, 'implement', 'qa', 'done', 'build', 'dispatch',"
        f" ?, ?, ?, 1, {'?' if ts else 'CURRENT_TIMESTAMP'})",
        (story_id, agent, CANDIDATE_MODEL, engg_domain, task_type, quality, quality)
        + ((ts,) if ts else ()),
    )
    conn.commit()
    return story_id


def capability_endpoint(monkeypatch, db_path):
    """Call the daemon's real ``/capability`` handler against this database."""
    import synlynk
    from synlynk import daemon as daemon_module

    handler_cls = daemon_module._make_daemon_handler(SimpleNamespace(sentinel_path=None))
    handler = object.__new__(handler_cls)
    captured = {}
    handler._send_json = lambda code, data: captured.update(code=code, data=data)
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(db_path), raising=False)
    handler._handle_capability()
    return captured["data"]


def seed_comparison(conn, *, pr_number=101, head_sha="a" * 40, muse_verdict="WOULD-APPROVE",
                    binding_verdict="APPROVE", status="resolved", actual_cost_usd=1.25,
                    needs_reconciliation=0, verdict_artifact_ref="artifact://verdict",
                    binding_review_id=9001, binding_review_url="https://example/r/9001",
                    resolved=True, settled=True, candidate_model=CANDIDATE_MODEL,
                    candidate_harness="muse", job_id=None):
    """Insert one shadow_reviews row shaped like a coordinator settlement."""
    job_id = job_id or f"job-{pr_number}-{head_sha[:7]}"
    agreement = int((muse_verdict, binding_verdict) in {
        ("WOULD-APPROVE", "APPROVE"), ("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES")})
    false_approval = int(muse_verdict == "WOULD-APPROVE" and binding_verdict == "REQUEST_CHANGES")
    cur = conn.execute(
        """INSERT INTO shadow_reviews (
               repository, pr_number, head_sha, candidate_harness, candidate_model,
               implementer_harness, implementer_model, muse_verdict, binding_verdict,
               binding_reviewer, binding_review_id, binding_review_url, verdict_artifact_ref,
               agreement, false_approval, job_id, sweep_id, status, reserved_usd,
               actual_cost_usd, known_cost_usd, needs_reconciliation,
               created_at, started_at, finished_at, settled_at, resolved_at
           ) VALUES (?, ?, ?, ?, ?, 'codex', 'codex-1', ?, ?, 'qa-app', ?, ?, ?, ?, ?, ?,
                     'sweep-1', ?, 3.0, ?, 0, ?,
                     '2026-12-30T00:00:00+00:00', '2026-12-30T00:01:00+00:00',
                     '2026-12-30T00:02:00+00:00', ?, ?)""",
        (REPOSITORY, pr_number, head_sha, candidate_harness, candidate_model,
         muse_verdict, binding_verdict, binding_review_id, binding_review_url,
         verdict_artifact_ref, agreement, false_approval, job_id, status,
         actual_cost_usd, needs_reconciliation,
         "2026-12-30T00:03:00+00:00" if settled else None,
         "2026-12-30T00:04:00+00:00" if resolved else None),
    )
    conn.commit()
    return cur.lastrowid


def ratings(conn):
    return conn.execute(
        "SELECT agent, model_version, discipline, task_type, signal_source, quality,"
        " correct, story_id, pr_number, note FROM capability_ratings"
    ).fetchall()


def seed_qualified(conn, count, *, candidate_model=CANDIDATE_MODEL, cost=1.25, first_pr=200):
    for index in range(count):
        seed_comparison(
            conn, pr_number=first_pr + index, head_sha=f"{index:040x}",
            candidate_model=candidate_model, actual_cost_usd=cost,
            job_id=f"job-{candidate_model}-{index}",
        )
    projection.project(conn)


# --- Step 1: one idempotent projection per verified, settled comparison ---

def test_projects_one_row_per_verified_settled_comparison(db):
    shadow_id = seed_comparison(db)

    assert projection.project(db) == 1
    rows = ratings(db)
    assert len(rows) == 1
    agent, model, discipline, task_type, signal_source = rows[0][:5]
    assert (agent, model) == ("muse", CANDIDATE_MODEL)
    assert discipline == projection.SHADOW_DISCIPLINE
    assert signal_source == projection.SIGNAL_SOURCE
    assert task_type == projection.SHADOW_TASK_TYPE
    # The shadow row ID is retained so the rating can be traced back.
    assert json.loads(rows[0][-1])["shadow_review_id"] == shadow_id
    assert rows[0][7] == projection.shadow_story_id(shadow_id)


def test_reprojection_creates_no_duplicates(db):
    seed_comparison(db)
    assert projection.project(db) == 1
    assert projection.project(db) == 0
    assert projection.project(db) == 0
    assert len(ratings(db)) == 1


def test_keyed_by_candidate_harness_and_resolved_model(db):
    seed_comparison(db, pr_number=1, head_sha="1" * 40, candidate_model="muse-wonder-1")
    seed_comparison(db, pr_number=2, head_sha="2" * 40, candidate_model="muse-ember-1")
    projection.project(db)
    assert {(row[0], row[1]) for row in ratings(db)} == {
        ("muse", "muse-wonder-1"), ("muse", "muse-ember-1")}


@pytest.mark.parametrize("overrides", [
    {"status": "reserved"},
    {"status": "running"},
    {"status": "verdict_recorded"},
    {"status": "stale"},
    {"status": "failed"},
    {"resolved": False},
    {"settled": False},
    {"needs_reconciliation": 1},
    {"verdict_artifact_ref": ""},
    {"binding_review_id": None},
    {"binding_review_url": ""},
    {"binding_verdict": "NONE"},
    {"actual_cost_usd": None},
    {"candidate_model": None},
])
def test_unsettled_or_unverified_comparisons_are_not_projected(db, overrides):
    seed_comparison(db, **overrides)
    assert projection.project(db) == 0
    assert ratings(db) == []


def test_agreement_false_approval_and_measured_spend_recorded(db):
    agreeing = seed_comparison(db, pr_number=11, head_sha="b" * 40, actual_cost_usd=0.75)
    false_approving = seed_comparison(db, pr_number=12, head_sha="c" * 40,
                                      binding_verdict="REQUEST_CHANGES", actual_cost_usd=2.5)
    projection.project(db)
    projected = {json.loads(row[-1])["shadow_review_id"]: (row, json.loads(row[-1]))
                 for row in ratings(db)}

    row, note = projected[agreeing]
    assert note["agreement"] == 1 and note["false_approval"] == 0
    assert note["measured_cost_usd"] == 0.75
    assert row[5] > 0 and row[6] == 1  # quality credited, still correct

    row, note = projected[false_approving]
    assert note["agreement"] == 0 and note["false_approval"] == 1
    assert note["measured_cost_usd"] == 2.5
    assert row[5] == 0 and row[6] == 0  # no quality credit, marked incorrect


def test_measured_spend_prefers_the_ledger_over_an_understated_settlement(db):
    shadow_id = seed_comparison(db, actual_cost_usd=0.10, job_id="job-ledger")
    db.execute("INSERT INTO cost_entries (session_date, cost_source, job_id, harness,"
               " total_cost_usd) VALUES ('2026-12-30', 'dispatch', 'job-ledger', 'muse', 2.0)")
    db.commit()
    projection.project(db)
    note = json.loads(ratings(db)[0][-1])
    assert note["shadow_review_id"] == shadow_id
    assert note["measured_cost_usd"] == 2.0


# --- Step 1: exclusion from every routing, quality and eligibility use ---

@pytest.mark.parametrize("task_type", ["review", "implement", "test", "gh_write"])
def test_shadow_rows_are_not_routing_samples(db, task_type):
    seed_qualified(db, 6)
    assert len(ratings(db)) == 6
    assert routing._sample_count(db, "muse", task_type) == 0
    assert routing.is_calibrated("muse", task_type, db) is False


def test_shadow_task_type_is_outside_the_routable_vocabulary():
    # Structural exclusion: the projected task_type can never name a routing cell.
    assert projection.SHADOW_TASK_TYPE not in routing.valid_task_types()


def test_shadow_rows_do_not_move_routing_scores(db):
    router = routing.LiveQueryRouter()
    before = router._score(db, "muse", "review", ["muse", "codex"])
    seed_qualified(db, 6)
    assert router._score(db, "muse", "review", ["muse", "codex"]) == before


def test_shadow_rows_are_excluded_from_binding_cost_joins(db):
    seed_qualified(db, 6)
    joined = db.execute(
        """SELECT COUNT(*) FROM capability_ratings cr
             JOIN cost_entries_effective ce ON ce.story_id = cr.story_id
            WHERE cr.pr_number IS NOT NULL"""
    ).fetchone()[0]
    assert joined == 0
    # No projected row claims a PR, so no binding reader can key on one.
    assert db.execute(
        "SELECT COUNT(*) FROM capability_ratings WHERE pr_number IS NOT NULL").fetchone()[0] == 0


def test_shadow_rows_are_excluded_from_pr_provenance_lookups(db):
    seed_qualified(db, 6)
    for pr_number in range(200, 206):
        assert pr_governs_linkage_violations(db, pr_number) == []
        assert db.execute(
            "SELECT COUNT(*) FROM capability_ratings WHERE pr_number=?", (pr_number,)
        ).fetchone()[0] == 0


# --- Review finding 1: shadow rows stay out of the real quality readers ---

def test_daemon_capability_endpoint_ignores_shadow_rows(db, db_path, monkeypatch):
    """``/capability`` averages and counts quality; shadow rows must not reach it."""
    seed_binding_rating(db, quality=8.0, suffix="a")
    seed_binding_rating(db, quality=6.0, suffix="b")
    baseline = capability_endpoint(monkeypatch, db_path)
    assert baseline == [{"agent": "muse", "domain": "backend",
                         "avg_quality": 7.0, "count": 2}]

    seed_qualified(db, 6)  # six projected rows, each scored 10.0
    assert len(ratings(db)) == 8

    # Neither the average nor the count may move, and no shadow group may appear.
    assert capability_endpoint(monkeypatch, db_path) == baseline


def test_capability_drop_signal_ignores_shadow_rows(db, db_path, monkeypatch):
    """A run of disagreeing shadow rows must not read as a capability regression."""
    import synlynk
    from synlynk import support_engineer

    # Prior window: two binding ratings at the top of the scale.
    for index in range(2):
        seed_binding_rating(db, quality=10.0, ts="2026-12-20T00:00:00", suffix=f"p{index}")
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(db_path), raising=False)
    assert support_engineer._collect_capability_drop({}) == []

    # Recent window: six disagreeing shadow comparisons, each projected at quality 0.
    for index in range(6):
        seed_comparison(db, pr_number=500 + index, head_sha=f"{index:040x}",
                        binding_verdict="REQUEST_CHANGES", job_id=f"job-drop-{index}")
    assert projection.project(db) == 6

    assert support_engineer._collect_capability_drop({}) == []


def seed_active_model(conn, *, harness="muse", model=CANDIDATE_MODEL):
    """Register a probe-discovered, never-calibrated active model."""
    conn.execute(
        "INSERT INTO harness_models (harness_name, model_id, first_seen_at,"
        " last_seen_at, status, discovery_source)"
        " VALUES (?, ?, '2026-12-30', '2026-12-30', 'active', 'self_report')",
        (harness, model),
    )
    conn.commit()


def test_stage0_cold_start_survives_a_projected_shadow_row(db):
    """gh:#5821 QA finding 1: one shadow row must not cost a model its cold start.

    ``_apply_stage0_explore_bonus``'s ``model_associations`` CTE reads
    ``capability_ratings``. A projected shadow row carries discipline
    ``shadow_review``, so it moves ``COUNT(ma.model_id)`` from zero to one while
    matching no real story coordinate — which would drop an uncalibrated model
    out of cold-start eligibility entirely. Driven through the real query.
    """
    from synlynk import jobs

    seed_active_model(db)
    before = jobs._apply_stage0_explore_bonus(db, [], discipline="backend", phase="build")
    assert {model for _agent, _score, model in before} == {CANDIDATE_MODEL}

    seed_comparison(db)
    assert projection.project(db) == 1

    after = jobs._apply_stage0_explore_bonus(db, [], discipline="backend", phase="build")
    assert {model for _agent, _score, model in after} == {CANDIDATE_MODEL}, (
        "a shadow_review association must not remove cold-start eligibility")
    assert {model: score for _agent, score, model in after} == {
        model: score for _agent, score, model in before}


def test_stage0_explore_bonus_survives_a_projected_shadow_row(db):
    """The bonus for an already-scored but uncalibrated model also survives."""
    from synlynk import jobs

    seed_active_model(db)
    seed_qualified(db, 6)

    result = jobs._apply_stage0_explore_bonus(
        db, [("muse", 0.6, CANDIDATE_MODEL)], discipline="backend", phase="build")

    scores = {model: score for _agent, score, model in result}
    assert scores[CANDIDATE_MODEL] == 0.6 + jobs._STAGE0_EXPLORE_BONUS


def test_stage0_still_excludes_a_real_nonmatching_discipline_association(db):
    """The exclusion is narrow: a genuine binding association still disqualifies."""
    from synlynk import jobs

    seed_active_model(db, model="muse-frontend-1")
    story_id = "story-frontend-assoc"
    db.execute(
        "INSERT INTO stories (story_id, title, stage, readiness)"
        " VALUES (?, 'frontend story', 'done', 'done')", (story_id,))
    db.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, engg_domain,"
        " discipline, role, stage, phase, signal_source, task_type, quality, correct, ts)"
        " VALUES (?, 'muse', 'muse-frontend-1', 'frontend', 'frontend', 'dev', 'done',"
        " 'build', 'dispatch', 'implement', 9.0, 1, CURRENT_TIMESTAMP)", (story_id,))
    db.commit()

    result = jobs._apply_stage0_explore_bonus(db, [], discipline="backend", phase="build")
    assert "muse-frontend-1" not in {model for _agent, _score, model in result}


def test_measured_sample_count_ignores_shadow_rows(db):
    """The n>=5 routing gate must not be cleared by never-binding shadow reviews."""
    from synlynk.capability_sweep import _measured_sample_count

    seed_binding_rating(db, quality=9.0, suffix="m")
    assert _measured_sample_count(db, "muse") == 1

    seed_qualified(db, 6)
    assert len(ratings(db)) == 7
    assert _measured_sample_count(db, "muse") == 1
    assert _measured_sample_count(db, "muse") < 5


# --- Review finding 2: reviewer identity is not duplicated into the projection ---

def test_projection_does_not_duplicate_the_binding_reviewer_identity(db):
    """A binding reviewer may be an individual: keep the shadow row ID, not them."""
    shadow_id = seed_comparison(db)  # seeded with binding_reviewer 'qa-app'
    assert projection.project(db) == 1

    row = db.execute("SELECT * FROM capability_ratings").fetchone()
    columns = [description[0] for description in db.execute(
        "SELECT * FROM capability_ratings LIMIT 1").description]
    stored = dict(zip(columns, row))

    assert stored["verifier_agent"] is None
    assert stored["verifier_model"] is None
    # The reviewer login appears in no column of the projected row.
    assert "qa-app" not in " ".join(str(value) for value in stored.values())

    note = json.loads(stored["note"])
    assert note["shadow_review_id"] == shadow_id  # traceability is retained
    assert not {"binding_reviewer", "binding_review_id", "binding_review_url",
                "binding_job_id"} & set(note)


def test_projection_note_carries_only_the_metrics_it_needs(db):
    seed_comparison(db)
    projection.project(db)
    note = json.loads(ratings(db)[0][-1])
    assert set(note) == {"shadow_review_id", "pr_number", "agreement",
                         "false_approval", "measured_cost_usd", "resolved_at"}


def test_binding_exclusion_filter_removes_every_projected_row(db):
    seed_qualified(db, 6)
    remaining = db.execute(
        f"SELECT COUNT(*) FROM capability_ratings WHERE {projection.BINDING_EXCLUSION_SQL}"
    ).fetchone()[0]
    assert remaining == 0


# --- Step 1b: advisory floor of five qualified samples ---

def test_four_qualified_samples_do_not_meet_the_advisory_floor(db):
    seed_qualified(db, 4)
    report = projection.advisory_readiness(db, "muse", CANDIDATE_MODEL)
    assert projection.ADVISORY_SAMPLE_FLOOR == 5
    assert report["qualified_samples"] == 4
    assert report["floor_met"] is False


def test_five_qualified_samples_meet_the_advisory_floor(db):
    seed_qualified(db, 5)
    report = projection.advisory_readiness(db, "muse", CANDIDATE_MODEL)
    assert report["qualified_samples"] == 5
    assert report["floor_met"] is True
    assert report["agreement"] == 1.0
    assert report["median_cost_usd"] == median([1.25] * 5)


def test_samples_missing_cost_are_projected_but_do_not_qualify(db):
    seed_qualified(db, 5, cost=0.0)
    assert len(ratings(db)) == 5
    report = projection.advisory_readiness(db, "muse", CANDIDATE_MODEL)
    assert report["qualified_samples"] == 0
    assert report["unqualified_samples"] == 5
    assert report["floor_met"] is False


def test_advisory_floor_is_candidate_specific(db):
    seed_qualified(db, 5, candidate_model="muse-wonder-1", first_pr=300)
    seed_qualified(db, 2, candidate_model="muse-ember-1", first_pr=400)
    assert projection.advisory_readiness(db, "muse", "muse-wonder-1")["floor_met"] is True
    assert projection.advisory_readiness(db, "muse", "muse-ember-1")["floor_met"] is False


def test_six_shadow_samples_with_zero_binding_samples_miss_the_binding_floor(db):
    seed_qualified(db, 6)
    report = projection.advisory_readiness(db, "muse", CANDIDATE_MODEL)
    assert report["qualified_samples"] == 6
    assert report["floor_met"] is True  # advisory only
    assert report["binding_samples"] == 0
    assert report["binding_floor_met"] is False
    assert report["advisory_only"] is True


def test_advisory_readiness_requires_a_named_candidate(db):
    with pytest.raises(ValueError):
        projection.advisory_readiness(db, "muse", "")


# --- Step 1b: existing qualification report thresholds unchanged ---

def test_existing_qualification_thresholds_are_untouched(db):
    assert (MIN_REVIEWS, MIN_DISTINCT_PRS, MIN_AGREEMENT, MAX_MEDIAN_COST) == (10, 5, 0.90, 3.0)
    seed_qualified(db, 6)
    rows = [{"pr_number": 200 + i, "agreement": 1, "false_approval": 0,
             "cost_usd": 1.25, "resolved_at": "2026-12-30"} for i in range(6)]
    # Six advisory samples still fall short of the binding report's ten-review bar.
    assert upgrade_decision(rows)["eligible"] is False
