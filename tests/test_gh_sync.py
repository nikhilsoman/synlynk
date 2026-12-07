def test_content_hash_is_stable_for_same_input():
    from synlynk.gh_sync import _content_hash

    a = _content_hash({"title": "v1.0.0", "status": "shipped", "due_on": "2026-01-01"})
    b = _content_hash({"title": "v1.0.0", "status": "shipped", "due_on": "2026-01-01"})
    assert a == b


def test_content_hash_differs_when_input_differs():
    from synlynk.gh_sync import _content_hash

    a = _content_hash({"title": "v1.0.0", "status": "shipped"})
    b = _content_hash({"title": "v1.0.0", "status": "planned"})
    assert a != b


def test_gh_api_json_parses_successful_response(monkeypatch):
    import subprocess

    from synlynk import gh_sync

    def fake_run_gh(args, **kwargs):
        assert args[0] == "api"
        return subprocess.CompletedProcess(args, 0, '[{"number": 1, "title": "v1.0.0"}]', "")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)
    result = gh_sync._gh_api_json(["repos/o/r/milestones", "--paginate"])
    assert result == [{"number": 1, "title": "v1.0.0"}]


def test_gh_api_json_raises_on_nonzero_exit(monkeypatch):
    import subprocess

    import pytest

    from synlynk import gh_sync

    def fake_run_gh(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, "", "refused")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)
    with pytest.raises(RuntimeError, match="refused"):
        gh_sync._gh_api_json(["repos/o/r/milestones"])


def test_gh_api_json_retries_on_secondary_rate_limit_then_succeeds(monkeypatch):
    import subprocess

    from synlynk import gh_sync

    calls = 0

    def fake_run_gh(args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return subprocess.CompletedProcess(
                args, 1, "", "You have exceeded a SECONDARY RATE LIMIT"
            )
        return subprocess.CompletedProcess(args, 0, '{"number": 1}', "")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)
    monkeypatch.setattr(gh_sync.time, "sleep", lambda seconds: None)

    result = gh_sync._gh_api_json(["repos/o/r/issues", "--method", "POST"])

    assert result == {"number": 1}
    assert calls == 2


def test_gh_api_json_raises_after_exhausting_rate_limit_retries(monkeypatch):
    import subprocess

    import pytest

    from synlynk import gh_sync

    calls = 0

    def fake_run_gh(args, **kwargs):
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(args, 1, "", "secondary rate limit")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)
    monkeypatch.setattr(gh_sync.time, "sleep", lambda seconds: None)

    with pytest.raises(RuntimeError, match="secondary rate limit"):
        gh_sync._gh_api_json(["repos/o/r/issues", "--method", "POST"])

    assert calls == 1 + len(gh_sync._RATE_LIMIT_BACKOFF_SECONDS)


def test_gh_api_json_does_not_retry_on_other_failures(monkeypatch):
    import subprocess

    import pytest

    from synlynk import gh_sync

    calls = 0
    sleeps = []

    def fake_run_gh(args, **kwargs):
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(args, 1, "", "HTTP 404: Not Found")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)
    monkeypatch.setattr(gh_sync.time, "sleep", sleeps.append)

    with pytest.raises(RuntimeError, match="HTTP 404"):
        gh_sync._gh_api_json(["repos/o/r/issues/404"])

    assert calls == 1
    assert sleeps == []


def test_gh_api_json_passes_role_through_environment(monkeypatch):
    import subprocess

    from synlynk import gh_sync

    received = {}

    def fake_run_gh(args, **kwargs):
        received.update(kwargs)
        return subprocess.CompletedProcess(args, 0, "{}", "")

    monkeypatch.setattr(gh_sync, "run_gh", fake_run_gh)

    gh_sync._gh_api_json(
        ["repos/o/r/milestones"],
        role="qa",
        env={"SYNLYNK_GH_ROLE": "pm", "KEEP_ME": "yes"},
    )

    assert received["env"]["SYNLYNK_GH_ROLE"] == "qa"
    assert received["env"]["KEEP_ME"] == "yes"


