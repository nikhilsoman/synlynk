"""Focused unit tests for synlynk.role_activation_seed.seed_role_capability_envelope."""
import sqlite3

import pytest

from synlynk.role_activation_seed import (
    MODEL_VERSION,
    ROLE_STARTER_COORDINATES,
    SEED_QUALITY,
    seed_role_capability_envelope,
)


def _fresh_db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE stories (
            story_id TEXT PRIMARY KEY, engg_domain TEXT, org_domain TEXT,
            industry TEXT, phase TEXT, estimated_tokens INTEGER, goal_id TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE capability_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, story_id TEXT, agent TEXT,
            model_version TEXT DEFAULT 'unknown', split_model INTEGER DEFAULT 0,
            engg_domain TEXT, discipline TEXT, org_domain TEXT, role TEXT,
            stage TEXT, industry TEXT, phase TEXT, signal_source TEXT DEFAULT 'auto',
            quality REAL, ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    return conn


def _ratings(conn, role):
    return conn.execute(
        "SELECT story_id, agent, model_version, split_model, engg_domain,"
        " discipline, org_domain, role, stage, industry, phase,"
        " signal_source, quality FROM capability_ratings WHERE agent=?",
        (role,),
    ).fetchall()


def test_constants_shape():
    assert isinstance(MODEL_VERSION, str) and MODEL_VERSION
    assert SEED_QUALITY == 0.6
    assert set(ROLE_STARTER_COORDINATES) == {"secops", "infra-devops", "maintainer"}
    for coords in ROLE_STARTER_COORDINATES.values():
        assert len(coords) == 1
        assert len(coords[0]) == 7


@pytest.mark.parametrize("role", ["secops", "infra-devops", "maintainer"])
def test_seeds_one_story_and_rating_per_role(role):
    conn = _fresh_db()
    assert seed_role_capability_envelope(conn, role) is None
    stories = conn.execute(
        "SELECT story_id FROM stories WHERE story_id LIKE ?",
        (f"{role}-activation-seed-%",),
    ).fetchall()
    assert len(stories) == len(ROLE_STARTER_COORDINATES[role])
    assert len(_ratings(conn, role)) == len(ROLE_STARTER_COORDINATES[role])


def test_secops_field_values_match_coordinates():
    conn = _fresh_db()
    seed_role_capability_envelope(conn, "secops")
    (row,) = _ratings(conn, "secops")
    (story_id, agent, model_version, split_model, engg_domain, discipline,
     org_domain, role, stage, industry, phase, signal_source, quality) = row
    assert story_id == "secops-activation-seed-00"
    assert agent == "secops"
    assert role == "secops"
    assert model_version == MODEL_VERSION
    assert split_model == 0
    assert signal_source == "seed"
    assert quality == SEED_QUALITY
    assert (discipline, org_domain, stage, engg_domain, industry, phase) == (
        "security", "platform", "execute", "security", "unknown", "build",
    )
    story = conn.execute(
        "SELECT engg_domain, org_domain, industry, phase, estimated_tokens"
        " FROM stories WHERE story_id=?",
        (story_id,),
    ).fetchone()
    assert story == ("security", "platform", "unknown", "build", 1000)


def test_infra_devops_and_maintainer_coordinates():
    conn = _fresh_db()
    seed_role_capability_envelope(conn, "infra-devops")
    (row,) = _ratings(conn, "infra-devops")
    assert (row[5], row[4], row[8]) == ("infra", "infra", "execute")
    assert conn.execute(
        "SELECT estimated_tokens FROM stories WHERE story_id=?",
        ("infra-devops-activation-seed-00",),
    ).fetchone() == (1200,)

    conn2 = _fresh_db()
    seed_role_capability_envelope(conn2, "maintainer")
    (mrow,) = _ratings(conn2, "maintainer")
    assert (mrow[5], mrow[4], mrow[8]) == ("platform", "platform", "execute")
    assert conn2.execute(
        "SELECT estimated_tokens FROM stories WHERE story_id=?",
        ("maintainer-activation-seed-00",),
    ).fetchone() == (600,)


def test_unknown_role_is_noop():
    conn = _fresh_db()
    assert seed_role_capability_envelope(conn, "not-a-real-role") is None
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)


@pytest.mark.parametrize("role", ["", "SECOPS", "secops ", None])
def test_empty_case_mismatched_or_none_role_is_noop(role):
    conn = _fresh_db()
    assert seed_role_capability_envelope(conn, role) is None
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)


def test_is_idempotent():
    conn = _fresh_db()
    seed_role_capability_envelope(conn, "secops")
    seed_role_capability_envelope(conn, "secops")
    seed_role_capability_envelope(conn, "secops")
    assert len(_ratings(conn, "secops")) == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM stories WHERE story_id='secops-activation-seed-00'"
    ).fetchone() == (1,)


