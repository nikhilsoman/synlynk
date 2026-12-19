"""Tests for Domain Pack v4 content pipeline, fact-check, gold key, and review records."""

from __future__ import annotations

from copy import deepcopy
from datetime import date
from decimal import Decimal
import subprocess

import pytest

from synlynk.domain_pack_content import (
    MAX_SPEND_PER_PACK_VERSION,
    MAX_SPEND_PER_WEEK,
    QUARTERLY_REEVAL_DAYS,
    ContentPipelineError,
    DraftStageResult,
    FactCheckResult,
    FreshnessReport,
    GoldKey,
    GoldKeyError,
    GoldKeyItem,
    ReviewRecord,
    ReviewRecordError,
    SpendCapError,
    SpendLedger,
    assert_gold_key_hidden,
    build_draft_pack,
    check_pack_freshness,
    create_review_record,
    fact_check_pack,
    freeze_gold_key,
    gold_key_ref_for_draft,
    propose_gold_key,
    resolve_contested_item,
    verify_gold_key,
    verify_review_record,
)


def _sample_v4_pack(*, expires: str = "2027-06-18", status: str = "verified") -> dict:
    return {
        "schema_version": "4.0",
        "industry": "software_technology",
        "domain": "mobile_applications",
        "display_name": "Mobile Applications Engineering",
        "version": "1.1.0",
        "description": "Graph-first mobile grounding guidebook",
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
                    "expires": expires,
                    "content_hash": "sha256:" + "a" * 64,
                    "status": status,
                },
                "stage:build": {
                    "type": "stage",
                    "claim": "Build stage",
                },
                "mobile:t-room": {
                    "type": "tool",
                    "claim": "Use Room for local offline persistence",
                    "why": "Compile-time SQL verification",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.95,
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
                    "steps": ["Write mutation to Room outbox table"],
                    "verify": {
                        "name": "Verify offline queue",
                        "default_role": "test",
                        "required_stacks": ["android_kotlin"],
                        "verification_command": "echo ok",
                    },
                },
            },
            "edges": [
                {"source": "mobile:p-offline-queue", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-offline-queue", "target": "stage:build", "type": "applies_at", "weight": 0.9},
                {"source": "mobile:p-offline-queue", "target": "mobile:t-room", "type": "implemented_by", "weight": 0.85},
                {"source": "mobile:t-room", "target": "s12", "type": "cites", "weight": 1.0},
            ],
        },
        "tools": {
            "gradle": {
                "name": "Gradle",
                "bin": "gradle",
                "version_range": ">=8.0.0",
                "platform": ["macos", "linux"],
                "commands": [{"template": "./gradlew testDebugUnitTest", "working_directory": "."}],
                "verify_cmd": "gradle --version",
                "expected_exit": 0,
            }
        },
    }


def _sample_gold_items() -> list[GoldKeyItem]:
    return [
        GoldKeyItem(
            id="gk-1",
            prompt="How should offline writes be persisted on Android?",
            expected_answer="Use Room outbox table and WorkManager sync.",
            critical_nodes=["mobile:p-offline-queue"],
            proposed_by="claude",
            contested=False,
        ),
        GoldKeyItem(
            id="gk-2",
            prompt="When should local queue be avoided?",
            expected_answer="Strict real-time financial locks.",
            critical_nodes=["mobile:p-offline-queue"],
            proposed_by="codex",
            contested=True,
        ),
    ]


