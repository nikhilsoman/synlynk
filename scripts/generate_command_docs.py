"""Compatibility entry point for command documentation generation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from synlynk.generate_command_docs import main

if __name__ == "__main__":
    main()
