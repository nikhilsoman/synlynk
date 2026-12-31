import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("manager", ["uv", "pipx"])
@pytest.mark.parametrize("override", [None, "git+https://example.invalid/dev.git@branch"])
def test_install_sh_release_spec(tmp_path, manager, override):
    version = (ROOT / "VERSION").read_text().strip()
    for name, script in {
        "curl": f"cat '{ROOT / 'VERSION'}'",
        manager: (
            'shift\nprintf "install spec=%s\\n" "$2"' if manager == "uv"
            else 'printf "install spec=%s\\n" "$2"'
        ),
    }.items():
        executable = tmp_path / name
        executable.write_text(f"#!/bin/sh\n{script}\n")
        executable.chmod(0o755)
    (tmp_path / "python3").symlink_to(sys.executable)
    env = {"PATH": f"{tmp_path}:/bin:/usr/bin", "HOME": str(tmp_path)}
    if override:
        env["SYNLYNK_INSTALL_SPEC"] = override
    result = subprocess.run(
        ["/bin/sh", str(ROOT / "install.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    expected = override or f"git+https://github.com/nikhilsoman/synlynk.git@v{version}"
    assert f"install spec={expected}" in result.stdout.splitlines()


def test_install_sh_python_floor_check(tmp_path):
    """--check-prereqs exits 0 when a Python >= 3.10 is on PATH."""
    assert sys.version_info >= (3, 10)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python3").symlink_to(sys.executable)
    # /usr/bin/python3 is 3.9 on current macOS; the floor check must see >= 3.10.
    env = {"PATH": f"{bindir}:/bin:/usr/bin", "HOME": str(tmp_path)}
    res = subprocess.run(
        ["/bin/sh", str(ROOT / "install.sh"), "--check-prereqs"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
