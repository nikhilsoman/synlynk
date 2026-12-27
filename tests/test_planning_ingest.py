from synlynk.planning.ingest import parse_role_directive

def test_parses_authorized_directive():
    d = parse_role_directive('@qa please review', author='owner', owner='owner')
    assert (d.role, d.instruction, d.authorized) == ('qa', 'please review', True)

def test_ignores_unknown_and_fenced_directives():
    assert parse_role_directive('@nobody hi', author='a', owner='a') is None
    assert parse_role_directive('```\n@qa hi\n```', author='a', owner='a') is None


def test_all_supported_roles_and_app_handle():
    for role in ("tpm", "architect", "dev", "qa", "pm", "designer", "marketing"):
        directive = parse_role_directive(f"@synlynk-synlynk-{role} go", author="guest", owner="owner")
        assert (directive.role, directive.instruction, directive.authorized) == (role, "go", False)


def test_fenced_directives_do_not_hide_real_directive():
    body = "~~~~markdown\n@dev ignore\n~~~~\n@qa review"
    assert parse_role_directive(body, author="owner", owner="owner").role == "qa"


def test_observe_records_event_without_creating_jobs():
    import sqlite3
    from synlynk.tpm_sweep import process_comments

    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE events(event_type TEXT, payload_json TEXT,
                            created_at TEXT NOT NULL, emitted_by TEXT NOT NULL);
        CREATE TABLE jobs(id INTEGER);
    """)
    process_comments(conn, [{"body": "@qa review", "author": "owner", "issue": 1, "id": 2}], owner="owner")
    assert conn.execute("SELECT event_type FROM events").fetchall() == [("role_directive_observed",)]
    assert conn.execute("SELECT * FROM jobs").fetchall() == []
