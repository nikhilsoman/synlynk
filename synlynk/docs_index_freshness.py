"""Run the docs index freshness gate in CI."""

import subprocess
import sys

from synlynk.policy_gates import gate_mode_default_observe


def main() -> int:
    mode = gate_mode_default_observe("docs_authority", "docs_index_freshness_mode")
    result = subprocess.run(
        [sys.executable, "bin/synlynk.py", "docs", "index", "--check"]
    )
    if result.returncode == 0 or mode == "enforce":
        return result.returncode

    print("::warning file=docs/INDEX.md::Docs index freshness check failed. "
          "See the check output for details.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