def test_find_milestone_by_title_returns_match(monkeypatch):
    from synlynk import gh_sync

    milestones = [
        {"number": 41, "node_id": "MI_old", "title": "v0.25.0", "state": "closed"},
        {"number": 47, "node_id": "MI_match", "title": "v0.26.0", "state": "open"},
    ]
    monkeypatch.setattr(gh_sync, "_gh_api_json", lambda args, **kwargs: milestones)

    result = gh_sync._find_milestone_by_title("o", "r", "v0.26.0", role="qa")

    assert result == milestones[1]


def test_find_milestone_by_title_returns_none_when_no_match(monkeypatch):
    from synlynk import gh_sync

    milestones = [
        {"number": 41, "node_id": "MI_old", "title": "v0.25.0", "state": "closed"},
        {"number": 48, "node_id": "MI_new", "title": "v0.27.0", "state": "open"},
    ]
    monkeypatch.setattr(gh_sync, "_gh_api_json", lambda args, **kwargs: milestones)

    assert gh_sync._find_milestone_by_title("o", "r", "v0.26.0") is None


def _sync_arc_create_args(tmp_path, monkeypatch, target_date):
    import sqlite3

    from synlynk import gh_sync

    tmp_path.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "CREATE TABLE roadmap_uid_aliases ("
        "old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL, "
        "reason TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE cost_entries (actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v1.0.0', 'First release', "
        "'planned', ?, NULL, 1, 'arc-u1')",
        (target_date,),
    )
    conn.commit()

    created = {}

    def fake_gh_api_json(args, **kwargs):
        if args[1:3] == ["--method", "GET"]:
            return []
        created["args"] = args
        return {"number": 99, "node_id": "MI_abc"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)
    gh_sync.sync_arc(conn, arc_uid="arc-u1", owner="o", repo="r")
    conn.close()
    return created["args"]


def test_sync_arc_includes_due_on_for_full_iso_date(tmp_path, monkeypatch):
    args = _sync_arc_create_args(tmp_path, monkeypatch, "2026-08-23")

    assert "-fdue_on=2026-08-23T00:00:00Z" in args


def test_sync_arc_omits_due_on_for_non_iso_date(tmp_path, monkeypatch):
    for index, target_date in enumerate(("June 2026", "Q4 2026", "2026-08")):
        args = _sync_arc_create_args(tmp_path / str(index), monkeypatch, target_date)

        assert not any(arg.startswith("-fdue_on=") for arg in args)


def test_sync_arc_omits_due_on_when_target_date_is_none(tmp_path, monkeypatch):
    args = _sync_arc_create_args(tmp_path, monkeypatch, None)

    assert not any(arg.startswith("-fdue_on=") for arg in args)


def test_sync_arc_does_not_crash_when_arc_version_group_arc_uid_diverged(tmp_path, monkeypatch):
    """gh:#5443/LIVE-34 item 3: when an arc_version group's goals carry >1 distinct
    arc_uid, the roadmap_arcs view's arc_uid column is NULL for that group (per the
    CASE expression in db_schema.py), but is_milestone_eligible stays 1 -- so any
    caller that queries roadmap_arcs and passes its arc_uid straight into sync_arc
    can pass None. sync_arc must skip cleanly instead of crashing with
    TypeError: cannot unpack non-iterable NoneType object.
    """
    import synlynk
    from synlynk import gh_sync

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, arc_uid, placement_status) "
        "VALUES ('g1', 'o1', 'c1', 'active', 'v3.0.0', 'arc-one', 'placed')"
    )
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, arc_uid, placement_status) "
        "VALUES ('g2', 'o2', 'c2', 'active', 'v3.0.0', 'arc-two', 'placed')"
    )
    conn.commit()

    # Sanity-check the setup actually produced divergence (arc_uid is NULL for
    # the 'v3.0.0' group), matching db_schema.py's CASE WHEN COUNT(DISTINCT
    # arc_uid)=1 THEN MIN(arc_uid) ELSE NULL END expression.
    row = conn.execute(
        "SELECT arc_uid, is_milestone_eligible FROM roadmap_arcs WHERE version='v3.0.0'"
    ).fetchone()
    assert row == (None, 1)

    # Should return cleanly (skip), not raise.
    gh_sync.sync_arc(conn, arc_uid=None, owner="o", repo="r", role="pm")

    conn.close()


