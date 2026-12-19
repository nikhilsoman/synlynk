"""Domain Pack v4 content pipeline, gold-key tooling, fact-checking, and review records."""

from __future__ import annotations

import hashlib
import shlex
import subprocess
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Iterable, Optional

from synlynk.domain_pack_composition import canonical_json
from synlynk.domain_pack_schema import (
    _UNCITED_NODE_TYPES,
    DomainPackV2,
    GraphNode,
    ValidationError,
    is_genuine_source_hash,
    is_pending_source_hash,
    is_valid_source_content_hash,
    validate_pack_dict,
)


MAX_SPEND_PER_PACK_VERSION = Decimal("5.00")
MAX_SPEND_PER_WEEK = Decimal("25.00")
QUARTERLY_REEVAL_DAYS = 90
DEFAULT_COMMAND_TIMEOUT_SECONDS = 30


class ContentPipelineError(ValueError):
    """Base error for Domain Pack v4 content pipeline and gate failures."""


class GoldKeyError(ContentPipelineError):
    """Raised when gold-key proposal, resolution, freezing, or isolation fails."""


class FactCheckError(ContentPipelineError):
    """Raised when fact-checking encounters invalid or malformed inputs."""


class ReviewRecordError(ContentPipelineError):
    """Raised when a digest-pinned review record cannot be created or verified."""


class SpendCapError(ContentPipelineError):
    """Raised when spend exceeds the per-pack-version or weekly cap."""


