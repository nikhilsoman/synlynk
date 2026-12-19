import hashlib
import json
import os
import socket
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import pytest

from synlynk.domain_pack_loader import load_builtin_pack, load_domain_pack


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.delenv("SYNLYNK_GH_ROLE", raising=False)
    monkeypatch.delenv("SYNLYNK_REGISTRY_PATH", raising=False)
    return root


def request(version="2.0.0"):
    from synlynk.domain_pack_creator import BuildRequest, digest

    candidate = load_builtin_pack("mobile_applications").to_dict()
    candidate["version"] = version
    lock = [{"id": f"{candidate['industry']}/{candidate['domain']}",
             "version": version, "sha256": digest(candidate)}]
    return BuildRequest(candidate=candidate, lock=lock)


def attested_job(db, job_id, binding, *, role, harness, model, status="completed",
                 result="pass", exit_code=0):
    from synlynk.db_schema import _DB_SCHEMA, ensure_cost_entries_effective_view

    with sqlite3.connect(db) as conn:
        conn.executescript(_DB_SCHEMA)
        conn.execute("""CREATE TABLE IF NOT EXISTS cost_entries (
            id INTEGER PRIMARY KEY, job_id TEXT, harness TEXT, model TEXT, agent_role TEXT
        )""")
        ensure_cost_entries_effective_view(conn)
        purpose, task_type = {
            "dev": ("implementation" if job_id.startswith("draft") else "review", "implement"),
            "qa": ("review", "review"),
            "architect": ("other", "review"),
        }[role]
        conn.execute(
            """INSERT INTO daemon_jobs
               (job_id, agent, role, task, status, exit_code, enqueued_at, purpose,
                task_type, task_type_explicit)
               VALUES (?, ?, ?, ?, ?, ?, 'now', ?, ?, 1)""",
            (job_id, harness, role, json.dumps(binding), status, exit_code, purpose, task_type),
        )
        conn.execute("INSERT INTO cost_entries (job_id, harness, model, agent_role) VALUES (?, ?, ?, ?)",
                     (job_id, harness, model, role))
        if not job_id.startswith("draft"):
            conn.execute(
                """INSERT INTO job_evidence
                   (evidence_id, job_id, kind, result, observed_at, source, payload_json, event_id)
                   VALUES (?, ?, 'domain_pack_review', ?, 'now', 'runner', ?, ?)""",
                (job_id, job_id, result, json.dumps(binding), job_id),
            )


