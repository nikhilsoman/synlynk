"""Offline build requests and validation for staged domain packs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

from synlynk.domain_pack_content import (
    GoldKey, SpendLedger, build_draft_pack, check_pack_freshness, fact_check_pack,
    gold_key_ref_for_draft, verify_gold_key,
)
from synlynk.domain_pack_eval import (
    AbMetrics, AbRequest, ArmResponse, GateMetrics, GradeRequest, GradeResult,
    RetrievalMetrics, evaluate_release_gate, make_pack_retriever, run_release_gate,
)
from synlynk.domain_pack_query import query_domain_pack
from synlynk.domain_pack_schema import GraphNode

from synlynk.domain_pack_composition import canonical_json, compose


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


@dataclass(frozen=True)
class ReleaseInputs:
    gold_key: GoldKey
    fetch: Callable[[GraphNode], bytes | None]
    supports: Callable[[GraphNode, GraphNode, bytes], bool]
    command_runner: Callable[[str], tuple[int, str, str]]
    runner: Callable[[AbRequest], ArmResponse]
    grader: Callable[[GradeRequest], GradeResult]
    model: str
    executor_harness: str
    grader_harness: str
    ledger: SpendLedger


def draft_v4(source_inputs: object, *, extractor: Callable[[object], dict], gold_key: GoldKey) -> BuildRequest:
    """Extract from local source inputs and pin the resulting v4 manifest."""
    if not verify_gold_key(gold_key):
        raise BuildError("A verified frozen gold key is required")
    draft = build_draft_pack({}, extractor=extractor, source_inputs=source_inputs,
                             gold_key=gold_key)
    pack = draft.pack_dict
    _check_gold_key(pack, gold_key)
    return BuildRequest(pack, [{"id": gold_key.pack_id, "version": pack["version"],
                                "sha256": digest(pack)}])


def _check_gold_key(pack: dict, key: GoldKey) -> None:
    if (not verify_gold_key(key)
            or key.pack_id != f"{pack['industry']}/{pack['domain']}"
            or key.pack_version != pack["version"]
            or pack.get("gold_key_ref") != gold_key_ref_for_draft(key)):
        raise BuildError("Pack requires a matching verified frozen gold key")


def _release_evidence(pack: dict, inputs: ReleaseInputs | None) -> dict:
    from synlynk.domain_pack_updater import check_citations

    if inputs is None:
        raise BuildError("V4 validation requires release inputs")
    if (not inputs.executor_harness.strip() or not inputs.grader_harness.strip()
            or inputs.executor_harness.strip().lower() == inputs.grader_harness.strip().lower()):
        raise BuildError("Release evaluation requires distinct executor and grader harnesses")
    if not all(callable(runner) for runner in (
        inputs.fetch, inputs.supports, inputs.command_runner, inputs.runner, inputs.grader
    )):
        raise BuildError("Release evaluation requires injected runners")
    key = inputs.gold_key
    _check_gold_key(pack, key)
    draft = build_draft_pack(pack, gold_key=key)
    citations = check_citations(pack, fetch=inputs.fetch, supports=inputs.supports)
    if not citations["qa_passed"]:
        raise BuildError(f"Citation QA failed: {citations}")
    facts = fact_check_pack(pack, command_runner=inputs.command_runner)
    if not facts.passed:
        raise BuildError(f"Pack fact-check failed: {facts.failures}")
    result = run_release_gate(
        key, retriever=make_pack_retriever(pack), runner=inputs.runner,
        grader=inputs.grader, model=inputs.model,
        context_provider=lambda item: query_domain_pack(pack, task=item.prompt),
        citation_coverage=draft.citation_coverage, probes_passed=facts.passed,
        executor_harness=inputs.executor_harness, grader_harness=inputs.grader_harness,
        ledger=inputs.ledger, pack_id=key.pack_id, pack_version=key.pack_version,
    )
    if not result.passed:
        raise BuildError(f"Pack release gate failed: {result.failures}")
    return {"gold_key_sha256": key.sha256, "metrics": result.metrics.as_dict(),
            "evaluated": datetime.now(timezone.utc).date().isoformat()}


def _recheck_release(pack: dict, evidence: dict) -> None:
    # The existing independent QA and owner approval bind these metrics to
    # the exact request and artifact through the validation-record digest.
    try:
        ref = pack["gold_key_ref"]
        if not _is_digest(evidence["gold_key_sha256"]) or ref != {
            "pack_id": f"{pack['industry']}/{pack['domain']}",
            "pack_version": pack["version"], "sha256": evidence["gold_key_sha256"],
        }:
            raise BuildError("Invalid release gold key binding")
        evaluated = date.fromisoformat(evidence["evaluated"])
        today = datetime.now(timezone.utc).date()
        if evaluated > today or not check_pack_freshness(
            pack, as_of=today, last_eval_date=evaluated,
        ).fresh:
            raise BuildError("Release evidence is stale")
        metrics = dict(evidence["metrics"])
        metrics["retrieval"] = RetrievalMetrics(**metrics["retrieval"])
        metrics["ab"] = AbMetrics(**metrics["ab"])
        if not evaluate_release_gate(GateMetrics(**metrics)).passed:
            raise BuildError("Pack release gate failed")
    except (KeyError, TypeError, ValueError) as exc:
        raise BuildError(f"Invalid v4 release evidence: {exc}") from exc


def validate(workspace: str | Path, revision: str, *,
             release: ReleaseInputs | None = None) -> dict:
    """Validate and compile the candidate in isolation using fixed local checks."""
    from synlynk.domaingraph import compile_candidate_graph
    from synlynk.domain_pack_activation import _workspace

    request, _ = read_staged(workspace, revision)
    _reserve(BudgetMeter(request.budget), request.to_bytes())
    _check_evidence(request.evidence)
    composed = compose(request.core, request.candidate, request.overlays, request.lock)
    artifact = json.loads(composed.to_bytes())
    evidence = (_release_evidence(artifact["pack"], release)
                if composed.pack.schema_version == "4.0" else None)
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
    record = {
        "command": "synlynk domain validate", "exit_status": 0,
        "fixtures": checks, "request_sha256": revision,
        "artifact_sha256": digest(artifact), "graph_sha256": digest(graph),
    }
    if evidence is not None:
        record["release"] = evidence
    folder = _folder(workspace, "validation")
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / f"{revision}.json", canonical_json({
        "record": record, "artifact": artifact, "graph": graph,
    }))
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
        _recheck_release(value["artifact"]["pack"], record.get("release", {}))
    return value
