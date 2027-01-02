"""Workspace-level storage for durable agents' charter, memory, and
Statements of Record. See docs/superpowers/specs/2026-08-15-workspace-agent-artifact-storage-design.md.
"""
import fcntl
import hashlib
import json
import os
import re
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from synlynk import _write_json_atomic
from synlynk import charter_schema

_FALLBACK_WORKSPACE_ROOTS = {}
_REPO_ROOT = ContextVar("agent_store_repo_root", default=".")
_WORKSPACE_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def workspace_repo(repo_path):
    """Scope registry and charter access without changing the process cwd."""
    token = _REPO_ROOT.set(os.fspath(repo_path))
    try:
        yield
    finally:
        _REPO_ROOT.reset(token)


def _config_path() -> str:
    workspace_path = os.path.join(_REPO_ROOT.get(), ".synlynk", "workspace.json")
    if os.path.exists(workspace_path):
        return workspace_path
    return os.path.join(_REPO_ROOT.get(), ".synlynk", "config.json")


def _load_raw_config() -> dict:
    path = _config_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {}


def _is_workspace_uuid(value: str) -> bool:
    return bool(value and _WORKSPACE_UUID_RE.match(str(value).strip()))


def _recover_workspace_id_from_projections() -> Optional[str]:
    """Read UUID workspace_id from generated `.synlynk/agents/*.yaml` pointers.

    identity_slug and workspace_id share `~/.synlynk/workspaces/<id>/`. If
    config.workspace_id was overwritten with the slug, the agent registry is
    still keyed by the UUID in those projections (LIVE-16 follow-up / #1796).
    """
    agents_dir = os.path.join(_REPO_ROOT.get(), ".synlynk", "agents")
    if not os.path.isdir(agents_dir):
        return None
    found = []
    try:
        names = os.listdir(agents_dir)
    except OSError:
        return None
    for name in names:
        if not name.endswith(".yaml"):
            continue
        path = os.path.join(agents_dir, name)
        try:
            with open(path) as fh:
                for line in fh:
                    if line.startswith("workspace_id:"):
                        val = line.split(":", 1)[1].strip().strip("\"'")
                        if _is_workspace_uuid(val):
                            found.append(val)
                        break
        except OSError:
            continue
    if not found:
        return None
    counts = {}
    for wid in found:
        counts[wid] = counts.get(wid, 0) + 1
    ordered = sorted(counts, key=lambda w: (-counts[w], w))
    for wid in ordered:
        registry = os.path.join(_workspace_root(wid), "agents", "registry.json")
        if os.path.isfile(registry):
            return wid
    return ordered[0]


def get_workspace_id() -> str:
    """Return this repo's workspace_id, minting and persisting one on first call.

    Each repo currently gets its own workspace_id (no cross-repo sharing yet —
    see design spec Conflict B). A UUID value is never overwritten. A non-UUID
    slug (often identity_slug) is recovered from agent projections when present.
    """
    config = _load_raw_config()
    existing = config.get("workspace_id")
    if existing and _is_workspace_uuid(str(existing)):
        return str(existing)
    recovered = _recover_workspace_id_from_projections()
    if recovered:
        if existing != recovered:
            config["workspace_id"] = recovered
            _write_json_atomic(_config_path(), config)
        return recovered
    if existing:
        return existing
    workspace_id = str(uuid.uuid4())
    config["workspace_id"] = workspace_id
    _write_json_atomic(_config_path(), config)
    return workspace_id


def _workspace_root(workspace_id: str) -> str:
    fallback = _FALLBACK_WORKSPACE_ROOTS.get(workspace_id)
    if fallback:
        return fallback
    return os.path.expanduser(os.path.join("~", ".synlynk", "workspaces", workspace_id))


def _local_workspace_root(workspace_id: str) -> str:
    return os.path.abspath(os.path.join(_REPO_ROOT.get(), ".synlynk", "workspaces", workspace_id))


def _write_registry_with_fallback(registry: dict, workspace_id: str) -> None:
    """Persist the registry, falling back when a dispatched home is read-only."""
    path = _registry_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _write_json_atomic(path, registry)
        return
    except OSError as primary_error:
        fallback = _local_workspace_root(workspace_id)
        try:
            os.makedirs(os.path.dirname(os.path.join(fallback, "agents", "registry.json")), exist_ok=True)
            _write_json_atomic(os.path.join(fallback, "agents", "registry.json"), registry)
        except OSError:
            raise primary_error
        _FALLBACK_WORKSPACE_ROOTS[workspace_id] = fallback