def test_render_arc_description_includes_notes_then_agenda(tmp_path):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE cost_entries (actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v0.26.7', 'Jantt', 'planned', NULL, "
        "'Pitch paragraph.\\n\\n## Investigation\\nSkinny payloads first.', 1, 'arc-jantt')"
    )
    conn.execute(
        "INSERT INTO roadmap_phases (arc_version, phase_title, status) "
        "VALUES ('v0.26.7', 'Skinny view-scoped payloads (#2671)', 'planned')"
    )
    conn.commit()
    text = gh_sync._render_arc_description(conn, "arc-jantt")
    conn.close()
    assert text.startswith("Pitch paragraph.")
    assert "## Investigation" in text
    assert "- [ ] Skinny view-scoped payloads (#2671)" in text
    assert "**Cost rollup:**" in text


def test_sync_arc_creates_milestone_when_absent(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "CREATE TABLE roadmap_uid_aliases ("
        "old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL, "
        "reason TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cost_entries ("
        "actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v1.0.0', 'First release', 'planned', NULL, NULL, 1, 'arc-first')"
    )
    conn.commit()

    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["--method", "GET"]:
            return []
        return {"number": 99, "node_id": "MI_abc"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-first", owner="o", repo="r")

    mapped = conn.execute(
        "SELECT github_number FROM github_sync_map WHERE entity_type='roadmap_arc' AND entity_id='arc-first'"
    ).fetchone()
    assert mapped == (99,)
    create_calls = [c for c in calls if "--method" in c and "POST" in c]
    assert len(create_calls) == 1
    conn.close()


def test_sync_arc_adopts_existing_milestone_by_title_instead_of_posting(
    tmp_path, monkeypatch
):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.executescript(
        """
        CREATE TABLE roadmap_arcs (
            id INTEGER PRIMARY KEY, version TEXT, title TEXT, status TEXT,
            target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT
        );
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE github_sync_map (
            entity_type TEXT, entity_id TEXT, github_number INTEGER,
            github_node_id TEXT, content_hash TEXT, last_synced_at TEXT,
            PRIMARY KEY (entity_type, entity_id)
        );
        CREATE TABLE roadmap_uid_aliases (
            old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL,
            reason TEXT NOT NULL
        );
        CREATE TABLE roadmap_phases (
            id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT
        );
        CREATE TABLE cost_entries (
            actual_usd REAL, estimate_basis TEXT, epic_id INTEGER
        );
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        INSERT INTO roadmap_arcs
        VALUES (47, 'v0.26.0', 'Existing release', 'planned', NULL, NULL, 1, 'arc-47');
        """
    )
    conn.commit()
    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["--method", "GET"]:
            return [{"number": 26, "node_id": "MI_existing", "title": "v0.26.0"}]
        return {"number": 26, "node_id": "MI_existing", "title": "v0.26.0"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-47", owner="o", repo="r", role="qa")

    write_calls = [call for call in calls if "--method" in call and "GET" not in call]
    assert len(write_calls) == 1
    assert write_calls[0][:3] == ["repos/o/r/milestones/26", "--method", "PATCH"]
    assert not any("POST" in call for call in calls)
    mapped = conn.execute(
        "SELECT github_number, github_node_id FROM github_sync_map "
        "WHERE entity_type='roadmap_arc' AND entity_id='arc-47'"
    ).fetchone()
    assert mapped == (26, "MI_existing")
    conn.close()


def test_sync_arc_recovers_from_stale_mapping_without_retargeting_milestone(
    tmp_path, monkeypatch
):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.executescript(
        """
        CREATE TABLE roadmap_arcs (
            id INTEGER PRIMARY KEY, version TEXT, title TEXT, status TEXT,
            target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT
        );
        CREATE TABLE github_sync_map (
            entity_type TEXT, entity_id TEXT, github_number INTEGER,
            github_node_id TEXT, content_hash TEXT, last_synced_at TEXT,
            PRIMARY KEY (entity_type, entity_id)
        );
        CREATE TABLE roadmap_uid_aliases (
            old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL,
            reason TEXT NOT NULL
        );
        CREATE TABLE roadmap_phases (
            id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT
        );
        CREATE TABLE cost_entries (actual_usd REAL, estimate_basis TEXT, epic_id INTEGER);
        CREATE VIEW cost_entries_effective AS SELECT * FROM cost_entries;
        INSERT INTO roadmap_arcs VALUES
            (1, 'v0.26.10', 'Release', 'planned', NULL, NULL, 1, 'arc-2610');
        INSERT INTO github_sync_map
            (entity_type, entity_id, github_number, content_hash)
            VALUES ('roadmap_arc', 'arc-2610', 21, 'stale-hash');
        """
    )
    conn.commit()

    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[0].endswith("/milestones/21"):
            return {"number": 21, "node_id": "MI_wrong", "title": "0.39.2"}
        if args[0].endswith("/milestones") and "POST" not in args:
            return []
        return {"number": 30, "node_id": "MI_new"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-2610", owner="o", repo="r")

    assert not any(
        args[0].endswith("/milestones/21") and "PATCH" in args for args in calls
    )
    assert any(
        args[0].endswith("/milestones") and "POST" in args for args in calls
    )
    assert conn.execute(
        "SELECT github_number FROM github_sync_map "
        "WHERE entity_type='roadmap_arc' AND entity_id='arc-2610'"
    ).fetchone() == (30,)
    conn.close()


def test_sync_arc_still_posts_when_no_existing_milestone_matches(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.executescript(
        """
        CREATE TABLE roadmap_arcs (
            id INTEGER PRIMARY KEY, version TEXT, title TEXT, status TEXT,
            target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT
        );
        CREATE TABLE github_sync_map (
            entity_type TEXT, entity_id TEXT, github_number INTEGER,
            github_node_id TEXT, content_hash TEXT, last_synced_at TEXT,
            PRIMARY KEY (entity_type, entity_id)
        );
        CREATE TABLE roadmap_uid_aliases (
            old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL,
            reason TEXT NOT NULL
        );
        CREATE TABLE roadmap_phases (
            id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT
        );
        CREATE TABLE cost_entries (
            actual_usd REAL, estimate_basis TEXT, epic_id INTEGER
        );
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        INSERT INTO roadmap_arcs
        VALUES (47, 'v0.26.0', 'New release', 'planned', NULL, NULL, 1, 'arc-47');
        """
    )
    conn.commit()
    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["--method", "GET"]:
            return [{"number": 25, "node_id": "MI_other", "title": "v0.25.0"}]
        return {"number": 99, "node_id": "MI_new", "title": "v0.26.0"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-47", owner="o", repo="r")

    post_calls = [call for call in calls if "POST" in call]
    assert len(post_calls) == 1
    assert post_calls[0][0] == "repos/o/r/milestones"
    assert not any("PATCH" in call for call in calls)
    mapped = conn.execute(
        "SELECT github_number FROM github_sync_map "
        "WHERE entity_type='roadmap_arc' AND entity_id='arc-47'"
    ).fetchone()
    assert mapped == (99,)
    conn.close()


def test_sync_arc_skips_patch_when_content_hash_unchanged(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "CREATE TABLE roadmap_uid_aliases ("
        "old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL, "
        "reason TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cost_entries ("
        "actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v1.0.0', 'First release', 'planned', NULL, NULL, 1, 'arc-u1')"
    )
    fields = gh_sync._arc_sync_fields(conn, arc_uid="arc-u1")
    existing_hash = gh_sync._content_hash(fields)
    conn.execute(
        "INSERT INTO github_sync_map VALUES ('roadmap_arc', 'arc-u1', 99, 'MI_abc', ?, datetime('now'))",
        (existing_hash,),
    )
    conn.commit()

    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        return []

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-u1", owner="o", repo="r")

    assert calls == []  # no API calls at all -- nothing changed
    conn.close()


def _mapped_arc_connection(tmp_path):
    import sqlite3

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "CREATE TABLE roadmap_uid_aliases ("
        "old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL, "
        "reason TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE cost_entries (actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES "
        "(1, 'v1.0.0', 'First release', 'planned', NULL, 'Updated notes', 1, 'arc-u1')"
    )
    conn.execute(
        "INSERT INTO github_sync_map VALUES "
        "('roadmap_arc', 'arc-u1', 99, 'MI_abc', 'stale-hash', datetime('now'))"
    )
    conn.commit()
    return conn


def test_sync_arc_warns_and_recovers_when_mapped_title_has_drifted(
    tmp_path, monkeypatch, capsys
):
    from synlynk import gh_sync

    conn = _mapped_arc_connection(tmp_path)
    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[0].endswith("/milestones/99"):
            return {"number": 99, "node_id": "MI_wrong", "title": "v0.9.0"}
        if args[0].endswith("/milestones") and "POST" not in args:
            return []
        return {"number": 100, "node_id": "MI_new"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-u1", owner="o", repo="r")

    assert len(calls) == 3
    assert not any("PATCH" in call for call in calls)
    assert any(args[0].endswith("/milestones") and "POST" in args for args in calls)
    warning = capsys.readouterr().err
    assert "arc-u1" in warning
    assert "v1.0.0" in warning
    assert "v0.9.0" in warning
    conn.close()


def test_sync_arc_patches_when_mapped_live_title_matches(tmp_path, monkeypatch):
    from synlynk import gh_sync

    conn = _mapped_arc_connection(tmp_path)
    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["--method", "GET"]:
            return {"number": 99, "node_id": "MI_abc", "title": "v1.0.0"}
        return {"number": 99, "node_id": "MI_abc", "title": "v1.0.0"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_arc(conn, arc_uid="arc-u1", owner="o", repo="r")

    assert len(calls) == 2
    assert calls[0][1:3] == ["--method", "GET"]
    assert calls[1][1:3] == ["--method", "PATCH"]
    conn.close()


def test_sync_arc_noop_when_not_milestone_eligible(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "CREATE TABLE roadmap_uid_aliases ("
        "old_uid TEXT PRIMARY KEY, new_uid TEXT NOT NULL, uid_kind TEXT NOT NULL, "
        "reason TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cost_entries ("
        "actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (2, 'Future Expansions', NULL, 'planned', NULL, NULL, 0, 'arc-future')"
    )
    conn.commit()

    calls = []
    monkeypatch.setattr(gh_sync, "_gh_api_json", lambda args, **kw: calls.append(args))

    gh_sync.sync_arc(conn, arc_uid="arc-future", owner="o", repo="r")

    assert calls == []
    conn.close()


def test_sync_story_creates_issue_with_footer(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, "
        "gh_issue TEXT, summary TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "INSERT INTO stories VALUES ('story-abc', 'Core cluster', 'open', NULL, 'Core cluster')"
    )
    conn.commit()

    created = {}

    def fake_gh_api_json(args, **kwargs):
        if "--method" in args and "POST" in args:
            created["args"] = args
            return {"number": 7, "node_id": "I_xyz"}
        return []

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_story(conn, story_id="story-abc", owner="o", repo="r", milestone_number=None)

    body_arg = next(a for a in created["args"] if a.startswith("-fbody="))
    assert "<!-- synlynk:story_id=story-abc -->" in body_arg
    mapped = conn.execute(
        "SELECT github_number FROM github_sync_map "
        "WHERE entity_type='story' AND entity_id='story-abc'"
    ).fetchone()
    assert mapped == (7,)
    conn.close()


def test_story_sync_fields_preserves_short_title_and_full_body(tmp_path):
    import sqlite3

    from synlynk.gh_sync import _story_sync_fields

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, summary TEXT)"
    )
    conn.execute(
        "INSERT INTO stories VALUES ('story-short', 'Short title', 'open', 'Short title')"
    )

    fields = _story_sync_fields(conn, "story-short")

    assert fields["title"] == "Short title"
    assert fields["body"] == "Short title\n\n<!-- synlynk:story_id=story-short -->"
    conn.close()


def test_story_sync_fields_uses_only_stripped_first_line_for_issue_title(tmp_path):
    import sqlite3

    from synlynk.gh_sync import _story_sync_fields

    raw_title = "  First line  \nSecond line\n\nFourth line"
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, summary TEXT)"
    )
    conn.execute(
        "INSERT INTO stories VALUES ('story-multiline', ?, 'open', 'First line')",
        (raw_title,),
    )

    fields = _story_sync_fields(conn, "story-multiline")

    assert fields["title"] == "First line"
    assert fields["body"] == (
        f"{raw_title}\n\n<!-- synlynk:story_id=story-multiline -->"
    )
    conn.close()


def test_story_sync_fields_uses_summary_and_keeps_the_prompt_in_the_body(tmp_path):
    import sqlite3

    from synlynk.gh_sync import _story_sync_fields

    raw_title = "Implement Task 9. " + ("x" * 200)
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, summary TEXT)"
    )
    conn.execute(
        "INSERT INTO stories VALUES ('story-long', ?, 'done', 'Task 9: rollback dry run')",
        (raw_title,),
    )

    fields = _story_sync_fields(conn, "story-long")

    assert fields["title"] == "Task 9: rollback dry run"
    assert "..." not in fields["title"]
    assert fields["state"] == "closed"
    assert fields["body"] == f"{raw_title}\n\n<!-- synlynk:story_id=story-long -->"
    conn.close()