class TestGoldKeyTooling:
    def test_propose_resolve_and_freeze_gold_key(self):
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        assert isinstance(gk, GoldKey)
        assert gk.frozen is False
        assert gk.sha256 == ""

        # Cannot freeze while contested item is unresolved
        with pytest.raises(GoldKeyError, match="contested"):
            freeze_gold_key(gk)

        resolved = resolve_contested_item(gk, "gk-2", approved=True, owner="nikhilsoman", note="Agreed")
        assert resolved.items[1].resolved_by == "nikhilsoman"
        assert resolved.items[1].resolution_note == "Agreed"
        frozen = freeze_gold_key(resolved)
        assert frozen.frozen is True
        assert len(frozen.sha256) == 64
        assert verify_gold_key(frozen) is True

    def test_resolve_contested_item_refuses_non_contested_and_hashes_resolved_by(self):
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        with pytest.raises(GoldKeyError, match="not contested"):
            resolve_contested_item(gk, "gk-1", approved=True, owner="nikhilsoman")

        resolved = resolve_contested_item(gk, "gk-2", approved=True, owner="nikhilsoman", note="Agreed")
        frozen = freeze_gold_key(resolved)
        tampered = deepcopy(frozen)
        tampered.items[1].resolved_by = "other_owner"
        assert verify_gold_key(tampered) is False

    def test_rejected_contested_item_blocks_freeze(self):
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        rejected = resolve_contested_item(gk, "gk-2", approved=False, owner="nikhilsoman")
        with pytest.raises(GoldKeyError, match="contested"):
            freeze_gold_key(rejected)

    def test_tampered_frozen_gold_key_fails_verification(self):
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        gk = resolve_contested_item(gk, "gk-2", approved=True, owner="nikhilsoman")
        frozen = freeze_gold_key(gk)
        tampered = deepcopy(frozen)
        tampered.items[0].expected_answer = "Altered answer"
        assert verify_gold_key(tampered) is False

    def test_gold_key_hidden_from_draft_only_hash_visible(self):
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        gk = resolve_contested_item(gk, "gk-2", approved=True, owner="nikhilsoman")
        frozen = freeze_gold_key(gk)

        ref = gold_key_ref_for_draft(frozen)
        assert ref["sha256"] == frozen.sha256
        assert "items" not in ref
        assert "expected_answer" not in ref

        draft = _sample_v4_pack()
        draft["gold_key_ref"] = ref
        assert_gold_key_hidden(draft, frozen)

        # Leaking gold key content or answers in draft fails Invariant 3
        leaky_draft = deepcopy(draft)
        leaky_draft["gold_key_ref"] = {"sha256": frozen.sha256, "items": [{"id": "gk-1"}]}
        with pytest.raises(GoldKeyError, match="hidden"):
            assert_gold_key_hidden(leaky_draft, frozen)

        leaky_text = deepcopy(draft)
        leaky_text["description"] = "Use Room outbox table and WorkManager sync."
        with pytest.raises(GoldKeyError, match="hidden"):
            assert_gold_key_hidden(leaky_text, frozen)


class TestDraftPipeline:
    def test_build_draft_pack_validates_and_hashes(self):
        gk = freeze_gold_key(
            resolve_contested_item(
                propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items()),
                "gk-2",
                approved=True,
                owner="nikhilsoman",
            )
        )
        ref = gold_key_ref_for_draft(gk)
        result = build_draft_pack(_sample_v4_pack(), gold_key_ref=ref)
        assert isinstance(result, DraftStageResult)
        assert result.gold_key_hash == gk.sha256
        assert result.citation_coverage == 1.0
        assert result.node_count == 4
        assert result.source_count == 1
        assert len(result.pack_digest) == 64

    def test_build_draft_pack_with_extractor(self):
        def fake_extractor(sources):
            pack = _sample_v4_pack()
            pack["description"] = f"Extracted from {len(sources)} sources"
            return pack

        result = build_draft_pack(
            {},
            extractor=fake_extractor,
            source_inputs=["https://developer.android.com"],
        )
        assert result.pack_dict["description"] == "Extracted from 1 sources"

    def test_build_draft_rejects_uncited_node(self):
        pack = _sample_v4_pack()
        pack["graph"]["edges"] = [
            edge for edge in pack["graph"]["edges"]
            if not (edge["source"] == "mobile:t-room" and edge["type"] == "cites")
        ]
        with pytest.raises(ContentPipelineError, match="cites"):
            build_draft_pack(pack)

    def test_build_draft_pack_with_gold_key_enforces_verification_and_hiding(self):
        gk_unfrozen = resolve_contested_item(
            propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items()),
            "gk-2",
            approved=True,
            owner="nikhilsoman",
        )
        with pytest.raises(GoldKeyError, match="frozen"):
            build_draft_pack(_sample_v4_pack(), gold_key=gk_unfrozen)

        frozen = freeze_gold_key(gk_unfrozen)
        result = build_draft_pack(_sample_v4_pack(), gold_key=frozen)
        assert result.gold_key_hash == frozen.sha256

        leaky_pack = _sample_v4_pack()
        leaky_pack["description"] = "Use Room outbox table and WorkManager sync."
        with pytest.raises(GoldKeyError, match="hidden"):
            build_draft_pack(leaky_pack, gold_key=frozen)

        with pytest.raises(GoldKeyError, match="does not match"):
            build_draft_pack(
                _sample_v4_pack(),
                gold_key_ref={"pack_id": "x/y", "pack_version": "0.0.1", "sha256": "deadbeef"},
                gold_key=frozen,
            )


class TestFactCheckStage:
    def test_fact_check_passes_with_verified_sources_and_commands(self):
        executed: list[str] = []

        def runner(cmd: str) -> tuple[int, str, str]:
            executed.append(cmd)
            return (0, "ok", "")

        def source_verifier(node, source) -> tuple[bool, str]:
            return (True, "supported")

        result = fact_check_pack(
            _sample_v4_pack(),
            command_runner=runner,
            source_verifier=source_verifier,
            as_of=date(2026, 12, 18),
        )
        assert isinstance(result, FactCheckResult)
        assert result.passed is True
        assert result.checked_claims == 2
        assert result.executed_commands == 2
        assert "gradle --version" in executed
        assert "echo ok" in executed

    def test_fact_check_fails_on_expired_or_drifted_source(self):
        expired_pack = _sample_v4_pack(expires="2026-12-01", status="verified")
        res_expired = fact_check_pack(
            expired_pack,
            command_runner=lambda cmd: (0, "", ""),
            as_of=date(2026, 12, 18),
        )
        assert res_expired.passed is False
        assert any("expired" in f.lower() for f in res_expired.failures)

        drifted_pack = _sample_v4_pack(status="drifted")
        res_drifted = fact_check_pack(
            drifted_pack,
            command_runner=lambda cmd: (0, "", ""),
            as_of=date(2026, 12, 18),
        )
        assert res_drifted.passed is False
        assert any("drifted" in f.lower() for f in res_drifted.failures)

    def test_fact_check_fails_when_verify_cmd_returns_unexpected_exit(self):
        result = fact_check_pack(
            _sample_v4_pack(),
            command_runner=lambda cmd: (1, "", "boom") if "gradle" in cmd else (0, "", ""),
            as_of=date(2026, 12, 18),
        )
        assert result.passed is False
        assert any("gradle" in f for f in result.failures)

    def test_fact_check_converts_command_timeout_into_failure(self):
        def timeout_runner(cmd: str) -> tuple[int, str, str]:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=30)

        result = fact_check_pack(
            _sample_v4_pack(),
            command_runner=timeout_runner,
            as_of=date(2026, 12, 18),
        )
        assert result.passed is False
        assert result.executed_commands == 2
        assert len(result.failures) == 2
        assert all("timed out" in f.lower() for f in result.failures)