def agent_store_path(agent_id: str) -> str:
    """Resolve the canonical on-disk directory for one agent's artifacts."""
    workspace_id = get_workspace_id()
    return os.path.join(_workspace_root(workspace_id), "agents", agent_id)


def _registry_path() -> str:
    workspace_id = get_workspace_id()
    return os.path.join(_workspace_root(workspace_id), "agents", "registry.json")


def _load_registry() -> dict:
    path = _registry_path()
    if not os.path.exists(path):
        return {"agents": []}
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {"agents": []}


def register_agent(agent_id: str, aliases: list) -> None:
    """Register a new agent_id with its aliases. Fails loudly on any collision.

    aliases: list of {"kind": str, "value": str} dicts.
    """
    workspace_id = get_workspace_id()
    registry = _load_registry()
    existing_ids = {a["agent_id"] for a in registry["agents"]}
    if agent_id in existing_ids:
        raise ValueError(f"agent_id {agent_id!r} is already registered")

    existing_values = {
        alias["value"] for agent in registry["agents"] for alias in agent["aliases"]
    }
    for alias in aliases:
        if alias["value"] in existing_values:
            raise ValueError(f"alias {alias['value']!r} is already registered to another agent")

    registry["agents"].append({
        "agent_id": agent_id,
        "created_at": _now_iso(),
        "aliases": aliases,
        "history": [{"event": "created", "at": _now_iso()}],
    })
    _write_registry_with_fallback(registry, workspace_id)


def resolve_agent_id(alias: str) -> str:
    """Resolve an alias to its canonical agent_id, or None if unregistered.

    Never guesses — an unregistered alias returns None, it does not fork a
    new agent record.
    """
    registry = _load_registry()
    for agent in registry["agents"]:
        for a in agent["aliases"]:
            if a["value"] == alias:
                return agent["agent_id"]
    return None


def list_agents() -> list:
    """Return all registry entries (agent_id, aliases, disabled, created_at, history)."""
    return _load_registry()["agents"]


def set_agent_disabled(agent_id: str, actor: str) -> None:
    """Idempotently mark an agent disabled, appending a history event."""
    registry = _load_registry()
    for entry in registry["agents"]:
        if entry["agent_id"] == agent_id:
            if entry.get("disabled"):
                return
            entry["disabled"] = True
            entry["history"].append(
                {"event": "disabled", "at": _now_iso(), "actor": actor}
            )
            _write_json_atomic(_registry_path(), registry)
            return


class RevisionConflictError(Exception):
    """Raised when a proposed revision's parent_revision doesn't match the current head."""


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _read_versioned_file(file_path: str, revisions_path: str):
    """Return (content, current_revision) for a single-file versioned artifact."""
    if not os.path.exists(file_path):
        return "", 0
    with open(file_path) as f:
        content = f.read()
    revision = 0
    if os.path.exists(revisions_path):
        with open(revisions_path) as f:
            revision = sum(1 for line in f if line.strip())
    return content, revision


def read_charter(agent_id: str):
    """Return (content, current_revision) for an agent's charter."""
    base = agent_store_path(agent_id)
    charter = os.path.join(base, "charter.md")
    revisions = os.path.join(base, "charter.revisions.jsonl")
    try:
        lock = open(os.path.join(base, "charter.lock"), "r")
    except FileNotFoundError:
        return _read_versioned_file(charter, revisions)
    with lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        return _read_versioned_file(charter, revisions)


_VALID_ACTOR_TYPES = ("human", "agent", "service")