def test_story_sync_fields_refuses_a_missing_summary(tmp_path):
    import sqlite3

    import pytest

    from synlynk.gh_sync import _story_sync_fields

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, summary TEXT)"
    )
    conn.execute("INSERT INTO stories VALUES ('story-nosum', 'A long prompt', 'open', '')")

    with pytest.raises(ValueError, match="no summary"):
        _story_sync_fields(conn, "story-nosum")
    conn.close()


def test_sync_story_closes_a_done_story_with_a_follow_up_patch(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, "
        "gh_issue TEXT, summary TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "INSERT INTO stories VALUES ('story-done', 'full prompt', 'done', NULL, 'Ship the gate')"
    )
    calls = []

    def fake_gh_api_json(args, **kwargs):
        calls.append(args)
        if "POST" in args:
            return {"number": 9, "node_id": "I_9"}
        return {"node_id": "I_9"}

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)
    gh_sync.sync_story(conn, story_id="story-done", owner="o", repo="r", milestone_number=None)

    create = calls[0]
    assert not any(part.startswith("-fstate=") for part in create)
    assert any(part == "-fstate=closed" for part in calls[1])
    conn.close()


def _decision_sync_fields_for_topic(tmp_path, topic):
    import sqlite3

    from synlynk.gh_sync import _decision_sync_fields

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, topic TEXT, status TEXT, "
        "synthesis TEXT, decision_text TEXT)"
    )
    conn.execute(
        "INSERT INTO decisions VALUES ('dec-title', ?, 'decided', 'Because', 'Do it')",
        (topic,),
    )
    fields = _decision_sync_fields(conn, "dec-title")
    conn.close()
    return fields


