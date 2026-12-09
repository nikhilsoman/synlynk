# synlynk/graph_generation.py
"""Immutable graph generations: manifest, fingerprint, whole-build lock, atomic pointer."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # non-POSIX
    fcntl = None

from synlynk.graph_coverage import (
    EXCLUDE_RULES,
    compute_coverage,
    dirty_in_scope_paths,
    tracked_in_scope_files,
)
from synlynk.graph_schema import ADAPTER_VERSION, GraphSchemaError, load_graph

MANIFEST_NAME = "generation.json"
_HELD: set[str] = set()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _head(repo_root: str) -> str:
    res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else ""


def _file_hashes(repo_root: str) -> dict[str, str]:
    root = Path(repo_root)
    return {
        rel: _sha256(root / rel)
        for rel in tracked_in_scope_files(repo_root)
        if (root / rel).is_file()
    }


def fingerprint(repo_root: str) -> str:
    """HEAD + in-scope file hashes + dirty list. Equal before and after extraction => inputs were stable."""
    root = Path(repo_root)
    dirty = {
        rel: (_sha256(root / rel) if (root / rel).is_file() else None)
        for rel in dirty_in_scope_paths(repo_root)
    }
    payload = [_head(repo_root), _file_hashes(repo_root), dirty]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def build_manifest(
    repo_root: str,
    graph_path: str | Path,
    *,
    extractor: str,
    release_id: str,
    errors: list[str] | None = None,
) -> dict:
    """Build a generation manifest binding snapshot, cleanliness, coverage, and artifact hashes."""
    gpath = Path(graph_path)
    graph = load_graph(gpath)
    coverage = compute_coverage(repo_root, graph.nodes)
    return {
        "schema": 1,
        "adapter_version": ADAPTER_VERSION,
        "extractor": extractor,
        "release_id": release_id,
        "commit": _head(repo_root),
        "worktree_clean": not dirty_in_scope_paths(repo_root),
        "fingerprint": fingerprint(repo_root),
        "include_rules": "git-tracked source files",
        "exclude_rules": {k: list(v) for k, v in EXCLUDE_RULES.items()},
        "files": _file_hashes(repo_root),
        "coverage": {
            "total": coverage.total,
            "covered": coverage.covered,
            "missing": coverage.missing,
            "empty_accounted": coverage.empty_accounted,
        },
        "extraction_errors": list(errors or []),
        "artifacts": {"graph.json": _sha256(gpath)},
    }


def generation_id(manifest: dict) -> str:
    """Content-addressed generation id combining commit prefix and manifest digest."""
    digest = hashlib.sha256(
        json.dumps(
            [
                manifest["commit"],
                manifest["files"],
                manifest["extractor"],
                manifest["adapter_version"],
                manifest["artifacts"],
                manifest["worktree_clean"],
                manifest["fingerprint"],
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return f"{manifest['commit'][:12]}-{digest[:8]}"


def atomic_write_text(path: Path | str, content: str) -> None:
    """Atomically write ``content`` to ``path`` via a same-directory temp file + os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.tmp.",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _store(repo_root: str) -> Path:
    return Path(repo_root) / ".synlynk" / "graph"


@contextlib.contextmanager
def writer_lock(repo_root: str, timeout: float = 120.0):
    """Serialize the WHOLE build (fingerprint -> extract -> manifest -> publish)."""
    if fcntl is None:
        raise RuntimeError("graph generations require a POSIX flock (macOS/Linux)")
    store = _store(repo_root)
    store.mkdir(parents=True, exist_ok=True)
    handle = open(store / "lock", "w", encoding="utf-8")
    deadline = time.monotonic() + timeout
    key = os.path.realpath(repo_root)
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("graph writer lock busy")
                time.sleep(0.05)
        acquired = True
        _HELD.add(key)
        yield
    finally:
        if acquired:
            _HELD.discard(key)
        handle.close()


def current_generation(repo_root: str) -> str:
    """Return the active generation id from ``current.json``, or empty string if absent/unreadable."""
    try:
        doc = json.loads((_store(repo_root) / "current.json").read_text(encoding="utf-8"))
        return str(doc.get("generation") or "") if isinstance(doc, dict) else ""
    except (OSError, json.JSONDecodeError):
        return ""


