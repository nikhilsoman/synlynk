"""Non-TTY contract: launch must stop at EOF, tui must refuse a missing terminal."""
import io
import subprocess
import sys
from pathlib import Path

import synlynk
from synlynk import wizard
from synlynk.cli import main

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "bin" / "synlynk.py"
# Interactive redraw loops would exceed this. A single screen does not.
_OUTPUT_BOUND = 64_000


def _run(args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(REPO),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
        check=False,
    )


def test_launch_closes_at_eof_with_bounded_output():
    result = _run(["launch"])
    output = result.stdout + result.stderr
    assert result.returncode == 0
    assert len(output) < _OUTPUT_BOUND


def test_noninteractive_launch_skips_workspace_scan(monkeypatch):
    scans = []

    def scan_workspace(**options):
        scans.append(options)
        return {"workspace_name": "test"}

    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(synlynk, "run_workspace_scan", scan_workspace)

    assert main(["launch"]) == 0
    assert scans == []


def test_launch_reads_key_when_terminal_raw_mode_is_unavailable(monkeypatch):
    stdin = io.StringIO("q\n")
    monkeypatch.setattr(stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", stdin)

    assert wizard._read_launch_key() == "q"


def test_tui_needs_a_terminal_and_exits_nonzero():
    result = _run(["tui"])
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert b"needs a terminal" in output.lower()
    assert len(output) < _OUTPUT_BOUND
    assert b"usage: synlynk" not in output.lower()
