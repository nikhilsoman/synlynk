import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from synlynk import report_bundle as rb


def test_home_dir_becomes_tilde(monkeypatch):
    monkeypatch.setenv("HOME", "/Users/alice")
    assert rb.normalize_path("/Users/alice/dev/x") == "~/dev/x"


def test_salted_hash_differs_across_installs_and_is_stable(tmp_path):
    a = rb.salted_hash("alice", salt_path=tmp_path / "a")
    b = rb.salted_hash("alice", salt_path=tmp_path / "b")
    assert a != b
    assert a == rb.salted_hash("alice", salt_path=tmp_path / "a")
    assert "alice" not in a


def test_remote_strips_credentials():
    assert rb.normalize_remote("https://tok:x@github.com/o/r.git") == "github.com/o/r"
    assert rb.normalize_remote("git@github.com:o/r.git") == "github.com/o/r"


def test_remote_withholds_local_paths_queries_and_ambiguous_values():
    assert rb.normalize_remote("file:///Users/alice/private/repo") == "none"
    assert (
        rb.normalize_remote("https://tok@github.com/o/r.git?access_token=secret#x")
        == "github.com/o/r"
    )
    assert rb.normalize_remote("/Users/alice/private/repo") == "none"
    assert rb.normalize_remote("C:/Users/alice/private/repo") == "none"
    assert rb.normalize_remote("host:/home/alice/private/repo") == "none"
    assert rb.normalize_remote("https://[malformed/repo") == "none"


def test_fingerprint_ignores_variable_parts():
    f1 = rb.fingerprint(
        ["doctor.cfg"], "init", 1, "error at /tmp/a1b2c3d4e5f6/x line 42"
    )
    f2 = rb.fingerprint(
        ["doctor.cfg"], "init", 1, "error at /tmp/ffeeddccbbaa/x line 99"
    )
    assert f1 == f2 and len(f1) == 12


def test_fingerprint_sorts_check_ids():
    assert rb.fingerprint(["b", "a"], "x", 1, "e") == rb.fingerprint(
        ["a", "b"], "x", 1, "e"
    )


def test_collect_emits_only_allowlisted_fields(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-CANARY1234567890abcdef")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://tok:pw@gw.example.com")
    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")
    assert set(bundle) <= set(rb.ALLOWED_FIELDS)
    assert bundle["env_set"]["ANTHROPIC_API_KEY"] is True
    body = rb.render_body(bundle, description="")
    assert "CANARY" not in body and "gw.example.com" not in body


def test_env_set_uses_name_membership_even_for_empty_value(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")

    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")

    assert bundle["env_set"]["ANTHROPIC_API_KEY"] is True


def test_harness_collection_uses_configured_cli(monkeypatch):
    looked_up = []

    def which(executable):
        looked_up.append(executable)
        return f"/bin/{executable}"

    monkeypatch.setattr(rb.shutil, "which", which)
    rows = rb._collect_harnesses()

    assert "aider" in looked_up
    assert "synlynk" in looked_up
    assert all(row["version"] == "unavailable" for row in rows)


def test_collector_failure_yields_unavailable(monkeypatch, tmp_path):
    def fail_doctor():
        raise RuntimeError("x")

    monkeypatch.setattr(rb, "_collect_doctor", fail_doctor)
    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")
    assert bundle["doctor"] == "unavailable"


def test_salt_write_failure_withholds_identity(monkeypatch, tmp_path):
    def fail_salt(path):
        raise PermissionError("read-only home")

    monkeypatch.setattr(rb, "_salt", fail_salt)

    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")

    assert bundle["identity"] == "unavailable"


def test_concurrent_salt_creation_is_stable_and_owner_only(tmp_path):
    salt_path = tmp_path / "install" / "report_salt"
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes = list(pool.map(lambda _: rb.salted_hash("alice", salt_path), range(20)))

    assert len(set(hashes)) == 1
    assert len(salt_path.read_bytes()) == 16
    assert salt_path.stat().st_mode & 0o777 == 0o600


def test_render_contains_fingerprint_line_and_description(tmp_path):
    body = rb.render_body(
        rb.collect_bundle(salt_path=tmp_path / "s"), description="init fails"
    )
    assert any(line.startswith("fingerprint: ") for line in body.splitlines())
    assert "init fails" in body


def test_joint_leak_is_flagged_by_whole_body_scan():
    from synlynk.report_scan import find_secrets

    body = "remote: github.com/acme/private-repo\npassword=hunter2hunter2"
    assert find_secrets(body)


def test_schema_collectors_return_versions_only(monkeypatch, tmp_path):
    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "workspace.json").write_text(
        json.dumps({"schema_version": 7, "secret": "do-not-collect"})
    )
    (synlynk_dir / "billing.json").write_text(json.dumps({"schema_version": 3}))
    (synlynk_dir / "policy.json").write_text(
        json.dumps({"schema_version": 5, "token": "do-not-collect"})
    )

    assert rb._collect_config_schema(tmp_path) == {"billing": 3, "workspace": 7}
    assert rb._collect_policy_schema(tmp_path) == 5