def publish_generation(repo_root: str, staging: Path, gen_id: str) -> Path:
    """Validate ``staging``, move it to generations/<id>, atomically repoint ``current``.

    The caller MUST hold writer_lock. Published generations are never deleted or rewritten.
    Raises ValueError (staging discarded, prior generation untouched) on invalid graphs.
    """
    if os.path.realpath(repo_root) not in _HELD:
        raise RuntimeError("publish_generation requires the graph writer lock")
    staging = Path(staging)
    try:
        load_graph(staging / "graph.json")
        manifest = json.loads((staging / MANIFEST_NAME).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise GraphSchemaError("generation manifest must be a JSON object")
        artifacts = manifest.get("artifacts")
        if not isinstance(artifacts, dict) or "graph.json" not in artifacts:
            raise GraphSchemaError("generation manifest missing graph.json artifact hash")
        for name, expected in artifacts.items():
            if not (staging / name).is_file() or _sha256(staging / name) != expected:
                raise GraphSchemaError(f"staged {name} does not match its manifest hash")
    except (GraphSchemaError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(f"generation {gen_id} failed validation: {exc}") from exc
    generations_dir = _store(repo_root) / "generations"
    generations_dir.mkdir(parents=True, exist_ok=True)
    final = generations_dir / gen_id
    if final.exists():
        for name, expected in artifacts.items():
            if not (final / name).is_file() or _sha256(final / name) != expected:
                shutil.rmtree(staging, ignore_errors=True)
                raise ValueError(
                    f"generation {gen_id} failed validation: published {name} does not match its manifest hash"
                )
        shutil.rmtree(staging, ignore_errors=True)
    else:
        os.replace(staging, final)
    atomic_write_text(_store(repo_root) / "current.json", json.dumps({"generation": gen_id}))
    _mirror_legacy(repo_root, final, gen_id)
    return final


def _mirror_legacy(repo_root: str, generation_dir: Path, gen_id: str) -> bool:
    """Stopgap for readers not yet on graph_schema. Non-fatal; not atomic with the pointer."""
    legacy = Path(repo_root) / ".synlynk" / "graphify-out"
    try:
        legacy.mkdir(parents=True, exist_ok=True)
        commit = json.loads((generation_dir / "generation.json").read_text(encoding="utf-8")).get("commit", "")
        raw_graph = (generation_dir / "graph.json").read_text(encoding="utf-8")
        try:
            gdoc = json.loads(raw_graph)
        except ValueError:
            gdoc = None
        if isinstance(gdoc, dict):
            gdoc["built_at_commit"] = commit
            atomic_write_text(legacy / "graph.json", json.dumps(gdoc))
        else:
            atomic_write_text(legacy / "graph.json", raw_graph)
        manifest_target = legacy / "manifest.json"
        try:
            mdoc = json.loads(manifest_target.read_text(encoding="utf-8")) if manifest_target.is_file() else {}
        except (OSError, ValueError):
            mdoc = {}
        if isinstance(mdoc, dict):
            mdoc["built_at_commit"] = commit
            atomic_write_text(manifest_target, json.dumps(mdoc))
        atomic_write_text(legacy / "GENERATION", gen_id + "\n")
        docgraph = generation_dir / "docgraph.json"
        if docgraph.is_file():
            atomic_write_text(
                Path(repo_root) / ".synlynk" / "docgraph.json",
                docgraph.read_text(encoding="utf-8"),
            )
        return True
    except (OSError, ValueError) as exc:
        print(
            f"  ⚠ legacy graph mirror failed ({exc}); generation {gen_id} is still authoritative",
            file=sys.stderr,
        )
        return False


def graph_provenance(repo_root: str) -> dict:
    """Printable statement of which graph an answer came from, and how far to trust it."""
    from synlynk.graph_status import evaluate_graph

    result = evaluate_graph(repo_root, _head(repo_root))
    gen = current_generation(repo_root)
    manifest: dict = {}
    if gen and result.status.value != "unavailable":
        try:
            loaded = json.loads((_store(repo_root) / "generations" / gen / MANIFEST_NAME).read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest = loaded
        except (OSError, json.JSONDecodeError):
            manifest = {}
    cov = manifest.get("coverage") or {}
    return {
        "generation": gen if manifest else "",
        "commit": manifest.get("commit", ""),
        "release_id": manifest.get("release_id", ""),
        "coverage": f"{cov.get('covered', 0)}/{cov.get('total', 0)}" if cov else "",
        "extractor": manifest.get("extractor", ""),
        "status": result.status.value,
        "stale": result.stale,
        "partial": result.partial,
        "reasons": result.reasons,
    }


def provenance_line(prov: dict, *, compact: bool = False) -> str:
    """Render a one- or two-line markdown provenance header from a graph_provenance dict."""
    gen = (prov.get("generation") or "")[:12] or "-"
    cov = prov.get("coverage") or "-"
    status = prov.get("status") or "unavailable"
    if compact:  # sub-3k pack has a hard token ceiling
        return f"> graph:{status}@{gen} {cov}"
    line = f"> graph: {status} · generation {gen} · coverage {cov}"
    if status != "current":
        reasons = "; ".join(prov.get("reasons") or []) or "no detail"
        line += f"\n> ⚠ graph is {status} ({reasons}); treat results as unverified"
    return line
