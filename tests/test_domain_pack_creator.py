"""Tests for Domain Pack v4 Creator pipeline, gold-key gate, and activation."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from synlynk import domain_pack_activation as gate
from synlynk.domain_pack_content import (
    GoldKey,
    GoldKeyItem,
    ReviewRecord,
    SpendLedger,
    freeze_gold_key,
    propose_gold_key,
)
from synlynk.domain_pack_eval import AbRequest, ArmResponse, GradeRequest, GradeResult
from test_domain_pack_activation import attested_job, workspace


def _v4_pack_dict(
    version: str = "1.1.0",
    *,
    domain: str = "mobile_applications",
    status: str = "verified",
    expires: str = "2099-01-01",
) -> dict:
    return {
        "schema_version": "4.0",
        "industry": "software_technology",
        "domain": domain,
        "display_name": "Mobile Applications Engineering",
        "version": version,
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
                    "content_hash": "sha256:" + hashlib.sha256(b"offline-guide-v1").hexdigest(),
                    "status": status,
                },
                "stage:build": {
                    "type": "stage",
                    "claim": "Build stage",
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
                "mobile:ap-ui-retry": {
                    "type": "anti_pattern",
                    "claim": "Avoid unbounded synchronous retries on UI thread",
                    "why": "Causes ANRs and battery drain",
                    "not_when": "Never on main thread",
                    "tradeoff": "Async backoff adds state tracking",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.9,
                    "criticality": 0.9,
                },
            },
            "edges": [
                {"source": "mobile:p-offline-queue", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:p-offline-queue", "target": "stage:build", "type": "applies_at", "weight": 1.0},
                {"source": "mobile:ap-ui-retry", "target": "s12", "type": "cites", "weight": 1.0},
                {"source": "mobile:ap-ui-retry", "target": "stage:build", "type": "applies_at", "weight": 1.0},
            ],
        },
        "link_blocks": [
            {
                "stage": "build",
                "links": [
                    {
                        "source_id": "s12",
                        "title": "Android Offline Guide",
                        "url": "https://developer.android.com/topic/architecture/data-layer/offline-first",
                        "anchor": "3",
                    }
                ],
            }
        ],
        "tools": {
            "room_cli": {
                "name": "Room",
                "bin": "gradle",
                "verify_cmd": "echo room-ok",
                "expected_exit": 0,
            }
        },
    }


def _frozen_gold_key(version: str = "1.1.0", *, domain: str = "mobile_applications") -> GoldKey:
    items = [
        GoldKeyItem(
            id=f"gk-{idx:02d}",
            prompt=f"How should we handle offline queue writes and avoid UI thread retry #{idx}?",
            expected_answer=f"Persist mutations in a local offline queue #{idx}",
            critical_nodes=["mobile:p-offline-queue", "mobile:ap-ui-retry"],
        )
        for idx in range(1, 13)
    ]
    proposed = propose_gold_key(f"software_technology/{domain}", version, items)
    return freeze_gold_key(proposed)


def _fake_runner(req: AbRequest) -> ArmResponse:
    if req.arm == "with_pack":
        return ArmResponse(
            answer=f"PACK_ANSWER: Use local offline queue. Context={req.context[:40]}",
            model=req.model,
            context_tokens=800,
            cost_usd=Decimal("0.01"),
        )
    return ArmResponse(
        answer="BASELINE_ANSWER: Retry directly in UI.",
        model=req.model,
        context_tokens=0,
        cost_usd=Decimal("0.01"),
    )


def _passing_grader(req: GradeRequest) -> GradeResult:
    a_is_pack = "PACK_ANSWER" in req.answer_a
    if a_is_pack:
        return GradeResult(verdict_a="correct", verdict_b="incorrect", score_a=90.0, score_b=50.0, winner="a")
    return GradeResult(verdict_a="incorrect", verdict_b="correct", score_a=50.0, score_b=90.0, winner="b")


def _failing_grader(req: GradeRequest) -> GradeResult:
    return GradeResult(verdict_a="incorrect", verdict_b="incorrect", score_a=40.0, score_b=40.0, winner="tie")


def test_creator_drafts_v4_evaluates_gate_and_activates(workspace):
    from synlynk.domain_pack_creator import BuildRequest, create_v4_pack, digest

    db = gate.enroll(workspace)
    gold_key = _frozen_gold_key("1.1.0", domain="v4_custom_domain")
    extracted = _v4_pack_dict("1.1.0", domain="v4_custom_domain")
    extractor_calls = []

    def fake_extractor(sources):
        extractor_calls.append(sources)
        return extracted

    def fake_cmd(cmd: str):
        return 0, "ok", ""

    result = create_v4_pack(
        workspace,
        source_inputs={"urls": ["https://developer.android.com/topic/architecture/data-layer/offline-first"]},
        gold_key=gold_key,
        job_id="draft-v4-1",
        model="gpt-5",
        author_harness="codex",
        reviewer_harness="claude",
        owner_signoff="nikhil",
        extractor=fake_extractor,
        command_runner=fake_cmd,
        runner=_fake_runner,
        grader=_passing_grader,
        as_of=date(2026, 12, 19),
    )

    assert len(extractor_calls) == 1
    assert result.draft.gold_key_hash == gold_key.sha256
    assert result.fact_check.passed is True
    assert result.gate_result.passed is True
    assert result.review_record.pack_digest == result.draft.pack_digest
    assert result.review_record.gold_key_sha256 == gold_key.sha256

    # Complete owner-OS-account approval and fail-closed activation
    binding = gate.review_binding(workspace, result.revision)
    attested_job(db, "draft-v4-1", binding, role="dev", harness="codex", model="gpt-5")
    attested_job(db, "review-v4-1", binding, role="qa", harness="claude", model="sonnet")
    gate.approve(workspace, result.revision, "review-v4-1")
    active_rev = gate.activate(workspace, result.revision)

    resolved = gate.resolve(workspace)
    assert resolved.revision == active_rev
    assert resolved.generation["artifact"]["pack"]["schema_version"] == "4.0"
    assert resolved.generation["artifact"]["pack"]["gold_key_ref"]["sha256"] == gold_key.sha256


def test_creator_fails_closed_without_frozen_gold_key(workspace):
    from synlynk.domain_pack_creator import BuildError, create_v4_pack

    gate.enroll(workspace)
    unfrozen = propose_gold_key(
        "software_technology/mobile_applications",
        "1.1.0",
        [GoldKeyItem(id="gk-01", prompt="How?", expected_answer="Use queue", critical_nodes=["mobile:p-offline-queue"])],
    )
    with pytest.raises(BuildError, match="frozen|gold key"):
        create_v4_pack(
            workspace,
            raw_pack=_v4_pack_dict("1.1.0"),
            gold_key=unfrozen,
            job_id="draft-unfrozen",
            model="gpt-5",
            author_harness="codex",
            reviewer_harness="claude",
            owner_signoff="nikhil",
            command_runner=lambda _c: (0, "ok", ""),
            runner=_fake_runner,
            grader=_passing_grader,
        )


def test_creator_fails_closed_when_release_gate_fails_even_for_builtin(workspace):
    from synlynk.domain_pack_creator import BuildError, create_v4_pack

    gate.enroll(workspace)
    gold_key = _frozen_gold_key("1.1.0")
    with pytest.raises(BuildError, match="gate|Release gate"):
        create_v4_pack(
            workspace,
            raw_pack=_v4_pack_dict("1.1.0"),
            gold_key=gold_key,
            job_id="draft-builtin-fail",
            model="gpt-5",
            author_harness="codex",
            reviewer_harness="claude",
            owner_signoff="nikhil",
            is_builtin=True,
            command_runner=lambda _c: (0, "ok", ""),
            runner=_fake_runner,
            grader=_failing_grader,
            as_of=date(2026, 12, 19),
        )


def test_creator_validate_fails_closed_on_v4_without_gate_and_review(workspace):
    from synlynk.domain_pack_creator import BuildError, BuildRequest, digest, stage, validate

    gate.enroll(workspace)
    pack = _v4_pack_dict("1.1.0")
    req = BuildRequest(
        candidate=pack,
        lock=[{"id": "software_technology/mobile_applications", "version": "1.1.0", "sha256": digest(pack)}],
    )
    rev = stage(workspace, req, "draft-raw-v4")
    with pytest.raises(BuildError, match="v4|gold|gate|review"):
        validate(workspace, rev)


def test_creator_tampered_v4_gate_blocks_activation(workspace):
    from synlynk.domain_pack_creator import _folder, create_v4_pack

    db = gate.enroll(workspace)
    gold_key = _frozen_gold_key("1.1.0", domain="v4_tamper_domain")
    extracted = _v4_pack_dict("1.1.0", domain="v4_tamper_domain")

    result = create_v4_pack(
        workspace,
        raw_pack=extracted,
        gold_key=gold_key,
        job_id="draft-v4-tamper",
        model="gpt-5",
        author_harness="codex",
        reviewer_harness="claude",
        owner_signoff="nikhil",
        command_runner=lambda _c: (0, "ok", ""),
        runner=_fake_runner,
        grader=_passing_grader,
        as_of=date(2026, 12, 19),
    )
    binding = gate.review_binding(workspace, result.revision)
    attested_job(db, "draft-v4-tamper", binding, role="dev", harness="codex", model="gpt-5")
    attested_job(db, "review-v4-tamper", binding, role="qa", harness="claude", model="sonnet")
    gate.approve(workspace, result.revision, "review-v4-tamper")

    # Tamper with v4_gate in the validation record before activation
    val_path = _folder(workspace, "validation") / f"{result.revision}.json"
    val_data = json.loads(val_path.read_bytes())
    val_data["v4_gate"]["eval_gate_passed"] = False
    val_path.write_bytes(json.dumps(val_data).encode("utf-8"))

    with pytest.raises(gate.GateError, match="v4 gate|fact-check|release gate|digest"):
        gate.activate(workspace, result.revision)


def test_creator_fails_closed_when_fact_check_fails(workspace):
    from synlynk.domain_pack_creator import BuildError, create_v4_pack

    gate.enroll(workspace)
    gold_key = _frozen_gold_key("1.1.0", domain="v4_fc_domain")
    extracted = _v4_pack_dict("1.1.0", domain="v4_fc_domain")

    with pytest.raises(BuildError, match="fact-check"):
        create_v4_pack(
            workspace,
            raw_pack=extracted,
            gold_key=gold_key,
            job_id="draft-v4-fc-fail",
            model="gpt-5",
            author_harness="codex",
            reviewer_harness="claude",
            owner_signoff="nikhil",
            command_runner=lambda _c: (1, "", "verify failed"),
            runner=_fake_runner,
            grader=_passing_grader,
            as_of=date(2026, 12, 19),
        )
