"""Focused unit tests for synlynk.capability_tasks.seed_calibration_tasks."""

import sqlite3
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from synlynk.capability_tasks import _ROLE_TASK_TEMPLATES, seed_calibration_tasks

EXPECTED_ROLES = ("pm", "architect", "tpm", "dev", "designer", "qa", "marketing", "synlynk-bot")
EXPECTED_DIFFICULTIES = ("basic", "intermediate", "advanced")

CREATE_TABLE_SQL = """
CREATE TABLE capability_calibration_tasks (
    task_id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    skill TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    prompt_template TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.execute(CREATE_TABLE_SQL)
    yield connection
    connection.close()


def _all_rows(connection):
    return connection.execute(
        "SELECT task_id, role, skill, difficulty, prompt_template, created_at"
        " FROM capability_calibration_tasks"
    ).fetchall()


def test_templates_cover_all_roles_and_difficulties():
    assert set(_ROLE_TASK_TEMPLATES) == set(EXPECTED_ROLES)
    for role in EXPECTED_ROLES:
        assert set(_ROLE_TASK_TEMPLATES[role]) == set(EXPECTED_DIFFICULTIES)
        for difficulty in EXPECTED_DIFFICULTIES:
            template = _ROLE_TASK_TEMPLATES[role][difficulty]
            assert isinstance(template, str) and template.strip()


def test_seed_on_empty_table_inserts_full_pool(conn):
    assert seed_calibration_tasks(conn) is None
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)
    present = {(row[1], row[3]) for row in rows}
    expected = {(r, d) for r in EXPECTED_ROLES for d in EXPECTED_DIFFICULTIES}
    assert present == expected


def test_seed_stores_template_verbatim_and_general_skill(conn):
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    by_pair = {(row[1], row[3]): row for row in rows}
    for role in EXPECTED_ROLES:
        for difficulty in EXPECTED_DIFFICULTIES:
            _, _, skill, _, template, _ = by_pair[(role, difficulty)]
            assert skill == "general"
            assert template == _ROLE_TASK_TEMPLATES[role][difficulty]


def test_seed_assigns_unique_task_ids(conn):
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    task_ids = [row[0] for row in rows]
    assert len(set(task_ids)) == len(task_ids)
    for task_id in task_ids:
        uuid.UUID(task_id)  # raises if not a valid UUID


def test_seed_created_at_is_parseable_timestamp(conn):
    frozen = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    with patch("synlynk.capability_tasks.datetime") as mock_datetime:
        mock_datetime.now.return_value = frozen
        seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert rows
    for row in rows:
        parsed = datetime.fromisoformat(row[5])
        assert parsed.tzinfo is not None
        assert parsed == frozen


def test_seed_is_idempotent(conn):
    seed_calibration_tasks(conn)
    first = sorted(_all_rows(conn))
    seed_calibration_tasks(conn)
    second = sorted(_all_rows(conn))
    assert first == second
    assert len(second) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)


def test_seed_preserves_preexisting_custom_row(conn):
    custom_template = "custom prompt, do not overwrite"
    conn.execute(
        "INSERT INTO capability_calibration_tasks"
        " (task_id, role, skill, difficulty, prompt_template, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("custom-id-1", "dev", "general", "basic", custom_template, "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)
    dev_basic = conn.execute(
        "SELECT task_id, prompt_template FROM capability_calibration_tasks"
        " WHERE role = 'dev' AND difficulty = 'basic'"
    ).fetchall()
    assert dev_basic == [("custom-id-1", custom_template)]


def test_seed_backfills_only_missing_combinations(conn):
    seed_calibration_tasks(conn)
    conn.execute("DELETE FROM capability_calibration_tasks WHERE role = 'qa' AND difficulty = 'advanced'")
    conn.execute("DELETE FROM capability_calibration_tasks WHERE role = 'pm' AND difficulty = 'basic'")
    conn.commit()
    before_count = len(_all_rows(conn))
    assert before_count == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES) - 2
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)
    present = {(row[1], row[3]) for row in rows}
    assert ("qa", "advanced") in present
    assert ("pm", "basic") in present


def test_seed_keeps_unrelated_rows(conn):
    conn.execute(
        "INSERT INTO capability_calibration_tasks"
        " (task_id, role, skill, difficulty, prompt_template, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("extra-id", "future-role", "general", "basic", "extra", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES) + 1
    extra = conn.execute(
        "SELECT prompt_template FROM capability_calibration_tasks WHERE task_id = 'extra-id'"
    ).fetchone()
    assert extra == ("extra",)


def test_seed_preserves_context_placeholder(conn):
    seed_calibration_tasks(conn)
    templated = [
        (role, diff)
        for role in EXPECTED_ROLES
        for diff in ("intermediate", "advanced")
    ]
    for role, difficulty in templated:
        row = conn.execute(
            "SELECT prompt_template FROM capability_calibration_tasks WHERE role = ? AND difficulty = ?",
            (role, difficulty),
        ).fetchone()
        assert row is not None
        assert "{context}" in row[0]


class _CommitCountingConn:
    """Thin wrapper recording commit() calls while delegating everything else."""

    def __init__(self, real):
        self._real = real
        self.commits = 0

    def execute(self, *args, **kwargs):
        return self._real.execute(*args, **kwargs)

    def commit(self):
        self.commits += 1
        return self._real.commit()


def test_seed_commits(conn):
    counting = _CommitCountingConn(conn)
    seed_calibration_tasks(counting)
    assert counting.commits >= 1, "seed_calibration_tasks should commit its inserts"
    assert len(_all_rows(conn)) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)


def test_seed_works_when_table_already_complete(conn):
    seed_calibration_tasks(conn)
    snapshot = sorted(_all_rows(conn))
    seed_calibration_tasks(conn)
    seed_calibration_tasks(conn)
    assert sorted(_all_rows(conn)) == snapshot


def test_seed_single_call_shares_one_created_at(conn):
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert rows
    created_values = {row[5] for row in rows}
    assert len(created_values) == 1


def test_seed_backfilled_rows_get_fresh_timestamp(conn):
    first = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    second = datetime(2026, 2, 2, 12, 0, 0, tzinfo=timezone.utc)
    with patch("synlynk.capability_tasks.datetime") as mock_datetime:
        mock_datetime.now.return_value = first
        seed_calibration_tasks(conn)
    conn.execute("DELETE FROM capability_calibration_tasks WHERE role = 'qa' AND difficulty = 'advanced'")
    conn.commit()
    with patch("synlynk.capability_tasks.datetime") as mock_datetime:
        mock_datetime.now.return_value = second
        seed_calibration_tasks(conn)
    kept = conn.execute(
        "SELECT created_at FROM capability_calibration_tasks WHERE role = 'pm' AND difficulty = 'basic'"
    ).fetchone()
    assert kept == (first.isoformat(),)
    refilled = conn.execute(
        "SELECT created_at FROM capability_calibration_tasks WHERE role = 'qa' AND difficulty = 'advanced'"
    ).fetchone()
    assert refilled == (second.isoformat(),)


def test_seed_skips_same_pair_with_different_skill(conn):
    conn.execute(
        "INSERT INTO capability_calibration_tasks"
        " (task_id, role, skill, difficulty, prompt_template, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("other-skill-id", "dev", "custom-skill", "basic", "custom", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    seed_calibration_tasks(conn)
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)
    dev_basic = conn.execute(
        "SELECT task_id, skill, prompt_template FROM capability_calibration_tasks"
        " WHERE role = 'dev' AND difficulty = 'basic'"
    ).fetchall()
    assert dev_basic == [("other-skill-id", "custom-skill", "custom")]


def test_seed_uses_utc_now(conn):
    with patch("synlynk.capability_tasks.datetime") as mock_datetime:
        mock_datetime.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        seed_calibration_tasks(conn)
        assert mock_datetime.now.call_count >= 1
        for call in mock_datetime.now.call_args_list:
            assert call.args == (timezone.utc,) or call.kwargs.get("tz") == timezone.utc


def test_templates_format_with_context_kwarg():
    for role in EXPECTED_ROLES:
        for difficulty in EXPECTED_DIFFICULTIES:
            template = _ROLE_TASK_TEMPLATES[role][difficulty]
            rendered = template.format(context="demo feature")
            assert "{" not in rendered and "}" not in rendered
            assert "demo feature" in rendered or "{context}" not in template


def test_seed_does_not_mutate_templates(conn):
    import copy

    before = copy.deepcopy(_ROLE_TASK_TEMPLATES)
    seed_calibration_tasks(conn)
    assert _ROLE_TASK_TEMPLATES == before


def test_seed_inserts_one_uuid_per_missing_row(conn):
    conn.execute(
        "INSERT INTO capability_calibration_tasks"
        " (task_id, role, skill, difficulty, prompt_template, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("kept-id", "dev", "general", "basic", "kept", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    missing = len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES) - 1
    with patch("synlynk.capability_tasks.uuid.uuid4", side_effect=[uuid.UUID(int=i + 1) for i in range(missing)]) as mock_uuid:
        seed_calibration_tasks(conn)
        assert mock_uuid.call_count == missing
    rows = _all_rows(conn)
    assert len(rows) == len(EXPECTED_ROLES) * len(EXPECTED_DIFFICULTIES)
