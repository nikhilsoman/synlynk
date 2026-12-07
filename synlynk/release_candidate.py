"""Read-only local release candidate drafts, without release authority."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess


class CandidateError(RuntimeError):
    """A requested local Git candidate could not be resolved safely."""


def _git_environment() -> dict:
    # Git hooks and callers may export GIT_DIR, GIT_WORK_TREE, index and
    # object/config overrides. None may redirect a workspace-scoped lookup.
    return {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}


def _resolve(repo_root: str, expression: str) -> str:
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "rev-parse", "--verify", "--end-of-options", expression],
            cwd=repo_root,
            env=_git_environment(),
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
            env=_git_environment(),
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
    if not isinstance(repo_root, str) or not repo_root.strip():
        raise ValueError("repo_root must be a nonempty string")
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
