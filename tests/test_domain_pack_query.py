"""Tests for Domain Pack v4 graph-first retrieval (story G2)."""

import json
from types import SimpleNamespace

import pytest

from synlynk.domain_pack_query import (
    explain_node,
    query_domain_pack,
)
from synlynk.domain_pack_schema import validate_pack_dict
from synlynk.pack import cmd_pack, extract_domain_context_slice


def _sample_v4_pack_dict():
    return {
        "schema_version": "4.0",
        "industry": "software_technology",
        "domain": "mobile_applications",
        "display_name": "Mobile Applications Engineering",
        "version": "1.1.0",
        "description": "Graph-first mobile grounding guidebook",
        "stacks": {
            "android_kotlin": {
                "name": "Android Kotlin",
                "ecosystem": "kotlin",
                "manifest_patterns": ["build.gradle.kts", "settings.gradle.kts"],
                "competencies": [],
                "tools": [],
            },
            "ios_swift": {
                "name": "iOS Swift",
                "ecosystem": "swift",
                "manifest_patterns": ["Package.swift", "*.xcodeproj"],
                "competencies": [],
                "tools": [],
            },
        },
        "graph": {
            "nodes": {
                "s12": {
                    "type": "source",
                    "title": "Android Offline Guide",
                    "url": "https://developer.android.com/topic/architecture/data-layer/offline-first",
                    "publisher": "Google",
                    "anchor": "3",
                    "applicable_versions": ["API 26+"],
                    "retrieved": "2026-12-18",
                    "expires": "2027-06-18",
                    "content_hash": "sha256:" + "a" * 64,
                    "status": "verified",
                },
                "s15": {
                    "type": "source",
                    "title": "iOS Background Tasks",
                    "url": "https://developer.apple.com/documentation/backgroundtasks",
                    "publisher": "Apple",
                    "anchor": "2",
                    "status": "verified",
                },
                "stage:build": {
                    "type": "stage",
                    "claim": "Build stage",
                },
                "stage:test": {
                    "type": "stage",
                    "claim": "Test stage",
                },
                "mobile:c-local-db": {
                    "type": "concept",
                    "claim": "Maintain a single local source of truth for UI state",
                    "why": "Avoids split-brain state between network cache and UI",
                    "stage": "build",
                    "stacks": ["android_kotlin", "ios_swift"],
                    "confidence": 0.9,
                    "criticality": 0.9,
                },
                "mobile:p-offline-queue": {
                    "type": "practice",
                    "claim": "Persist mutations in a local queue before network sync",
                    "why": "Prevents data loss when connectivity drops",
                    "applies_when": "App supports offline writes",
                    "not_when": "Strict real-time financial locks",
                    "tradeoff": "Requires conflict resolution on sync",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.95,
                    "criticality": 1.0,
                    "steps": [
                        "Write mutation to Room outbox table",
                        "Enqueue WorkManager sync job",
                    ],
                    "verify": {
                        "name": "Verify offline queue",
                        "default_role": "test",
                        "required_stacks": ["android_kotlin"],
                        "verification_command": "./gradlew testDebugUnitTest",
                    },
                },
                "mobile:d-workmanager": {
                    "type": "decision",
                    "claim": "Use WorkManager for deferrable guaranteed sync",
                    "why": "Survives process death and respects Doze mode",
                    "not_when": "Immediate user-visible foreground action",
                    "tradeoff": "Adds job scheduling latency",
                    "stage": "",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.85,
                    "criticality": 0.7,
                },
                "mobile:t-room": {
                    "type": "tool",
                    "claim": "Use Room for local offline persistence",
                    "why": "Compile-time SQL verification and Flow support",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.8,
                    "criticality": 0.6,
                },
                "mobile:ap-unbounded-retry": {
                    "type": "anti_pattern",
                    "claim": "Avoid unbounded synchronous retries on UI thread",
                    "why": "Causes ANRs and battery drain",
                    "not_when": "Never on main thread",
                    "tradeoff": "Requires explicit backoff state",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.9,
                    "criticality": 0.5,
                },
                "mobile:p-ios-bg": {
                    "type": "practice",
                    "claim": "Schedule BGAppRefreshTask for iOS background sync",
                    "why": "System-managed background execution budget",
                    "not_when": "Foreground-only apps",
                    "tradeoff": "OS controls exact wake time",
                    "stage": "build",
                    "stacks": ["ios_swift"],
                    "confidence": 0.95,
                    "criticality": 0.9,
                },
                "mobile:p-hop2-extra": {
                    "type": "pattern",
                    "claim": "Emit sync telemetry events after batch flush",
                    "why": "Enables observability of retry rates",
                    "stage": "",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.7,
                    "criticality": 0.4,
                },
                "mobile:p-hop3-far": {
                    "type": "pattern",
                    "claim": "Archive cold telemetry to object storage",
                    "why": "Reduces hot index cost",
                    "stage": "operate",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.5,
                    "criticality": 0.2,
                },
            },
            "edges": [
                {"source": "mobile:p-offline-queue", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-offline-queue", "target": "stage:build", "type": "applies_at", "weight": 1.0},
                {"source": "mobile:p-offline-queue", "target": "mobile:c-local-db", "type": "requires", "weight": 0.95},
                {"source": "mobile:p-offline-queue", "target": "mobile:t-room", "type": "implemented_by", "weight": 0.85},
                {"source": "mobile:p-offline-queue", "target": "mobile:ap-unbounded-retry", "type": "mitigates", "weight": 0.8},
                {"source": "mobile:p-offline-queue", "target": "mobile:d-workmanager", "type": "decided_by", "weight": 0.75},
                {"source": "mobile:d-workmanager", "target": "mobile:p-hop2-extra", "type": "requires", "weight": 0.6},
                {"source": "mobile:p-hop2-extra", "target": "mobile:p-hop3-far", "type": "requires", "weight": 0.5},
                {"source": "mobile:c-local-db", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:d-workmanager", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:t-room", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:ap-unbounded-retry", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-ios-bg", "target": "s15", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-hop2-extra", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-hop3-far", "target": "s12", "type": "cites", "weight": 1.0},
            ],
        },
    }


def _sample_v4_pack():
    return validate_pack_dict(_sample_v4_pack_dict())


def test_query_citation_format_and_required_fields():
    pack = _sample_v4_pack()
    result = query_domain_pack(
        pack,
        stage="build",
        task="implement offline queue sync",
        stack="android_kotlin",
        budget=1500,
    )
    assert "[mobile:p-offline-queue -> s12§3] Persist mutations in a local queue before network sync - Prevents data loss when connectivity drops" in result
    assert "Strict real-time financial locks" in result  # not_when
    assert "Requires conflict resolution on sync" in result  # tradeoff
    assert "./gradlew testDebugUnitTest" in result  # verify command


def test_query_prerequisites_precede_dependents():
    pack = _sample_v4_pack()
    result = query_domain_pack(
        pack,
        stage="build",
        task="implement offline queue",
        stack="android_kotlin",
        budget=1500,
    )
    idx_prereq = result.index("mobile:c-local-db")
    idx_dependent = result.index("mobile:p-offline-queue")
    assert idx_prereq < idx_dependent


def test_query_always_includes_anti_patterns_and_verify_nodes():
    pack = _sample_v4_pack()
    # Even with a tighter budget, applicable anti-patterns and verify nodes are included.
    result = query_domain_pack(
        pack,
        stage="build",
        task="offline queue",
        stack="android_kotlin",
        budget=800,
    )
    assert "mobile:ap-unbounded-retry" in result
    assert "mobile:p-offline-queue" in result
    assert "./gradlew testDebugUnitTest" in result


def test_query_ranking_prefers_matching_stack_and_higher_score():
    pack = _sample_v4_pack()
    result = query_domain_pack(
        pack,
        stage="build",
        task="background sync",
        stack="android_kotlin",
        budget=1500,
    )
    # Android nodes should rank above iOS node when stack=android_kotlin.
    assert "mobile:p-offline-queue" in result
    if "mobile:p-ios-bg" in result:
        assert result.index("mobile:p-offline-queue") < result.index("mobile:p-ios-bg")


def test_query_respects_budget_ceiling():
    pack = _sample_v4_pack()
    for budget in (400, 800, 1500):
        result = query_domain_pack(
            pack,
            stage="build",
            task="offline queue sync",
            stack="android_kotlin",
            budget=budget,
        )
        assert len(result) <= budget * 4
        assert result.strip() != ""


def test_query_1_to_2_hop_expansion_includes_hop2_excludes_hop3():
    pack = _sample_v4_pack()
    result = query_domain_pack(
        pack,
        stage="build",
        task="offline queue",
        stack="android_kotlin",
        budget=1500,
    )
    # d-workmanager is 1 hop from p-offline-queue; p-hop2-extra is 2 hops.
    assert "mobile:d-workmanager" in result
    assert "mobile:p-hop2-extra" in result
    # p-hop3-far is 3 hops away and operate stage -> should not be expanded from build seed.
    assert "mobile:p-hop3-far" not in result


def test_query_detects_stack_from_manifest(tmp_path):
    (tmp_path / "build.gradle.kts").write_text("plugins { id(\"com.android.application\") }\n", encoding="utf-8")
    pack = _sample_v4_pack()
    result = query_domain_pack(
        pack,
        stage="build",
        task="sync data",
        stack=None,
        budget=1500,
        repo_root=str(tmp_path),
    )
    assert "android_kotlin" in result
    assert "mobile:p-offline-queue" in result


def test_explain_node_renders_why_tradeoff_not_when():
    pack = _sample_v4_pack()
    explanation = explain_node(pack, "mobile:p-offline-queue")
    assert "mobile:p-offline-queue" in explanation
    assert "Prevents data loss when connectivity drops" in explanation
    assert "Requires conflict resolution on sync" in explanation
    assert "Strict real-time financial locks" in explanation
    assert "s12" in explanation


def test_cli_pack_query_and_explain(tmp_path, capsys, monkeypatch):
    packs_dir = tmp_path / ".synlynk" / "packs"
    packs_dir.mkdir(parents=True)
    (packs_dir / "mobile_applications.json").write_text(
        json.dumps(_sample_v4_pack_dict()),
        encoding="utf-8",
    )

    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc:
        main([
            "pack", "query",
            "--domain", "mobile_applications",
            "--stage", "build",
            "--task", "offline queue",
            "--stack", "android_kotlin",
            "--budget", "1500",
            "--repo-root", str(tmp_path),
        ])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "[mobile:p-offline-queue -> s12§3]" in out

    with pytest.raises(SystemExit) as exc2:
        main([
            "pack", "explain", "mobile:p-offline-queue",
            "--domain", "mobile_applications",
            "--repo-root", str(tmp_path),
        ])
    assert exc2.value.code == 0
    out2 = capsys.readouterr().out
    assert "Strict real-time financial locks" in out2
    assert "Requires conflict resolution on sync" in out2


def test_extract_domain_context_slice_supports_v4_pack():
    pack_dict = _sample_v4_pack_dict()
    rendered = extract_domain_context_slice(
        pack_dict,
        task_id="build",
        story_title="implement offline queue sync",
        max_tokens=1500,
    )
    assert "[mobile:p-offline-queue -> s12§3]" in rendered
    assert len(rendered) <= 1500 * 4


def test_query_deterministic_on_score_ties_across_hash_seeds(tmp_path):
    import os
    import subprocess
    import sys

    pack_dict = _sample_v4_pack_dict()
    for suffix in ("f", "b", "e", "a", "d", "c"):
        nid = f"mobile:p-tie-{suffix}"
        pack_dict["graph"]["nodes"][nid] = {
            "type": "practice",
            "claim": "Synchronize local cache state reliably",
            "why": "Keeps offline state consistent",
            "stage": "build",
            "stacks": ["android_kotlin"],
            "confidence": 0.9,
            "criticality": 0.8,
        }
        pack_dict["graph"]["edges"].append(
            {"source": nid, "target": "s12", "type": "cites", "weight": 1.0}
        )

    pack_path = tmp_path / "pack.json"
    pack_path.write_text(json.dumps(pack_dict), encoding="utf-8")

    script = (
        "import json, sys; "
        "from synlynk.domain_pack_query import query_domain_pack; "
        "data = json.loads(open(sys.argv[1], encoding='utf-8').read()); "
        "print(query_domain_pack(data, stage='build', task='synchronize local cache', stack='android_kotlin', budget=900))"
    )

    outputs = []
    for seed in ("1", "2", "3", "42", "99", "123", "456", "789"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        proc = subprocess.run(
            [sys.executable, "-c", script, str(pack_path)],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outputs.append(proc.stdout)

    assert len(set(outputs)) == 1
    assert "mobile:p-tie-a" in outputs[0]


def test_query_flags_unverified_sources_in_offline_mode():
    pack_dict = _sample_v4_pack_dict()
    pack_dict["graph"]["nodes"]["s12"]["status"] = "unverified"
    pack = validate_pack_dict(pack_dict)
    result = query_domain_pack(
        pack,
        stage="build",
        task="offline queue",
        stack="android_kotlin",
        budget=1500,
    )
    assert "one or more cited sources are unverified/expired (offline mode)" in result


def test_cli_pack_explain_without_domain(tmp_path, capsys):
    packs_dir = tmp_path / ".synlynk" / "packs"
    packs_dir.mkdir(parents=True)
    (packs_dir / "mobile_applications.json").write_text(
        json.dumps(_sample_v4_pack_dict()),
        encoding="utf-8",
    )

    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc:
        main([
            "pack", "explain", "mobile:p-offline-queue",
            "--repo-root", str(tmp_path),
        ])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "mobile:p-offline-queue" in out
    assert "Strict real-time financial locks" in out


def test_cli_pack_and_pack_query_require_arguments(capsys):
    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc_bare:
        main(["pack"])
    assert exc_bare.value.code == 2
    captured_bare = capsys.readouterr()
    assert "target" in (captured_bare.err + captured_bare.out).lower()

    with pytest.raises(SystemExit) as exc_query:
        main(["pack", "query"])
    assert exc_query.value.code == 2
    captured_query = capsys.readouterr()
    assert "--domain" in (captured_query.err + captured_query.out)
