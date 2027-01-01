"""Check the interpreter and pytest before running contributor tests."""

import sys
from importlib.util import find_spec


def main():
    if sys.version_info < (3, 10):
        print(
            "Python 3.10 or newer is required. Install a supported interpreter, "
            "then run: python3.10 -m venv .venv",
            file=sys.stderr,
        )
        return 1
    if find_spec("pytest") is None:
        print('pytest is missing. Run: python -m pip install -e ".[test]"', file=sys.stderr)
        return 1
    print("Contributor setup is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
