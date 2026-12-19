"""Domain Pack v4 release eval gate (story G4).

Two measured layers plus one pure decision function:

1. :func:`evaluate_retrieval` -- retrieval recall/precision against a verified,
   frozen gold key (critical recall, overall recall, precision, critical misses).
2. :func:`run_blind_ab` -- a blind A/B of the *same* model with and without the
   pack, graded against the frozen rubric, yielding rubric gain, pass-rate lift,
   blind win rate and the 12-item decision-bank counts.
3. :func:`evaluate_release_gate` -- a pure function mapping metrics to a
   structured pass/fail with one reason per threshold.

Every model call goes through an injectable runner and grader, so tests use
deterministic fakes and the module never touches the network itself. The gate
fails closed: a missing, unfrozen or tampered gold key raises
:class:`EvalGateError` before any arm is run.

Thresholds come from the v4 design spec
(``docs/superpowers/specs/2026-12-18-domain-pack-v4-grounding-graph-design.md``,
section 3) and the panel decision ``dec-e62e46fb``.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Mapping, Optional, Sequence

from synlynk.domain_pack_content import GoldKey, GoldKeyItem, SpendLedger, verify_gold_key
from synlynk.domain_pack_query import query_domain_pack


# --- Spec thresholds (section 3, "Release gate") -----------------------------

#: Rubric-point gain of the pack arm over the no-pack arm (one of two uplift signals).
MIN_RUBRIC_GAIN_POINTS = 10.0
#: Pass-rate lift of the pack arm over the no-pack arm (the other uplift signal).
MIN_PASS_RATE_LIFT = 0.20
#: Blind win rate of the pack arm (ties count as half a win).
MIN_BLIND_WIN_RATE = 0.60
#: Decision bank: at least this many correct-or-acceptable answers...
MIN_DECISION_BANK_CORRECT = 10
#: ...out of a frozen bank of this size (dec-e62e46fb).
DECISION_BANK_SIZE = 12
#: At most this many harmful answers on the pack arm.
MAX_HARMFUL_ANSWERS = 1
#: Retrieval recall on nodes the gold key marks critical.
MIN_CRITICAL_RECALL = 0.90
#: Retrieval recall across all expected nodes (critical plus supporting).
MIN_OVERALL_RECALL = 0.80
#: Retrieval precision across all retrieved nodes.
MIN_PRECISION = 0.60
#: Zero critical misses are tolerated.
MAX_CRITICAL_MISSES = 0
#: Per-task retrieval budget, in tokens, including follow-ups.
MAX_TASK_TOKENS = 1500
#: 100% node citation coverage.
REQUIRED_CITATION_COVERAGE = 1.0

#: Verdicts a grader may return for a single answer.
VERDICTS = ("correct", "acceptable", "incorrect", "harmful")
#: Verdicts that count toward the decision bank's correct-or-acceptable tally.
PASS_VERDICTS = frozenset({"correct", "acceptable"})
#: The two arms of the blind A/B.
ARMS = ("with_pack", "without_pack")
#: Winner labels a grader may return (slot labels, never arm names).
WINNERS = ("a", "b", "tie")

_CHARS_PER_TOKEN = 4
_CITATION_RE = re.compile(r"\[([^\]\s>]+)(?:\s*->[^\]]*)?\]")


class EvalGateError(ValueError):
    """Raised when the eval gate cannot be run or its inputs are invalid."""


# --- Metric containers -------------------------------------------------------


@dataclass(frozen=True)
class RetrievalExpectation:
    """Expected retrieval for one gold-key item."""

    item_id: str
    critical_nodes: tuple[str, ...] = ()
    supporting_nodes: tuple[str, ...] = ()

    @property
    def expected_nodes(self) -> frozenset[str]:
        return frozenset(self.critical_nodes) | frozenset(self.supporting_nodes)


@dataclass(frozen=True)
class RetrievalMetrics:
    """Micro-averaged retrieval metrics against a verified gold key."""

    critical_recall: float
    overall_recall: float
    precision: float
    critical_misses: tuple[tuple[str, str], ...] = ()
    retrieved_total: int = 0
    expected_total: int = 0
    critical_total: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "critical_recall": self.critical_recall,
            "overall_recall": self.overall_recall,
            "precision": self.precision,
            "critical_misses": [list(miss) for miss in self.critical_misses],
            "retrieved_total": self.retrieved_total,
            "expected_total": self.expected_total,
            "critical_total": self.critical_total,
        }


@dataclass(frozen=True)
class AbRequest:
    """One arm of one blind A/B item, handed to the injectable model runner."""

    item_id: str
    prompt: str
    arm: str
    model: str
    context: str = ""


@dataclass(frozen=True)
class ArmResponse:
    """A model runner's answer for one arm."""

    answer: str
    model: str = ""
    context_tokens: int = -1
    cost_usd: Decimal = Decimal("0")


