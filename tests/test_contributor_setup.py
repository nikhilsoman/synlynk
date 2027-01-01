import runpy
import sys
from pathlib import Path

import pytest


CHECK = Path(__file__).resolve().parents[1] / "bin" / "check-dev.py"


@pytest.mark.parametrize(
    ("version", "has_pytest", "status", "message"),
    [
        ((3, 9), True, 1, "Python 3.10 or newer"),
        ((3, 10), False, 1, 'pip install -e ".[test]"'),
        ((3, 10), True, 0, "Contributor setup is ready"),
    ],
)
def test_contributor_setup(monkeypatch, capsys, version, has_pytest, status, message):
    monkeypatch.setattr(sys, "version_info", version)
    monkeypatch.setattr("importlib.util.find_spec", lambda name: has_pytest or None)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(CHECK), run_name="__main__")

    assert exit_info.value.code == status
    captured = capsys.readouterr()
    assert message in (captured.err if status else captured.out)
