import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from synlynk import domain_pack_activation as gate
from synlynk.db_schema import _DB_SCHEMA, ensure_cost_entries_effective_view
from synlynk.domain_pack_creator import BuildRequest, digest


ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "synlynk" / "packs"


def test_mobile_reference_cli_lifecycle(tmp_path, monkeypatch):
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    home.mkdir(mode=0o700)
    workspace.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    for key in ("SYNLYNK_REGISTRY_PATH", "SYNLYNK_GH_ROLE", "SYNLYNK_JOB_ID"):
        monkeypatch.delenv(key, raising=False)

    source_path = PACKS / "mobile_applications.json"
    source = json.loads(source_path.read_bytes())
    review_path = PACKS / "reviews" / source_path.name
    packaged = json.loads(review_path.read_bytes())
    assert packaged == {
        "schema_version": 1,
        "source_revision_sha256": digest(source),
        "owner_signoff": None,
        "status": "pending_owner_signoff",
    }
    try:
        import tomllib
    except ModuleNotFoundError:
        try:
            import tomli as tomllib
        except ModuleNotFoundError:
            tomllib = None
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    if tomllib is None:
        assert '"packs/reviews/*.json"' in pyproject or "'packs/reviews/*.json'" in pyproject
    else:
        metadata = tomllib.loads(pyproject)
        assert "packs/reviews/*.json" in metadata["tool"]["setuptools"]["package-data"]["synlynk"]

    def cli(*args, job=None, confirmation=None, error=None):
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        if job:
            env["SYNLYNK_JOB_ID"] = job
        # Simulate the terminal in this test while using the real CLI confirmation
        # and the actual OS UID of the owner enrolled in the temporary database.
        entry = "import sys; from synlynk import main; sys.exit(main())"
        if confirmation is not None:
            entry = "import sys; sys.stdin.isatty = lambda: True; " + entry
        result = subprocess.run(
            [sys.executable, "-c", entry, "domain", *args],
            cwd=workspace, env=env, input=confirmation or "", capture_output=True,
            text=True, timeout=30,
        )
        if error is not None:
            assert result.returncode == 1, (result.stdout, result.stderr)
            assert error in result.stderr
        else:
            assert result.returncode == 0, (result.stdout, result.stderr)
        return result.stdout.strip()

    cli("enroll")
    state = gate._location(workspace)
    db = gate._database_path(state)
    assert db.resolve().is_relative_to(tmp_path.resolve())
    assert db.is_relative_to(home / ".synlynk" / "workspaces")
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(_DB_SCHEMA)
        ensure_cost_entries_effective_view(conn)
        assert conn.execute("SELECT owner_uid FROM domain_pack_enrollment").fetchall() == [
            (os.geteuid(),),
        ]

    def publish(verb, snapshot_path):
        from synlynk.domain_pack_schema import validate_pack_dict

        raw_candidate = json.loads(snapshot_path.read_bytes())
        candidate = (
            validate_pack_dict(raw_candidate).to_v3_dict()
            if raw_candidate.get("schema_version") == "4.0"
            else raw_candidate
        )
        snapshot = json.dumps(candidate, sort_keys=True).encode("utf-8")
        evidence = [{
            "source_id": snapshot_path.stem,
            "publisher": "Lifecycle test fixture",
            "publication_date": "2026-12-17",
            "retrieval_date": "2026-12-17",
            "license": "Repository test fixture",
            "applicability": candidate["domain"],
            "claim_ids": ["fixture-pack-content"],
            "stale": False,
            "unsupported": False,
            "snapshot": snapshot.decode("utf-8"),
            "sha256": hashlib.sha256(snapshot).hexdigest(),
        }]
        lock = [{
            "id": f"{candidate['industry']}/{candidate['domain']}",
            "version": candidate["version"],
            "sha256": digest(candidate),
        }]
        request_path = tmp_path / f"{verb}-request.json"
        request_path.write_bytes(BuildRequest(candidate=candidate, lock=lock, evidence=evidence).to_bytes())
        active = gate.resolve(workspace).revision
        draft_job = f"draft-{verb}"
        revision = cli(verb, str(request_path), "--job", draft_job)
        validation = json.loads(cli("validate", revision))
        binding = validation["review_task"]
        if verb == "upgrade":
            candidate["upgrade_baseline"] = active
        assert binding["candidate_sha256"] == digest(candidate)

        # These job identities exist only in the test database. The review CLI
        # must supply the verdict before the simulated worker can complete.
        reviewer = f"fixture-qa-{verb}"
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.executemany(
                """INSERT INTO daemon_jobs
                   (job_id, agent, role, task, status, exit_code, enqueued_at, purpose)
                   VALUES (?, ?, ?, ?, ?, ?, '2026-12-17', ?)""",
                [
                    (draft_job, "codex", "dev", json.dumps(binding), "completed", 0, "implementation"),
                    (reviewer, "claude", "qa", json.dumps(binding), "running", None, "review"),
                ],
            )
            conn.executemany(
                """INSERT INTO cost_entries
                   (job_id, harness, model, agent_role, session_date, cost_source)
                   VALUES (?, ?, ?, ?, '2026-12-17', 'estimated')""",
                [
                    (draft_job, "codex", "fixture-draft", "dev"),
                    (reviewer, "claude", "fixture-review", "qa"),
                ],
            )
        cli("review", revision, "--decision", "pass", job=reviewer)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute(
                "UPDATE daemon_jobs SET status = 'completed', exit_code = 0 WHERE job_id = ?",
                (reviewer,),
            )

        # A valid review plus the pending release record still supplies no owner approval.
        before = (state / "active.json").read_bytes()
        cli("activate", revision, error="Missing approval")
        assert (state / "active.json").read_bytes() == before
        cli("approve", revision, "--review-job", reviewer, *(("--accept-breaking",) if verb == "draft" else ()), confirmation=revision + "\n")
        return cli("activate", revision), validation

    baseline_path = tmp_path / "mobile-baseline.json"
    baseline_raw = json.loads(source_path.read_bytes())
    from synlynk.domain_pack_schema import validate_pack_dict
    baseline_v3 = (
        validate_pack_dict(baseline_raw).to_v3_dict()
        if baseline_raw.get("schema_version") == "4.0"
        else baseline_raw
    )
    baseline_v3["version"] = "2.0.0"
    baseline_v3["migration_guidance"] = "v3 compatibility baseline"
    baseline_path.write_text(json.dumps(baseline_v3), encoding="utf-8")
    first, _ = publish("draft", baseline_path)
    baseline = gate.resolve(workspace).generation
    assert baseline["artifact"]["pack"]["version"] == baseline_v3["version"]

    upgrade_path = tmp_path / "mobile-upgrade.json"
    fixture = json.loads((ROOT / "tests/fixtures/domain_packs/upgrades/mobile-additive.json").read_bytes())
    baseline_v3["version"] = "2.1.0"
    baseline_v3["stacks"][fixture["stack_id"]] = fixture["stack"]
    upgrade_path.write_text(json.dumps(baseline_v3), encoding="utf-8")
    second, validation = publish("upgrade", upgrade_path)
    assert second != first
    assert validation["comparison"]["classification"] == "minor"
    updated = gate.resolve(workspace)
    assert updated.revision == second
    assert updated.generation["graph"]["task_index"] == baseline["graph"]["task_index"]
    for stack, details in baseline["graph"]["stack_index"].items():
        assert updated.generation["graph"]["stack_index"][stack] == details

    assert cli("rollback", first, "--reason", "Restore the baseline", confirmation="") == first
    restored = gate.resolve(workspace)
    assert restored.revision == first
    assert restored.generation == baseline
    pointer = json.loads((state / "active.json").read_bytes())
    assert pointer["rollback_history"][-1] == {
        "from": second, "to": first, "reason": "Restore the baseline", "actor_uid": os.geteuid(),
    }
