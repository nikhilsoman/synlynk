"""Read-only local release candidate drafts, without release authority."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess


class CandidateError(RuntimeError):
    """A requested local Git candidate could not be resolved safely."""


def _resolve(repo_root: str, expression: str) -> str:
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "rev-parse", "--verify", "--end-of-options", expression],
            cwd=repo_root,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise CandidateError("Cannot resolve the requested local Git candidate") from exc
    oid = result.stdout.strip()
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid):
        raise CandidateError("Git returned an invalid candidate object ID")
    return oid


def _working_tree_state(repo_root: str) -> str:
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "status", "--porcelain"],
            cwd=repo_root,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return "dirty" if result.stdout else "clean"


def snapshot_candidate(repo_root: str, ref: str, version: str) -> dict:
    """Resolve a commit/tree snapshot; this is not a release or approval."""
    if not isinstance(ref, str) or not ref.strip() or not isinstance(version, str) or not version.strip():
        raise ValueError("ref and version must be nonempty strings")
    commit = _resolve(repo_root, f"{ref}^{{commit}}")
    tree = _resolve(repo_root, f"{commit}^{{tree}}")
    identity = {"schema_version": 1, "track": "stable", "version": version, "commit": commit, "tree": tree}
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return {
        **identity,
        "source_ref": ref,
        "candidate_id": hashlib.sha256(canonical).hexdigest(),
        "working_tree": _working_tree_state(repo_root),
        "verification": "not_available",
        "human_approval": "not_available",
        "publication": "not_available",
    }
