"""Local owner enrollment, attested review and atomic domain pack activation."""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import stat
import sys
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from synlynk.domain_pack_composition import canonical_json
from synlynk.domain_pack_creator import (
    _is_digest,
    _store,
    atomic_write,
    digest,
    read_staged,
    read_validation,
)
from synlynk.product_store import identity_slug_from_config, state_db_path
from synlynk.state_registry import (
    StateRegistryError, canonical_path, ensure_registered_product, registry_path,
)


POLICY_VERSION = 1
BUILTINS = "builtins"
TASK_BINDING_PREFIX = "SYNLYNK_DOMAIN_PACK_BINDING: "


class GateError(ValueError):
    """A managed workspace or activation could not be verified."""


_INVALID = (OSError, ValueError, TypeError, KeyError, sqlite3.Error, StateRegistryError)


@dataclass(frozen=True)
class Resolution:
    managed: bool
    revision: str | None = None
    generation: dict | None = None


def _workspace(root: str | Path) -> str:
    checkout = Path(root).resolve()
    for candidate in (checkout, *checkout.parents):
        git = candidate / ".git"
        if git.is_dir():
            return str(candidate)
        if git.is_file():
            # Linked worktrees point to .git/worktrees/<id>. Verify the
            # backlink so an unrelated checkout cannot claim that identity.
            prefix, separator, path = git.read_text(encoding="utf-8").strip().partition(": ")
            if prefix != "gitdir" or not separator:
                raise GateError("Invalid Git worktree link")
            admin = (candidate / path).resolve()
            common = admin.parent.parent
            if admin.parent.name == "worktrees" and common.name == ".git":
                backlink = (admin / "gitdir").read_text(encoding="utf-8").strip()
                if (admin / backlink).resolve() != git.resolve():
                    raise GateError("Git worktree link points to a different checkout")
                return str(common.parent)
            return str(candidate)
    return str(checkout)


def _location(root: str | Path) -> Path:
    return Path.home() / ".synlynk" / "workspaces" / ".domain-packs" / digest(_workspace(root))


def _marker(root: str | Path) -> Path:
    return Path(_workspace(root)) / ".synlynk" / "domain_packs" / "managed"


