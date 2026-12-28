#!/usr/bin/env python3
"""One-off migration for portable decision records."""

from pathlib import Path

from synlynk.decision_paths import rewrite_decision_paths


def main() -> None:
    directory = Path("project-docs/decisions")
    print(f"Changed {rewrite_decision_paths(directory)} decision record files.")


if __name__ == "__main__":
    main()