def propose_charter_revision(
    agent_id: str,
    content: str,
    actor: str,
    parent_revision: int,
    actor_type: str = "service",
) -> int:
    """Write a new charter revision if parent_revision matches the current head.

    actor_type must be classifiable as 'human', 'agent', or 'service' (§3a.1/§3b.3
    audit-immutability seam) — no auto-approval logic is included; the gated
    mutability tier is out of scope.
    """
    if actor_type not in _VALID_ACTOR_TYPES:
        raise ValueError(
            f"actor_type {actor_type!r} must be one of {_VALID_ACTOR_TYPES}"
        )
    charter_schema.validate_charter(content)
    base = agent_store_path(agent_id)
    from synlynk.graph_generation import atomic_write_text

    os.makedirs(base, exist_ok=True)
    charter = Path(base) / "charter.md"
    revisions = Path(base) / "charter.revisions.jsonl"
    with open(Path(base) / "charter.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous, head = _read_versioned_file(str(charter), str(revisions))
        if parent_revision != head:
            raise RevisionConflictError(
                f"parent_revision {parent_revision} does not match current head {head}"
            )
        history = revisions.read_text(encoding="utf-8") if revisions.exists() else ""
        entry = {
            "revision": head + 1,
            "parent_hash": _content_hash(previous) if head else None,
            "content_hash": _content_hash(content),
            "actor": actor,
            "actor_type": actor_type,
            "workspace_id": get_workspace_id(),
            "timestamp": _now_iso(),
        }
        existed = charter.exists()
        atomic_write_text(charter, content)
        try:
            atomic_write_text(revisions, history + json.dumps(entry) + "\n")
        except OSError:
            if existed:
                atomic_write_text(charter, previous)
            else:
                charter.unlink()
            raise
    return head + 1


def sync_dispatch_routing(agent_id: str, role: str, actor: str) -> int:
    """Regenerate an agent's charter `dispatch_routing` frontmatter block
    from .synlynk/policy.json's <role>_authority.task_allocation table.

    No-op (returns the current revision unchanged, no new revision written)
    if the role has no task_allocation entry in policy.json.
    """
    from synlynk import policy as policy_mod

    content, revision = read_charter(agent_id)
    merged_policy = policy_mod.load_policy(repo_path=os.getcwd())
    authority = merged_policy.get(f"{role}_authority", {})
    task_allocation = authority.get("task_allocation")
    if not task_allocation:
        return revision

    block = charter_schema.render_dispatch_routing_block(task_allocation)
    new_content = charter_schema.set_frontmatter_block(content, "dispatch_routing", block)
    return propose_charter_revision(agent_id, new_content, actor=actor, parent_revision=revision)


_ENTRY_CATEGORIES = ("memory", "statements-of-record")


def _entry_file_path(agent_id: str, category: str, entry_name: str) -> str:
    assert category in _ENTRY_CATEGORIES, f"unknown category {category}"
    return os.path.join(agent_store_path(agent_id), category, f"{entry_name}.md")


def _entry_revisions_path(agent_id: str, category: str) -> str:
    assert category in _ENTRY_CATEGORIES, f"unknown category {category}"
    return os.path.join(agent_store_path(agent_id), category, "revisions.jsonl")


def _current_entry_revision(revisions_path: str, entry_name: str) -> int:
    if not os.path.exists(revisions_path):
        return 0
    count = 0
    with open(revisions_path) as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["entry"] == entry_name:
                count += 1
    return count


def _latest_entry_content_hash(revisions_path: str, entry_name: str):
    if not os.path.exists(revisions_path):
        return None
    latest = None
    with open(revisions_path) as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["entry"] == entry_name:
                latest = row
    return latest["content_hash"] if latest else None


def read_entry(agent_id: str, category: str, entry_name: str):
    """Return (content, current_revision) for one named entry in memory/ or statements-of-record/."""
    file_path = _entry_file_path(agent_id, category, entry_name)
    revisions_path = _entry_revisions_path(agent_id, category)
    if not os.path.exists(file_path):
        return "", 0
    with open(file_path) as f:
        content = f.read()
    return content, _current_entry_revision(revisions_path, entry_name)


def propose_entry_revision(
    agent_id: str,
    category: str,
    entry_name: str,
    content: str,
    actor: str,
    parent_revision: int,
) -> int:
    """Write a new revision of one named entry.

    Raises RevisionConflictError on stale parent_revision.
    """
    file_path = _entry_file_path(agent_id, category, entry_name)
    revisions_path = _entry_revisions_path(agent_id, category)

    current_revision = _current_entry_revision(revisions_path, entry_name)
    if parent_revision != current_revision:
        raise RevisionConflictError(
            f"parent_revision {parent_revision} does not match current head "
            f"{current_revision} for entry {entry_name}"
        )
    parent_hash = _latest_entry_content_hash(revisions_path, entry_name)

    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w") as f:
        f.write(content)

    new_revision = current_revision + 1
    entry_row = {
        "entry": entry_name,
        "revision": new_revision,
        "parent_hash": parent_hash,
        "content_hash": _content_hash(content),
        "actor": actor,
        "timestamp": _now_iso(),
    }
    with open(revisions_path, "a") as f:
        f.write(json.dumps(entry_row) + "\n")
    return new_revision