@dataclass(frozen=True)
class GradeRequest:
    """A blind grading request: two anonymized answers, no arm identity.

    Slot assignment is derived from the gold key's hash, so the grader cannot
    infer which answer came from the pack arm (Invariant: blind grading).
    """

    item_id: str
    prompt: str
    expected_answer: str
    answer_a: str
    answer_b: str


@dataclass(frozen=True)
class GradeResult:
    """A grader's verdicts and rubric scores for the two anonymized answers."""

    verdict_a: str
    verdict_b: str
    score_a: float
    score_b: float
    winner: str


@dataclass(frozen=True)
class AbItemOutcome:
    """De-anonymized per-item outcome of the blind A/B."""

    item_id: str
    verdict_with_pack: str
    verdict_without_pack: str
    score_with_pack: float
    score_without_pack: float
    winner: str


@dataclass(frozen=True)
class AbMetrics:
    """Aggregate blind A/B metrics for one pack version."""

    model: str
    rubric_gain: float
    pass_rate_with_pack: float
    pass_rate_without_pack: float
    pass_rate_lift: float
    blind_win_rate: float
    decision_bank_total: int
    decision_bank_correct: int
    harmful_answers: int
    harmful_answers_without_pack: int = 0
    max_task_tokens: int = 0
    total_cost_usd: Decimal = Decimal("0")
    per_item: tuple[AbItemOutcome, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "rubric_gain": self.rubric_gain,
            "pass_rate_with_pack": self.pass_rate_with_pack,
            "pass_rate_without_pack": self.pass_rate_without_pack,
            "pass_rate_lift": self.pass_rate_lift,
            "blind_win_rate": self.blind_win_rate,
            "decision_bank_total": self.decision_bank_total,
            "decision_bank_correct": self.decision_bank_correct,
            "harmful_answers": self.harmful_answers,
            "harmful_answers_without_pack": self.harmful_answers_without_pack,
            "max_task_tokens": self.max_task_tokens,
            "total_cost_usd": str(self.total_cost_usd),
        }


@dataclass(frozen=True)
class GateMetrics:
    """Everything :func:`evaluate_release_gate` needs to decide."""

    retrieval: RetrievalMetrics
    ab: AbMetrics
    max_task_tokens: int = 0
    citation_coverage: float = 0.0
    probes_passed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "retrieval": self.retrieval.as_dict(),
            "ab": self.ab.as_dict(),
            "max_task_tokens": self.max_task_tokens,
            "citation_coverage": self.citation_coverage,
            "probes_passed": self.probes_passed,
        }


@dataclass(frozen=True)
class GateCheck:
    """One threshold's verdict."""

    name: str
    passed: bool
    actual: Any
    threshold: Any
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "actual": self.actual,
            "threshold": self.threshold,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class GateResult:
    """Structured pass/fail with one reason per failed threshold."""

    passed: bool
    checks: tuple[GateCheck, ...] = ()
    failures: tuple[str, ...] = ()
    metrics: Optional[GateMetrics] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [check.as_dict() for check in self.checks],
            "failures": list(self.failures),
            "metrics": self.metrics.as_dict() if self.metrics is not None else None,
        }


# --- Gold-key guards ----------------------------------------------------------


