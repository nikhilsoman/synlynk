"""Keep decision records portable across checkouts."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


_HOME_CHECKOUT = re.compile(
    r"(?:file://)?/(?:Users|home)/[^/\s)\]>'\"]+(?:/[^/\s)\]>'\"]+)*/synlynk[^/\s)\]>'\"]*/"
)
_HOME_SYNLYNK = re.compile(r"(?:file://)?/(?:Users|home)/[^/\s)\]>'\"]+(?:/[^/\s)\]>'\"]+)*/(\.synlynk/)")
_HOME_PATH = re.compile(r"(?:file://)?/(?:Users|home)/[^\s)\]>'\"]+")


def _repo_root() -> Path:
    try:
        return Path(subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()).resolve()
    except (OSError, subprocess.SubprocessError):
        return Path.cwd().resolve()


def normalize_decision_text(value: str, repo_root: Path | None = None) -> str:
    """Convert checkout-local absolute links and paths to repository paths."""
    root = (repo_root or _repo_root()).resolve()
    normalized = value.replace(f"file://{root}/", "").replace(str(root) + os.sep, "")
    normalized = _HOME_CHECKOUT.sub("", normalized)
    normalized = _HOME_SYNLYNK.sub(r"\1", normalized)
    return _HOME_PATH.sub("relative-path", normalized)


def rewrite_decision_paths(decisions_dir: Path | str, repo_root: Path | None = None) -> int:
    """Rewrite existing decision records and return the number of changed files."""
    directory = Path(decisions_dir)
    changed = 0
    for path in sorted(directory.glob("**/*")):
        if path.suffix not in {".md", ".json"} or not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        updated = normalize_decision_text(original, repo_root=repo_root)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed
