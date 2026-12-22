import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from synlynk import domain_pack_activation as gate
from synlynk.domain_pack_creator import digest
from test_domain_pack_activation import attested_job, prepare, request, workspace


def repin(build):
    build.lock[0].update(version=build.candidate["version"], sha256=digest(build.candidate))
    return build


def _v3_request(version="2.0.0", *, migration_guidance=None):
    from synlynk.domain_pack_creator import BuildRequest
    from synlynk.domain_pack_loader import load_builtin_pack

    candidate = load_builtin_pack("mobile_applications").to_v3_dict()
    candidate["version"] = version
    if migration_guidance is not None:
        candidate["migration_guidance"] = migration_guidance
    lock = [{"id": f"{candidate['industry']}/{candidate['domain']}",
             "version": version, "sha256": digest(candidate)}]
    return BuildRequest(candidate=candidate, lock=lock)


def publish(root, version="2.0.0", build=None):
    build = build or _v3_request(version, migration_guidance="Baseline v3 fixture")
    _, revision, reviewer = prepare(root, version, build=build)
    gate.approve(root, revision, reviewer, accept_breaking=True)
    return gate.activate(root, revision)


@pytest.mark.parametrize(("version", "change", "minimum"), [
    ("1.0.1", "description", "patch"),
    ("1.1.0", "add", "minor"),
    ("2.0.0", "remove", "major"),
    ("1.0.0", "description", None),
    ("1.0.1", "add", None),
    ("1.9.0", "remove", None),
])
def test_semver(version, change, minimum):
    from synlynk.domain_pack_updater import classify_change

    old = request("1.0.0").candidate
    new = request(version).candidate
    if change == "description":
        new["description"] += " Correction."
    elif change == "add":
        new["stacks"]["optional"] = {"name": "Optional"}
    else:
        new["stacks"]["android_kotlin"]["tools"].pop()
    if minimum:
        assert classify_change(old, new) == minimum
    else:
        with pytest.raises(ValueError, match="version|SemVer"):
            classify_change(old, new)


def test_drift_preserves_active_bytes(workspace):
    from synlynk.domain_pack_updater import drift_check

    build = _v3_request("2.0.0", migration_guidance="Baseline v3 fixture")
    for source in ["expired", "missing"]:
        build.evidence.append(dict(source_id=source, publisher="Test", publication_date="2020-01-01",
                                   retrieval_date="2020-02-01",
                                   expires_at="2021-01-01" if source == "expired" else "2099-01-01",
                                   license="CC0", applicability="test", claim_ids=["claim"],
                                   stale=False, unsupported=False, snapshot="snapshot",
                                   sha256=hashlib.sha256(b"snapshot").hexdigest()))
    publish(workspace, build=build)
    location = gate._location(workspace)
    before = {p.name: p.read_bytes() for p in location.iterdir()}
    report = drift_check(workspace, evidence=build.evidence[:1],
                         manifests=[request("2.0.0").candidate])
    assert report["expired_evidence"] == ["expired"]
    assert report["missing_evidence"] == ["missing"]
    assert report["incompatible_dependencies"]
    assert {p.name: p.read_bytes() for p in location.iterdir()} == before


