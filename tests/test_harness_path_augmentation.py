import os
from pathlib import Path
import pytest
from synlynk._constants import augment_path_for_harnesses
from synlynk.dispatch import _build_subprocess_env
from synlynk.probe_binding import probe_harness_live


def test_augment_path_appends_standard_directories(tmp_path, monkeypatch):
    home = tmp_path / "fakehome"
    local_bin = home / ".local" / "bin"
    grok_bin = home / ".grok" / "bin"
    local_bin.mkdir(parents=True)
    grok_bin.mkdir(parents=True)

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("NVM_DIR", raising=False)

    bare_path = "/usr/bin:/bin"
    augmented = augment_path_for_harnesses(bare_path)
    parts = augmented.split(os.pathsep)

    assert "/usr/bin" in parts
    assert "/bin" in parts
    assert str(local_bin) in parts
    assert str(grok_bin) in parts


def test_augment_path_discovers_nvm_node_versions(tmp_path, monkeypatch):
    home = tmp_path / "fakehome"
    nvm_dir = home / ".nvm"
    node_v24_bin = nvm_dir / "versions" / "node" / "v24.15.0" / "bin"
    node_v22_bin = nvm_dir / "versions" / "node" / "v22.10.0" / "bin"
    node_v24_bin.mkdir(parents=True)
    node_v22_bin.mkdir(parents=True)

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("NVM_DIR", str(nvm_dir))

    bare_path = "/usr/bin:/bin"
    augmented = augment_path_for_harnesses(bare_path)
    parts = augmented.split(os.pathsep)

    assert str(node_v24_bin) in parts
    assert str(node_v22_bin) in parts
    assert parts.index(str(node_v24_bin)) < parts.index(str(node_v22_bin))


def test_augment_path_respects_local_tool_manager_install_roots(tmp_path, monkeypatch):
    home = tmp_path / "fakehome"
    uv_bin = tmp_path / "uv-tools"
    pipx_bin = tmp_path / "pipx-tools"
    cargo_bin = tmp_path / "cargo" / "bin"
    bun_bin = tmp_path / "bun" / "bin"
    for directory in (uv_bin, pipx_bin, cargo_bin, bun_bin):
        directory.mkdir(parents=True)

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("UV_TOOL_BIN_DIR", str(uv_bin))
    monkeypatch.setenv("PIPX_BIN_DIR", str(pipx_bin))
    monkeypatch.setenv("CARGO_HOME", str(cargo_bin.parent))
    monkeypatch.setenv("BUN_INSTALL", str(bun_bin.parent))

    parts = augment_path_for_harnesses("/usr/bin:/bin").split(os.pathsep)

    assert str(uv_bin) in parts
    assert str(pipx_bin) in parts
    assert str(cargo_bin) in parts
    assert str(bun_bin) in parts


def test_augment_path_ignores_empty_tool_manager_roots(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CARGO_HOME", "")
    monkeypatch.setenv("BUN_INSTALL", "")

    parts = augment_path_for_harnesses("/usr/bin:/bin").split(os.pathsep)

    assert "bin" not in parts


def test_build_subprocess_env_augments_path(tmp_path, monkeypatch):
    home = tmp_path / "fakehome"
    local_bin = home / ".local" / "bin"
    local_bin.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    proc_env, tmp_dir = _build_subprocess_env("codex", {}, False, "story-test")
    try:
        assert str(local_bin) in proc_env["PATH"].split(os.pathsep)
    finally:
        if tmp_dir:
            tmp_dir.cleanup()


def test_probe_harness_live_fallback_with_augmented_path(tmp_path, monkeypatch):
    home = tmp_path / "fakehome"
    nvm_bin = home / ".nvm" / "versions" / "node" / "v24.15.0" / "bin"
    nvm_bin.mkdir(parents=True)
    fake_codex = nvm_bin / "codex"
    fake_codex.write_text("#!/bin/sh\necho 'codex-cli 1.2.3'\n")
    fake_codex.chmod(0o755)

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("NVM_DIR", str(home / ".nvm"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    res = probe_harness_live("codex")
    assert res["installed"] is True
    assert res["status"] != "missing"