def test_decision_issue_title_short_single_line_topic_unchanged(tmp_path):
    fields = _decision_sync_fields_for_topic(tmp_path, "Should we do it?")

    assert fields["title"] == "Should we do it?"
    assert "**Topic:**" not in fields["body"]


def test_decision_issue_title_multiline_topic_uses_first_line(tmp_path):
    topic = "  Should we do it?  \nThe second paragraph explains why."

    fields = _decision_sync_fields_for_topic(tmp_path, topic)

    assert fields["title"] == "Should we do it?"
    assert f"**Topic:** {topic}" in fields["body"]


def test_decision_issue_title_long_single_line_topic_truncated(tmp_path):
    from synlynk.gh_sync import _TITLE_MAX_LEN

    topic = "x" * (_TITLE_MAX_LEN + 20)

    fields = _decision_sync_fields_for_topic(tmp_path, topic)

    assert fields["title"].endswith("…")
    assert len(fields["title"]) <= _TITLE_MAX_LEN
    assert f"**Topic:** {topic}" in fields["body"]


def test_decision_issue_title_empty_topic_falls_back(tmp_path):
    fields = _decision_sync_fields_for_topic(tmp_path, "   \n  ")

    assert fields["title"] == "(untitled decision)"


def test_sync_decision_creates_issue_with_decision_label(tmp_path, monkeypatch):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, topic TEXT, status TEXT, "
        "synthesis TEXT, decision_text TEXT)"
    )
    conn.execute(
        "CREATE TABLE github_sync_map (entity_type TEXT, entity_id TEXT, github_number INTEGER, "
        "github_node_id TEXT, content_hash TEXT, last_synced_at TEXT, "
        "PRIMARY KEY (entity_type, entity_id))"
    )
    conn.execute(
        "INSERT INTO decisions VALUES ('dec-1', 'Should we X?', 'decided', 'yes because', 'Do X')"
    )
    conn.commit()

    created = {}

    def fake_gh_api_json(args, **kwargs):
        if "--method" in args and "POST" in args:
            created["args"] = args
            return {"number": 12, "node_id": "I_dec"}
        return []

    monkeypatch.setattr(gh_sync, "_gh_api_json", fake_gh_api_json)

    gh_sync.sync_decision(conn, decision_id="dec-1", owner="o", repo="r")

    assert "-flabels[]=decision" in created["args"]
    mapped = conn.execute(
        "SELECT github_number FROM github_sync_map "
        "WHERE entity_type='decision' AND entity_id='dec-1'"
    ).fetchone()
    assert mapped == (12,)
    conn.close()