def test_additive_upgrade_and_rollback(workspace, monkeypatch):
    from synlynk.domain_pack_composition import canonical_json
    from synlynk.domain_pack_updater import compare, draft_replacement, rollback
    from synlynk.domain_pack_creator import validate

    (workspace / "build.gradle.kts").touch()
    first = publish(workspace)
    previous = gate.resolve(workspace).generation
    fixture = json.loads((Path(__file__).parent /
                          "fixtures/domain_packs/upgrades/mobile-additive.json").read_bytes())
    build = _v3_request("2.1.0")
    def migration(candidate):
        candidate["stacks"][fixture["stack_id"]] = fixture["stack"]

    revision = draft_replacement(workspace, build, "draft-upgrade", migration=migration)
    assert fixture["stack_id"] not in build.candidate["stacks"]
    with pytest.raises(gate.GateError):
        gate.activate(workspace, revision)
    assert gate.resolve(workspace).revision == first
    validate(workspace, revision)
    binding = gate.review_binding(workspace, revision)
    with gate._database(gate._location(workspace), workspace) as conn:
        db = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    attested_job(db, "draft-upgrade", binding, role="dev", harness="codex", model="gpt")
    attested_job(db, "review-upgrade", binding, role="qa", harness="claude", model="sonnet")
    gate.approve(workspace, revision, "review-upgrade")
    second = gate.activate(workspace, revision)
    current = gate.resolve(workspace).generation
    result = compare(previous["artifact"], current["artifact"], workspace)
    assert result["classification"] == "minor"
    assert result["unchanged_contracts"]
    assert current["graph"]["task_index"] == previous["graph"]["task_index"]
    assert all(current["graph"]["stack_index"][key] == value
               for key, value in previous["graph"]["stack_index"].items())
    actor = os.geteuid()
    path = gate._location(workspace) / f"generation-{first}.json"
    original = path.read_bytes()
    path.write_bytes(original + b"x")
    with pytest.raises(ValueError):
        rollback(workspace, first, "tampered", actor)
    path.write_bytes(original)
    with pytest.raises(gate.GateError, match="actor"):
        rollback(workspace, first, "wrong owner", actor + 1)
    with monkeypatch.context() as patch:
        patch.setattr(gate, "POLICY_VERSION", gate.POLICY_VERSION + 1)
        with pytest.raises(gate.GateError, match="approval"):
            rollback(workspace, first, "policy changed", actor)
    assert gate.resolve(workspace).revision == second
    assert rollback(workspace, first, "restore former guidance", actor) == first
    restored = gate.resolve(workspace).generation
    assert canonical_json(restored["artifact"]["lock"]) == canonical_json(previous["artifact"]["lock"])
    assert canonical_json(restored["graph"]) == canonical_json(previous["graph"])
    pointer = json.loads((gate._location(workspace) / "active.json").read_bytes())
    assert pointer["rollback_history"][-1] == {
        "from": second, "to": first, "reason": "restore former guidance", "actor_uid": actor,
    }


def test_breaking_change_needs_guidance_and_owner_acceptance(workspace):
    publish(workspace)
    build = _v3_request("3.0.0")
    build.candidate["stacks"]["android_kotlin"]["competencies"].pop()
    db, revision, reviewer = prepare(workspace, "3.0.0", build=repin(build))
    with pytest.raises(gate.GateError, match="migration guidance"):
        gate.approve(workspace, revision, reviewer, accept_breaking=True)
    build.candidate["migration_guidance"] = "Replace the removed competency in local guidance."
    _, revision, reviewer = prepare(workspace, "3.0.1", build=repin(build))
    with pytest.raises(gate.GateError, match="explicit owner acceptance"):
        gate.approve(workspace, revision, reviewer)
    gate.approve(workspace, revision, reviewer, accept_breaking=True)
    assert gate.activate(workspace, revision)


def test_updater_cli_commands(workspace, capsys, tmp_path):
    import argparse
    from synlynk.domain_cli import add_lifecycle_commands, cmd_domain_lifecycle

    parser = argparse.ArgumentParser()
    add_lifecycle_commands(parser.add_subparsers(dest="domain_action", required=True))
    first = publish(workspace)
    path = tmp_path / "upgrade.json"
    path.write_bytes(_v3_request("2.1.0").to_bytes())
    old_pointer = (gate._location(workspace) / "active.json").read_bytes()
    args = parser.parse_args(["upgrade", str(path), "--job", "draft-cli"])
    assert cmd_domain_lifecycle(args, str(workspace)) == 0
    assert len(capsys.readouterr().out.strip()) == 64
    assert (gate._location(workspace) / "active.json").read_bytes() == old_pointer
    assert cmd_domain_lifecycle(parser.parse_args(["drift"]), str(workspace)) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == first
    assert cmd_domain_lifecycle(
        parser.parse_args(["rollback", first, "--reason", "already active"]), str(workspace)
    ) == 0
    cli = Path(__file__).resolve().parents[1] / "bin" / "synlynk.py"
    process = subprocess.run(
        [sys.executable, str(cli), "domain", "drift"], cwd=workspace,
        env={**os.environ, "HOME": str(tmp_path / "home")},
        capture_output=True, text=True, check=False,
    )
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["revision"] == first


def test_plain_draft_cannot_bypass_same_version_check(workspace):
    first = publish(workspace)
    build = _v3_request("2.0.0", migration_guidance="Baseline v3 fixture")
    build.candidate["description"] += " An unversioned change."
    _, revision, reviewer = prepare(workspace, "replacement", build=repin(build))
    with pytest.raises(gate.GateError, match="same version"):
        gate.approve(workspace, revision, reviewer)
    assert gate.resolve(workspace).revision == first


def test_failed_graph_verification_keeps_active_generation(workspace):
    first = publish(workspace)
    _, revision, reviewer = prepare(workspace, "2.1.0", build=_v3_request("2.1.0"))
    # The compiled source index was reviewed before the Kotlin stack appeared.
    (workspace / "build.gradle.kts").touch()
    (workspace / "Main.kt").touch()
    with pytest.raises(gate.GateError, match="current workspace compilation"):
        gate.approve(workspace, revision, reviewer)
    assert gate.resolve(workspace).revision == first


