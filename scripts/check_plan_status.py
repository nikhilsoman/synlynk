"""Check that every plan in docs/superpowers/plans/ has a valid status.

Reads the YAML-ish front matter of each ``*.md`` file and requires a
``status:`` value from ``synlynk.doc_status.ALLOWED_STATUSES``. Files
without front matter, without a status key, or with a value outside the
allowed set are listed on stdout and the script exits non-zero.

Stdlib only.
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from synlynk.doc_status import ALLOWED_STATUSES
except ImportError:  # pragma: no cover - fallback for standalone use
    ALLOWED_STATUSES = frozenset(
        {
            "proposed",
            "approved",
            "implemented",
            "superseded",
            "abandoned",
            "live-intent",
            "future-intent",
            "retired",
        }
    )

DEFAULT_PLANS_DIR = Path(__file__).resolve().parent.parent / "docs" / "superpowers" / "plans"


def _strip_comment(value: str) -> str:
    in_single = in_double = False
    for index, char in enumerate(value):
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif char == "#" and not in_single and not in_double:
            return value[:index]
    return value


def status_of(path: Path) -> str | None:
    """Return the raw ``status:`` value from front matter, or None if absent."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition(":")
        if separator and key.strip() == "status":
            value = _strip_comment(value).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            return value.strip() or None
    return None


def is_valid_status(value: str | None) -> bool:
    return (
        isinstance(value, str)
        and value.strip() != ""
        and value.strip().lower() in {s.lower() for s in ALLOWED_STATUSES}
    )


def find_violations(plans_dir: Path) -> list[Path]:
    """Return sorted plan files lacking a valid ``status:`` value."""
    plans_dir = Path(plans_dir)
    violations = [
        path
        for path in sorted(plans_dir.glob("*.md"))
        if not is_valid_status(status_of(path))
    ]
    return violations


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    plans_dir = Path(args[0]) if args else DEFAULT_PLANS_DIR
    if not plans_dir.is_dir():
        print(f"plans dir not found: {plans_dir}", file=sys.stderr)
        return 0
    violations = find_violations(plans_dir)
    for path in violations:
        try:
            print(path.relative_to(Path.cwd()))
        except ValueError:
            print(path)
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