def test_db_shape_contains_counts_but_no_row_content(tmp_path):
    db_path = tmp_path / "state.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA user_version = 9")
        conn.execute("CREATE TABLE stories (id INTEGER, title TEXT)")
        conn.executemany(
            "INSERT INTO stories VALUES (?, ?)",
            [(1, "secret first title"), (2, "secret second title")],
        )

    shape = rb._collect_db_shape(db_path)

    assert shape == {"user_version": 9, "table_count": 1, "row_count": 2}
    assert "secret" not in repr(shape)


def test_db_shape_handles_uri_delimiters_in_filename(tmp_path):
    db_path = tmp_path / "state?#.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE stories (id INTEGER)")
        conn.execute("INSERT INTO stories VALUES (1)")

    assert rb._collect_db_shape(db_path)["row_count"] == 1


def test_db_shape_resolves_product_store_without_state_db_env(monkeypatch, tmp_path):
    db_path = tmp_path / "product" / "state.db"
    db_path.parent.mkdir()
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE stories (id INTEGER)")
        conn.executemany("INSERT INTO stories VALUES (?)", [(1,), (2,)])

    monkeypatch.delenv("SYNLYNK_STATE_DB_PATH", raising=False)
    monkeypatch.setattr(
        "synlynk.product_store.identity_slug_from_config", lambda root: "demo"
    )
    monkeypatch.setattr("synlynk.product_store.state_db_path", lambda slug: db_path)
    monkeypatch.setattr(
        "synlynk.state_registry.canonical_path", lambda slug, default: default
    )

    assert rb._collect_db_shape()["row_count"] == 2


def test_db_shape_uses_registered_canonical_ledger(monkeypatch, tmp_path):
    fallback = tmp_path / "fallback.db"
    canonical = tmp_path / "canonical.db"
    for path, count in ((fallback, 1), (canonical, 3)):
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE stories (id INTEGER)")
            conn.executemany(
                "INSERT INTO stories VALUES (?)", [(index,) for index in range(count)]
            )

    monkeypatch.delenv("SYNLYNK_STATE_DB_PATH", raising=False)
    monkeypatch.setattr(
        "synlynk.product_store.identity_slug_from_config", lambda root: "demo"
    )
    monkeypatch.setattr("synlynk.product_store.state_db_path", lambda slug: fallback)
    monkeypatch.setattr(
        "synlynk.state_registry.canonical_path",
        lambda slug, default: canonical,
    )

    assert rb._collect_db_shape()["row_count"] == 3


def test_state_db_resolver_uses_project_root_from_nested_directory(
    monkeypatch, tmp_path
):
    project = tmp_path / "project"
    nested = project / "docs" / "pm"
    nested.mkdir(parents=True)
    (project / ".synlynk").mkdir()
    (project / ".synlynk" / "config.json").write_text(
        json.dumps({"schema_version": 1, "identity_slug": "synlynk"})
    )
    expected = tmp_path / "synlynk-state.db"
    seen = []
    monkeypatch.chdir(nested)
    monkeypatch.delenv("SYNLYNK_STATE_DB_PATH", raising=False)
    monkeypatch.setattr("synlynk._project_root", lambda: str(project))
    monkeypatch.setattr(
        "synlynk.product_store.state_db_path",
        lambda slug: seen.append(slug) or expected,
    )
    monkeypatch.setattr(
        "synlynk.state_registry.canonical_path", lambda slug, default: default
    )

    assert rb._state_db_path_read_only() == expected
    assert seen == ["synlynk"]


def test_no_fake_secret_appears_in_rendered_body(monkeypatch, tmp_path):
    fakes = {
        "ANTHROPIC_API_KEY": "sk-FAKEKEY0123456789abcdef",
        "ANTHROPIC_AUTH_TOKEN": "tok-FAKEAUTH0123456789",
        "USER": "zebulon-secret-user",
        "HOME": str(tmp_path / "zebulon-home"),
    }
    for key, value in fakes.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(rb.platform, "node", lambda: "secret-hostname.internal")
    body = rb.render_body(
        rb.collect_bundle(salt_path=tmp_path / "salt"), description=""
    )
    for needle in [*fakes.values(), "secret-hostname", "zebulon"]:
        assert needle not in body


def test_collect_bundle_does_not_initialize_bare_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    rb.collect_bundle(salt_path=tmp_path / "outside-local-synlynk-salt")

    assert not (tmp_path / ".synlynk").exists()