def test_arc_sync_fields_milestone_title_uses_release_anchor(tmp_path):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, "
        "arc_uid TEXT, release_anchor TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cost_entries ("
        "actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'arc-2', 'Second arc', 'planned', NULL, NULL, 1, "
        "'arc-u2', '0.41.0')"
    )
    conn.commit()
    try:
        fields = gh_sync._arc_sync_fields(conn, arc_uid="arc-u2")
        # Post-relabel the milestone title must carry the semver release target,
        # not the sequential arc-N display label.
        assert fields["title"] == "0.41.0"
    finally:
        conn.close()


def test_arc_sync_fields_milestone_title_falls_back_to_version(tmp_path):
    import sqlite3

    from synlynk import gh_sync

    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT, is_milestone_eligible BOOLEAN, arc_uid TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS roadmap_phases ("
        "id INTEGER PRIMARY KEY, arc_version TEXT, phase_title TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cost_entries ("
        "actual_usd REAL, estimate_basis TEXT, epic_id INTEGER)"
    )
    conn.execute("CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries")
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v1.0.0', 'First release', 'planned', NULL, NULL, 1, 'arc-u1')"
    )
    conn.commit()
    try:
        fields = gh_sync._arc_sync_fields(conn, arc_uid="arc-u1")
        assert fields["title"] == "v1.0.0"
    finally:
        conn.close()