def test_preexisting_seed_row_not_duplicated():
    conn = _fresh_db()
    conn.execute(
        "INSERT INTO stories (story_id, engg_domain, org_domain, industry, phase,"
        " estimated_tokens) VALUES (?, ?, ?, ?, ?, ?)",
        ("secops-activation-seed-00", "security", "platform", "unknown", "build", 1000),
    )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, split_model,"
        " engg_domain, discipline, org_domain, role, stage, industry, phase,"
        " signal_source, quality) VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, 'seed', ?)",
        ("secops-activation-seed-00", "secops", MODEL_VERSION, "security",
         "security", "platform", "secops", "execute", "unknown", "build", SEED_QUALITY),
    )
    conn.commit()
    seed_role_capability_envelope(conn, "secops")
    assert len(_ratings(conn, "secops")) == 1


def test_preserves_preexisting_story_row():
    conn = _fresh_db()
    conn.execute(
        "INSERT INTO stories (story_id, engg_domain, org_domain, industry, phase,"
        " estimated_tokens) VALUES (?, ?, ?, ?, ?, ?)",
        ("secops-activation-seed-00", "custom", "custom", "custom", "custom", 9999),
    )
    conn.commit()
    seed_role_capability_envelope(conn, "secops")
    assert conn.execute(
        "SELECT engg_domain, estimated_tokens FROM stories"
        " WHERE story_id='secops-activation-seed-00'"
    ).fetchone() == ("custom", 9999)
    assert len(_ratings(conn, "secops")) == 1


def test_non_seed_row_with_same_story_and_agent_does_not_block_seed():
    conn = _fresh_db()
    conn.execute(
        "INSERT INTO stories (story_id, engg_domain, org_domain, industry, phase,"
        " estimated_tokens) VALUES (?, ?, ?, ?, ?, ?)",
        ("secops-activation-seed-00", "security", "platform", "unknown", "build", 1000),
    )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, signal_source, quality)"
        " VALUES (?, ?, 'auto', 0.9)",
        ("secops-activation-seed-00", "secops"),
    )
    conn.commit()
    seed_role_capability_envelope(conn, "secops")
    rows = _ratings(conn, "secops")
    assert len(rows) == 2
    assert sorted(r[11] for r in rows) == ["auto", "seed"]


def test_does_not_touch_other_roles():
    conn = _fresh_db()
    seed_role_capability_envelope(conn, "secops")
    assert _ratings(conn, "maintainer") == []
    assert _ratings(conn, "infra-devops") == []
    seed_role_capability_envelope(conn, "maintainer")
    assert len(_ratings(conn, "secops")) == 1
    assert len(_ratings(conn, "maintainer")) == 1


def test_owns_transaction_commits():
    conn = _fresh_db()
    assert not conn.in_transaction
    seed_role_capability_envelope(conn, "secops")
    assert not conn.in_transaction
    assert len(_ratings(conn, "secops")) == 1


def test_joins_outer_transaction_without_committing():
    conn = _fresh_db()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        "INSERT INTO stories (story_id) VALUES ('outer-marker')"
    )
    seed_role_capability_envelope(conn, "secops")
    # Still inside the caller's transaction: caller can roll everything back.
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)


def test_failure_inside_outer_transaction_reraises_without_rolling_back():
    conn = _fresh_db()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        "INSERT INTO stories (story_id) VALUES ('outer-marker')"
    )
    conn.execute(
        """
        CREATE TRIGGER force_ratings_failure_outer
        BEFORE INSERT ON capability_ratings
        BEGIN
            SELECT RAISE(ABORT, 'forced outer failure');
        END
        """
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced outer failure"):
        seed_role_capability_envelope(conn, "secops")
    # Caller still owns the transaction: nothing auto-committed or rolled back.
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)


def test_all_roles_seed_independently_in_shared_db():
    conn = _fresh_db()
    for role in ("secops", "infra-devops", "maintainer"):
        seed_role_capability_envelope(conn, role)
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (3,)
    assert conn.execute(
        "SELECT COUNT(*) FROM capability_ratings WHERE signal_source='seed'"
    ).fetchone() == (3,)
    assert conn.execute(
        "SELECT COUNT(DISTINCT agent) FROM capability_ratings"
    ).fetchone() == (3,)


def test_empty_coordinate_list_is_noop(monkeypatch):
    import synlynk.role_activation_seed as seed_mod

    monkeypatch.setitem(seed_mod.ROLE_STARTER_COORDINATES, "empty-role", [])
    conn = _fresh_db()
    assert seed_role_capability_envelope(conn, "empty-role") is None
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)


def test_failure_inside_owned_transaction_rolls_back_and_reraises():
    conn = _fresh_db()
    # Fail at the ratings INSERT, but only once the seed story row is already
    # present — so an empty stories table afterwards is evidence of rollback,
    # not of the seeder bailing out before it wrote anything.
    conn.execute(
        """
        CREATE TRIGGER force_ratings_failure
        BEFORE INSERT ON capability_ratings
        BEGIN
            SELECT RAISE(ABORT, 'forced ratings failure')
            WHERE (
                SELECT COUNT(*) FROM stories
                WHERE story_id = 'secops-activation-seed-00'
            ) = 1;
        END
        """
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced ratings failure"):
        seed_role_capability_envelope(conn, "secops")
    assert conn.execute("SELECT COUNT(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone() == (0,)
    assert not conn.in_transaction
