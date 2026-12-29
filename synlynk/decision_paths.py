"""Keep decision records portable across checkouts."""

from __future__ import annotations

import os
import re
from pathlib import Path
import subprocess


_FILE_SCHEME = r"(?:file://)?"
_HOME_ROOT = r"/(?:Users|home)/"
_PATH_SEGMENT = r"[^/\s)\]>'\"]+"
_PATH_SEGMENT_TAIL = r"[^/\s)\]>'\"]*"
_REST_OF_PATH = r"[^\s)\]>'\"]+"

_HOME_CHECKOUT: re.Pattern[str] = re.compile(
    _FILE_SCHEME + _HOME_ROOT + _PATH_SEGMENT + r"(?:/" + _PATH_SEGMENT + r")*/synlynk" + _PATH_SEGMENT_TAIL + r"/"
)
_HOME_SYNLYNK: re.Pattern[str] = re.compile(
    _FILE_SCHEME + _HOME_ROOT + _PATH_SEGMENT + r"(?:/" + _PATH_SEGMENT + r")*/(\.synlynk/)"
)
_HOME_PATH: re.Pattern[str] = re.compile(_FILE_SCHEME + _HOME_ROOT + _REST_OF_PATH)

_REWRITABLE_SUFFIXES: frozenset[str] = frozenset({".md", ".json"})


def _repo_root() -> Path:
    try:
        return Path(subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()).resolve()
    except (OSError, subprocess.SubprocessError):
        return Path.cwd().resolve()


def _strip_repo_root_prefix(text: str, root: Path) -> str:
    """Remove a leading ``root`` path with or without a ``file://`` scheme."""
    without_scheme = text.replace(f"file://{root}/", "")
    return without_scheme.replace(str(root) + os.sep, "")


def normalize_decision_text(value: str, repo_root: Path | None = None) -> str:
    """Convert checkout-local absolute links and paths to repository paths."""
    root = (repo_root or _repo_root()).resolve()
    without_root = _strip_repo_root_prefix(value, root)
    without_checkout = _HOME_CHECKOUT.sub("", without_root)
    without_home_synlynk = _HOME_SYNLYNK.sub(r"\1", without_checkout)
    return _HOME_PATH.sub("relative-path", without_home_synlynk)


def rewrite_decision_paths(decisions_dir: Path | str, repo_root: Path | None = None) -> int:
    """Rewrite existing decision records and return the number of changed files."""
    directory = Path(decisions_dir)
    changed = 0
    for path in sorted(directory.glob("**/*")):
        if path.suffix not in _REWRITABLE_SUFFIXES or not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        updated = normalize_decision_text(original, repo_root=repo_root)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed
