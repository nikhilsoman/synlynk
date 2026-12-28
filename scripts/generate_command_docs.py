"""Compatibility entry point for command documentation generation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from synlynk.generate_command_docs import (  # noqa: F401 - re-exported for tests/tools
    README_END,
    README_START,
    TIER_LABELS,
    main,
    render_readme_section,
    render_reference_doc,
)

if __name__ == "__main__":
    main()
