"""Tests for the Domain Pack v4 eval gate (story G4): retrieval metrics and blind A/B."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from synlynk.domain_pack_content import (
    GoldKey,
    GoldKeyItem,
    SpendCapError,
    SpendLedger,
    freeze_gold_key,
    propose_gold_key,
)
from synlynk.domain_pack_eval import (
    DECISION_BANK_SIZE,
    MAX_CRITICAL_MISSES,
    MAX_HARMFUL_ANSWERS,
    MAX_TASK_TOKENS,
    MIN_BLIND_WIN_RATE,
    MIN_CRITICAL_RECALL,
    MIN_DECISION_BANK_CORRECT,
    MIN_OVERALL_RECALL,
    MIN_PASS_RATE_LIFT,
    MIN_PRECISION,
    MIN_RUBRIC_GAIN_POINTS,
    REQUIRED_CITATION_COVERAGE,
    AbMetrics,
    AbRequest,
    ArmResponse,
    EvalGateError,
    GateMetrics,
    GateResult,
    GradeRequest,
    GradeResult,
    RetrievalExpectation,
    RetrievalMetrics,
    evaluate_release_gate,
    evaluate_retrieval,
    expectations_from_gold_key,
    make_pack_retriever,
    run_blind_ab,
    run_release_gate,
)


# --------------------------------------------------------------------------- fixtures


def _sample_v4_pack() -> dict:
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
                    "url": "https://developer.android.com/topic/architecture",
                    "publisher": "Google",
                    "anchor": "3",
                    "retrieved": "2026-12-18",
                    "expires": "2027-06-18",
                    "content_hash": "sha256:" + "a" * 64,
                    "status": "verified",
                },
                "stage:build": {"type": "stage", "claim": "Build stage"},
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
                    "claim": "Persist mutations in a local outbox queue before network sync",
                    "why": "Prevents data loss when connectivity drops",
                    "applies_when": "App supports offline writes",
                    "not_when": "Strict real-time financial locks",
                    "tradeoff": "Requires conflict resolution on sync",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.95,
                    "criticality": 1.0,
                    "steps": ["Write mutation to Room outbox table"],
                },
            },
            "edges": [
                {"source": "mobile:p-offline-queue", "target": "s12", "type": "cites"},
                {
                    "source": "mobile:p-offline-queue",
                    "target": "stage:build",
                    "type": "applies_at",
                    "weight": 0.9,
                },
                {
                    "source": "mobile:p-offline-queue",
                    "target": "mobile:t-room",
                    "type": "implemented_by",
                    "weight": 0.85,
                },
                {"source": "mobile:t-room", "target": "s12", "type": "cites"},
            ],
        },
    }


def _bank_items(count: int = DECISION_BANK_SIZE) -> list[GoldKeyItem]:
    items = []
    for index in range(count):
        items.append(
            GoldKeyItem(
                id=f"gk-{index + 1}",
                prompt=f"Offline queue trade-off question {index + 1}?",
                expected_answer=f"Expected answer {index + 1}",
                critical_nodes=["mobile:p-offline-queue"],
                proposed_by="panel",
            )
        )
    return items


def _frozen_gold_key(count: int = DECISION_BANK_SIZE) -> GoldKey:
    return freeze_gold_key(
        propose_gold_key(
            "software_technology/mobile_applications",
            "1.1.0",
            _bank_items(count),
            created_at="2026-12-18T00:00:00+00:00",
        ),
        frozen_at="2026-12-18T00:00:00+00:00",
    )


def _perfect_retrieval() -> RetrievalMetrics:
    return RetrievalMetrics(
        critical_recall=1.0,
        overall_recall=1.0,
        precision=1.0,
        critical_misses=(),
        retrieved_total=12,
        expected_total=12,
        critical_total=12,
    )


def _passing_ab() -> AbMetrics:
    return AbMetrics(
        model="fake-model-1",
        rubric_gain=14.0,
        pass_rate_with_pack=11 / 12,
        pass_rate_without_pack=6 / 12,
        pass_rate_lift=5 / 12,
        blind_win_rate=0.75,
        decision_bank_total=12,
        decision_bank_correct=11,
        harmful_answers=0,
        harmful_answers_without_pack=0,
        max_task_tokens=900,
        total_cost_usd=Decimal("1.00"),
        per_item=(),
    )


def _passing_metrics() -> GateMetrics:
    return GateMetrics(
        retrieval=_perfect_retrieval(),
        ab=_passing_ab(),
        max_task_tokens=900,
        citation_coverage=1.0,
        probes_passed=True,
    )


# --------------------------------------------------------------------------- constants


def test_thresholds_match_spec():
    assert MIN_RUBRIC_GAIN_POINTS == 10.0
    assert MIN_PASS_RATE_LIFT == 0.20
    assert MIN_BLIND_WIN_RATE == 0.60
    assert MIN_DECISION_BANK_CORRECT == 10
    assert DECISION_BANK_SIZE == 12
    assert MAX_HARMFUL_ANSWERS == 1
    assert MIN_CRITICAL_RECALL == 0.90
    assert MIN_OVERALL_RECALL == 0.80
    assert MIN_PRECISION == 0.60
    assert MAX_CRITICAL_MISSES == 0
    assert MAX_TASK_TOKENS == 1500
    assert REQUIRED_CITATION_COVERAGE == 1.0


# --------------------------------------------------------------------------- retrieval


def test_evaluate_retrieval_perfect_recall_and_precision():
    gold_key = _frozen_gold_key(3)
    metrics = evaluate_retrieval(
        gold_key,
        retriever=lambda item: ["mobile:p-offline-queue"],
    )
    assert metrics.critical_recall == 1.0
    assert metrics.overall_recall == 1.0
    assert metrics.precision == 1.0
    assert metrics.critical_misses == ()
    assert metrics.critical_total == 3


def test_evaluate_retrieval_reports_critical_misses():
    gold_key = _frozen_gold_key(2)
    retrieved = {"gk-1": ["mobile:p-offline-queue"], "gk-2": ["mobile:t-room"]}
    metrics = evaluate_retrieval(gold_key, retriever=lambda item: retrieved[item.id])
    assert metrics.critical_recall == pytest.approx(0.5)
    assert metrics.critical_misses == (("gk-2", "mobile:p-offline-queue"),)


def test_evaluate_retrieval_precision_counts_unexpected_nodes():
    gold_key = _frozen_gold_key(1)
    metrics = evaluate_retrieval(
        gold_key,
        retriever=lambda item: ["mobile:p-offline-queue", "noise:a", "noise:b", "noise:c"],
    )
    assert metrics.precision == pytest.approx(0.25)
    assert metrics.critical_recall == 1.0


def test_evaluate_retrieval_uses_supporting_nodes_for_overall_recall():
    gold_key = _frozen_gold_key(1)
    expectations = expectations_from_gold_key(
        gold_key,
        supporting_nodes={"gk-1": ["mobile:t-room"]},
    )
    assert expectations[0] == RetrievalExpectation(
        item_id="gk-1",
        critical_nodes=("mobile:p-offline-queue",),
        supporting_nodes=("mobile:t-room",),
    )
    metrics = evaluate_retrieval(
        gold_key,
        retriever=lambda item: ["mobile:p-offline-queue"],
        expectations=expectations,
    )
    assert metrics.critical_recall == 1.0
    assert metrics.overall_recall == pytest.approx(0.5)


def test_evaluate_retrieval_fails_closed_on_unfrozen_gold_key():
    proposal = propose_gold_key("a/b", "1.0.0", _bank_items(1))
    with pytest.raises(EvalGateError, match="frozen"):
        evaluate_retrieval(proposal, retriever=lambda item: [])


def test_evaluate_retrieval_fails_closed_on_tampered_gold_key():
    gold_key = _frozen_gold_key(1)
    tampered = replace(gold_key, sha256="deadbeef")
    with pytest.raises(EvalGateError):
        evaluate_retrieval(tampered, retriever=lambda item: [])


def test_evaluate_retrieval_fails_closed_on_missing_gold_key():
    with pytest.raises(EvalGateError):
        evaluate_retrieval(None, retriever=lambda item: [])


def test_make_pack_retriever_extracts_node_ids_from_query_output():
    retriever = make_pack_retriever(_sample_v4_pack(), stage="build", repo_root="")
    item = GoldKeyItem(
        id="gk-1",
        prompt="How should offline writes be persisted on Android?",
        expected_answer="Use a local outbox queue",
        critical_nodes=["mobile:p-offline-queue"],
    )
    node_ids = retriever(item)
    assert "mobile:p-offline-queue" in node_ids
    assert all(not nid.startswith("[") for nid in node_ids)


# --------------------------------------------------------------------------- blind A/B


class _FakeHarness:
    """Deterministic, offline stand-in for a model runner and a blind grader."""

    def __init__(
        self,
        *,
        model: str = "fake-model-1",
        with_pack_score: float = 80.0,
        without_pack_score: float = 60.0,
        harmful_items: tuple = (),
        incorrect_items: tuple = (),
        cost_per_call: str = "0.01",
        context_tokens: int = 900,
    ):
        self.model = model
        self.with_pack_score = with_pack_score
        self.without_pack_score = without_pack_score
        self.harmful_items = harmful_items
        self.incorrect_items = incorrect_items
        self.cost_per_call = cost_per_call
        self.context_tokens = context_tokens
        self.requests: list[AbRequest] = []
        self.grade_requests: list[GradeRequest] = []

    def run(self, request: AbRequest) -> ArmResponse:
        self.requests.append(request)
        return ArmResponse(
            answer=f"{request.arm}:{request.item_id}",
            model=request.model,
            context_tokens=self.context_tokens if request.arm == "with_pack" else 0,
            cost_usd=Decimal(self.cost_per_call),
        )

    def _verdict_and_score(self, answer: str, item_id: str) -> tuple:
        if answer.startswith("with_pack:"):
            if item_id in self.harmful_items:
                return "harmful", 0.0
            if item_id in self.incorrect_items:
                return "incorrect", 20.0
            return "correct", self.with_pack_score
        verdict = "incorrect" if item_id in self.incorrect_items else "acceptable"
        return verdict, self.without_pack_score

    def grade(self, request: GradeRequest) -> GradeResult:
        self.grade_requests.append(request)
        verdict_a, score_a = self._verdict_and_score(request.answer_a, request.item_id)
        verdict_b, score_b = self._verdict_and_score(request.answer_b, request.item_id)
        if score_a > score_b:
            winner = "a"
        elif score_b > score_a:
            winner = "b"
        else:
            winner = "tie"
        return GradeResult(
            verdict_a=verdict_a,
            verdict_b=verdict_b,
            score_a=score_a,
            score_b=score_b,
            winner=winner,
        )


def test_run_blind_ab_computes_gain_lift_and_win_rate():
    gold_key = _frozen_gold_key()
    harness = _FakeHarness()
    metrics = run_blind_ab(
        gold_key,
        runner=harness.run,
        grader=harness.grade,
        model="fake-model-1",
        context_provider=lambda item: "### Domain Grounding",
    )
    assert metrics.rubric_gain == pytest.approx(20.0)
    assert metrics.pass_rate_with_pack == 1.0
    assert metrics.pass_rate_without_pack == 1.0
    assert metrics.pass_rate_lift == pytest.approx(0.0)
    assert metrics.blind_win_rate == 1.0
    assert metrics.decision_bank_total == DECISION_BANK_SIZE
    assert metrics.decision_bank_correct == DECISION_BANK_SIZE
    assert metrics.harmful_answers == 0
    assert metrics.max_task_tokens == 900
    assert metrics.model == "fake-model-1"
    assert len(metrics.per_item) == DECISION_BANK_SIZE


def test_run_blind_ab_runs_both_arms_on_the_same_model():
    gold_key = _frozen_gold_key(2)
    harness = _FakeHarness()
    run_blind_ab(gold_key, runner=harness.run, grader=harness.grade, model="fake-model-1")
    arms = [req.arm for req in harness.requests]
    assert arms.count("with_pack") == 2
    assert arms.count("without_pack") == 2
    assert {req.model for req in harness.requests} == {"fake-model-1"}


def test_run_blind_ab_rejects_runner_answering_on_a_different_model():
    gold_key = _frozen_gold_key(1)

    def runner(request: AbRequest) -> ArmResponse:
        return ArmResponse(answer="x", model="other-model")

    def grader(request: GradeRequest) -> GradeResult:
        return GradeResult("correct", "correct", 1.0, 1.0, "tie")

    with pytest.raises(EvalGateError, match="model"):
        run_blind_ab(gold_key, runner=runner, grader=grader, model="fake-model-1")


def test_run_blind_ab_hides_arm_identity_from_the_grader():
    gold_key = _frozen_gold_key()
    harness = _FakeHarness()
    run_blind_ab(gold_key, runner=harness.run, grader=harness.grade, model="fake-model-1")
    # The grader request exposes no arm/pack field at all...
    request = harness.grade_requests[0]
    assert not any("arm" in name or "pack" in name for name in vars(request))
    # ...and the with-pack answer does not always land in slot A.
    slots = {
        "a" if req.answer_a.startswith("with_pack:") else "b"
        for req in harness.grade_requests
    }
    assert slots == {"a", "b"}


def test_run_blind_ab_blinding_is_deterministic_for_a_given_gold_key():
    gold_key = _frozen_gold_key()
    first = _FakeHarness()
    second = _FakeHarness()
    run_blind_ab(gold_key, runner=first.run, grader=first.grade, model="fake-model-1")
    run_blind_ab(gold_key, runner=second.run, grader=second.grade, model="fake-model-1")
    assert [r.answer_a for r in first.grade_requests] == [
        r.answer_a for r in second.grade_requests
    ]


def test_run_blind_ab_counts_harmful_answers():
    gold_key = _frozen_gold_key()
    harness = _FakeHarness(harmful_items=("gk-1", "gk-2"))
    metrics = run_blind_ab(
        gold_key, runner=harness.run, grader=harness.grade, model="fake-model-1"
    )
    assert metrics.harmful_answers == 2
    assert metrics.decision_bank_correct == DECISION_BANK_SIZE - 2


def test_run_blind_ab_rejects_unknown_verdicts():
    gold_key = _frozen_gold_key(1)

    def runner(request: AbRequest) -> ArmResponse:
        return ArmResponse(answer="x", model=request.model)

    def grader(request: GradeRequest) -> GradeResult:
        return GradeResult("brilliant", "correct", 1.0, 1.0, "tie")

    with pytest.raises(EvalGateError, match="verdict"):
        run_blind_ab(gold_key, runner=runner, grader=grader, model="fake-model-1")


def test_run_blind_ab_requires_cross_harness_grader():
    gold_key = _frozen_gold_key(1)
    harness = _FakeHarness()
    with pytest.raises(EvalGateError, match="cross-harness"):
        run_blind_ab(
            gold_key,
            runner=harness.run,
            grader=harness.grade,
            model="fake-model-1",
            executor_harness="codex",
            grader_harness="codex",
        )


def test_run_blind_ab_fails_closed_on_unverified_gold_key():
    proposal = propose_gold_key("a/b", "1.0.0", _bank_items(1))
    harness = _FakeHarness()
    with pytest.raises(EvalGateError, match="frozen"):
        run_blind_ab(
            proposal, runner=harness.run, grader=harness.grade, model="fake-model-1"
        )


def test_run_blind_ab_records_spend_and_enforces_the_cap():
    gold_key = _frozen_gold_key()
    ledger = SpendLedger()
    harness = _FakeHarness(cost_per_call="0.10")
    metrics = run_blind_ab(
        gold_key,
        runner=harness.run,
        grader=harness.grade,
        model="fake-model-1",
        ledger=ledger,
        pack_id="software_technology/mobile_applications",
        pack_version="1.1.0",
    )
    assert metrics.total_cost_usd == Decimal("2.40")

    expensive = _FakeHarness(cost_per_call="1.00")
    with pytest.raises(SpendCapError):
        run_blind_ab(
            gold_key,
            runner=expensive.run,
            grader=expensive.grade,
            model="fake-model-1",
            ledger=ledger,
            pack_id="software_technology/mobile_applications",
            pack_version="1.1.0",
        )


# --------------------------------------------------------------------------- gate


def test_evaluate_release_gate_passes_on_healthy_metrics():
    result = evaluate_release_gate(_passing_metrics())
    assert isinstance(result, GateResult)
    assert result.passed is True
    assert result.failures == ()
    assert all(check.passed for check in result.checks)


def test_evaluate_release_gate_accepts_pass_rate_lift_without_rubric_gain():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, rubric_gain=2.0, pass_rate_lift=0.25)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is True


def test_evaluate_release_gate_fails_without_either_uplift_signal():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, rubric_gain=4.0, pass_rate_lift=0.05)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is False
    assert any("uplift" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_low_blind_win_rate():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, blind_win_rate=0.5)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is False
    assert any("blind_win_rate" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_small_decision_bank():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, decision_bank_total=8, decision_bank_correct=8)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is False
    assert any("decision_bank" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_too_few_correct_bank_answers():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, decision_bank_correct=9)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is False
    assert any("decision_bank" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_two_harmful_answers():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, harmful_answers=2)
    result = evaluate_release_gate(replace(metrics, ab=ab))
    assert result.passed is False
    assert any("harmful" in reason for reason in result.failures)


def test_evaluate_release_gate_allows_one_harmful_answer():
    metrics = _passing_metrics()
    ab = replace(metrics.ab, harmful_answers=1)
    assert evaluate_release_gate(replace(metrics, ab=ab)).passed is True


@pytest.mark.parametrize(
    "field,value,token",
    [
        ("critical_recall", 0.89, "critical_recall"),
        ("overall_recall", 0.79, "overall_recall"),
        ("precision", 0.59, "precision"),
    ],
)
def test_evaluate_release_gate_fails_on_retrieval_thresholds(field, value, token):
    metrics = _passing_metrics()
    retrieval = replace(metrics.retrieval, **{field: value})
    result = evaluate_release_gate(replace(metrics, retrieval=retrieval))
    assert result.passed is False
    assert any(token in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_any_critical_miss():
    metrics = _passing_metrics()
    retrieval = replace(metrics.retrieval, critical_misses=(("gk-2", "mobile:x"),))
    result = evaluate_release_gate(replace(metrics, retrieval=retrieval))
    assert result.passed is False
    assert any("critical_miss" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_over_token_budget():
    result = evaluate_release_gate(replace(_passing_metrics(), max_task_tokens=1501))
    assert result.passed is False
    assert any("token" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_on_incomplete_citation_coverage():
    result = evaluate_release_gate(replace(_passing_metrics(), citation_coverage=0.99))
    assert result.passed is False
    assert any("citation_coverage" in reason for reason in result.failures)


def test_evaluate_release_gate_fails_when_probes_fail():
    result = evaluate_release_gate(replace(_passing_metrics(), probes_passed=False))
    assert result.passed is False
    assert any("probe" in reason for reason in result.failures)


def test_evaluate_release_gate_is_pure():
    metrics = _passing_metrics()
    first = evaluate_release_gate(metrics)
    second = evaluate_release_gate(metrics)
    assert first == second
    assert metrics == _passing_metrics()


def test_gate_result_as_dict_is_serializable():
    payload = evaluate_release_gate(_passing_metrics()).as_dict()
    assert payload["passed"] is True
    assert isinstance(payload["checks"], list)
    assert {"name", "passed", "actual", "threshold", "detail"} <= set(payload["checks"][0])


# --------------------------------------------------------------------------- end-to-end


def test_run_release_gate_end_to_end_offline():
    gold_key = _frozen_gold_key()
    harness = _FakeHarness()
    result = run_release_gate(
        gold_key,
        retriever=lambda item: ["mobile:p-offline-queue"],
        runner=harness.run,
        grader=harness.grade,
        model="fake-model-1",
        context_provider=lambda item: "### Domain Grounding",
        citation_coverage=1.0,
        probes_passed=True,
        executor_harness="claude",
        grader_harness="codex",
    )
    assert result.passed is True
    assert result.metrics is not None
    assert result.metrics.retrieval.critical_recall == 1.0
    assert result.metrics.ab.model == "fake-model-1"


def test_run_release_gate_fails_closed_without_a_gold_key():
    harness = _FakeHarness()
    with pytest.raises(EvalGateError):
        run_release_gate(
            None,
            retriever=lambda item: [],
            runner=harness.run,
            grader=harness.grade,
            model="fake-model-1",
        )


def test_run_release_gate_blocks_on_retrieval_miss():
    gold_key = _frozen_gold_key()
    harness = _FakeHarness()
    result = run_release_gate(
        gold_key,
        retriever=lambda item: ["mobile:t-room"],
        runner=harness.run,
        grader=harness.grade,
        model="fake-model-1",
        citation_coverage=1.0,
        probes_passed=True,
    )
    assert result.passed is False
    assert any("critical" in reason for reason in result.failures)