def _owned(path: Path, *, directory: bool = False) -> None:
    info = path.lstat()
    expected_kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected_kind(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise GateError(f"Unsafe owner state path: {path}")


def _secure_directory(path: Path, *, create: bool = False) -> None:
    home = Path.home()
    for part in reversed((path, *path.parents)):
        if part == home or home in part.parents:
            if create and part != home:
                part.mkdir(mode=0o700, exist_ok=True)
            _owned(part, directory=True)


def _connect(db: Path, *, write: bool = False) -> sqlite3.Connection:
    if not db.is_relative_to(Path.home() / ".synlynk" / "workspaces"):
        raise GateError("Domain pack state database must be in the owner workspace store")
    _secure_directory(db.parent)
    _owned(db)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = db.with_name(db.name + suffix)
        if os.path.lexists(sidecar):
            _owned(sidecar)
    return sqlite3.connect(f"{db.as_uri()}?mode={'rw' if write else 'ro'}", uri=True)


@contextmanager
def _lock(location: Path):
    fd = os.open(location / "switch.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as handle:
        _owned(location / "switch.lock")
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _database_path(location: Path) -> Path:
    _secure_directory(location)
    reference = location / "database.json"
    _owned(reference)
    reference = json.loads(reference.read_bytes())
    return Path(reference["database"])


def _database(location: Path, root: str | Path, *, write: bool = False):
    conn = _connect(_database_path(location), write=write)
    try:
        row = conn.execute(
            "SELECT owner_uid FROM domain_pack_enrollment WHERE workspace = ?", (_workspace(root),)
        ).fetchone()
        if row != (os.geteuid(),):
            raise GateError("Workspace owner enrollment is missing or belongs to another OS user")
    except BaseException:
        conn.close()
        raise
    return conn


def _interactive_owner() -> None:
    if not sys.stdin.isatty() or os.environ.get("SYNLYNK_GH_ROLE"):
        raise GateError("Owner approval requires an interactive owner account")


def enroll(root: str | Path) -> Path:
    """Enroll the current OS owner, retaining the existing product job ledger."""
    location = _location(root)
    try:
        _secure_directory(location, create=True)
        with _lock(location):
            reference = location / "database.json"
            if os.path.lexists(reference):
                with closing(_database(location, root)):
                    return _database_path(location)
            if os.path.lexists(_marker(root)):
                raise GateError("Managed workspace enrollment record is missing")
            slug = identity_slug_from_config(_workspace(root))
            registry = registry_path()
            for path in (registry, registry.with_name(f".{registry.name}.lock")):
                if os.path.lexists(path):
                    _owned(path)
            db = canonical_path(slug, state_db_path(slug))
            if not db.is_relative_to(Path.home() / ".synlynk" / "workspaces"):
                raise GateError("Canonical state database is outside the owner workspace store")
            _secure_directory(db.parent, create=True)
            if not os.path.lexists(db):
                fd = os.open(db, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                os.close(fd)
            ensure_registered_product(slug, db, repo_path=Path(_workspace(root)))
            with closing(_connect(db, write=True)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS domain_pack_enrollment (
                        workspace TEXT PRIMARY KEY, owner_uid INTEGER NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS domain_pack_approvals (
                        workspace TEXT NOT NULL, approval_sha256 TEXT NOT NULL,
                        record TEXT NOT NULL, PRIMARY KEY (workspace, approval_sha256)
                    );
                """)
                conn.execute("INSERT OR IGNORE INTO domain_pack_enrollment VALUES (?, ?)",
                             (_workspace(root), os.geteuid()))
                if conn.execute("SELECT owner_uid FROM domain_pack_enrollment WHERE workspace = ?",
                                (_workspace(root),)).fetchone() != (os.geteuid(),):
                    raise GateError("Workspace enrollment belongs to another OS user")
            atomic_write(location / "active.json", canonical_json({"revision": BUILTINS}))
            atomic_write(reference, canonical_json({"database": str(db)}))
            marker = _store(root) / "managed"
            marker.parent.mkdir(parents=True, exist_ok=True)
            # The repo marker can only deny legacy resolution. Owner state authorizes it.
            try:
                marker.touch(exist_ok=False)
            except FileExistsError:
                pass
            return db
    except _INVALID as exc:
        raise GateError(f"Cannot enroll domain packs: {exc}") from exc


def _pointer_record(location: Path) -> dict:
    path = location / "active.json"
    _owned(path)
    pointer = json.loads(path.read_bytes())
    revision = pointer["revision"]
    if revision != BUILTINS and not _is_digest(revision):
        raise GateError("Invalid active generation pointer")
    return pointer


def _pointer(location: Path) -> str:
    return _pointer_record(location)["revision"]


def _binding(root, revision, request, validation, baseline) -> dict:
    return {
        **draft_binding(root, request), "revision": revision, "baseline": baseline,
        "validation_sha256": digest(validation["record"]), "policy_version": POLICY_VERSION,
    }


def draft_binding(root, request) -> dict:
    return {
        "workspace": _workspace(root), "candidate_sha256": digest(request.candidate),
        "lock_sha256": digest(request.lock),
    }


def _task_binding(task: str) -> dict:
    lines = [line.removeprefix(TASK_BINDING_PREFIX) for line in task.splitlines()
             if line.startswith(TASK_BINDING_PREFIX)]
    if len(lines) > 1:
        raise GateError("Job task includes conflicting domain pack bindings")
    binding = json.loads(lines[0] if lines else task)
    if not isinstance(binding, dict):
        raise GateError("Job task is missing a domain pack binding")
    return binding


def review_binding(root: str | Path, revision: str) -> dict:
    """Return the exact JSON task payload for an independent review dispatch."""
    location = _location(root)
    try:
        with closing(_database(location, root)):
            baseline = _pointer(location)
            request, _ = read_staged(root, revision)
            return _binding(root, revision, request, read_validation(root, revision, request), baseline)
    except _INVALID as exc:
        raise GateError(f"Cannot bind a review: {exc}") from exc


def _job(conn, job_id, role, purpose):
    job = conn.execute(
        "SELECT role, purpose, task, status, exit_code, task_type, task_type_explicit "
        "FROM daemon_jobs WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    if not job or job[0] != role:
        raise GateError(f"Missing or ineligible {role} job: {job_id}")
    # The dispatcher currently classifies explicit architect review tasks as other.
    if job[1] != purpose and not (
        role == "architect" and purpose == "review" and job[1] == "other" and job[5:] == ("review", 1)
    ):
        raise GateError(f"Missing or ineligible {role} job: {job_id}")
    return job


def _identity(conn, job_id, role, purpose) -> tuple[str, str]:
    job = _job(conn, job_id, role, purpose)
    rows = conn.execute(
        "SELECT DISTINCT harness, model, agent_role FROM cost_entries_effective WHERE job_id = ?", (job_id,)
    ).fetchall()
    if ((purpose == "review" and job[3:5] != ("completed", 0))
            or len(rows) != 1 or rows[0][2] != role
            or any(not isinstance(value, str) or not value.strip() for value in rows[0][:2])):
        raise GateError(f"Missing completed job or attested execution identity: {job_id}")
    return tuple(value.strip().casefold() for value in rows[0][:2])


def _reviews(conn, binding, drafter, reviewer, architect=None) -> list[dict]:
    draft_identity = _identity(conn, drafter, "dev", "implementation")
    task = _task_binding(_job(conn, drafter, "dev", "implementation")[2])
    keys = ("workspace", "candidate_sha256", "lock_sha256")
    if any(task.get(key) != binding[key] for key in keys):
        raise GateError("Drafting job does not attest these inputs")
    reviews = []
    for role, job_id in (("qa", reviewer), ("architect", architect)):
        if role == "architect" and not job_id:
            continue
        harness, model = _identity(conn, job_id, role, "review")
        if harness == draft_identity[0] or model == draft_identity[1]:
            raise GateError(f"Review needs an independent harness and model: {job_id}")
        task = _task_binding(_job(conn, job_id, role, "review")[2])
        evidence = conn.execute(
            "SELECT result, payload_json FROM job_evidence WHERE job_id = ? "
            "AND kind = 'domain_pack_review'", (job_id,),
        ).fetchall()
        if (task != binding or not evidence or
                any(result != "pass" or json.loads(payload) != binding for result, payload in evidence)):
            raise GateError(f"Review job did not pass for these exact inputs: {job_id}")
        reviews.append({"job_id": job_id, "role": role, "harness": harness, "model": model})
    return reviews


def record_review(root: str | Path, revision: str, decision: str) -> None:
    """Record the verdict of a running job whose trusted task binds these inputs."""
    job_id = os.environ.get("SYNLYNK_JOB_ID")
    location = _location(root)
    if not job_id or decision not in {"pass", "fail"}:
        raise GateError("Review requires a dispatched job and an explicit verdict")
    try:
        binding = review_binding(root, revision)
        with closing(_database(location, root, write=True)) as conn, conn:
            row = conn.execute("SELECT role FROM daemon_jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not row or row[0] not in {"qa", "architect"}:
                raise GateError("Review must run as a QA or architect job")
            job = _job(conn, job_id, row[0], "review")
            if job[3] != "running" or _task_binding(job[2]) != binding:
                raise GateError("Running review job does not match these inputs")
            evidence_id = digest([job_id, binding, decision])
            conn.execute(
                """INSERT OR IGNORE INTO job_evidence
                   (evidence_id, job_id, kind, result, observed_at, source, payload_json, event_id)
                   VALUES (?, ?, 'domain_pack_review', ?, CURRENT_TIMESTAMP, 'domain review', ?, ?)""",
                (evidence_id, job_id, decision, canonical_json(binding).decode(), evidence_id),
            )
    except _INVALID as exc:
        raise GateError(f"Cannot record review: {exc}") from exc


def _boundary(pack) -> dict:
    if pack is None:
        return {"interfaces": {}, "tools": {}, "task_bindings": {}}
    return {
        "interfaces": pack.get("interfaces") or {},
        "tools": {
            stack: sorted(value["tools"]) for stack, value in pack["stacks"].items() if value.get("tools")
        },
        "task_bindings": {
            "/".join((function_id, workflow_id, task_id)): {
                "tools": sorted(task.get("tools", [])),
                "verification_command": task.get("verification_command"),
            }
            for function_id, function in pack["functions"].items()
            for workflow_id, workflow in function["workflows"].items()
            for task_id, task in workflow["tasks"].items()
            if task.get("tools") or task.get("verification_command")
        },
    }


def _requires_architect(active: Resolution, pack: dict) -> bool:
    from synlynk.domain_pack_loader import load_builtin_pack

    baseline = active.generation["artifact"]["pack"] if active.generation else None
    if baseline is None:
        builtin = load_builtin_pack(pack["domain"])
        baseline = builtin.to_dict() if builtin else None
    return _boundary(baseline) != _boundary(pack)


def _approval(conn, location, root, revision, reviewer, architect, accept_breaking) -> dict:
    from synlynk.domain_pack_composition import ComposedPack
    from synlynk.domaingraph import compile_candidate_graph
    from synlynk.domain_pack_updater import _replacement, _require_guidance, compare

    active = _baseline(location)
    request, drafter = read_staged(root, revision)
    validation = read_validation(root, revision, request)
    artifact = validation["artifact"]
    previous, classification = _replacement(active, request, artifact)
    comparison = None
    if previous is not None:
        comparison = compare(previous, artifact, _workspace(root), check_pins=active.generation is not None)
        classification = comparison["classification"]
        graph_digest = comparison["new_graph_sha256"]
    else:
        graph_digest = digest(compile_candidate_graph(_workspace(root), ComposedPack(canonical_json(artifact))))
    if graph_digest != validation["record"]["graph_sha256"]:
        raise GateError("Validated graph differs from the current workspace compilation")
    binding = _binding(root, revision, request, validation, active.revision)
    if _requires_architect(active, validation["artifact"]["pack"]) and not architect:
        raise GateError("An architect review is required for contract or permission changes")
    if classification == "major":
        _require_guidance(request)
        if accept_breaking is not True:
            raise GateError("Breaking change requires explicit owner acceptance")
    reviews = _reviews(conn, binding, drafter, reviewer, architect)
    return {
        "binding": binding, "drafter": drafter, "reviews": reviews,
        "owner_uid": os.geteuid(), "decision": "approve", "validation": validation["record"],
        "comparison": comparison, "accepted_breaking": classification == "major",
    }


def approve(root: str | Path, revision: str, reviewer: str, architect: str | None = None,
            *, accept_breaking: bool = False) -> str:
    _interactive_owner()
    location = _location(root)
    try:
        _secure_directory(location)
        with _lock(location), closing(_database(location, root, write=True)) as conn, conn:
            record = _approval(conn, location, root, revision, reviewer, architect, accept_breaking)
            approval_id = digest(record)
            conn.execute("INSERT OR IGNORE INTO domain_pack_approvals VALUES (?, ?, ?)",
                         (_workspace(root), approval_id, canonical_json(record).decode()))
            return approval_id
    except _INVALID as exc:
        raise GateError(f"Cannot approve domain pack: {exc}") from exc


def _verify_approval(conn, root, record) -> None:
    binding = record["binding"]
    if (record["decision"] != "approve" or record["owner_uid"] != os.geteuid()
            or binding["workspace"] != _workspace(root) or binding["policy_version"] != POLICY_VERSION
            or binding["validation_sha256"] != digest(record["validation"])):
        raise GateError("Invalid generation approval")
    row = conn.execute(
        "SELECT record FROM domain_pack_approvals WHERE workspace = ? AND approval_sha256 = ?",
        (_workspace(root), digest(record)),
    ).fetchone()
    if not row or json.loads(row[0]) != record:
        raise GateError("Missing or invalid generation approval")
    reviewers = {entry["role"]: entry["job_id"] for entry in record["reviews"]}
    if _reviews(conn, binding, record["drafter"], reviewers["qa"], reviewers.get("architect")) != record["reviews"]:
        raise GateError("Generation job attestations changed")


def _read_generation(location, revision) -> dict:
    if not _is_digest(revision):
        raise GateError("Invalid generation revision")
    path = location / f"generation-{revision}.json"
    _owned(path)
    payload = path.read_bytes()
    generation = json.loads(payload)
    if canonical_json(generation) != payload or digest(generation) != revision:
        raise GateError("Generation digest mismatch")
    validation = generation["approval"]["validation"]
    if (validation["artifact_sha256"] != digest(generation["artifact"])
            or validation["graph_sha256"] != digest(generation["graph"])):
        raise GateError("Generation artifact digest mismatch")
    if "request" in generation:
        binding = generation["approval"]["binding"]
        request = generation["request"]
        if (digest(request) != binding["revision"] or digest(request["candidate"]) != binding["candidate_sha256"]
                or digest(request["lock"]) != binding["lock_sha256"]):
            raise GateError("Generation request digest mismatch")
    return generation


def _baseline(location) -> Resolution:
    revision = _pointer(location)
    generation = None if revision == BUILTINS else _read_generation(location, revision)
    return Resolution(True, revision, generation)


def _active(conn, location, root) -> Resolution:
    active = _baseline(location)
    if active.generation is not None:
        _verify_approval(conn, root, active.generation["approval"])
    return active


def resolve(root: str | Path) -> Resolution:
    """Read one pointer. Invalid owner state is managed and supplies no guidance."""
    try:
        location = _location(root)
        location.lstat()
    except FileNotFoundError:
        return Resolution(os.path.lexists(_marker(root)))
    except _INVALID:
        return Resolution(True)
    try:
        with closing(_database(location, root)) as conn:
            return _active(conn, location, root)
    except _INVALID:
        return Resolution(True)


def activate(root: str | Path, revision: str) -> str:
    from synlynk.domain_pack_updater import _replacement

    location = _location(root)
    _secure_directory(location)
    with _lock(location), closing(_database(location, root)) as conn:
        try:
            current = _baseline(location)
            request, drafter = read_staged(root, revision)
            validated = read_validation(root, revision, request)
            binding = _binding(root, revision, request, validated, current.revision)
            if current.generation is not None:
                active_binding = current.generation["approval"]["binding"]
                if dict(binding, baseline=active_binding["baseline"]) == active_binding:
                    try:
                        _verify_approval(conn, root, current.generation["approval"])
                    except GateError:
                        pass  # An invalid current approval may be replaced by a fresh one.
                    else:
                        return current.revision
            records = conn.execute("SELECT record FROM domain_pack_approvals WHERE workspace = ?",
                                   (_workspace(root),)).fetchall()
            for (serialized,) in records:
                record = json.loads(serialized)
                if record["binding"] == binding and record["drafter"] == drafter:
                    break
            else:
                raise GateError("Missing approval for this candidate, baseline and policy")
            _verify_approval(conn, root, record)
            _, classification = _replacement(current, request, validated["artifact"])
            comparison = record.get("comparison") or {}
            if (classification == "major" or comparison.get("classification") == "major") and (
                record.get("accepted_breaking") is not True
            ):
                raise GateError("Breaking change requires explicit owner acceptance")
            generation = {
                "approval": record, "artifact": validated["artifact"], "graph": validated["graph"],
                "request": json.loads(request.to_bytes()),
            }
            new_revision = digest(generation)
            atomic_write(location / f"generation-{new_revision}.json", canonical_json(generation))
        except _INVALID as exc:
            raise GateError(f"Cannot activate domain pack: {exc}") from exc
        pointer = _pointer_record(location)
        pointer["revision"] = new_revision
        atomic_write(location / "active.json", canonical_json(pointer))
        return new_revision


def rollback(root: str | Path, revision: str, reason: str, *, actor: int | None = None) -> str:
    """Restore a previously published generation using the same verification gate."""
    from synlynk.domain_pack_creator import BuildRequest
    from synlynk.domain_pack_updater import _composition

    _interactive_owner()
    if actor is None:
        actor = os.geteuid()
    if type(actor) is not int or actor != os.geteuid():
        raise GateError("Rollback actor must match the enrolled OS owner")
    if not reason.strip():
        raise GateError("A rollback reason is required")
    location = _location(root)
    try:
        _secure_directory(location)
        with _lock(location), closing(_database(location, root)) as conn:
            pointer = _pointer_record(location)
            target = _read_generation(location, revision)
            _verify_approval(conn, root, target["approval"])
            if "request" in target:
                request = BuildRequest.from_bytes(canonical_json(target["request"]))
                if _composition(request).to_bytes() != canonical_json(target["artifact"]):
                    raise GateError("Rollback target differs from its reviewed composition")
            if pointer["revision"] != revision:
                pointer.setdefault("rollback_history", []).append({
                    "from": pointer["revision"], "to": revision, "reason": reason, "actor_uid": actor,
                })
                pointer["revision"] = revision
                atomic_write(location / "active.json", canonical_json(pointer))
            return revision
    except _INVALID as exc:
        raise GateError(f"Cannot roll back domain pack: {exc}") from exc