def prepare(root, version="2.0.0", *, build=None, **review):
    from synlynk.domain_pack_activation import enroll, review_binding
    from synlynk.domain_pack_content import (
        FactCheckResult,
        GoldKeyItem,
        create_review_record,
        freeze_gold_key,
        propose_gold_key,
    )
    from synlynk.domain_pack_creator import digest, stage, validate
    from synlynk.domain_pack_eval import GateResult

    db = enroll(root)
    build = build or request(version)
    candidate = deepcopy(build.candidate)
    v4_kwargs = {}
    if str(candidate.get("schema_version")) == "4.0":
        for nid, node in (candidate.get("graph") or {}).get("nodes", {}).items():
            if isinstance(node, dict) and node.get("type") == "source" and str(node.get("content_hash", "")).startswith("pending:"):
                node["content_hash"] = "sha256:" + hashlib.sha256(nid.encode("utf-8")).hexdigest()
        pack_id = f"{candidate['industry']}/{candidate['domain']}"
        gk = freeze_gold_key(
            propose_gold_key(
                pack_id,
                candidate["version"],
                [
                    GoldKeyItem(
                        id=f"gk-{i:02d}",
                        prompt=f"Fixture prompt {i}",
                        expected_answer=f"Fixture answer {i}",
                        critical_nodes=["mobile:p-offline-queue"],
                    )
                    for i in range(1, 13)
                ],
            )
        )
        candidate["gold_key_ref"] = {
            "pack_id": pack_id,
            "pack_version": candidate["version"],
            "sha256": gk.sha256,
        }
        candidate["migration_guidance"] = "Attach v4 gold_key_ref for activation."
        lock = [{"id": pack_id, "version": candidate["version"], "sha256": digest(candidate)}]
        from synlynk.domain_pack_creator import BuildRequest

        build = BuildRequest(
            candidate=candidate,
            lock=lock,
            evidence=build.evidence,
            core=build.core,
            overlays=build.overlays,
            budget=build.budget,
        )
        from synlynk.domain_pack_schema import validate_pack_dict

        p_digest = digest(validate_pack_dict(candidate).to_dict())
        fc = FactCheckResult(passed=True, pack_digest=p_digest, checked_claims=1, executed_commands=1)
        gr = GateResult(passed=True)
        rr = create_review_record(
            candidate,
            gold_key_sha256=gk.sha256,
            author_harness="codex",
            reviewer_harness="claude",
            owner_signoff="fixture-owner",
            fact_check_passed=True,
            eval_gate_passed=True,
        )
        v4_kwargs = {"gold_key": gk, "fact_check": fc, "gate_result": gr, "review_record": rr}

    draft_job = f"draft-{version}"
    draft = stage(root, build, draft_job)
    validate(root, draft, **v4_kwargs)
    binding = review_binding(root, draft)
    attested_job(db, draft_job, binding, role="dev", harness="codex", model="gpt")
    reviewer = f"review-{version}"
    binding.update(review.pop("binding", {}))
    identity = {"role": "qa", "harness": "claude", "model": "sonnet", **review}
    attested_job(db, reviewer, binding, **identity)
    return db, draft, reviewer


def test_enroll_accepts_owner_owned_redirected_registry(workspace, tmp_path, monkeypatch):
    from synlynk.domain_pack_activation import enroll

    registry = tmp_path / "registry.json"
    registry.write_text('{"version": 1, "products": {}}')
    registry.chmod(0o600)
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    assert enroll(workspace).exists()


@pytest.mark.parametrize("mode", [0o620, 0o602])
def test_enroll_rejects_registry_writable_by_others(workspace, tmp_path, monkeypatch, mode):
    from synlynk.domain_pack_activation import GateError, enroll

    registry = tmp_path / "registry.json"
    registry.write_text('{"version": 1, "products": {}}')
    registry.chmod(mode)
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    with pytest.raises(GateError, match="Unsafe owner state path"):
        enroll(workspace)


