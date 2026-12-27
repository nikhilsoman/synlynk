"""Run the POSIX smoke CLI script as a black box."""
import subprocess
from pathlib import Path

SMOKE_SCRIPT = Path(__file__).parent.parent / "scripts" / "smoke_cli.sh"


def test_smoke_cli_script():
    result = subprocess.run(["sh", str(SMOKE_SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout
