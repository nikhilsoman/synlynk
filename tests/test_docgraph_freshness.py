"""Docgraph freshness: commit distance and age against a configurable threshold."""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from synlynk.docgraph import (
    DEFAULT_DOCGRAPH_MAX_AGE_DAYS,
    DEFAULT_DOCGRAPH_MAX_COMMITS,
    assess_docgraph_freshness,
    build_docgraph,
    docgraph_thresholds,
    refresh_docgraph_if_stale,
)
from synlynk.doctor import HEALTH_CHECKS, _hc_docgraph_freshness


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.email", "dev@example.invalid")
    _git(repo, "config", "user.name", "Dev")


def _commit_empty(repo: Path, message: str) -> str:
    _git(repo, "commit", "--allow-empty", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _write_graph(repo: Path, *, commit: str, built_at: str) -> None:
    path = repo / ".synlynk" / "docgraph.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema_version": "1.0",
        "built_at": built_at,
        "built_at_commit": commit,
        "nodes": {},
        "edges": [],
    }), encoding="utf-8")


def _write_config(repo: Path, **values) -> None:
    path = repo / ".synlynk" / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values), encoding="utf-8")


def test_docgraph_check_is_registered():
    assert _hc_docgraph_freshness in HEALTH_CHECKS


def test_missing_sidecar_warns(tmp_path):
    _init_repo(tmp_path)
    report = assess_docgraph_freshness(str(tmp_path))
    assert report["status"] == "warn"
    assert "missing" in report["detail"]


def test_current_head_is_fresh(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_empty(tmp_path, "one")
    _write_graph(
        tmp_path,
        commit=sha,
        built_at=datetime.now(timezone.utc).isoformat(),
    )
    report = assess_docgraph_freshness(str(tmp_path))
    assert report["status"] == "ok"
    assert report["commit_distance"] == 0


def test_commit_threshold_from_config_warns(tmp_path):
    _init_repo(tmp_path)
    first = _commit_empty(tmp_path, "one")
    _commit_empty(tmp_path, "two")
    _write_graph(
        tmp_path,
        commit=first,
        built_at=datetime.now(timezone.utc).isoformat(),
    )
    _write_config(tmp_path, docgraph_max_commits=0, docgraph_max_age_days=365)
    report = assess_docgraph_freshness(str(tmp_path))
    assert report["status"] == "warn"
    assert report["commit_distance"] == 1
    check = _hc_docgraph_freshness(str(tmp_path))
    assert check.status == "warn"
    assert check.name == "docgraph freshness"


def test_age_threshold_warns_when_head_unchanged(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_empty(tmp_path, "one")
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    _write_graph(tmp_path, commit=sha, built_at=old)
    _write_config(tmp_path, docgraph_max_commits=50, docgraph_max_age_days=7)
    report = assess_docgraph_freshness(str(tmp_path))
    assert report["status"] == "warn"
    assert report["age_days"] >= 29


def test_refresh_rebuilds_stale_sidecar_and_flags(tmp_path, monkeypatch):
    _init_repo(tmp_path)
    first = _commit_empty(tmp_path, "one")
    _commit_empty(tmp_path, "two")
    _write_graph(
        tmp_path,
        commit=first,
        built_at=datetime.now(timezone.utc).isoformat(),
    )
    _write_config(tmp_path, docgraph_max_commits=0, docgraph_max_age_days=365)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")

    note = refresh_docgraph_if_stale(str(tmp_path))
    assert "refreshed" in note
    rebuilt = json.loads((tmp_path / ".synlynk" / "docgraph.json").read_text())
    assert rebuilt["built_at_commit"] == _git(tmp_path, "rev-parse", "HEAD")
    assert assess_docgraph_freshness(str(tmp_path))["status"] == "ok"


def test_nonfinite_config_thresholds_fall_back_to_defaults(tmp_path):
    path = tmp_path / ".synlynk" / "config.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        '{"docgraph_max_commits": 1e999, "docgraph_max_age_days": 1e999}\n',
        encoding="utf-8",
    )
    age, commits = docgraph_thresholds(str(tmp_path))
    assert age == DEFAULT_DOCGRAPH_MAX_AGE_DAYS
    assert commits == DEFAULT_DOCGRAPH_MAX_COMMITS


@pytest.mark.parametrize(
    "field,raw_value",
    [
        ("docgraph_max_age_days", "1e999"),
        ("docgraph_max_commits", "1e999"),
        ("docgraph_max_age_days", "1" + "0" * 400),
        ("docgraph_max_commits", "1" + "0" * 400),
    ],
    ids=["age-1e999", "commits-1e999", "age-10e400", "commits-10e400"],
)
def test_oversized_and_nonfinite_thresholds_fall_back_in_non_git_freshness(
    tmp_path, field, raw_value
):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "note.md").write_text("# Note\n", encoding="utf-8")
    build_docgraph(str(tmp_path))

    config = tmp_path / ".synlynk" / "config.json"
    config.write_text(f'{{"{field}": {raw_value}}}\n', encoding="utf-8")

    age, commits = docgraph_thresholds(str(tmp_path))
    assert age == DEFAULT_DOCGRAPH_MAX_AGE_DAYS
    assert commits == DEFAULT_DOCGRAPH_MAX_COMMITS

    report = assess_docgraph_freshness(str(tmp_path))
    assert report["status"] == "ok"
    assert report["stale"] is False
    assert report["commit_distance"] is None
    assert report["max_age_days"] == DEFAULT_DOCGRAPH_MAX_AGE_DAYS
    assert report["max_commits"] == DEFAULT_DOCGRAPH_MAX_COMMITS


def test_fresh_non_git_sidecar_stays_fresh_across_two_checks(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "note.md").write_text("# Note\n", encoding="utf-8")
    build_docgraph(str(tmp_path))
    sidecar = tmp_path / ".synlynk" / "docgraph.json"
    before = sidecar.read_text(encoding="utf-8")

    first = assess_docgraph_freshness(str(tmp_path))
    second = assess_docgraph_freshness(str(tmp_path))
    assert first["status"] == "ok"
    assert first["stale"] is False
    assert first["commit_distance"] is None
    assert second["status"] == "ok"
    assert second["stale"] is False

    assert refresh_docgraph_if_stale(str(tmp_path)) == ""
    assert refresh_docgraph_if_stale(str(tmp_path)) == ""
    assert sidecar.read_text(encoding="utf-8") == before


def test_context_generation_records_the_flag(tmp_path, monkeypatch):
    import synlynk
    from synlynk.context import generate_context

    _init_repo(tmp_path)
    first = _commit_empty(tmp_path, "one")
    _commit_empty(tmp_path, "two")
    docs = tmp_path / "project-docs"
    docs.mkdir()
    (docs / "todo.md").write_text("- [ ] open\n", encoding="utf-8")
    (docs / ".synlynk_config.json").write_text(
        json.dumps({"mode": "single"}), encoding="utf-8"
    )
    _write_graph(
        tmp_path,
        commit=first,
        built_at=datetime.now(timezone.utc).isoformat(),
    )
    _write_config(tmp_path, docgraph_max_commits=0, docgraph_max_age_days=365)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk, "_is_migrated", lambda: False)

    text = generate_context()
    assert "docgraph refreshed" in text
    assert os.path.exists(tmp_path / ".synlynk" / "context.md")
