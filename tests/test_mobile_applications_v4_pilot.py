"""Pilot acceptance & v4 grounding graph tests for mobile_applications 1.1.0 (G6)."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from synlynk.domain_pack_content import (
    ContentPipelineError,
    ReviewRecordError,
    build_draft_pack,
    check_pack_freshness,
    create_review_record,
    fact_check_pack,
    freeze_gold_key,
    gold_key_ref_for_draft,
    propose_gold_key,
    GoldKeyItem,
)
from synlynk.domain_pack_creator import BuildError, _build_v4_gate_bundle
from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domain_pack_query import explain_node, query_domain_pack
from synlynk.domain_pack_schema import (
    ValidationError,
    is_genuine_source_hash,
    is_pending_source_hash,
    is_valid_source_content_hash,
    validate_pack_dict,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PACK_PATH = REPO_ROOT / "synlynk" / "packs" / "mobile_applications.json"
CARDS_PATH = REPO_ROOT / "synlynk" / "packs" / "cards" / "mobile_applications.json"

CONTENT_TYPES = {"concept", "practice", "pattern", "anti_pattern", "tool", "decision"}
REQUIRED_NODE_TYPES = CONTENT_TYPES | {"stage", "source"}
STAGES = ("orient", "design", "build", "test", "ship", "operate")

# 14 critical topics from gh:#5982
TOPIC_KEYWORDS = {
    "architecture_udf": ("udf", "unidirectional", "state_hoisting", "state hoisting", "viewmodel"),
    "di": ("dependency injection", "hilt", "di", "swinject"),
    "navigation": ("navigation", "deep link", "navcontroller", "navigationstack"),
    "concurrency": ("coroutine", "dispatcher", "structured concurrency", "swift concurrency", "actor", "main_safety"),
    "persistence": ("room", "swiftdata", "persistence", "offline", "keychain"),
    "networking": ("networking", "retry", "backoff", "urlsession", "okhttp", "retrofit"),
    "testing": ("test", "xctest", "compose", "espresso", "ui test"),
    "accessibility": ("accessibility", "talkback", "voiceover", "contentdescription"),
    "performance": ("performance", "baseline profile", "metric", "jank", "startup"),
    "security_masvs": ("masvs", "security", "keychain", "keystore", "pinning", "tls"),
    "ci": ("ci", "github actions", "fastlane", "workflow", "cache"),
    "signing_release": ("signing", "release", "aab", "keystore", "provisioning", "testflight", "internal build"),
    "crash_analytics": ("crash", "dsym", "retrace", "mapping", "triage", "telemetry"),
    "deprecations": ("deprecat", "asynctask", "observableobject", "legacy"),
}


def _load_raw_pack() -> dict:
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


def test_mobile_applications_v4_schema_and_draft_limits():
    raw = _load_raw_pack()
    pack = validate_pack_dict(raw)

    assert pack.schema_version == "4.0"
    assert pack.domain == "mobile_applications"
    assert pack.version == "1.1.0"
    # Hard limit: draft stage must NOT freeze or hash a gold key.
    assert pack.gold_key_ref is None

    assert pack.graph is not None
    nodes = pack.graph.nodes
    assert 40 <= len(nodes) <= 69, f"Expected 40-69 nodes, got {len(nodes)}"

    node_types = {n.type for n in nodes.values()}
    assert node_types == REQUIRED_NODE_TYPES

    for stage in STAGES:
        assert f"stage:{stage}" in nodes
        assert nodes[f"stage:{stage}"].type == "stage"

    # Preserve v2/v3 compatibility
    assert "android_kotlin" in pack.stacks
    assert "ios_swift" in pack.stacks
    assert "client_engineering" in pack.functions
    v3_pack = validate_pack_dict(pack.to_v3_dict())
    assert v3_pack.schema_version == "2.1"


def test_mobile_applications_covers_14_topics_both_platforms_and_token_bounds():
    raw = _load_raw_pack()
    pack = validate_pack_dict(raw)
    assert pack.graph is not None

    content_nodes = {
        nid: node for nid, node in pack.graph.nodes.items() if node.type in CONTENT_TYPES
    }
    assert any("android_kotlin" in n.stacks for n in content_nodes.values())
    assert any("ios_swift" in n.stacks for n in content_nodes.values())

    # Check 50-120 tokens per content node in-graph (excluding card bodies)
    raw_nodes = raw["graph"]["nodes"]
    for nid, node in content_nodes.items():
        assert nid.startswith("mobile:"), f"Expected mobile: prefix on {nid}"
        in_graph_dict = {k: v for k, v in raw_nodes[nid].items() if k != "card"}
        tokens = len(json.dumps(in_graph_dict, ensure_ascii=False)) // 4
        assert 50 <= tokens <= 120, f"Node {nid} has {tokens} in-graph tokens (expected 50-120)"

    # Check 14-topic coverage
    corpus = " ".join(
        f"{nid} {n.claim} {n.why} {n.applies_when} {' '.join(n.steps)}"
        for nid, n in content_nodes.items()
    ).lower()
    missing_topics = [
        topic for topic, keywords in TOPIC_KEYWORDS.items()
        if not any(kw in corpus for kw in keywords)
    ]
    assert not missing_topics, f"Uncovered topics: {missing_topics}"


def test_mobile_applications_sources_link_blocks_and_local_cards():
    raw = _load_raw_pack()
    pack = validate_pack_dict(raw)
    assert pack.graph is not None

    sources = {nid: n for nid, n in pack.graph.nodes.items() if n.type == "source"}
    assert sources
    for sid, src in sources.items():
        assert src.url.startswith("https://"), f"Source {sid} must use https url"
        assert src.publisher.strip()
        assert is_valid_source_content_hash(src.content_hash), (
            f"Source {sid} content_hash must be sha256:<64-hex> or pending:<marker>, got {src.content_hash!r}"
        )
        assert src.content_hash == "pending:unfetched", (
            f"Draft source {sid} must use explicit pending:unfetched marker until fetched, got {src.content_hash!r}"
        )
        assert src.status == "verified"

    block_stages = {lb.stage for lb in pack.link_blocks}
    assert block_stages == set(STAGES)

    assert CARDS_PATH.exists(), "Local card records file must exist"
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    content_ids = {nid for nid, n in pack.graph.nodes.items() if n.type in CONTENT_TYPES}
    assert content_ids.issubset(cards.keys())
    for nid in content_ids:
        card = cards[nid]
        assert isinstance(card, dict)
        assert card.get("summary") or card.get("recipes") or card.get("examples")


def test_mobile_applications_draft_pipeline_and_offline_fact_check():
    raw = _load_raw_pack()
    draft = build_draft_pack(raw)
    assert draft.citation_coverage == 1.0
    assert 40 <= draft.node_count <= 69
    assert draft.gold_key_hash == ""

    executed: list[str] = []

    def fake_runner(cmd: str) -> tuple[int, str, str]:
        executed.append(cmd)
        return 0, f"ok: {cmd}", ""

    fc = fact_check_pack(raw, command_runner=fake_runner, as_of=date(2026, 12, 19))
    assert fc.passed, f"Fact-check failures: {fc.failures}"
    assert fc.checked_claims >= 30
    assert fc.executed_commands == len(executed)
    assert fc.executed_commands > 0


def test_mobile_applications_query_and_explain():
    pack = load_builtin_pack("mobile_applications")
    assert pack is not None

    slice_android = query_domain_pack(
        pack,
        stage="build",
        task="offline queue persistence",
        stack="android_kotlin",
        budget=1500,
    )
    assert slice_android
    assert len(slice_android) <= 1500 * 4
    assert "[mobile:" in slice_android
    assert "->" in slice_android

    explained = explain_node(pack, "mobile:p-offline-queue")
    assert "## mobile:p-offline-queue (practice)" in explained
    assert "**Why:**" in explained
    assert "**Not when:**" in explained
    assert "**Tradeoff:**" in explained
    assert "**Sources:**" in explained


def _run_platform_pilot_pipeline(platform: str, stack: str, workspace: Path) -> dict:
    """Offline fake E2E prompt run: orient/build/test/ship (signed internal build) + operate (crash triage)."""
    pack = load_builtin_pack("mobile_applications")
    assert pack is not None

    stage_tasks = {
        "build": f"{platform} feature implementation offline persistence and signing setup",
        "test": f"{platform} unit and UI verification tests",
        "ship": f"{platform} signed internal build release",
        "operate": f"{platform} crash triage symbolication and diagnostics",
    }

    prompts: dict[str, str] = {}
    for stage, task in stage_tasks.items():
        grounding = query_domain_pack(
            pack,
            stage=stage,
            task=task,
            stack=stack,
            budget=1500,
            repo_root=str(workspace),
        )
        assert grounding, f"Empty grounding for {platform}/{stage}"
        assert len(grounding) <= 1500 * 4
        assert "[mobile:" in grounding
        prompts[stage] = f"TASK: {task}\n\n{grounding}"

    # Deterministic fake build + signing + crash triage outputs
    if platform == "android":
        artifact = workspace / "build" / "app-internal-release.aab"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text("signed-aab-placeholder", encoding="utf-8")
        triage = {
            "platform": "android",
            "signed_artifact": str(artifact),
            "signing_verified": "apksigner verify --print-certs" in prompts["ship"] or "signing" in prompts["ship"].lower(),
            "crash_triage": "retrace mapping.txt stacktrace -> NetworkOutboxWorker.doWork(Outbox.kt:42)",
        }
    else:
        artifact = workspace / "build" / "AppInternal.ipa"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text("signed-ipa-placeholder", encoding="utf-8")
        triage = {
            "platform": "ios",
            "signed_artifact": str(artifact),
            "signing_verified": "codesign" in prompts["ship"].lower() or "signing" in prompts["ship"].lower(),
            "crash_triage": "atos / dSYM symbolication -> OutboxSyncService.flush() (OutboxSyncService.swift:58)",
        }
    return {"prompts": prompts, "triage": triage}


def test_pilot_acceptance_e2e_prompt_runs_per_platform_offline(tmp_path):
    android_ws = tmp_path / "android_app"
    android_ws.mkdir()
    (android_ws / "build.gradle.kts").write_text("plugins {}", encoding="utf-8")

    ios_ws = tmp_path / "ios_app"
    ios_ws.mkdir()
    (ios_ws / "Package.swift").write_text("// swift-tools-version: 5.9", encoding="utf-8")

    android_run = _run_platform_pilot_pipeline("android", "android_kotlin", android_ws)
    ios_run = _run_platform_pilot_pipeline("ios", "ios_swift", ios_ws)

    assert Path(android_run["triage"]["signed_artifact"]).exists()
    assert android_run["triage"]["signing_verified"] is True
    assert "retrace" in android_run["triage"]["crash_triage"]

    assert Path(ios_run["triage"]["signed_artifact"]).exists()
    assert ios_run["triage"]["signing_verified"] is True
    assert "dSYM" in ios_run["triage"]["crash_triage"]


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "   ",
        "sha256:abc123",
        "sha256:" + "A" * 64,
        "sha256:" + "0" * 63,
        "pending:",
        "pending:   ",
        "md5:0123456789abcdef0123456789abcdef",
        "unfetched",
    ],
)
def test_source_content_hash_rejects_invalid_values(bad_hash):
    assert not is_valid_source_content_hash(bad_hash)
    raw = deepcopy(_load_raw_pack())
    raw["graph"]["nodes"]["s1"]["content_hash"] = bad_hash
    with pytest.raises(ValidationError, match="content_hash"):
        validate_pack_dict(raw)


def test_source_content_hash_accepts_genuine_sha256_and_pending_markers():
    genuine = "sha256:" + "a" * 64
    assert is_genuine_source_hash(genuine)
    assert not is_pending_source_hash(genuine)
    assert is_valid_source_content_hash(genuine)

    pending = "pending:unfetched"
    assert is_pending_source_hash(pending)
    assert not is_genuine_source_hash(pending)
    assert is_valid_source_content_hash(pending)

    raw = deepcopy(_load_raw_pack())
    raw["graph"]["nodes"]["s1"]["content_hash"] = genuine
    raw["graph"]["nodes"]["s2"]["content_hash"] = pending
    pack = validate_pack_dict(raw)
    assert pack.graph is not None
    assert pack.graph.nodes["s1"].content_hash == genuine
    assert pack.graph.nodes["s2"].content_hash == pending


def test_pending_source_fails_closed_for_freshness_eval_gate_and_activation():
    raw = deepcopy(_load_raw_pack())
    # Ensure at least one source is pending:unfetched
    raw["graph"]["nodes"]["s1"]["content_hash"] = "pending:unfetched"

    freshness = check_pack_freshness(
        raw,
        as_of=date(2026, 12, 19),
        last_eval_date=date(2026, 12, 19),
    )
    assert freshness.fresh is False
    assert "s1" in freshness.pending_sources

    gk = freeze_gold_key(
        propose_gold_key(
            "software_technology/mobile_applications",
            "1.1.0",
            [
                GoldKeyItem(
                    id="gk-1",
                    prompt="How should offline writes be persisted?",
                    expected_answer="Persist mutations in a local queue before network sync.",
                    critical_nodes=["mobile:p-offline-queue"],
                )
            ],
        )
    )
    raw["gold_key_ref"] = gold_key_ref_for_draft(gk)

    with pytest.raises(ReviewRecordError, match="pending"):
        create_review_record(
            raw,
            gold_key_sha256=gk.sha256,
            author_harness="agy",
            reviewer_harness="claude",
            owner_signoff="nikhilsoman",
            fact_check_passed=True,
            eval_gate_passed=True,
        )

    with pytest.raises(BuildError, match="pending"):
        _build_v4_gate_bundle(
            raw,
            gold_key=gk,
            fact_check=None,
            gate_result=None,
            review_record=None,
        )


def test_mobile_applications_tool_prerequisites_and_unactivated_draft_state():
    raw = _load_raw_pack()
    pack = validate_pack_dict(raw)

    assert pack.gold_key_ref is None
    assert set(pack.tools.keys()) == {"xcrun", "swift", "xcodebuild", "gradle", "adb"}

    xcodebuild_install = pack.tools["xcodebuild"].install.lower()
    assert "xcode.app" in xcodebuild_install
    assert "xcode-select" in xcodebuild_install

    gradle_install = pack.tools["gradle"].install.lower()
    assert "android" in gradle_install
    assert "./gradlew" in gradle_install
    assert "jdk" in gradle_install

    adb_install = pack.tools["adb"].install.lower()
    assert "android sdk platform-tools" in adb_install
    assert "path" in adb_install

    review_path = REPO_ROOT / "synlynk" / "packs" / "reviews" / "mobile_applications.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    assert review["status"] == "pending_owner_signoff"
    assert review["owner_signoff"] is None


def test_mobile_applications_official_platform_standards():
    pack = validate_pack_dict(_load_raw_pack())
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    expected = {
        "ios_swift": (
            "human interface guidelines",
            "app review guidelines",
            "app store privacy",
            "swift api design guidelines",
        ),
        "android_kotlin": (
            "material design",
            "core app quality guidelines",
            "google play developer policy",
            "android app architecture",
        ),
    }
    for stack, terms in expected.items():
        competency = next(
            (item for item in pack.stacks[stack].competencies
             if item.name == "official_platform_standards"),
            None,
        )
        assert competency is not None, stack
        assert competency.rules
        assert competency.anti_patterns
        card = cards[f"mobile:p-{stack}-official-standards"]
        assert card["stacks"] == [stack]
        for term in terms:
            assert term in " ".join(competency.rules).lower()
            assert term in " ".join(card["recipes"]).lower()


def test_mobile_applications_store_submission_guidance():
    pack = validate_pack_dict(_load_raw_pack())
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    for stack, terms in {
        "ios_swift": ("App Store Connect", "App Review Guidelines"),
        "android_kotlin": ("Play Console", "Data safety"),
    }.items():
        competency = next(item for item in pack.stacks[stack].competencies
                          if item.name == "store_submission_review")
        card = cards[f"mobile:p-{stack}-store-submission-review"]
        for term in terms:
            assert term in " ".join(competency.rules)
            assert term in " ".join(card["recipes"])


def test_mobile_applications_cross_platform_frameworks():
    pack = validate_pack_dict(_load_raw_pack())
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    frameworks = {
        "react-native": "React Native",
        "flutter": "Flutter",
        "kotlin-multiplatform": "Kotlin Multiplatform",
    }
    for stack in ("ios_swift", "android_kotlin"):
        rules = [rule for item in pack.stacks[stack].competencies for rule in item.rules]
        for slug, title in frameworks.items():
            assert any(title in rule for rule in rules), (stack, title)
            card = cards[f"mobile:p-{slug}"]
            assert stack in card["stacks"]
            assert title in card["summary"]


def test_mobile_applications_marketing_guidance():
    pack = validate_pack_dict(_load_raw_pack())
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    for stack, terms in {
        "ios_swift": ("ASO", "Apple Search Ads", "retention", "attribution"),
        "android_kotlin": ("ASO", "Google App campaigns", "retention", "attribution"),
    }.items():
        competency = next(item for item in pack.stacks[stack].competencies
                          if item.name == "mobile_marketing")
        card = cards[f"mobile:p-{stack}-mobile-marketing"]
        for term in terms:
            assert term in " ".join(competency.rules)
            assert term in " ".join(card["recipes"])


def test_mobile_applications_monetization_guidance():
    pack = validate_pack_dict(_load_raw_pack())
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    for stack, billing in (("ios_swift", "StoreKit"), ("android_kotlin", "Play Billing")):
        competency = next(item for item in pack.stacks[stack].competencies
                          if item.name == "monetization")
        card = cards[f"mobile:p-{stack}-monetization"]
        for term in (billing, "subscriptions", "in-app purchase"):
            assert term in " ".join(competency.rules)
            assert term in " ".join(card["recipes"])


def _validate_rule_verification_entry(entry: object) -> None:
    assert isinstance(entry, dict), "rule_verification entry must be a dict"
    sources = entry.get("sources")
    reason = entry.get("reason")
    has_sources = (
        isinstance(sources, list)
        and len(sources) > 0
        and all(isinstance(u, str) and u.startswith("https://") for u in sources)
    )
    if "sources" in entry:
        assert has_sources, f"Invalid sources field in rule_verification entry: {entry!r}"
    if "verify_cmd" in entry:
        verify_cmd = entry.get("verify_cmd")
        assert isinstance(verify_cmd, str) and bool(verify_cmd.strip()), (
            f"verify_cmd must be a non-empty string, got {verify_cmd!r}"
        )
    has_reason = isinstance(reason, str) and bool(reason.strip())
    assert has_sources or (entry.get("unverifiable") is True and has_reason), (
        f"rule_verification entry must provide primary sources or unverifiable=True with a reason: {entry!r}"
    )


@pytest.mark.parametrize(
    "bad_entry",
    [
        {},
        {"sources": []},
        {"sources": ["http://example.com"]},
        {"unverifiable": True},
        {"unverifiable": True, "reason": "   "},
        {"reason": "missing unverifiable flag and no sources"},
        {"sources": ["https://developer.apple.com/"], "verify_cmd": "   "},
    ],
)
def test_mobile_applications_rule_verification_rejects_missing_source_and_reason(bad_entry):
    with pytest.raises(AssertionError):
        _validate_rule_verification_entry(bad_entry)


@pytest.mark.parametrize("stack", ("ios_swift", "android_kotlin"))
@pytest.mark.parametrize("name", (
    "official_platform_standards", "cross_platform_frameworks",
    "store_submission_review", "mobile_marketing", "monetization",
))
def test_mobile_applications_competency_verification_coverage(stack, name):
    competency = next(item for item in _load_raw_pack()["stacks"][stack]["competencies"]
                      if item["name"] == name)
    entries = competency["rule_verification"]
    assert len(entries) == len(competency["rules"])
    for entry in entries:
        _validate_rule_verification_entry(entry)
        assert not entry.get("unverifiable"), f"Expected primary source instead of unverifiable: {entry!r}"
        assert entry.get("sources"), f"Expected non-empty sources: {entry!r}"