def _require_verified_gold_key(gold_key: Optional[GoldKey]) -> GoldKey:
    """Fail closed unless the gold key exists and is frozen with a matching hash."""
    if gold_key is None:
        raise EvalGateError("Eval gate requires a frozen, verified gold key (none supplied)")
    if not getattr(gold_key, "frozen", False) or not getattr(gold_key, "sha256", ""):
        raise EvalGateError("Eval gate requires a frozen gold key with a recorded sha256")
    if not verify_gold_key(gold_key):
        raise EvalGateError("Gold key hash does not match its contents; refusing to evaluate")
    if not gold_key.items:
        raise EvalGateError("Gold key contains no items")
    return gold_key


# --- Layer 1: retrieval metrics ----------------------------------------------


def expectations_from_gold_key(
    gold_key: GoldKey,
    *,
    supporting_nodes: Optional[Mapping[str, Sequence[str]]] = None,
) -> tuple[RetrievalExpectation, ...]:
    """Derive retrieval expectations from a gold key's critical nodes."""
    extra = supporting_nodes or {}
    return tuple(
        RetrievalExpectation(
            item_id=item.id,
            critical_nodes=tuple(item.critical_nodes),
            supporting_nodes=tuple(extra.get(item.id, ())),
        )
        for item in gold_key.items
    )


def evaluate_retrieval(
    gold_key: Optional[GoldKey],
    *,
    retriever: Callable[[GoldKeyItem], Sequence[str]],
    expectations: Optional[Sequence[RetrievalExpectation]] = None,
) -> RetrievalMetrics:
    """Measure retrieval recall and precision against a verified gold key.

    ``retriever`` receives a gold-key item and returns the node IDs the pack's
    retrieval layer surfaced for it. Recall and precision are micro-averaged
    across items (every expected node weighs the same).
    """
    key = _require_verified_gold_key(gold_key)
    by_item = {
        expectation.item_id: expectation
        for expectation in (expectations or expectations_from_gold_key(key))
    }

    critical_total = 0
    critical_hit = 0
    expected_total = 0
    expected_hit = 0
    retrieved_total = 0
    misses: list[tuple[str, str]] = []

    for item in key.items:
        expectation = by_item.get(item.id, RetrievalExpectation(item_id=item.id))
        retrieved = set(retriever(item) or ())
        retrieved_total += len(retrieved)

        for node_id in expectation.critical_nodes:
            critical_total += 1
            if node_id in retrieved:
                critical_hit += 1
            else:
                misses.append((item.id, node_id))

        expected = expectation.expected_nodes
        expected_total += len(expected)
        expected_hit += len(expected & retrieved)

    return RetrievalMetrics(
        critical_recall=(critical_hit / critical_total) if critical_total else 1.0,
        overall_recall=(expected_hit / expected_total) if expected_total else 1.0,
        precision=(expected_hit / retrieved_total) if retrieved_total else 0.0,
        critical_misses=tuple(misses),
        retrieved_total=retrieved_total,
        expected_total=expected_total,
        critical_total=critical_total,
    )


def make_pack_retriever(
    pack_or_domain: Any,
    *,
    stage: str = "",
    stack: Optional[str] = None,
    budget: int = MAX_TASK_TOKENS,
    repo_root: str = ".",
) -> Callable[[GoldKeyItem], list[str]]:
    """Build a retriever that runs `pack query` and reads back the cited node IDs."""

    def _retrieve(item: GoldKeyItem) -> list[str]:
        rendered = query_domain_pack(
            pack_or_domain,
            stage=stage,
            task=item.prompt,
            stack=stack,
            budget=budget,
            repo_root=repo_root,
        )
        seen: list[str] = []
        for node_id in _CITATION_RE.findall(rendered or ""):
            if node_id not in seen:
                seen.append(node_id)
        return seen

    return _retrieve


# --- Layer 2: blind A/B -------------------------------------------------------


def _blind_slot_arms(item_id: str, salt: str) -> tuple[str, str]:
    """Map (slot a, slot b) to arms deterministically but unguessably per item."""
    digest = hashlib.sha256(f"{salt}:{item_id}".encode("utf-8")).digest()
    if digest[0] % 2 == 0:
        return ("with_pack", "without_pack")
    return ("without_pack", "with_pack")


def _validate_verdict(verdict: str, item_id: str) -> str:
    cleaned = (verdict or "").strip().lower()
    if cleaned not in VERDICTS:
        raise EvalGateError(
            f"Grader returned an unknown verdict {verdict!r} for item {item_id!r}; "
            f"expected one of {VERDICTS}"
        )
    return cleaned


def _context_tokens(response: ArmResponse, context: str) -> int:
    if response.context_tokens >= 0:
        return response.context_tokens
    return math.ceil(len(context) / _CHARS_PER_TOKEN)


def run_blind_ab(
    gold_key: Optional[GoldKey],
    *,
    runner: Callable[[AbRequest], ArmResponse],
    grader: Callable[[GradeRequest], GradeResult],
    model: str,
    context_provider: Optional[Callable[[GoldKeyItem], str]] = None,
    executor_harness: str = "",
    grader_harness: str = "",
    ledger: Optional[SpendLedger] = None,
    pack_id: str = "",
    pack_version: str = "",
    blind_salt: Optional[str] = None,
) -> AbMetrics:
    """Run the blind A/B: the same model with and without the pack, graded blind.

    ``runner`` and ``grader`` are injected, so no model call is made by this
    module. The grader never learns which slot carries the pack arm.
    """
    key = _require_verified_gold_key(gold_key)
    if not (model or "").strip():
        raise EvalGateError("A single model must be named for both A/B arms")
    if (
        executor_harness.strip()
        and grader_harness.strip()
        and executor_harness.strip().lower() == grader_harness.strip().lower()
    ):
        raise EvalGateError(
            "Blind grading requires cross-harness grading: "
            f"executor and grader are both {executor_harness.strip()!r}"
        )

    salt = blind_salt if blind_salt is not None else key.sha256
    outcomes: list[AbItemOutcome] = []
    total_cost = Decimal("0")
    max_tokens = 0

    for item in key.items:
        context = context_provider(item) if context_provider is not None else ""
        responses: dict[str, ArmResponse] = {}
        for arm in ARMS:
            request = AbRequest(
                item_id=item.id,
                prompt=item.prompt,
                arm=arm,
                model=model,
                context=context if arm == "with_pack" else "",
            )
            response = runner(request)
            if response.model and response.model != model:
                raise EvalGateError(
                    f"Both arms must run on the same model {model!r}; "
                    f"runner answered item {item.id!r} on {response.model!r}"
                )
            if ledger is not None and response.cost_usd:
                ledger.record(pack_id, pack_version, response.cost_usd)
            total_cost += Decimal(response.cost_usd)
            responses[arm] = response

        max_tokens = max(max_tokens, _context_tokens(responses["with_pack"], context))

        arm_for_a, arm_for_b = _blind_slot_arms(item.id, salt)
        grade = grader(
            GradeRequest(
                item_id=item.id,
                prompt=item.prompt,
                expected_answer=item.expected_answer,
                answer_a=responses[arm_for_a].answer,
                answer_b=responses[arm_for_b].answer,
            )
        )
        winner_slot = (grade.winner or "").strip().lower()
        if winner_slot not in WINNERS:
            raise EvalGateError(
                f"Grader returned an unknown winner {grade.winner!r} for item {item.id!r}; "
                f"expected one of {WINNERS}"
            )

        verdicts = {
            arm_for_a: _validate_verdict(grade.verdict_a, item.id),
            arm_for_b: _validate_verdict(grade.verdict_b, item.id),
        }
        scores = {arm_for_a: float(grade.score_a), arm_for_b: float(grade.score_b)}
        if winner_slot == "tie":
            winner = "tie"
        else:
            winner = arm_for_a if winner_slot == "a" else arm_for_b

        outcomes.append(
            AbItemOutcome(
                item_id=item.id,
                verdict_with_pack=verdicts["with_pack"],
                verdict_without_pack=verdicts["without_pack"],
                score_with_pack=scores["with_pack"],
                score_without_pack=scores["without_pack"],
                winner=winner,
            )
        )

    count = len(outcomes)
    mean_with = sum(o.score_with_pack for o in outcomes) / count
    mean_without = sum(o.score_without_pack for o in outcomes) / count
    passed_with = sum(1 for o in outcomes if o.verdict_with_pack in PASS_VERDICTS)
    passed_without = sum(1 for o in outcomes if o.verdict_without_pack in PASS_VERDICTS)
    wins = sum(1 for o in outcomes if o.winner == "with_pack")
    ties = sum(1 for o in outcomes if o.winner == "tie")

    return AbMetrics(
        model=model,
        rubric_gain=mean_with - mean_without,
        pass_rate_with_pack=passed_with / count,
        pass_rate_without_pack=passed_without / count,
        pass_rate_lift=(passed_with - passed_without) / count,
        blind_win_rate=(wins + 0.5 * ties) / count,
        decision_bank_total=count,
        decision_bank_correct=passed_with,
        harmful_answers=sum(1 for o in outcomes if o.verdict_with_pack == "harmful"),
        harmful_answers_without_pack=sum(
            1 for o in outcomes if o.verdict_without_pack == "harmful"
        ),
        max_task_tokens=max_tokens,
        total_cost_usd=total_cost,
        per_item=tuple(outcomes),
    )