def test_v4_updater_qa_checks_reachability_hash_drift_expiry_and_passage_support():
    from synlynk.domain_pack_updater import SourceFetchResult, updater_qa
    from test_domain_pack_creator import _v4_pack_dict

    pack = _v4_pack_dict("1.1.0", expires="2027-06-01")
    expected_hash = pack["graph"]["nodes"]["s12"]["content_hash"]

    # 1. All checks pass when reachable, hash matches, not expired, and passage supports claims.
    ok_report = updater_qa(
        pack,
        fetcher=lambda src: SourceFetchResult(
            reachable=True,
            content_hash=expected_hash,
            passage="Persist mutations in a local queue and avoid unbounded retries on UI thread.",
        ),
        passage_verifier=lambda node, src, passage: (True, "supported"),
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert ok_report.passed is True
    assert ok_report.offline is False
    assert ok_report.diff_for_review is None

    # 2. Hash drift fails Updater QA and opens a diff for review.
    drifted_report = updater_qa(
        pack,
        fetcher=lambda src: SourceFetchResult(
            reachable=True,
            content_hash="sha256:different-hash",
            passage="Changed content.",
        ),
        passage_verifier=lambda node, src, passage: (True, "supported"),
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert drifted_report.passed is False
    assert drifted_report.drifted_sources == ["s12"]
    assert drifted_report.diff_for_review is not None
    assert drifted_report.diff_for_review["requires_gate_rerun"] is True
    assert drifted_report.diff_for_review["failed_sources"][0]["source_id"] == "s12"

    # 3. Expired source fails Updater QA and opens a diff for review.
    expired_pack = _v4_pack_dict("1.1.0", expires="2026-12-01")
    expired_report = updater_qa(
        expired_pack,
        fetcher=lambda src: SourceFetchResult(
            reachable=True,
            content_hash=expected_hash,
            passage="Still there.",
        ),
        passage_verifier=lambda node, src, passage: (True, "supported"),
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert expired_report.passed is False
    assert expired_report.expired_sources == ["s12"]
    assert expired_report.diff_for_review is not None

    # 4. Unsupported passage fails Updater QA and opens a diff for review.
    unsupported_report = updater_qa(
        pack,
        fetcher=lambda src: SourceFetchResult(
            reachable=True,
            content_hash=expected_hash,
            passage="Unrelated text.",
        ),
        passage_verifier=lambda node, src, passage: (False, "passage does not support claim"),
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert unsupported_report.passed is False
    assert len(unsupported_report.unsupported_claims) == 2
    assert unsupported_report.diff_for_review is not None

    # 5. Unreachable source fails Updater QA and opens a diff for review.
    unreachable_report = updater_qa(
        pack,
        fetcher=lambda src: SourceFetchResult(reachable=False),
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert unreachable_report.passed is False
    assert unreachable_report.unreachable_sources == ["s12"]
    assert unreachable_report.diff_for_review is not None

    # 6. Offline mode (no fetcher): marks sources unverified and flags offline without failing on network.
    offline_report = updater_qa(
        pack,
        fetcher=None,
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 18),
    )
    assert offline_report.offline is True
    assert offline_report.unverified_sources == ["s12"]


def test_v4_classify_change_supports_graph_nodes_and_tools():
    from synlynk.domain_pack_updater import classify_change
    from test_domain_pack_creator import _v4_pack_dict

    old = _v4_pack_dict("1.1.0")
    new_minor = _v4_pack_dict("1.2.0")
    new_minor["graph"]["nodes"]["mobile:p-new"] = {
        "type": "practice",
        "claim": "Use WorkManager for background sync",
        "why": "Survives process death",
        "not_when": "Immediate foreground work",
        "tradeoff": "Minimum 15m periodic interval",
        "stage": "build",
        "stacks": ["android_kotlin"],
    }
    new_minor["graph"]["edges"].append(
        {"source": "mobile:p-new", "target": "s12", "type": "cites", "weight": 1.0}
    )
    assert classify_change(old, new_minor) == "minor"

    new_bad = _v4_pack_dict("1.1.1")
    new_bad["graph"]["nodes"]["mobile:p-new"] = new_minor["graph"]["nodes"]["mobile:p-new"]
    new_bad["graph"]["edges"].append(
        {"source": "mobile:p-new", "target": "s12", "type": "cites", "weight": 1.0}
    )
    with pytest.raises(ValueError, match="minor SemVer bump"):
        classify_change(old, new_bad)
