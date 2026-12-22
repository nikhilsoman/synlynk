from importlib import metadata as importlib_metadata
import os
import sys
import types


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import synlynk


def test_detect_install_type_pipx(monkeypatch, tmp_path):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.delenv("PIPX_HOME", raising=False)
    fake_meta = types.SimpleNamespace(
        locate_file=lambda _: tmp_path / "pipx" / "venvs" / "synlynk"
    )
    monkeypatch.setattr(importlib_metadata, "distribution", lambda _: fake_meta)
    assert synlynk._detect_install_type() == "pipx"


def test_detect_install_type_pip(monkeypatch, tmp_path):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.delenv("PIPX_HOME", raising=False)
    fake_meta = types.SimpleNamespace(locate_file=lambda _: tmp_path / "site-packages")
    monkeypatch.setattr(importlib_metadata, "distribution", lambda _: fake_meta)
    assert synlynk._detect_install_type() == "pip"


def test_detect_install_type_script(monkeypatch, tmp_path):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.delenv("PIPX_HOME", raising=False)
    monkeypatch.setattr(
        importlib_metadata,
        "distribution",
        lambda _: (_ for _ in ()).throw(Exception("no dist")),
    )
    shim = tmp_path / "synlynk"
    shim.write_text("#!/bin/bash\npython3 synlynk")
    monkeypatch.setattr(
        os.path,
        "expanduser",
        lambda p: str(tmp_path / "synlynk") if "~/.synlynk/bin/synlynk" in p else p,
    )
    assert synlynk._detect_install_type() == "script"


def test_detect_install_type_unknown(monkeypatch):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.delenv("PIPX_HOME", raising=False)
    monkeypatch.setattr(
        importlib_metadata,
        "distribution",
        lambda _: (_ for _ in ()).throw(Exception("no dist")),
    )
    monkeypatch.setattr(os.path, "exists", lambda p: False)
    assert synlynk._detect_install_type() == "unknown"


def test_run_upgrade_pipx_success(monkeypatch, capsys):
    import subprocess

    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "pipx")
    monkeypatch.setattr(synlynk, "_get_pipx_source", lambda: "")
    calls = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (calls.append(cmd), types.SimpleNamespace(returncode=0))[-1],
    )
    synlynk._run_upgrade("9.9.9")
    assert calls[0] == ["pipx", "upgrade", "synlynk"]
    out = capsys.readouterr().out
    assert "via pipx" in out


def test_run_upgrade_pipx_failure(monkeypatch, capsys):
    import subprocess

    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "pipx")
    monkeypatch.setattr(synlynk, "_get_pipx_source", lambda: "")
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: types.SimpleNamespace(returncode=1)
    )
    synlynk._run_upgrade("9.9.9")
    out = capsys.readouterr().out
    assert "run manually" in out


def test_run_upgrade_script_prints_pipx_migration(monkeypatch, capsys):
    import urllib.request

    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "script")
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must not fetch installer")),
    )
    synlynk._run_upgrade("9.9.9")
    out = capsys.readouterr().out
    assert "script install is retired" in out
    assert "pipx install git+https://github.com/nikhilsoman/synlynk" in out
    assert "✓ Upgraded" not in out


def test_pyproject_package_data_includes_packs():
    root = os.path.dirname(os.path.dirname(__file__))
    pyproject_path = os.path.join(root, "pyproject.toml")
    try:
        import tomllib
        with open(pyproject_path, "rb") as f:
            data = tomllib.load(f)
        pkg_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {}).get("synlynk", [])
        assert "packs/*.yaml" in pkg_data
        assert "packs/*.json" in pkg_data
    except ModuleNotFoundError:
        try:
            import tomli as tomllib
            with open(pyproject_path, "rb") as f:
                data = tomllib.load(f)
            pkg_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {}).get("synlynk", [])
            assert "packs/*.yaml" in pkg_data
            assert "packs/*.json" in pkg_data
        except ModuleNotFoundError:
            with open(pyproject_path, "r", encoding="utf-8") as f:
                content = f.read()
            assert '"packs/*.yaml"' in content or "'packs/*.yaml'" in content
            assert '"packs/*.json"' in content or "'packs/*.json'" in content


def test_pyproject_package_data_includes_runtime_json_assets():
    root = os.path.dirname(os.path.dirname(__file__))
    pyproject_path = os.path.join(root, "pyproject.toml")
    try:
        import tomllib
        with open(pyproject_path, "rb") as f:
            data = tomllib.load(f)
        pkg_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {}).get("synlynk", [])
        assert "domain_packs/*.json" in pkg_data
        assert "sfia_taxonomy.json" in pkg_data
    except ModuleNotFoundError:
        with open(pyproject_path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "domain_packs/*.json" in content
        assert "sfia_taxonomy.json" in content


