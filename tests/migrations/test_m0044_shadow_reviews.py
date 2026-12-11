import sqlite3

from synlynk.migrations.m0044_shadow_reviews import MIGRATION

EXPECTED = {"id", "pr_number", "head_sha", "implementer_harness", "implementer_model",
            "muse_verdict", "muse_review_url", "binding_verdict", "binding_reviewer",
            "agreement", "false_approval", "cost_usd", "job_id", "created_at", "resolved_at"}


def test_m0044_creates_shadow_reviews_table():
    conn = sqlite3.connect(":memory:")

    MIGRATION.up(conn)

    columns = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    assert columns == EXPECTED

    index_names = [row[1] for row in
                   conn.execute("PRAGMA index_list(shadow_reviews)").fetchall()]
    assert any("pr_number" in name for name in index_names)


def test_m0044_is_idempotent_and_preserves_rows():
    conn = sqlite3.connect(":memory:")

    MIGRATION.up(conn)
    conn.execute(
        "INSERT INTO shadow_reviews (pr_number, head_sha, job_id, muse_verdict) "
        "VALUES (12, 'abc', 'job-1', 'WOULD-APPROVE')"
    )

    MIGRATION.up(conn)

    row = conn.execute(
        "SELECT pr_number, head_sha, job_id, muse_verdict FROM shadow_reviews"
    ).fetchone()
    assert row == (12, "abc", "job-1", "WOULD-APPROVE")
