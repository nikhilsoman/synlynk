# tests/graphify_fixture.py
"""Build a tiny git repo and run the REAL graphify on it. Used by contract tests."""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from synlynk._constants import SUPPORTED_GRAPHIFY_VERSIONS


def graphify_version() -> str:
    exe = shutil.which("graphify")
    if not exe:
        return ""
    out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout
    return out.strip().split()[-1] if out.strip() else ""


_VERSION = graphify_version()
if os.environ.get("SYNLYNK_REQUIRE_REAL_GRAPHIFY") == "1" and _VERSION not in SUPPORTED_GRAPHIFY_VERSIONS:
    # CI sets this so a missing/unsupported extractor is a red build, never a silent skip.
    raise RuntimeError(f"SYNLYNK_REQUIRE_REAL_GRAPHIFY=1 but graphify is {_VERSION or 'missing'}")
requires_real_graphify = pytest.mark.skipif(
    _VERSION not in SUPPORTED_GRAPHIFY_VERSIONS,
    reason=f"real graphify {SUPPORTED_GRAPHIFY_VERSIONS} required (found {_VERSION or 'none'})",
)

FILES = {
    "pkg/__init__.py": "",
    "pkg/m.py": "def b():\n    return 1\n\n\ndef a():\n    return b()\n",
    "pkg/n.py": "from pkg.m import a\n\n\ndef c():\n    return a()\n",
    "tests/test_m.py": "from pkg.m import a\n\n\ndef test_a():\n    assert a() == 1\n",
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()


def make_fixture_repo(root: Path, files: dict = None) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    for rel, text in (files or FILES).items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    return repo


def run_real_extract(repo: Path) -> dict:
    """Run synlynk's own extraction path (not a hand-built command) and load the graph."""
    from synlynk.scan import _run_graphify_extract

    assert _run_graphify_extract(str(repo)) is True
    graph_path = repo / ".synlynk" / "graphify-out" / "graph.json"
    return json.loads(graph_path.read_text())


GOOD_GRAPH = {"nodes": [{"id": "n", "source_file": "a.py"}], "links": []}


def stage_generation(root: Path, name: str, graph=None, manifest=None) -> Path:
    """Write a staging dir with a correct artifact hash (tests tamper with it deliberately)."""
    graph = GOOD_GRAPH if graph is None else graph
    d = root / ".synlynk" / "graph" / "generations" / f"{name}.staging"
    d.mkdir(parents=True, exist_ok=True)
    gpath = d / "graph.json"
    gpath.write_text(json.dumps(graph))
    m = dict(manifest or {})
    m.setdefault("commit", name)
    m["artifacts"] = {"graph.json": hashlib.sha256(gpath.read_bytes()).hexdigest()}
    (d / "generation.json").write_text(json.dumps(m))
    return d