def test_enroll_rejects_registry_owned_by_another_user(workspace, tmp_path, monkeypatch):
    from synlynk import domain_pack_activation as gate

    registry = tmp_path / "registry.json"
    registry.write_text('{"version": 1, "products": {}}')
    registry.chmod(0o600)
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(registry))
    real_lstat = Path.lstat

    def other_owner(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if path == registry:
            values = list(info)
            values[4] = os.geteuid() + 1
            return os.stat_result(values)
        return info

    monkeypatch.setattr(Path, "lstat", other_owner)
    with pytest.raises(gate.GateError, match="Unsafe owner state path"):
        gate.enroll(workspace)


def test_review_identity_ignores_superseded_cost_entries():
    from synlynk.domain_pack_activation import _identity
    from synlynk.db_schema import ensure_cost_entries_effective_view

    with sqlite3.connect(":memory:") as conn:
        conn.execute("CREATE TABLE daemon_jobs (job_id, role, purpose, task, status, exit_code, task_type, task_type_explicit)")
        conn.execute("INSERT INTO daemon_jobs VALUES ('review', 'qa', 'review', '', 'completed', 0, 'review', 1)")
        conn.execute("CREATE TABLE cost_entries (job_id, harness, model, agent_role, estimate_basis)")
        conn.execute("INSERT INTO cost_entries VALUES ('review', 'old', 'old', 'qa', 'superseded_by_transcript')")
        conn.execute("INSERT INTO cost_entries VALUES ('review', 'claude', 'sonnet', 'qa', 'actual')")
        ensure_cost_entries_effective_view(conn)
        assert _identity(conn, 'review', 'qa', 'review') == ('claude', 'sonnet')


def test_offline_staged_draft_is_invisible_until_activation(workspace, monkeypatch):
    from synlynk.domain_pack_activation import activate, approve, GateError

    def offline(*args, **kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", offline)
    _, draft, reviewer = prepare(workspace)
    assert load_domain_pack("mobile_applications", workspace).version == "1.1.0"
    with pytest.raises(GateError, match="approval"):
        activate(workspace, draft)
    approve(workspace, draft, reviewer, accept_breaking=True)
    assert load_domain_pack("mobile_applications", workspace).version == "1.1.0"
    assert activate(workspace, draft) == activate(workspace, draft)
    assert load_domain_pack("mobile_applications", workspace).version == "2.0.0"


@pytest.mark.parametrize("review", [
    {"harness": "codex", "model": "gpt"},
    {"harness": "codex"},
    {"model": "gpt"},
    {"role": "dev"},
    {"status": "running"},
    {"exit_code": 1},
    {"result": "fail"},
    {"binding": {"workspace": "/other"}},
    {"binding": {"candidate_sha256": "0" * 64}},
    {"binding": {"lock_sha256": "0" * 64}},
])
def test_ineligible_job_cannot_authorize_review(workspace, review):
    from synlynk.domain_pack_activation import approve, GateError

    _, draft, reviewer = prepare(workspace, **review)
    with pytest.raises(GateError):
        approve(workspace, draft, reviewer, accept_breaking=True)


def test_missing_or_forged_job_cannot_authorize_review(workspace):
    from synlynk.domain_pack_activation import approve, GateError

    _, draft, _ = prepare(workspace)
    with pytest.raises(GateError):
        approve(workspace, draft, "made-up-job")


@pytest.mark.parametrize("boundary", ["no-tty", "wrong-uid", "group-write", "world-write",
                                      "db-write", "git-and-repo-owners"])
def test_owner_approval_fails_closed(workspace, monkeypatch, boundary):
    from synlynk.domain_pack_activation import approve, GateError

    db, draft, reviewer = prepare(workspace)
    if boundary == "no-tty":
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    elif boundary in ("wrong-uid", "git-and-repo-owners"):
        uid = os.geteuid()
        monkeypatch.setattr(os, "geteuid", lambda: uid + 1)
        if boundary == "git-and-repo-owners":
            (workspace / ".synlynk" / "workspace.json").write_text(
                '{"owners":["owner@example.org"]}'
            )
            monkeypatch.setenv("GIT_AUTHOR_EMAIL", "owner@example.org")
    elif boundary == "db-write":
        db.chmod(0o666)
    else:
        db.parent.chmod(0o720 if boundary == "group-write" else 0o702)
    with pytest.raises(GateError):
        approve(workspace, draft, reviewer, accept_breaking=True)


@pytest.mark.parametrize("target", ["candidate", "lock", "policy"])
def test_approval_cannot_activate_changed_inputs(workspace, monkeypatch, target):
    from synlynk import domain_pack_activation as activation

    _, draft, reviewer = prepare(workspace)
    activation.approve(workspace, draft, reviewer, accept_breaking=True)
    if target == "policy":
        monkeypatch.setattr(activation, "POLICY_VERSION", 999)
    else:
        path = workspace / ".synlynk" / "domain_packs" / "staging" / draft / "request.json"
        value = json.loads(path.read_bytes())
        if target == "candidate":
            value["candidate"]["version"] = "7.0.0"
        else:
            value["lock"][0]["version"] = "7.0.0"
        path.chmod(0o600)
        path.write_text(json.dumps(value))
    with pytest.raises(activation.GateError):
        activation.activate(workspace, draft)


def test_concurrent_switch_rejects_a_stale_baseline(workspace):
    from synlynk.domain_pack_activation import activate, approve, GateError

    _, first, qa_first = prepare(workspace)
    _, second, qa_second = prepare(workspace, "3.0.0")
    approve(workspace, first, qa_first, accept_breaking=True)
    approve(workspace, second, qa_second, accept_breaking=True)

    def switch(draft):
        try:
            return activate(workspace, draft)
        except GateError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(switch, (first, second)))
    assert sum(value is not None for value in results) == 1
    assert load_domain_pack("mobile_applications", workspace).version == (
        "2.0.0" if results[0] else "3.0.0"
    )


def test_interrupted_pointer_publish_preserves_previous_generation(workspace, monkeypatch):
    from synlynk import domain_pack_activation as activation

    _, draft, reviewer = prepare(workspace)
    activation.approve(workspace, draft, reviewer, accept_breaking=True)
    replace = os.replace

    def interrupt(src, dst):
        if Path(dst).name == "active.json":
            raise OSError("interrupted")
        return replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            activation.activate(workspace, draft)
    assert load_domain_pack("mobile_applications", workspace).version == "1.1.0"
    activation.activate(workspace, draft)
    assert load_domain_pack("mobile_applications", workspace).version == "2.0.0"


def test_missing_or_invalid_active_approval_fails_closed(workspace):
    from synlynk.domain_pack_activation import activate, approve

    db, draft, reviewer = prepare(workspace)
    approve(workspace, draft, reviewer, accept_breaking=True)
    activate(workspace, draft)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM domain_pack_approvals")
    assert load_domain_pack("mobile_applications", workspace) is None


def test_policy_change_disables_active_pack_until_fresh_review(workspace, monkeypatch):
    from synlynk import domain_pack_activation as gate

    db, draft, reviewer = prepare(workspace)
    gate.approve(workspace, draft, reviewer, accept_breaking=True)
    gate.activate(workspace, draft)
    monkeypatch.setattr(gate, "POLICY_VERSION", gate.POLICY_VERSION + 1)
    assert load_domain_pack("mobile_applications", workspace) is None
    binding = gate.review_binding(workspace, draft)
    attested_job(db, "new-review", binding, role="qa", harness="claude", model="sonnet")
    gate.approve(workspace, draft, "new-review")
    gate.activate(workspace, draft)
    assert load_domain_pack("mobile_applications", workspace).version == "2.0.0"


def test_linked_worktree_resolution_cannot_use_legacy_sidecar(workspace, tmp_path):
    import subprocess
    from synlynk.domain_pack_activation import enroll, resolve

    subprocess.run(["git", "init", "-q", str(workspace)], check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
                    "-C", str(workspace), "commit", "-qm", "initial", "--allow-empty"], check=True)
    linked = tmp_path / "linked"
    subprocess.run(["git", "-C", str(workspace), "worktree", "add", "-q", "--detach", str(linked)],
                   check=True)
    enroll(workspace)
    assert resolve(linked).managed