class TestReviewRecordAndDigestPinning:
    def _frozen_gk(self) -> GoldKey:
        gk = propose_gold_key("software_technology/mobile_applications", "1.1.0", _sample_gold_items())
        return freeze_gold_key(resolve_contested_item(gk, "gk-2", approved=True, owner="nikhilsoman"))

    def test_create_and_verify_digest_pinned_review_record(self):
        gk = self._frozen_gk()
        pack = _sample_v4_pack()
        pack["gold_key_ref"] = gold_key_ref_for_draft(gk)

        record = create_review_record(
            pack,
            gold_key_sha256=gk.sha256,
            author_harness="agy",
            reviewer_harness="claude",
            owner_signoff="nikhilsoman",
            fact_check_passed=True,
            eval_gate_passed=True,
            eval_metrics={"rubric_gain": 12.5, "blind_win_rate": 0.75},
        )
        assert isinstance(record, ReviewRecord)
        assert verify_review_record(record, pack, gold_key_sha256=gk.sha256) is True

        # Any digest change invalidates the review record (gate must rerun)
        modified = deepcopy(pack)
        modified["graph"]["nodes"]["mobile:t-room"]["claim"] = "Changed claim"
        assert verify_review_record(record, modified, gold_key_sha256=gk.sha256) is False

    def test_same_harness_review_rejected(self):
        gk = self._frozen_gk()
        pack = _sample_v4_pack()
        pack["gold_key_ref"] = gold_key_ref_for_draft(gk)

        with pytest.raises(ReviewRecordError, match="cross-harness"):
            create_review_record(
                pack,
                gold_key_sha256=gk.sha256,
                author_harness="agy",
                reviewer_harness="agy",
                owner_signoff="nikhilsoman",
                fact_check_passed=True,
                eval_gate_passed=True,
            )

    def test_builtin_pack_gets_no_exemption(self):
        gk = self._frozen_gk()
        pack = _sample_v4_pack()
        pack["gold_key_ref"] = gold_key_ref_for_draft(gk)

        with pytest.raises(ReviewRecordError, match="gate"):
            create_review_record(
                pack,
                gold_key_sha256=gk.sha256,
                author_harness="agy",
                reviewer_harness="claude",
                owner_signoff="nikhilsoman",
                fact_check_passed=True,
                eval_gate_passed=False,
                is_builtin=True,
            )

        record = create_review_record(
            pack,
            gold_key_sha256=gk.sha256,
            author_harness="agy",
            reviewer_harness="claude",
            owner_signoff="nikhilsoman",
            fact_check_passed=True,
            eval_gate_passed=True,
            is_builtin=True,
        )
        assert record.is_builtin is True
        assert verify_review_record(record, pack, gold_key_sha256=gk.sha256) is True

    def test_review_record_rejects_mismatched_gold_key_ref_pack_metadata(self):
        other_gk = freeze_gold_key(
            resolve_contested_item(
                propose_gold_key("software_technology/other_domain", "9.9.9", _sample_gold_items()),
                "gk-2",
                approved=True,
                owner="nikhilsoman",
            )
        )
        pack = _sample_v4_pack()
        pack["gold_key_ref"] = gold_key_ref_for_draft(other_gk)

        with pytest.raises(ReviewRecordError, match="pack_id"):
            create_review_record(
                pack,
                gold_key_sha256=other_gk.sha256,
                author_harness="agy",
                reviewer_harness="claude",
                owner_signoff="nikhilsoman",
                fact_check_passed=True,
                eval_gate_passed=True,
            )

        # Even if a ReviewRecord were constructed for the pack, verify_review_record rejects mismatched gold_key_ref
        valid_gk = self._frozen_gk()
        valid_pack = _sample_v4_pack()
        valid_pack["gold_key_ref"] = gold_key_ref_for_draft(valid_gk)
        record = create_review_record(
            valid_pack,
            gold_key_sha256=valid_gk.sha256,
            author_harness="agy",
            reviewer_harness="claude",
            owner_signoff="nikhilsoman",
            fact_check_passed=True,
            eval_gate_passed=True,
        )
        mismatched_pack = _sample_v4_pack()
        mismatched_pack["gold_key_ref"] = gold_key_ref_for_draft(other_gk)
        assert verify_review_record(record, mismatched_pack, gold_key_sha256=other_gk.sha256) is False


class TestSpendCapsAndFreshness:
    def test_spend_caps_enforce_per_version_and_weekly_limits(self):
        assert MAX_SPEND_PER_PACK_VERSION == Decimal("5.00")
        assert MAX_SPEND_PER_WEEK == Decimal("25.00")

        ledger = SpendLedger()
        ledger.record("software_technology/mobile_applications", "1.1.0", "3.50", when=date(2026, 12, 14))
        with pytest.raises(SpendCapError, match="pack version"):
            ledger.record("software_technology/mobile_applications", "1.1.0", "2.00", when=date(2026, 12, 15))

        # Different versions within the same week share the $25 weekly cap
        for i in range(4):
            ledger.record("software_technology/other", f"1.0.{i}", "5.00", when=date(2026, 12, 15))
        with pytest.raises(SpendCapError, match="weekly"):
            ledger.record("software_technology/another", "1.0.0", "2.00", when=date(2026, 12, 16))

    def test_freshness_check_detects_expiry_drift_and_quarterly_reeval(self):
        assert QUARTERLY_REEVAL_DAYS == 90
        pack = _sample_v4_pack(expires="2027-06-18", status="verified")
        fresh = check_pack_freshness(
            pack,
            as_of=date(2026, 12, 18),
            last_eval_date=date(2026, 12, 1),
        )
        assert isinstance(fresh, FreshnessReport)
        assert fresh.fresh is True
        assert fresh.needs_reeval is False

        stale = check_pack_freshness(
            _sample_v4_pack(expires="2026-12-01", status="drifted"),
            as_of=date(2026, 12, 18),
            last_eval_date=date(2026, 9, 1),
        )
        assert stale.fresh is False
        assert stale.expired_sources == ["s12"]
        assert stale.drifted_sources == ["s12"]
        assert stale.needs_reeval is True

        never_evaluated = check_pack_freshness(
            pack,
            as_of=date(2026, 12, 18),
            last_eval_date=None,
        )
        assert never_evaluated.fresh is False
        assert never_evaluated.needs_reeval is True
