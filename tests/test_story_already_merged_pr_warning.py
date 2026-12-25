"""Pre-dispatch warning when a dispatched story already has a merged PR
referencing it (gh:#6168 fix 3). This is a non-blocking signal only."""

import json
import subprocess

import pytest

import synlynk as sl
from synlynk.dispatch import _check_story_already_merged_pr_warning


class _FakeCompleted:
    def __init__(self, returncode=0, stdout="[]", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_warns_with_pr_numbers_when_merged_pr_found(monkeypatch, capsys):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id, gh_issue) VALUES ('story-abc', '42')")
    conn.commit()

    captured_cmd = {}

    def fake_run(cmd, **kwargs):
        captured_cmd["cmd"] = cmd
        captured_cmd["kwargs"] = kwargs
        return _FakeCompleted(
            returncode=0,
            stdout=json.dumps([{"number": 101, "title": "fix thing"}, {"number": 102, "title": "other"}]),
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-abc", db_conn=conn)
    conn.close()

    assert message is not None
    assert "#101" in message
    assert "#102" in message
    assert "story-abc" in message

    out = capsys.readouterr().out
    assert "#101" in out
    assert "#102" in out

    assert captured_cmd["kwargs"].get("timeout") == 10
    search_arg = captured_cmd["cmd"][captured_cmd["cmd"].index("--search") + 1]
    assert "story-abc" in search_arg
    assert "gh:#42" in search_arg


def test_no_warning_when_no_merged_pr_found(monkeypatch, capsys):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-clean')")
    conn.commit()

    def fake_run(cmd, **kwargs):
        return _FakeCompleted(returncode=0, stdout="[]")

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-clean", db_conn=conn)
    conn.close()

    assert message is None
    assert capsys.readouterr().out == ""


def test_gh_error_fails_soft_no_warning_no_exception(monkeypatch, capsys):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-err')")
    conn.commit()

    def fake_run(cmd, **kwargs):
        return _FakeCompleted(returncode=1, stdout="", stderr="gh: network error")

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-err", db_conn=conn)
    conn.close()

    assert message is None
    assert capsys.readouterr().out == ""


def test_gh_timeout_fails_soft(monkeypatch):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-timeout')")
    conn.commit()

    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 10))

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-timeout", db_conn=conn)
    conn.close()

    assert message is None


def test_gh_binary_missing_fails_soft(monkeypatch):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-nogh')")
    conn.commit()

    def fake_run(cmd, **kwargs):
        raise FileNotFoundError("gh not found")

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-nogh", db_conn=conn)
    conn.close()

    assert message is None


def test_story_without_gh_issue_uses_story_id_only(monkeypatch):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-nogh-field')")
    conn.commit()

    captured_cmd = {}

    def fake_run(cmd, **kwargs):
        captured_cmd["cmd"] = cmd
        return _FakeCompleted(returncode=0, stdout=json.dumps([{"number": 7, "title": "x"}]))

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-nogh-field", db_conn=conn)
    conn.close()

    assert message is not None
    search_arg = captured_cmd["cmd"][captured_cmd["cmd"].index("--search") + 1]
    assert search_arg == "story-nogh-field"
    assert "gh:#" not in search_arg


def test_missing_story_returns_none_without_calling_gh(monkeypatch):
    conn = sl._get_db()

    def fake_run(cmd, **kwargs):
        raise AssertionError("gh should not be called for a missing story")

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-does-not-exist", db_conn=conn)
    conn.close()

    assert message is None


def test_no_story_id_returns_none_immediately(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise AssertionError("gh should not be called when no story_id is given")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert _check_story_already_merged_pr_warning(None) is None
    assert _check_story_already_merged_pr_warning("") is None


def test_bad_json_from_gh_fails_soft(monkeypatch):
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-badjson')")
    conn.commit()

    def fake_run(cmd, **kwargs):
        return _FakeCompleted(returncode=0, stdout="not json")

    monkeypatch.setattr(subprocess, "run", fake_run)

    message = _check_story_already_merged_pr_warning("story-badjson", db_conn=conn)
    conn.close()

    assert message is None
