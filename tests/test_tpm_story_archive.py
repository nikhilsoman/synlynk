"""Verification for the TPM sweep archive mode."""

import json
from unittest.mock import MagicMock

import pytest
import synlynk as sl
from synlynk.tpm_sweep import archive_superseded_stories


def test_archive_named_stories(tmp_path):
    with sl._get_db(str(tmp_path / "state.db")) as conn:
        conn.executemany(
            "INSERT INTO stories (story_id, title, status) VALUES (?, ?, ?)",
            [(sid, sid, status) for sid, status in (
                ("story-selected", "open"), ("story-done", "done"),
                ("story-bs7-interop", "open"),
            )],
        )
        for invalid in ("story-missing", "story-done"):
            with pytest.raises(ValueError, match=invalid):
                archive_superseded_stories(conn, ids=["story-selected", invalid])
        assert archive_superseded_stories(conn, ids=["story-selected"], dry_run=True) == ["story-selected"]
        assert conn.execute("SELECT status FROM stories WHERE story_id='story-selected'").fetchone()[0] == "open"
        assert archive_superseded_stories(conn, ids=["story-selected", "story-selected"]) == ["story-selected"]
        assert archive_superseded_stories(conn, ids=["story-selected"]) == []
        row = conn.execute(
            "SELECT status, archived_at, superseded_by FROM stories WHERE story_id='story-selected'"
        ).fetchone()
        assert row[0] == "archived" and row[1] and row[2] is None
        assert conn.execute("SELECT status FROM stories WHERE story_id='story-bs7-interop'").fetchone()[0] == "open"
        events = conn.execute("SELECT payload_json FROM events WHERE event_type='story_archived'").fetchall()
        assert [json.loads(row[0]) for row in events] == [{"story_id": "story-selected"}]


_OWNER_SUPERSEDED = (
    "story-33ab504a",
    "story-be7cb922",
    "story-ce11b0df",
    "story-eb9bfa85",
)


def test_default_archive_covers_owner_superseded_stories(tmp_path):
    """A default archive run retires the four owner-selected superseded stories."""
    from synlynk.tpm_sweep import SUPERSEDED_STORY_IDS

    for sid in _OWNER_SUPERSEDED:
        assert sid in SUPERSEDED_STORY_IDS
    assert "story-a4479016" not in SUPERSEDED_STORY_IDS
    assert "story-bbeb7349" not in SUPERSEDED_STORY_IDS

    with sl._get_db(str(tmp_path / "state.db")) as conn:
        conn.executemany(
            "INSERT INTO stories (story_id, title, status) VALUES (?, ?, 'open')",
            [(sid, sid) for sid in _OWNER_SUPERSEDED],
        )
        assert archive_superseded_stories(conn) == list(_OWNER_SUPERSEDED)
        rows = conn.execute(
            "SELECT story_id, status, superseded_by FROM stories ORDER BY story_id"
        ).fetchall()
        assert rows == [
            (sid, "archived", "dec-4e81b29a") for sid in sorted(_OWNER_SUPERSEDED)
        ]


def test_tpm_sweep_archive_cli(monkeypatch, capsys):
    from synlynk.cli import _dispatch_command

    archive = MagicMock(return_value=["story-selected"])
    monkeypatch.setattr("synlynk.tpm_sweep.archive_superseded_stories", archive)
    _dispatch_command(["tpm", "sweep", "--archive-stories", "story-selected", "--dry-run"])
    archive.assert_called_once_with(ids=["story-selected"], dry_run=True)
    assert "Would archive: story-selected" in capsys.readouterr().out