def _sha256_canonical(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_iso_date(raw: str, label: str) -> Optional[date]:
    text = raw.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ContentPipelineError(f"Invalid ISO date for {label}: {raw!r}") from exc


def _parse_decimal_amount(value: str | Decimal | int | float) -> Decimal:
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise SpendCapError(f"Invalid spend amount: {value!r}") from exc
    if not amount.is_finite() or amount < 0:
        raise SpendCapError(f"Spend amount must be non-negative and finite: {value!r}")
    return amount


@dataclass
class GoldKeyItem:
    """A single blind evaluation item in a Domain Pack v4 gold key."""

    id: str
    prompt: str
    expected_answer: str
    critical_nodes: list[str] = field(default_factory=list)
    proposed_by: str = ""
    contested: bool = False
    owner_approved: Optional[bool] = None
    resolved_by: str = ""
    resolution_note: str = ""


@dataclass
class GoldKey:
    """Frozen, hashed evaluation gold key for a Domain Pack v4 version."""

    pack_id: str
    pack_version: str
    items: list[GoldKeyItem]
    frozen: bool = False
    sha256: str = ""
    created_at: str = ""
    frozen_at: str = ""


@dataclass(frozen=True)
class DraftStageResult:
    """Validated draft output from the content pipeline."""

    pack_dict: dict[str, Any]
    pack_digest: str
    gold_key_hash: str
    node_count: int
    source_count: int
    citation_coverage: float


@dataclass(frozen=True)
class FactCheckResult:
    """Outcome of source claim checks and tool/node verification commands."""

    passed: bool
    pack_digest: str
    checked_claims: int
    executed_commands: int
    failures: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReviewRecord:
    """Digest-pinned cross-harness review and owner sign-off record."""

    pack_id: str
    pack_version: str
    pack_digest: str
    gold_key_sha256: str
    author_harness: str
    reviewer_harness: str
    owner_signoff: str
    fact_check_passed: bool
    eval_gate_passed: bool
    eval_metrics: dict[str, Any] = field(default_factory=dict)
    is_builtin: bool = False
    created_at: str = ""
    record_digest: str = ""


@dataclass(frozen=True)
class FreshnessReport:
    """Freshness and quarterly re-eval status for a Domain Pack v4 pack."""

    fresh: bool
    expired_sources: list[str] = field(default_factory=list)
    drifted_sources: list[str] = field(default_factory=list)
    needs_reeval: bool = False
    pending_sources: list[str] = field(default_factory=list)


def _gold_key_payload(gold_key: GoldKey) -> dict[str, Any]:
    # Items are hashed in proposal order so item ordering is part of the canonical gold-key commitment.
    return {
        "pack_id": gold_key.pack_id,
        "pack_version": gold_key.pack_version,
        "items": [asdict(item) for item in gold_key.items],
    }


def propose_gold_key(
    pack_id: str,
    pack_version: str,
    items: Iterable[GoldKeyItem],
    *,
    created_at: Optional[str] = None,
) -> GoldKey:
    """Create an unfrozen gold key proposal from panel items."""
    item_list = [deepcopy(item) for item in items]
    if not pack_id.strip() or not pack_version.strip():
        raise GoldKeyError("pack_id and pack_version must be non-empty")
    if not item_list:
        raise GoldKeyError("Gold key must contain at least one item")
    seen: set[str] = set()
    for item in item_list:
        if not item.id.strip() or not item.prompt.strip() or not item.expected_answer.strip():
            raise GoldKeyError("Each gold key item requires non-empty id, prompt, and expected_answer")
        if item.id in seen:
            raise GoldKeyError(f"Duplicate gold key item id: {item.id!r}")
        seen.add(item.id)
    return GoldKey(
        pack_id=pack_id,
        pack_version=pack_version,
        items=item_list,
        frozen=False,
        sha256="",
        created_at=created_at or _utc_now_iso(),
    )


def resolve_contested_item(
    gold_key: GoldKey,
    item_id: str,
    *,
    approved: bool,
    owner: str,
    note: str = "",
) -> GoldKey:
    """Record owner resolution on a contested gold-key item."""
    if gold_key.frozen:
        raise GoldKeyError("Cannot modify a frozen gold key")
    if not owner.strip():
        raise GoldKeyError("Owner identity is required to resolve a contested item")
    updated = deepcopy(gold_key)
    for item in updated.items:
        if item.id == item_id:
            if not item.contested:
                raise GoldKeyError(f"Gold key item {item_id!r} is not contested")
            item.owner_approved = approved
            item.resolved_by = owner.strip()
            item.resolution_note = note
            return updated
    raise GoldKeyError(f"Unknown gold key item id: {item_id!r}")


def freeze_gold_key(gold_key: GoldKey, *, frozen_at: Optional[str] = None) -> GoldKey:
    """Freeze and hash a gold key after all contested items are owner-approved."""
    if gold_key.frozen:
        raise GoldKeyError("Gold key is already frozen")
    if not gold_key.items:
        raise GoldKeyError("Cannot freeze an empty gold key")
    for item in gold_key.items:
        if item.contested and item.owner_approved is not True:
            raise GoldKeyError(
                f"Cannot freeze gold key while contested item {item.id!r} is not owner-approved"
            )
    frozen = deepcopy(gold_key)
    frozen.frozen = True
    frozen.frozen_at = frozen_at or _utc_now_iso()
    frozen.sha256 = _sha256_canonical(_gold_key_payload(frozen))
    return frozen


def verify_gold_key(gold_key: GoldKey) -> bool:
    """Verify that a frozen gold key's sha256 matches its canonical payload."""
    if not gold_key.frozen or not gold_key.sha256:
        return False
    return gold_key.sha256 == _sha256_canonical(_gold_key_payload(gold_key))


def gold_key_ref_for_draft(gold_key: GoldKey) -> dict[str, str]:
    """Return the hash-only gold-key reference safe for visibility during drafting."""
    if not verify_gold_key(gold_key):
        raise GoldKeyError("Gold key must be frozen and valid before exposing its hash reference")
    return {
        "pack_id": gold_key.pack_id,
        "pack_version": gold_key.pack_version,
        "sha256": gold_key.sha256,
    }


def _extract_gold_key_hash(ref: Any) -> str:
    if isinstance(ref, str):
        return ref
    if isinstance(ref, dict):
        return str(ref.get("sha256", ""))
    return ""


def assert_gold_key_hidden(draft_payload: dict[str, Any], gold_key: GoldKey) -> None:
    """Enforce Invariant 3: only the gold key hash may appear in a draft pack."""
    ref = draft_payload.get("gold_key_ref")
    if isinstance(ref, dict) and set(ref.keys()) - {"pack_id", "pack_version", "sha256"}:
        raise GoldKeyError("Gold key must remain hidden from draft: only hash metadata is allowed")
    ref_hash = _extract_gold_key_hash(ref)
    if gold_key.sha256 and ref_hash and ref_hash != gold_key.sha256:
        raise GoldKeyError("Draft gold_key_ref hash does not match the frozen gold key")

    # Substring scan is a backstop against accidental leaks, not the primary isolation control:
    # it can miss paraphrases and may false-positive if legitimate pack text happens to match.
    serialized = canonical_json(draft_payload).decode("utf-8")
    for item in gold_key.items:
        if item.expected_answer in serialized or item.prompt in serialized:
            raise GoldKeyError(
                f"Gold key item {item.id!r} must remain hidden from the draft stage"
            )


def _node_citation_coverage(pack: DomainPackV2) -> tuple[int, int, float]:
    if not pack.graph or not pack.graph.nodes:
        return 0, 0, 1.0
    nodes = pack.graph.nodes
    source_count = sum(1 for node in nodes.values() if node.type == "source")
    claim_nodes = [nid for nid, node in nodes.items() if node.type not in _UNCITED_NODE_TYPES]
    if not claim_nodes:
        return len(nodes), source_count, 1.0
    cited = {edge.source for edge in pack.graph.edges if edge.type == "cites"}
    covered = sum(1 for nid in claim_nodes if nid in cited)
    return len(nodes), source_count, covered / len(claim_nodes)


def build_draft_pack(
    raw_pack: dict[str, Any],
    *,
    gold_key_ref: Optional[str | dict[str, Any]] = None,
    gold_key: Optional[GoldKey] = None,
    extractor: Optional[Callable[[Any], dict[str, Any]]] = None,
    source_inputs: Any = None,
) -> DraftStageResult:
    """Run optional extraction, attach hash-only gold-key ref, validate v4 schema, and hash."""
    if gold_key is not None:
        if not verify_gold_key(gold_key):
            raise GoldKeyError("Gold key must be frozen and valid for draft stage verification")
        if gold_key_ref is None:
            gold_key_ref = gold_key_ref_for_draft(gold_key)

    candidate = deepcopy(extractor(source_inputs) if extractor is not None else raw_pack)
    if not isinstance(candidate, dict):
        raise ContentPipelineError("Draft pack payload must be a dictionary")

    if gold_key_ref is not None:
        if isinstance(gold_key_ref, dict) and set(gold_key_ref.keys()) - {
            "pack_id",
            "pack_version",
            "sha256",
        }:
            raise GoldKeyError("gold_key_ref in draft may only expose hash metadata")
        candidate["gold_key_ref"] = deepcopy(gold_key_ref)

    try:
        validated = validate_pack_dict(candidate)
    except ValidationError as exc:
        raise ContentPipelineError(f"Draft pack failed schema validation: {exc}") from exc

    if validated.schema_version != "4.0" or validated.graph is None:
        raise ContentPipelineError("Draft pack must use schema_version '4.0' with a graph")

    # 100% node citation coverage is a schema-level guarantee enforced by validate_pack_dict (G1).
    node_count, source_count, coverage = _node_citation_coverage(validated)

    normalized_dict = validated.to_dict()
    if gold_key is not None:
        assert_gold_key_hidden(normalized_dict, gold_key)

    return DraftStageResult(
        pack_dict=normalized_dict,
        pack_digest=_sha256_canonical(normalized_dict),
        gold_key_hash=_extract_gold_key_hash(validated.gold_key_ref),
        node_count=node_count,
        source_count=source_count,
        citation_coverage=coverage,
    )


def _default_command_runner(
    command: str,
    *,
    timeout: float = DEFAULT_COMMAND_TIMEOUT_SECONDS,
) -> tuple[int, str, str]:
    completed = subprocess.run(
        shlex.split(command),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    return completed.returncode, completed.stdout, completed.stderr


def _check_source_node(source: GraphNode, as_of: date) -> Optional[str]:
    if source.status in ("expired", "drifted", "unverified"):
        return f"Source '{source.id}' has non-verified status {source.status!r}"
    if not source.content_hash.strip():
        return f"Source '{source.id}' is missing a pinned content_hash"
    if not is_valid_source_content_hash(source.content_hash):
        return f"Source '{source.id}' has invalid content_hash {source.content_hash!r}"
    expires_date = _parse_iso_date(source.expires, f"source '{source.id}' expires")
    if expires_date is not None and expires_date <= as_of:
        return f"Source '{source.id}' expired on {source.expires}"
    return None


def find_unready_sources(pack: DomainPackV2) -> list[str]:
    """Return IDs of source nodes lacking a genuine sha256:<64-hex> content_hash."""
    if pack.graph is None:
        return []
    return [
        node_id
        for node_id, node in pack.graph.nodes.items()
        if node.type == "source" and not is_genuine_source_hash(node.content_hash)
    ]


def fact_check_pack(
    raw_pack: dict[str, Any],
    *,
    command_runner: Optional[Callable[[str], tuple[int, str, str]]] = None,
    source_verifier: Optional[Callable[[GraphNode, GraphNode], tuple[bool, str]]] = None,
    as_of: Optional[date] = None,
) -> FactCheckResult:
    """Verify every claim against its pinned source and execute every verify_cmd."""
    try:
        pack = validate_pack_dict(raw_pack)
    except ValidationError as exc:
        raise FactCheckError(f"Pack failed schema validation: {exc}") from exc

    if pack.graph is None:
        raise FactCheckError("Fact-check requires a v4 pack with a graph")

    check_date = as_of or _utc_today()
    runner = command_runner or _default_command_runner
    failures: list[str] = []

    sources_by_node: dict[str, list[GraphNode]] = {}
    for edge in pack.graph.edges:
        if edge.type == "cites":
            sources_by_node.setdefault(edge.source, []).append(pack.graph.nodes[edge.target])

    checked_claims = 0
    executed_commands = 0

    for node_id, node in pack.graph.nodes.items():
        if node.type in _UNCITED_NODE_TYPES:
            continue
        checked_claims += 1
        cited_sources = sources_by_node.get(node_id, [])
        for source in cited_sources:
            source_issue = _check_source_node(source, check_date)
            if source_issue:
                failures.append(f"Node '{node_id}': {source_issue}")
            elif source_verifier is not None:
                supported, reason = source_verifier(node, source)
                if not supported:
                    failures.append(
                        f"Node '{node_id}' claim unsupported by '{source.id}': {reason}"
                    )
        if node.verify and node.verify.verification_command.strip():
            executed_commands += 1
            try:
                exit_code, _, stderr = runner(node.verify.verification_command)
            except subprocess.TimeoutExpired as exc:
                failures.append(
                    f"Node '{node_id}' verify command timed out after {exc.timeout}s: "
                    f"{node.verify.verification_command!r}"
                )
            else:
                if exit_code != 0:
                    failures.append(
                        f"Node '{node_id}' verify command failed ({exit_code}): {stderr.strip()}"
                    )

    for tool_id, tool in pack.tools.items():
        if tool.verify_cmd.strip():
            executed_commands += 1
            try:
                exit_code, _, stderr = runner(tool.verify_cmd)
            except subprocess.TimeoutExpired as exc:
                failures.append(
                    f"Tool '{tool_id}' verify_cmd {tool.verify_cmd!r} timed out after {exc.timeout}s"
                )
            else:
                if exit_code != tool.expected_exit:
                    failures.append(
                        f"Tool '{tool_id}' verify_cmd {tool.verify_cmd!r} exited {exit_code}, "
                        f"expected {tool.expected_exit}: {stderr.strip()}"
                    )

    return FactCheckResult(
        passed=not failures,
        pack_digest=_sha256_canonical(pack.to_dict()),
        checked_claims=checked_claims,
        executed_commands=executed_commands,
        failures=failures,
    )


def _review_record_payload(record: ReviewRecord) -> dict[str, Any]:
    return {
        "pack_id": record.pack_id,
        "pack_version": record.pack_version,
        "pack_digest": record.pack_digest,
        "gold_key_sha256": record.gold_key_sha256,
        "author_harness": record.author_harness,
        "reviewer_harness": record.reviewer_harness,
        "owner_signoff": record.owner_signoff,
        "fact_check_passed": record.fact_check_passed,
        "eval_gate_passed": record.eval_gate_passed,
        "eval_metrics": record.eval_metrics,
        "is_builtin": record.is_builtin,
        "created_at": record.created_at,
    }


def create_review_record(
    raw_pack: dict[str, Any],
    *,
    gold_key_sha256: str,
    author_harness: str,
    reviewer_harness: str,
    owner_signoff: str,
    fact_check_passed: bool,
    eval_gate_passed: bool,
    eval_metrics: Optional[dict[str, Any]] = None,
    is_builtin: bool = False,
    created_at: Optional[str] = None,
) -> ReviewRecord:
    """Create a digest-pinned review record; built-in packs receive no gate exemption."""
    try:
        pack = validate_pack_dict(raw_pack)
    except ValidationError as exc:
        raise ReviewRecordError(f"Pack failed schema validation: {exc}") from exc

    if not author_harness.strip() or not reviewer_harness.strip():
        raise ReviewRecordError("Both author_harness and reviewer_harness are required")
    if author_harness.strip().lower() == reviewer_harness.strip().lower():
        raise ReviewRecordError("Independent cross-harness review requires distinct harnesses")
    if not owner_signoff.strip():
        raise ReviewRecordError("owner_signoff is required")
    if not fact_check_passed:
        raise ReviewRecordError("Cannot create review record: fact-check gate did not pass")
    if not eval_gate_passed:
        raise ReviewRecordError("Cannot create review record: eval gate did not pass")
    if not gold_key_sha256.strip():
        raise ReviewRecordError("gold_key_sha256 is required")
    unready = find_unready_sources(pack)
    if unready:
        raise ReviewRecordError(
            f"Cannot create review record: sources have pending or unverified content_hash: {unready}"
        )

    expected_pack_id = f"{pack.industry}/{pack.domain}"
    if isinstance(pack.gold_key_ref, dict):
        if pack.gold_key_ref.get("pack_id") != expected_pack_id:
            raise ReviewRecordError(
                f"Pack gold_key_ref pack_id {pack.gold_key_ref.get('pack_id')!r} "
                f"does not match {expected_pack_id!r}"
            )
        if pack.gold_key_ref.get("pack_version") != pack.version:
            raise ReviewRecordError(
                f"Pack gold_key_ref pack_version {pack.gold_key_ref.get('pack_version')!r} "
                f"does not match {pack.version!r}"
            )

    pack_ref_hash = _extract_gold_key_hash(pack.gold_key_ref)
    if pack_ref_hash and pack_ref_hash != gold_key_sha256:
        raise ReviewRecordError("Pack gold_key_ref hash does not match gold_key_sha256")

    pack_digest = _sha256_canonical(pack.to_dict())
    record = ReviewRecord(
        pack_id=expected_pack_id,
        pack_version=pack.version,
        pack_digest=pack_digest,
        gold_key_sha256=gold_key_sha256,
        author_harness=author_harness.strip(),
        reviewer_harness=reviewer_harness.strip(),
        owner_signoff=owner_signoff.strip(),
        fact_check_passed=True,
        eval_gate_passed=True,
        eval_metrics=deepcopy(eval_metrics) if eval_metrics is not None else {},
        is_builtin=is_builtin,
        created_at=created_at or _utc_now_iso(),
    )
    record_digest = _sha256_canonical(_review_record_payload(record))
    return ReviewRecord(**{**asdict(record), "record_digest": record_digest})


def verify_review_record(
    record: ReviewRecord,
    raw_pack: dict[str, Any],
    *,
    gold_key_sha256: Optional[str] = None,
) -> bool:
    """Verify record integrity, cross-harness sign-off, and pack digest pinning."""
    if not record.record_digest or record.record_digest != _sha256_canonical(
        _review_record_payload(record)
    ):
        return False
    if not record.fact_check_passed or not record.eval_gate_passed:
        return False
    if not record.owner_signoff.strip():
        return False
    if record.author_harness.strip().lower() == record.reviewer_harness.strip().lower():
        return False
    if gold_key_sha256 is not None and record.gold_key_sha256 != gold_key_sha256:
        return False
    try:
        pack = validate_pack_dict(raw_pack)
    except ValidationError:
        return False
    if find_unready_sources(pack):
        return False
    expected_pack_id = f"{pack.industry}/{pack.domain}"
    if isinstance(pack.gold_key_ref, dict):
        if (
            pack.gold_key_ref.get("pack_id") != expected_pack_id
            or pack.gold_key_ref.get("pack_version") != pack.version
        ):
            return False
        ref_hash = pack.gold_key_ref.get("sha256")
        if ref_hash and ref_hash != record.gold_key_sha256:
            return False
    elif (
        isinstance(pack.gold_key_ref, str)
        and pack.gold_key_ref
        and pack.gold_key_ref != record.gold_key_sha256
    ):
        return False
    return record.pack_digest == _sha256_canonical(pack.to_dict())


@dataclass
class SpendLedger:
    """In-memory $5/pack-version and $25/week spend ledger (persistence is G4/G5 scope)."""

    per_version_cap: Decimal = MAX_SPEND_PER_PACK_VERSION
    weekly_cap: Decimal = MAX_SPEND_PER_WEEK
    _entries: list[tuple[str, str, Decimal, date]] = field(default_factory=list)

    def record(
        self,
        pack_id: str,
        pack_version: str,
        amount: str | Decimal | int | float,
        *,
        when: Optional[date] = None,
    ) -> Decimal:
        """Record spend if within both per-pack-version and weekly caps."""
        cost = _parse_decimal_amount(amount)
        entry_date = when or _utc_today()
        iso_year, iso_week, _ = entry_date.isocalendar()

        version_total = sum(
            (
                entry_cost
                for pid, pver, entry_cost, _ in self._entries
                if pid == pack_id and pver == pack_version
            ),
            start=Decimal("0"),
        )
        if version_total + cost > self.per_version_cap:
            raise SpendCapError(
                f"Spend for {pack_id}@{pack_version} would exceed "
                f"${self.per_version_cap} pack version cap"
            )

        weekly_total = sum(
            (
                entry_cost
                for _, _, entry_cost, d in self._entries
                if d.isocalendar()[:2] == (iso_year, iso_week)
            ),
            start=Decimal("0"),
        )
        if weekly_total + cost > self.weekly_cap:
            raise SpendCapError(
                f"Spend for week {iso_year}-W{iso_week:02d} would exceed "
                f"${self.weekly_cap} weekly cap"
            )

        self._entries.append((pack_id, pack_version, cost, entry_date))
        return cost


def check_pack_freshness(
    raw_pack: dict[str, Any],
    *,
    as_of: Optional[date] = None,
    last_eval_date: Optional[date] = None,
) -> FreshnessReport:
    """Check source expiration, drift status, and quarterly re-eval schedule."""
    try:
        pack = validate_pack_dict(raw_pack)
    except ValidationError as exc:
        raise ContentPipelineError(f"Pack failed schema validation: {exc}") from exc

    check_date = as_of or _utc_today()
    expired_sources: list[str] = []
    drifted_sources: list[str] = []
    pending_sources: list[str] = []

    if pack.graph is not None:
        for node_id, node in pack.graph.nodes.items():
            if node.type != "source":
                continue
            expires_date = _parse_iso_date(node.expires, f"source '{node_id}' expires")
            if node.status == "expired" or (
                expires_date is not None and expires_date <= check_date
            ):
                expired_sources.append(node_id)
            if node.status == "drifted":
                drifted_sources.append(node_id)
            if is_pending_source_hash(node.content_hash):
                pending_sources.append(node_id)

    needs_reeval = (
        last_eval_date is None or (check_date - last_eval_date).days >= QUARTERLY_REEVAL_DAYS
    )
    fresh = not expired_sources and not drifted_sources and not pending_sources and not needs_reeval
    return FreshnessReport(
        fresh=fresh,
        expired_sources=expired_sources,
        drifted_sources=drifted_sources,
        needs_reeval=needs_reeval,
        pending_sources=pending_sources,
    )
