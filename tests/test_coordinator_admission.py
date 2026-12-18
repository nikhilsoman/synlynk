"""Atomic admission and dispatch gating against a real SQLite ledger."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from unittest.mock import Mock

import pytest

from synlynk import _get_db, coordinator
from synlynk.jobs import acquire_task_lease


@pytest.fixture
def conn(tmp_path):
    with closing(_get_db(str(tmp_path / "ledger.db"))) as conn:
        conn.execute("INSERT INTO stories (story_id, gh_issue) VALUES ('story-one', '42')")
        conn.commit()
        yield conn


def admit(conn, key, alias="story-one"):
    return coordinator.admit(
        conn, alias=alias, purpose="build", owner_session=key, request_key=key,
    )


def test_concurrent_connections_admit_once(conn):
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.executemany("INSERT INTO stories (story_id) VALUES (?)",
                     [(f"race-{i}",) for i in range(50)])
    conn.commit()
    barrier = Barrier(2)

    def contender(index, holder):
        with closing(sqlite3.connect(path)) as candidate:
            barrier.wait(timeout=5)
            return admit(candidate, f"{index}-{holder}", f"race-{index}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        for index in range(50):
            results = [pool.submit(contender, index, holder) for holder in range(2)]
            assert sorted(f.result()["admitted"] for f in results) == [False, True]


@pytest.mark.parametrize("first,second", [("story-one", "gh:#42"), ("gh:#42", "story-one")])
def test_story_and_issue_share_owner(conn, first, second):
    assert admit(conn, "first", first)["admitted"]
    assert admit(conn, "second", second)["reason"] == "already_owned"


def test_duplicate_issue_mapping_is_ambiguous(conn):
    assert admit(conn, "first")["admitted"]
    conn.execute("INSERT INTO stories (story_id, source_ref) VALUES ('story-two', 'gh:#42')")
    conn.commit()
    assert admit(conn, "second", "gh:#42")["reason"] == "ambiguous"


def test_unknown_alias_is_distinct_from_ambiguous(conn):
    assert admit(conn, "missing", "story-missing")["reason"] == "not_found"


def test_numeric_story_id_can_be_admitted(conn):
    conn.execute("INSERT INTO stories (story_id) VALUES ('14')")
    conn.commit()
    assert admit(conn, "numeric", "14")["admitted"]


def test_incompatible_connection_queues():
    assert gate(object(), "broken")["reason"] == "queued"


def test_generated_issue_story_cannot_claim_around_linked_story(conn):
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-issue-42')")
    conn.commit()
    assert admit(conn, "canonical")["admitted"]
    assert admit(conn, "generated", "story-issue-42")["reason"] == "already_owned"


def test_late_issue_link_cannot_split_an_owned_item(conn):
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-issue-51')")
    conn.commit()
    assert admit(conn, "generated", "gh:#51")["admitted"]
    conn.execute("INSERT INTO stories (story_id, gh_issue) VALUES ('story-linked', '51')")
    conn.commit()
    assert admit(conn, "linked", "story-linked")["reason"] == "ambiguous"


def test_request_replay_returns_original_attempt(conn):
    first = admit(conn, "first")
    assert admit(conn, "first") == first


def test_lease_uses_heartbeat_and_ignores_dead_pid(conn):
    first = admit(conn, "first")
    conn.execute("UPDATE attempts SET pid=2147483647")
    conn.commit()
    assert admit(conn, "second")["reason"] == "already_owned"
    conn.execute("UPDATE attempts SET heartbeat_at='2000-01-01T00:00:00Z'")
    conn.commit()
    assert admit(conn, "second")["admitted"]
    assert not coordinator.token_valid(conn, first["token"])


def test_legacy_claim_uses_same_atomic_owner(conn):
    first = acquire_task_lease("story-one", "human", pid=2147483647, conn=conn)
    assert first["acquired"] and first["lease_id"]
    assert conn.execute("SELECT status FROM stories").fetchone()[0] == "in_progress"
    assert acquire_task_lease("story-one", "other", conn=conn)["reason"] == "already_leased"
    assert admit(conn, "dispatcher", "gh:#42")["reason"] == "already_owned"


def gate(conn, requester, **kwargs):
    return coordinator.gate_dispatch(
        conn, alias="story-one", owner_session=requester, request_key=requester,
        role=kwargs.pop("role", "dev"), **kwargs,
    )


def ready(conn):
    coordinator.record_readiness(
        conn, alias="story-one", approved_revision="rev-1", ready_revision="rev-1",
        role="dev", budget_grant="budget-1",
    )


def test_three_dispatchers_only_spawn_one_worker(conn):
    ready(conn)
    spawn = Mock()
    for requester in ("interactive", "tpm", "maintainer"):
        result = gate(conn, requester)
        if result["admitted"]:
            spawn(requester)
        else:
            assert result["reason"] == "queued"
    spawn.assert_called_once_with("interactive")


def test_unreachable_ledger_queues_before_spawn():
    def connect():
        raise sqlite3.OperationalError("unreachable")

    spawn = Mock()
    result = gate(connect, "tpm")
    if result["admitted"]:
        spawn()
    assert result["reason"] == "queued"
    spawn.assert_not_called()


@pytest.mark.parametrize("requester", ["interactive", "tpm"])
def test_build_requires_current_readiness_and_grants(conn, requester):
    assert gate(conn, requester)["reason"] == "queued"
    for revision, role, budget in [
        ("old", "dev", "budget-1"),
        ("rev-1", "qa", "budget-1"),
        ("rev-1", "dev", ""),
    ]:
        coordinator.record_readiness(
            conn, alias="story-one", approved_revision="rev-1", ready_revision=revision,
            role=role, budget_grant=budget,
        )
        assert gate(conn, requester)["reason"] == "queued"
    ready(conn)
    assert gate(conn, requester)["admitted"]


def test_aliases_are_product_and_repository_scoped(conn):
    ready(conn)
    for product, repo in [("alpha", "org/app"), ("beta", "org/app"), ("alpha", "org/other")]:
        coordinator.record_readiness(
            conn, alias="story-one", approved_revision="rev-1", ready_revision="rev-1",
            role="dev", budget_grant="budget-1", product_id=product, repository=repo,
        )
    results = [gate(conn, str(i), product_id=product, repository=repo)
               for i, (product, repo) in enumerate(
                   [("alpha", "org/app"), ("beta", "org/app"), ("alpha", "org/other")])]
    assert all(result["admitted"] for result in results)
    assert len({result["work_item_id"] for result in results}) == 3


def test_review_carries_role_and_head_independently_of_build(conn):
    ready(conn)
    assert gate(conn, "build")["admitted"]
    review = gate(conn, "reviewer", purpose="review", role="qa", head_revision="abc123")
    assert review["admitted"]
    assert coordinator.review_assignment(conn, review["attempt_id"]) == {
        "role": "qa", "head_revision": "abc123",
    }