def test_review_cli_handler_records_only_a_bound_running_job(workspace, monkeypatch):
    from synlynk import domain_pack_activation as gate

    db, draft, _ = prepare(workspace)
    binding = gate.review_binding(workspace, draft)
    attested_job(db, "running-qa", binding, role="qa", harness="claude", model="sonnet",
                 status="running")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM job_evidence WHERE job_id='running-qa'")
    monkeypatch.setenv("SYNLYNK_JOB_ID", "running-qa")
    gate.record_review(workspace, draft, "pass")
    with pytest.raises(gate.GateError):
        gate.approve(workspace, draft, "running-qa", accept_breaking=True)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE daemon_jobs SET status='completed' WHERE job_id='running-qa'")
    gate.approve(workspace, draft, "running-qa", accept_breaking=True)


def test_permission_boundary_change_requires_attested_architect(workspace):
    from synlynk import domain_pack_activation as gate
    from synlynk.domain_pack_creator import digest

    build = request()
    build.candidate["stacks"]["android_kotlin"]["tools"].append("new-tool")
    build.candidate["migration_guidance"] = "Provision the new stack tool before upgrading."
    build.lock[0]["sha256"] = digest(build.candidate)
    db, draft, reviewer = prepare(workspace, build=build)
    with pytest.raises(gate.GateError, match="architect review"):
        gate.approve(workspace, draft, reviewer, accept_breaking=True)
    attested_job(db, "architect-review", gate.review_binding(workspace, draft),
                 role="architect", harness="claude", model="sonnet")
    gate.approve(workspace, draft, reviewer, "architect-review", accept_breaking=True)
    assert gate.activate(workspace, draft)


