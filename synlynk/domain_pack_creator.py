"""Offline build requests and validation for staged domain packs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from synlynk.domain_pack_composition import canonical_json, compose
from synlynk.domain_pack_content import (
    ContentPipelineError,
    DraftStageResult,
    FactCheckResult,
    GoldKey,
    GoldKeyItem,
    ReviewRecord,
    SpendLedger,
    build_draft_pack,
    create_review_record,
    fact_check_pack,
    verify_gold_key,
    verify_review_record,
)
from synlynk.domain_pack_eval import (
    AbRequest,
    ArmResponse,
    EvalGateError,
    GateResult,
    GradeRequest,
    GradeResult,
    RetrievalExpectation,
    make_pack_retriever,
    run_release_gate,
)
from synlynk.domain_pack_query import query_domain_pack
from synlynk.domain_pack_schema import GraphNode, is_genuine_source_hash


class BuildError(ValueError):
    """The request or a staged artifact failed validation."""


def digest(value: object) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _amount(value: str | None) -> Decimal:
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise BuildError("Unmeterable spend") from exc
    if not result.is_finite() or result < 0:
        raise BuildError("Unmeterable spend")
    return result


@dataclass(frozen=True)
class Budget:
    max_spend: str = "0"
    max_tokens: int = 100_000
    max_input_bytes: int = 400_000
    max_retries: int = 0

    def __post_init__(self) -> None:
        _amount(self.max_spend)
        for name in ("max_tokens", "max_input_bytes", "max_retries"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise BuildError(f"{name} must be a non-negative integer")


@dataclass
class BudgetMeter:
    """Reserve cumulative spend and tokens before each attempt."""

    budget: Budget
    _spend: Decimal = field(init=False, default=Decimal(0))
    _tokens: int = field(init=False, default=0)
    _attempts: int = field(init=False, default=0)

    def reserve(self, *, spend: str | None, tokens: int, input_bytes: int) -> None:
        cost = _amount(spend)
        if self._attempts > self.budget.max_retries:
            raise BuildError("Build retries exceeded")
        if self._spend + cost > _amount(self.budget.max_spend):
            raise BuildError("Build spend exceeded")
        if type(tokens) is not int or tokens < 0 or self._tokens + tokens > self.budget.max_tokens:
            raise BuildError("Build tokens exceeded")
        if type(input_bytes) is not int or not 0 <= input_bytes <= self.budget.max_input_bytes:
            raise BuildError("Build input size exceeded")
        self._spend += cost
        self._tokens += tokens
        self._attempts += 1


@dataclass(frozen=True)
class BuildRequest:
    candidate: dict
    lock: list[dict]
    evidence: list[dict] = field(default_factory=list)
    core: list[dict] = field(default_factory=list)
    overlays: list[dict] = field(default_factory=list)
    budget: Budget = field(default_factory=Budget)
    builder_version: str = "1"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1 or self.builder_version != "1":
            raise BuildError("Unsupported build request version")
        if not isinstance(self.budget, Budget) or not isinstance(self.candidate, dict):
            raise BuildError("Invalid build request candidate or budget")
        for entries in (self.lock, self.evidence, self.core, self.overlays):
            if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
                raise BuildError("Build request entries must be JSON objects in arrays")

    @classmethod
    def from_bytes(cls, payload: bytes) -> BuildRequest:
        def unique_keys(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise BuildError("Duplicate build request key")
            return result

        value = json.loads(payload, object_pairs_hook=unique_keys)
        if not isinstance(value, dict):
            raise BuildError("Build request must be a JSON object")
        try:
            budget = Budget(**value.pop("budget", {}))
            return cls(**value, budget=budget)
        except TypeError as exc:
            raise BuildError("Invalid build request fields") from exc

    def to_bytes(self) -> bytes:
        return canonical_json(asdict(self))

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.to_bytes()).hexdigest()


def _store(workspace: str | Path) -> Path:
    from synlynk.domain_pack_activation import _workspace

    root = Path(_workspace(workspace)) / ".synlynk"
    store = root / "domain_packs"
    if root.is_symlink() or store.is_symlink():
        raise BuildError("Domain pack staging requires workspace-local directories")
    return store


def _folder(workspace: str | Path, name: str) -> Path:
    folder = _store(workspace) / name
    if folder.is_symlink():
        raise BuildError(f"Domain pack {name} must be a workspace-local directory")
    return folder


def _is_digest(value: str) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _reserve(meter: BudgetMeter, payload: bytes) -> None:
    # One token per UTF-8 byte is a conservative bound for the offline request.
    meter.reserve(spend="0", tokens=len(payload),
                  input_bytes=len(payload))


def stage(workspace: str | Path, request: BuildRequest, job_id: str,
          *, meter: BudgetMeter | None = None) -> str:
    """Stage a supplied payload without invoking a provider or running pack commands."""
    if not isinstance(job_id, str) or not job_id.strip():
        raise BuildError("A drafting job ID is required")
    if meter is not None and meter.budget != request.budget:
        raise BuildError("Build meter and request budgets differ")
    payload = request.to_bytes()
    _reserve(meter if meter is not None else BudgetMeter(request.budget), payload)
    staging = _folder(workspace, "staging")
    staging.mkdir(parents=True, exist_ok=True)
    revision = hashlib.sha256(payload).hexdigest()
    target = staging / revision
    temporary = Path(tempfile.mkdtemp(dir=staging))
    try:
        for name, data in (("request.json", payload), ("drafter.json", canonical_json(job_id))):
            path = temporary / name
            path.write_bytes(data)
            path.chmod(0o400)
        temporary.chmod(0o500)
        try:
            temporary.rename(target)
        except OSError:
            stored, drafter = read_staged(workspace, revision)
            if stored.to_bytes() != payload or drafter != job_id:
                raise BuildError("Staged build already belongs to a different drafting job")
    finally:
        if temporary.exists():
            temporary.chmod(0o700)
            shutil.rmtree(temporary)
    return revision


def read_staged(workspace: str | Path, revision: str) -> tuple[BuildRequest, str]:
    if not _is_digest(revision):
        raise BuildError("Invalid staged revision")
    directory = _folder(workspace, "staging") / revision
    payload = (directory / "request.json").read_bytes()
    if hashlib.sha256(payload).hexdigest() != revision:
        raise BuildError("Staged build digest mismatch")
    request = BuildRequest.from_bytes(payload)
    drafter = json.loads((directory / "drafter.json").read_bytes())
    if not isinstance(drafter, str) or not drafter.strip():
        raise BuildError("Invalid drafting job ID")
    return request, drafter


def _check_evidence(evidence: list[dict]) -> None:
    sources = set()
    for entry in evidence:
        for key in ("source_id", "publisher", "publication_date", "retrieval_date",
                    "license", "applicability"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise BuildError(f"Evidence requires {key}")
        claims = entry.get("claim_ids")
        if (not isinstance(claims, list) or not claims
                or any(not isinstance(claim, str) or not claim for claim in claims)
                or any(type(entry.get(flag)) is not bool for flag in ("stale", "unsupported"))):
            raise BuildError("Evidence requires claim IDs and review flags")
        snapshot = entry.get("snapshot")
        if not _is_digest(entry.get("sha256")) or (
            not entry["unsupported"] or snapshot is not None
        ) and (
            not isinstance(snapshot, str)
            or hashlib.sha256(snapshot.encode("utf-8")).hexdigest() != entry["sha256"]
        ):
            raise BuildError("Evidence snapshot digest mismatch")
        if entry["source_id"] in sources:
            raise BuildError("Duplicate evidence source ID")
        sources.add(entry["source_id"])


def atomic_write(path: Path, data: bytes) -> None:
    """Publish a complete file with one atomic replacement on the same volume."""
    fd, name = tempfile.mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def _extract_gold_key_hash(ref: Any) -> str:
    if isinstance(ref, str):
        return ref
    if isinstance(ref, dict):
        return str(ref.get("sha256", ""))
    return ""


def _assert_sources_ready(artifact_pack: dict) -> None:
    nodes = (artifact_pack.get("graph") or {}).get("nodes") or {}
    unready = [
        node_id
        for node_id, node in nodes.items()
        if isinstance(node, dict)
        and node.get("type") == "source"
        and not is_genuine_source_hash(node.get("content_hash", ""))
    ]
    if unready:
        raise BuildError(
            f"v4 domain pack sources have pending or unverified content_hash: {unready}"
        )


def _build_v4_gate_bundle(
    artifact_pack: dict,
    *,
    gold_key: Optional[GoldKey],
    fact_check: Optional[FactCheckResult],
    gate_result: Optional[GateResult],
    review_record: Optional[ReviewRecord],
) -> dict[str, Any]:
    _assert_sources_ready(artifact_pack)
    if gold_key is None or not verify_gold_key(gold_key):
        raise BuildError("v4 domain pack requires a verified, frozen gold key")
    ref_hash = _extract_gold_key_hash(artifact_pack.get("gold_key_ref"))
    if not ref_hash or ref_hash != gold_key.sha256:
        raise BuildError("v4 domain pack gold_key_ref does not match the frozen gold key")
    if fact_check is None or not fact_check.passed:
        raise BuildError("v4 domain pack requires a passing fact-check")
    if fact_check.pack_digest != digest(artifact_pack):
        raise BuildError("v4 fact-check digest does not match candidate pack")
    if gate_result is None or not gate_result.passed:
        failures = "; ".join(gate_result.failures) if gate_result else "missing gate result"
        raise BuildError(f"v4 domain pack failed evaluate_release_gate: {failures}")
    if review_record is None or not verify_review_record(
        review_record, artifact_pack, gold_key_sha256=gold_key.sha256
    ):
        raise BuildError("v4 domain pack requires a valid digest-pinned review record")
    return {
        "gold_key_sha256": gold_key.sha256,
        "fact_check_passed": True,
        "eval_gate_passed": True,
        "review_record": asdict(review_record),
    }


def _verify_v4_gate_bundle(artifact_pack: dict, v4_gate: Any) -> None:
    _assert_sources_ready(artifact_pack)
    if not isinstance(v4_gate, dict):
        raise BuildError("v4 domain pack validation is missing v4 gate attestation")
    gold_key_sha256 = v4_gate.get("gold_key_sha256")
    if not isinstance(gold_key_sha256, str) or not _is_digest(gold_key_sha256):
        raise BuildError("v4 domain pack validation has invalid gold_key_sha256")
    ref_hash = _extract_gold_key_hash(artifact_pack.get("gold_key_ref"))
    if not ref_hash or ref_hash != gold_key_sha256:
        raise BuildError("v4 domain pack gold_key_ref does not match attested gold key")
    if v4_gate.get("fact_check_passed") is not True or v4_gate.get("eval_gate_passed") is not True:
        raise BuildError("v4 domain pack failed fact-check or release gate")
    raw_review = v4_gate.get("review_record")
    if not isinstance(raw_review, dict):
        raise BuildError("v4 domain pack validation is missing review_record")
    try:
        review = ReviewRecord(**raw_review)
    except TypeError as exc:
        raise BuildError("Invalid v4 review_record in validation") from exc
    if not verify_review_record(review, artifact_pack, gold_key_sha256=gold_key_sha256):
        raise BuildError("v4 review_record failed digest or cross-harness verification")


def validate(
    workspace: str | Path,
    revision: str,
    *,
    gold_key: Optional[GoldKey] = None,
    fact_check: Optional[FactCheckResult] = None,
    gate_result: Optional[GateResult] = None,
    review_record: Optional[ReviewRecord] = None,
) -> dict:
    """Validate and compile the candidate in isolation using fixed local checks."""
    from synlynk.domaingraph import compile_candidate_graph
    from synlynk.domain_pack_activation import _workspace

    request, _ = read_staged(workspace, revision)
    _reserve(BudgetMeter(request.budget), request.to_bytes())
    _check_evidence(request.evidence)
    composed = compose(request.core, request.candidate, request.overlays, request.lock)
    artifact = json.loads(composed.to_bytes())
    graph = compile_candidate_graph(_workspace(workspace), composed)
    checks = {
        "schema_and_references": artifact["pack"]["domain"] == graph["pack"]["domain"],
        "lock_and_composition": artifact["lock"] == sorted(
            request.lock, key=lambda pin: composed.order.index(pin["id"])
        ),
        "graph_task_index": all(graph["task_index"].get(task_id) for function in
                                composed.pack.functions.values() for workflow in
                                function.workflows.values() for task_id in workflow.tasks),
    }
    if not all(checks.values()):
        raise BuildError("Domain pack fixture checks failed")
    record: dict[str, Any] = {
        "command": "synlynk domain validate", "exit_status": 0,
        "fixtures": checks, "request_sha256": revision,
        "artifact_sha256": digest(artifact), "graph_sha256": digest(graph),
    }
    payload: dict[str, Any] = {
        "record": record, "artifact": artifact, "graph": graph,
    }
    if composed.pack.schema_version == "4.0":
        v4_gate = _build_v4_gate_bundle(
            artifact["pack"],
            gold_key=gold_key,
            fact_check=fact_check,
            gate_result=gate_result,
            review_record=review_record,
        )
        record["v4_gate_sha256"] = digest(v4_gate)
        payload["v4_gate"] = v4_gate
    folder = _folder(workspace, "validation")
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / f"{revision}.json", canonical_json(payload))
    return record


def read_validation(workspace: str | Path, revision: str, request: BuildRequest) -> dict:
    value = json.loads((_folder(workspace, "validation") / f"{revision}.json").read_bytes())
    record = value["record"]
    composed = compose(request.core, request.candidate, request.overlays, request.lock)
    if (record["request_sha256"] != revision or record["exit_status"] != 0
            or record["command"] != "synlynk domain validate"
            or record["fixtures"] != {
                "schema_and_references": True, "lock_and_composition": True, "graph_task_index": True,
            }
            or record["artifact_sha256"] != digest(value["artifact"])
            or record["graph_sha256"] != digest(value["graph"])
            or canonical_json(value["artifact"]) != composed.to_bytes()):
        raise BuildError("Invalid candidate validation record")
    if composed.pack.schema_version == "4.0":
        v4_gate = value.get("v4_gate")
        if record.get("v4_gate_sha256") != digest(v4_gate):
            raise BuildError("v4 gate attestation digest mismatch")
        _verify_v4_gate_bundle(value["artifact"]["pack"], v4_gate)
    return value


@dataclass(frozen=True)
class V4CreationResult:
    """Result of drafting, fact-checking, evaluating, and staging a v4 domain pack."""

    revision: str
    request: BuildRequest
    draft: DraftStageResult
    fact_check: FactCheckResult
    gate_result: GateResult
    review_record: ReviewRecord


def create_v4_pack(
    workspace: str | Path,
    *,
    gold_key: Optional[GoldKey],
    job_id: str,
    model: str,
    author_harness: str,
    reviewer_harness: str,
    owner_signoff: str,
    runner: Callable[[AbRequest], ArmResponse],
    grader: Callable[[GradeRequest], GradeResult],
    raw_pack: Optional[dict[str, Any]] = None,
    source_inputs: Any = None,
    extractor: Optional[Callable[[Any], dict[str, Any]]] = None,
    command_runner: Optional[Callable[[str], tuple[int, str, str]]] = None,
    source_verifier: Optional[Callable[[GraphNode, GraphNode], tuple[bool, str]]] = None,
    retriever: Optional[Callable[[GoldKeyItem], Sequence[str]]] = None,
    context_provider: Optional[Callable[[GoldKeyItem], str]] = None,
    expectations: Optional[Sequence[RetrievalExpectation]] = None,
    probes_passed: bool = True,
    is_builtin: bool = False,
    ledger: Optional[SpendLedger] = None,
    as_of: Optional[date] = None,
    blind_salt: Optional[str] = None,
    evidence: Optional[list[dict]] = None,
    core: Optional[list[dict]] = None,
    overlays: Optional[list[dict]] = None,
    budget: Optional[Budget] = None,
    meter: Optional[BudgetMeter] = None,
) -> V4CreationResult:
    """Draft a v4 pack from cited sources via G3, run G2+G4 eval gate, and stage for approval."""
    if gold_key is None or not verify_gold_key(gold_key):
        raise BuildError("v4 pack creation requires a verified, frozen gold key")

    try:
        draft = build_draft_pack(
            raw_pack or {},
            gold_key=gold_key,
            extractor=extractor,
            source_inputs=source_inputs,
        )
        fact_check = fact_check_pack(
            draft.pack_dict,
            command_runner=command_runner,
            source_verifier=source_verifier,
            as_of=as_of,
        )
    except ContentPipelineError as exc:
        raise BuildError(str(exc)) from exc

    if not fact_check.passed:
        raise BuildError(f"v4 pack fact-check failed: {'; '.join(fact_check.failures)}")

    pack_dict = draft.pack_dict
    _assert_sources_ready(pack_dict)
    pack_id = f"{pack_dict['industry']}/{pack_dict['domain']}"
    pack_version = pack_dict["version"]

    effective_retriever = retriever or make_pack_retriever(pack_dict)
    effective_context = context_provider or (
        lambda item: query_domain_pack(pack_dict, task=item.prompt)
    )

    try:
        gate_result = run_release_gate(
            gold_key,
            retriever=effective_retriever,
            runner=runner,
            grader=grader,
            model=model,
            context_provider=effective_context,
            expectations=expectations,
            citation_coverage=draft.citation_coverage,
            probes_passed=probes_passed,
            executor_harness=author_harness,
            grader_harness=reviewer_harness,
            ledger=ledger,
            pack_id=pack_id,
            pack_version=pack_version,
            blind_salt=blind_salt,
        )
    except (EvalGateError, ContentPipelineError) as exc:
        raise BuildError(str(exc)) from exc

    if not gate_result.passed:
        raise BuildError(f"Release gate failed: {'; '.join(gate_result.failures)}")

    try:
        review_record = create_review_record(
            pack_dict,
            gold_key_sha256=gold_key.sha256,
            author_harness=author_harness,
            reviewer_harness=reviewer_harness,
            owner_signoff=owner_signoff,
            fact_check_passed=fact_check.passed,
            eval_gate_passed=gate_result.passed,
            eval_metrics=gate_result.as_dict(),
            is_builtin=is_builtin,
        )
    except ContentPipelineError as exc:
        raise BuildError(str(exc)) from exc

    lock = [{"id": pack_id, "version": pack_version, "sha256": digest(pack_dict)}]
    request = BuildRequest(
        candidate=pack_dict,
        lock=lock,
        evidence=list(evidence or []),
        core=list(core or []),
        overlays=list(overlays or []),
        budget=budget or Budget(),
    )
    revision = stage(workspace, request, job_id, meter=meter)
    validate(
        workspace,
        revision,
        gold_key=gold_key,
        fact_check=fact_check,
        gate_result=gate_result,
        review_record=review_record,
    )
    return V4CreationResult(
        revision=revision,
        request=request,
        draft=draft,
        fact_check=fact_check,
        gate_result=gate_result,
        review_record=review_record,
    )
