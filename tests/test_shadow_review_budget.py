import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

from synlynk import shadow_review_budget as budget
from synlynk.db import _migrate_db
from synlynk.shadow_review import shadow_week_spend


NOW = datetime(2026, 12, 30, 23, 59, tzinfo=timezone.utc)
REVISIONS = ((1, "abc"), (2, "def"), (3, "ghi"))


@pytest.fixture
def db(tmp_path):
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn:
        _migrate_db(conn)
        yield conn


def reserve(db, index=0, **overrides):
    pr, sha = REVISIONS[index]
    options = dict(repository="org/repo", pr_number=pr, head_sha=sha,
                   candidate_model="model", authorized_role="qa", now=NOW)
    return budget.reserve(db, **(options | overrides))


def test_reserves_full_3_dollars_independent_of_estimate(db):
    reserve(db, estimate=0.01)
    assert db.execute("SELECT reserved_usd FROM shadow_reviews").fetchone() == (3,)
    assert shadow_week_spend(db, NOW) == 3


def test_day_and_sweep_windows_charge_failed_and_stale_attempts(db):
    sweep = budget.create_sweep(db, "org/repo", REVISIONS, authorized_role="qa")
    first = reserve(db, sweep_id=sweep)
    second = reserve(db, 1, sweep_id=sweep)
    tomorrow = NOW + timedelta(minutes=2)
    budget.recover(db, first, outcome="failed", terminated=True, actual_cost=3, now=tomorrow)
    budget.recover(db, second, outcome="stale", terminated=True, actual_cost=3, now=tomorrow)
    with pytest.raises(budget.AdmissionDenied, match="day"):
        reserve(db, 2)
    with pytest.raises(budget.AdmissionDenied, match="sweep"):
        reserve(db, 2, sweep_id=sweep, now=tomorrow)
    reserve(db, 2, now=tomorrow)


@pytest.mark.parametrize("known, charge", [(1, 3), (4, 4)])
def test_uncertain_settlement_charges_max_of_reservation_and_known_cost(db, known, charge):
    job = reserve(db)
    budget.recover(db, job, outcome="failed", terminated=True, known_cost=known)
    assert budget.week_spend(db, NOW) == charge


def test_concurrent_contenders_for_last_slot_only_one_wins(db):
    reserve(db)
    path = db.execute("PRAGMA database_list").fetchone()[2]
    barrier = Barrier(2)

    def contend(index):
        with closing(sqlite3.connect(path)) as conn:
            barrier.wait()
            try:
                reserve(conn, index)
            except budget.AdmissionDenied:
                return False
            return True

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(contend, (1, 2))) == [False, True]


def test_release_only_on_verified_prespawn_failure_or_authoritative_settlement(db):
    first = reserve(db)
    budget.recover(db, first, outcome="prespawn_failed", verified_prespawn=True)
    assert budget.week_spend(db, NOW) == 0
    second = reserve(db, retry_of=first)
    budget.mark_running(db, second)
    with pytest.raises(ValueError):
        budget.recover(db, second, outcome="prespawn_failed", verified_prespawn=True)
    budget.recover(db, second, outcome="stale", terminated=True, actual_cost=1)
    assert budget.week_spend(db, NOW) == 1


def test_unknown_process_state_keeps_reservation_and_pauses_admission(db):
    job = reserve(db)
    budget.recover(db, job, outcome="failed", actual_cost=0)
    assert budget.week_spend(db, NOW) == 3
    with pytest.raises(budget.AdmissionDenied, match="paused"):
        reserve(db, 1)


def test_two_consecutive_muse_failures_pause_admission(db):
    for index in (0, 1):
        job = reserve(db, index)
        budget.recover(db, job, outcome="failed", terminated=True, actual_cost=0)
    with pytest.raises(budget.AdmissionDenied, match="paused"):
        reserve(db, 2)


def test_retry_gets_fresh_id_and_reservation_and_keeps_charged_attempt(db):
    first = reserve(db)
    budget.recover(db, first, outcome="failed", terminated=True, actual_cost=2)
    second = reserve(db, retry_of=first, now=NOW + timedelta(minutes=2))
    assert first != second
    assert budget.week_spend(db, NOW + timedelta(minutes=2)) == 5
    assert db.execute("SELECT COUNT(DISTINCT sweep_id) FROM shadow_reviews").fetchone() == (1,)


def test_admission_requires_explicit_qa_authorization_and_pinned_membership(db):
    with pytest.raises(PermissionError):
        reserve(db, authorized_role="dev")
    sweep = budget.create_sweep(db, "org/repo", REVISIONS[:2], authorized_role="qa")
    with pytest.raises(budget.AdmissionDenied, match="revision"):
        reserve(db, 2, sweep_id=sweep)


def test_reconciliation_is_idempotent_and_reopens_admission(db):
    job = reserve(db)
    budget.mark_running(db, job)
    budget.recover(db, job, outcome="failed", known_cost=1)
    budget.recover(db, job, outcome="stale", terminated=True, actual_cost=1)
    budget.recover(db, job, outcome="stale", terminated=True, actual_cost=0)
    assert budget.week_spend(db, NOW) == 1
    reserve(db, 1)


def test_trailing_week_includes_legacy_review_spend(db):
    db.execute("""
        INSERT INTO shadow_reviews (pr_number, head_sha, cost_usd, created_at)
        VALUES (5, 'old', 23, ?)
    """, ((NOW - timedelta(days=2)).isoformat(),))
    db.commit()
    with pytest.raises(budget.AdmissionDenied, match="trailing week"):
        reserve(db)