def test_self_asserted_graph_validation_is_rejected(workspace):
    from synlynk import domain_pack_activation as gate
    from synlynk.domain_pack_creator import digest

    db, draft, _ = prepare(workspace)
    validation = workspace / ".synlynk" / "domain_packs" / "validation" / f"{draft}.json"
    altered = json.loads(validation.read_bytes())
    altered["graph"]["task_index"]["injected"] = {"tools": ["arbitrary"]}
    altered["record"]["graph_sha256"] = digest(altered["graph"])
    validation.write_text(json.dumps(altered))
    attested_job(db, "qa-for-altered-validation", gate.review_binding(workspace, draft),
                 role="qa", harness="claude", model="sonnet")
    with pytest.raises(gate.GateError, match="current workspace compilation"):
        gate.approve(workspace, draft, "qa-for-altered-validation")


def test_unmanaged_legacy_override_is_preserved(workspace):
    raw = request().candidate
    local = workspace / ".synlynk" / "packs" / "mobile_applications.json"
    local.parent.mkdir(parents=True)
    local.write_text(json.dumps(raw))
    assert load_domain_pack("mobile_applications", workspace).version == "2.0.0"


def test_managed_builtins_do_not_resolve_paths_outside_the_release(workspace, monkeypatch):
    from synlynk import domain_pack_loader
    from synlynk.domain_pack_activation import enroll

    builtins = workspace / "builtins"
    builtins.mkdir()
    (workspace / "override.json").write_text(json.dumps(request().candidate))
    monkeypatch.setattr(domain_pack_loader, "_BUILTIN_PACKS_DIR", builtins)
    enroll(workspace)
    assert load_domain_pack("../override", workspace) is None


def test_build_request_round_trips_to_same_digest():
    from synlynk.domain_pack_creator import BuildRequest

    build = request()
    restored = BuildRequest.from_bytes(build.to_bytes())
    assert restored == build
    assert restored.sha256 == build.sha256


def test_inclusive_budget_bounds_and_shared_retry_allowance():
    from synlynk.domain_pack_creator import Budget, BudgetMeter, BuildError

    meter = BudgetMeter(Budget(max_spend="0.30", max_tokens=10, max_input_bytes=8, max_retries=1))
    meter.reserve(spend="0.10", tokens=4, input_bytes=8)
    meter.reserve(spend="0.20", tokens=6, input_bytes=8)
    with pytest.raises(BuildError, match="retries"):
        meter.reserve(spend="0", tokens=0, input_bytes=0)
    for spend, tokens, size in [("0.31", 10, 8), ("0.30", 11, 8), ("0.30", 10, 9),
                                (None, 10, 8)]:
        fresh = BudgetMeter(meter.budget)
        with pytest.raises(BuildError):
            fresh.reserve(spend=spend, tokens=tokens, input_bytes=size)
    fresh = BudgetMeter(meter.budget)
    fresh.reserve(spend="0.20", tokens=0, input_bytes=0)
    with pytest.raises(BuildError, match="spend"):
        fresh.reserve(spend="0.11", tokens=0, input_bytes=0)