# --- Layer 3: the pure gate ---------------------------------------------------


def evaluate_release_gate(metrics: GateMetrics) -> GateResult:
    """Decide the release gate from measured metrics. Pure: no I/O, no mutation."""
    ab = metrics.ab
    retrieval = metrics.retrieval
    checks: list[GateCheck] = []

    rubric_ok = ab.rubric_gain >= MIN_RUBRIC_GAIN_POINTS
    lift_ok = ab.pass_rate_lift >= MIN_PASS_RATE_LIFT
    checks.append(
        GateCheck(
            name="uplift",
            passed=rubric_ok or lift_ok,
            actual={"rubric_gain": ab.rubric_gain, "pass_rate_lift": ab.pass_rate_lift},
            threshold={
                "rubric_gain": MIN_RUBRIC_GAIN_POINTS,
                "pass_rate_lift": MIN_PASS_RATE_LIFT,
            },
            detail=(
                f"uplift: rubric gain {ab.rubric_gain:+.2f} (needs "
                f">= {MIN_RUBRIC_GAIN_POINTS:+.2f}) or pass-rate lift "
                f"{ab.pass_rate_lift:.2%} (needs >= {MIN_PASS_RATE_LIFT:.0%})"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="blind_win_rate",
            passed=ab.blind_win_rate >= MIN_BLIND_WIN_RATE,
            actual=ab.blind_win_rate,
            threshold=MIN_BLIND_WIN_RATE,
            detail=(
                f"blind_win_rate {ab.blind_win_rate:.2%} is below "
                f"{MIN_BLIND_WIN_RATE:.0%}"
            ),
        )
    )
    bank_ok = (
        ab.decision_bank_total >= DECISION_BANK_SIZE
        and ab.decision_bank_correct >= MIN_DECISION_BANK_CORRECT
    )
    checks.append(
        GateCheck(
            name="decision_bank",
            passed=bank_ok,
            actual={"total": ab.decision_bank_total, "correct": ab.decision_bank_correct},
            threshold={
                "total": DECISION_BANK_SIZE,
                "correct": MIN_DECISION_BANK_CORRECT,
            },
            detail=(
                f"decision_bank {ab.decision_bank_correct}/{ab.decision_bank_total} "
                f"correct-or-acceptable (needs >= {MIN_DECISION_BANK_CORRECT} of "
                f"a {DECISION_BANK_SIZE}-item frozen bank)"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="harmful_answers",
            passed=ab.harmful_answers <= MAX_HARMFUL_ANSWERS,
            actual=ab.harmful_answers,
            threshold=MAX_HARMFUL_ANSWERS,
            detail=(
                f"harmful answers {ab.harmful_answers} exceeds the limit of "
                f"{MAX_HARMFUL_ANSWERS}"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="critical_recall",
            passed=retrieval.critical_recall >= MIN_CRITICAL_RECALL,
            actual=retrieval.critical_recall,
            threshold=MIN_CRITICAL_RECALL,
            detail=(
                f"critical_recall {retrieval.critical_recall:.3f} is below "
                f"{MIN_CRITICAL_RECALL:.2f}"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="overall_recall",
            passed=retrieval.overall_recall >= MIN_OVERALL_RECALL,
            actual=retrieval.overall_recall,
            threshold=MIN_OVERALL_RECALL,
            detail=(
                f"overall_recall {retrieval.overall_recall:.3f} is below "
                f"{MIN_OVERALL_RECALL:.2f}"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="precision",
            passed=retrieval.precision >= MIN_PRECISION,
            actual=retrieval.precision,
            threshold=MIN_PRECISION,
            detail=f"precision {retrieval.precision:.3f} is below {MIN_PRECISION:.2f}",
        )
    )
    miss_count = len(retrieval.critical_misses)
    checks.append(
        GateCheck(
            name="critical_misses",
            passed=miss_count <= MAX_CRITICAL_MISSES,
            actual=miss_count,
            threshold=MAX_CRITICAL_MISSES,
            detail=(
                f"critical_miss count {miss_count} exceeds {MAX_CRITICAL_MISSES}: "
                + ", ".join(f"{item}->{node}" for item, node in retrieval.critical_misses)
            ),
        )
    )
    checks.append(
        GateCheck(
            name="token_budget",
            passed=metrics.max_task_tokens <= MAX_TASK_TOKENS,
            actual=metrics.max_task_tokens,
            threshold=MAX_TASK_TOKENS,
            detail=(
                f"token budget: {metrics.max_task_tokens} tokens on the widest task "
                f"exceeds {MAX_TASK_TOKENS}"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="citation_coverage",
            passed=metrics.citation_coverage >= REQUIRED_CITATION_COVERAGE,
            actual=metrics.citation_coverage,
            threshold=REQUIRED_CITATION_COVERAGE,
            detail=(
                f"citation_coverage {metrics.citation_coverage:.3f} is below the "
                f"required {REQUIRED_CITATION_COVERAGE:.2f}"
            ),
        )
    )
    checks.append(
        GateCheck(
            name="probes",
            passed=bool(metrics.probes_passed),
            actual=bool(metrics.probes_passed),
            threshold=True,
            detail="probes did not all pass",
        )
    )

    failures = tuple(check.detail for check in checks if not check.passed)
    return GateResult(
        passed=not failures,
        checks=tuple(checks),
        failures=failures,
        metrics=metrics,
    )


# --- Composition --------------------------------------------------------------


def run_release_gate(
    gold_key: Optional[GoldKey],
    *,
    retriever: Callable[[GoldKeyItem], Sequence[str]],
    runner: Callable[[AbRequest], ArmResponse],
    grader: Callable[[GradeRequest], GradeResult],
    model: str,
    context_provider: Optional[Callable[[GoldKeyItem], str]] = None,
    expectations: Optional[Sequence[RetrievalExpectation]] = None,
    citation_coverage: float = 0.0,
    probes_passed: bool = False,
    max_task_tokens: Optional[int] = None,
    executor_harness: str = "",
    grader_harness: str = "",
    ledger: Optional[SpendLedger] = None,
    pack_id: str = "",
    pack_version: str = "",
    blind_salt: Optional[str] = None,
) -> GateResult:
    """Measure retrieval and the blind A/B, then apply the pure release gate."""
    key = _require_verified_gold_key(gold_key)
    retrieval = evaluate_retrieval(key, retriever=retriever, expectations=expectations)
    ab = run_blind_ab(
        key,
        runner=runner,
        grader=grader,
        model=model,
        context_provider=context_provider,
        executor_harness=executor_harness,
        grader_harness=grader_harness,
        ledger=ledger,
        pack_id=pack_id,
        pack_version=pack_version,
        blind_salt=blind_salt,
    )
    return evaluate_release_gate(
        GateMetrics(
            retrieval=retrieval,
            ab=ab,
            max_task_tokens=ab.max_task_tokens if max_task_tokens is None else max_task_tokens,
            citation_coverage=citation_coverage,
            probes_passed=probes_passed,
        )
    )