def test_doctor_collection_does_not_run_mutating_or_network_checks(monkeypatch):
    import synlynk.doctor as doctor

    forbidden = {"_hc_model_registry", "_hc_identity_roles", "_hc_version_current"}
    called = []

    def fake_check(name):
        def check():
            called.append(name)
            raise AssertionError(name)

        check.__name__ = name
        return check

    monkeypatch.setattr(
        doctor,
        "HEALTH_CHECKS",
        [fake_check(name) for name in sorted(forbidden)],
    )

    rows = rb._collect_doctor()

    assert called == []
    assert all(row["status"] == "unavailable" for row in rows)


def test_collect_bundle_uninitialized_dir_and_empty_db(tmp_path, monkeypatch):
    bare = tmp_path / "bare"
    bare.mkdir()
    empty_db = tmp_path / "empty.db"
    empty_db.write_bytes(b"")
    monkeypatch.chdir(bare)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(empty_db))

    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")

    assert not (bare / ".synlynk").exists()
    assert bundle["schema"] == rb.BUNDLE_SCHEMA_VERSION
    assert set(bundle) == set(rb.ALLOWED_FIELDS)
    assert bundle["db_shape"] == "unavailable"
    assert bundle["config_schema"] == "unavailable"
    assert bundle["policy_schema"] == "unavailable"


def test_render_body_normalizes_embedded_home_paths_and_redacts_secrets(
    monkeypatch, tmp_path
):
    from synlynk.report_scan import find_secrets

    monkeypatch.setenv("HOME", "/Users/alice")
    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")
    secret = "github_pat_" + "A" * 40

    body = rb.render_body(
        bundle,
        description=(
            f"failed at /Users/alice/dev/app and /home/bob/proj "
            f"with {secret} and password=hunter2hunter2"
        ),
    )

    assert "/Users/alice" not in body
    assert "/home/bob" not in body
    assert secret not in body
    assert "hunter2hunter2" not in body
    assert "~/dev/app" in body
    assert "~/proj" in body
    assert "[redacted]" in body
    assert find_secrets(body) == []


def test_sanitize_report_text_redacts_hosts_emails_and_file_urls(monkeypatch, tmp_path):
    from synlynk.report_scan import find_secrets

    monkeypatch.setenv("HOME", "/Users/alice")
    raw = (
        "ssh: connect to host devbox.example.test: Permission denied for "
        "alice@example.test; file:///home/other/private.txt"
    )

    normalized = rb.normalize_path(raw)
    assert "/home/other" not in normalized

    sanitized = rb.sanitize_report_text(raw)
    for leaked in (
        "devbox.example.test",
        "alice@example.test",
        "alice",
        "example.test",
        "file://",
        "/home/other",
        "private.txt",
    ):
        assert leaked not in sanitized
    assert "[redacted]" in sanitized

    # Preserve non-hostname English words following "host"
    assert (
        rb.sanitize_report_text("Host key verification failed.")
        == "Host key verification failed."
    )
    assert (
        rb.sanitize_report_text("host='internal-01.corp' host=db02.corp")
        == "host='[redacted]' host=[redacted]"
    )

    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")
    body = rb.render_body(bundle, description=raw)
    for leaked in (
        "devbox.example.test",
        "alice@example.test",
        "file://",
        "/home/other",
        "private.txt",
    ):
        assert leaked not in body
    assert find_secrets(body) == []


def test_sanitize_report_text_redacts_explicit_ssh_host_in_non_name_list(
    monkeypatch, tmp_path
):
    from synlynk.report_scan import find_secrets

    monkeypatch.setenv("HOME", "/Users/alice")
    raw = (
        "ssh: connect to host unknown: Permission denied for "
        "alice@example.test; file:///home/other/private.txt"
    )
    sanitized = rb.sanitize_report_text(raw)
    assert "unknown" not in sanitized
    assert sanitized == "ssh: connect to host [redacted]: Permission denied for [redacted]; [redacted]"
    assert rb.sanitize_report_text(sanitized) == sanitized

    assert (
        rb.sanitize_report_text("ssh: connect to host unknown port 22: Connection refused")
        == "ssh: connect to host [redacted] port 22: Connection refused"
    )
    assert (
        rb.sanitize_report_text(
            "ssh: Could not resolve hostname unknown: Name or service not known"
        )
        == "ssh: Could not resolve hostname [redacted]: Name or service not known"
    )
    # Free-floating non-name words remain preserved outside explicit SSH contexts
    assert rb.sanitize_report_text("host unreachable") == "host unreachable"

    bundle = rb.collect_bundle(salt_path=tmp_path / "salt")
    body = rb.render_body(bundle, description=raw)
    assert "unknown" not in body
    assert find_secrets(body) == []
