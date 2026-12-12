import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_ver_tuple_basic():
    from synlynk import _ver_tuple

    assert _ver_tuple("0.10.0") > _ver_tuple("0.9.9")
    assert _ver_tuple("0.9.10") > _ver_tuple("0.9.9")
    assert _ver_tuple("1.0.0") > _ver_tuple("0.10.0")
    assert _ver_tuple("0.10.0") == _ver_tuple("0.10.0")


def test_ver_tuple_malformed():
    from synlynk import _ver_tuple

    assert _ver_tuple("bad") == (0,)


def test_detect_install_type_pipx_binary(monkeypatch):
    import shutil

    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/home/user/.local/pipx/venvs/synlynk/bin/synlynk",
    )
    from synlynk import _detect_install_type

    assert _detect_install_type() == "pipx"


def test_detect_install_type_pipx_env(monkeypatch):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.setenv("PIPX_HOME", "/home/user/.local/pipx")
    from synlynk import _detect_install_type

    assert _detect_install_type() == "pipx"


def test_detect_install_type_script(monkeypatch, tmp_path):
    import importlib.metadata
    import synlynk
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/synlynk")
    monkeypatch.delenv("PIPX_HOME", raising=False)
    def _not_installed(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "distribution", _not_installed)
    fake_bin = tmp_path / ".synlynk" / "bin" / "synlynk"
    fake_bin.parent.mkdir(parents=True)
    fake_bin.touch()
    monkeypatch.setattr(
        synlynk.os.path,
        "expanduser",
        lambda p: str(tmp_path / p.lstrip("~/")),
    )
    from synlynk import _detect_install_type

    assert _detect_install_type() == "script"


def test_run_upgrade_pipx_prints_migrate_hint(monkeypatch, capsys):
    import synlynk

    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "pipx")

    class Result:
        returncode = 0

    monkeypatch.setattr(synlynk.subprocess, "run", lambda *args, **kwargs: Result())
    synlynk._run_upgrade("0.10.1")
    out = capsys.readouterr().out
    assert "✓ Upgraded to v0.10.1 via pipx" in out
    assert "Run 'synlynk migrate' if prompted" in out


def test_run_upgrade_pipx_local_path_reinstalls_release(monkeypatch, tmp_path, capsys):
    import synlynk

    metadata = {
        "main_package": {"package_or_url": "/home/user/dev/synlynk"}
    }
    meta_file = tmp_path / "venvs" / "synlynk" / "pipx_metadata.json"
    meta_file.parent.mkdir(parents=True)
    meta_file.write_text(json.dumps(metadata))
    monkeypatch.setenv("PIPX_HOME", str(tmp_path))
    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "pipx")

    calls = []

    class Result:
        returncode = 0

    def fake_run(args, text=True):
        calls.append(args)
        return Result()

    monkeypatch.setattr(synlynk.subprocess, "run", fake_run)
    synlynk._run_upgrade("0.10.1")
    out = capsys.readouterr().out
    assert calls[0] == [
        "pipx",
        "install",
        "git+https://github.com/nikhilsoman/synlynk@v0.10.1",
        "--force",
    ]
    assert "switched to release channel" in out


def test_run_upgrade_script_prints_pipx_migration_hint(monkeypatch, capsys):
    import synlynk

    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "script")

    monkeypatch.setattr(
        synlynk.urllib.request,
        "urlopen",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not fetch installer")),
    )
    synlynk._run_upgrade("0.10.1")
    out = capsys.readouterr().out
    assert "script install is retired" in out
    assert "pipx install git+https://github.com/nikhilsoman/synlynk" in out
    assert "rm -rf ~/.synlynk/bin ~/.synlynk/lib" in out
    assert "✓ Upgraded" not in out


def test_run_upgrade_pipx_records_leg2_manifest(tmp_path, monkeypatch):
    import importlib
    import synlynk
    from synlynk import rollback

    upgrade_mod = importlib.import_module("synlynk.upgrade")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(upgrade_mod, "VERSION", "0.12.0")
    monkeypatch.setattr(synlynk, "_detect_install_type", lambda: "pipx")
    monkeypatch.setattr(synlynk, "_get_pipx_source", lambda: "")
    monkeypatch.setattr(
        upgrade_mod.subprocess,
        "run",
        lambda args, **kw: __import__("subprocess").CompletedProcess(args, 0),
    )

    upgrade_mod._run_upgrade("0.13.0")

    manifest = rollback._read_manifest()
    assert manifest["op_type"] == "upgrade"
    assert manifest["previous_version"] == "0.12.0"
    assert manifest["install_type"] == "pipx"


def test_get_pipx_source_local_path(monkeypatch, tmp_path):
    metadata = {
        "main_package": {"package_or_url": "/home/user/dev/synlynk"}
    }
    meta_file = tmp_path / "venvs" / "synlynk" / "pipx_metadata.json"
    meta_file.parent.mkdir(parents=True)
    meta_file.write_text(json.dumps(metadata))
    monkeypatch.setenv("PIPX_HOME", str(tmp_path))
    from synlynk import _get_pipx_source

    assert _get_pipx_source() == "/home/user/dev/synlynk"


def test_get_pipx_source_git_url(monkeypatch, tmp_path):
    metadata = {
        "main_package": {"package_or_url": "git+https://github.com/nikhilsoman/synlynk"}
    }
    meta_file = tmp_path / "venvs" / "synlynk" / "pipx_metadata.json"
    meta_file.parent.mkdir(parents=True)
    meta_file.write_text(json.dumps(metadata))
    monkeypatch.setenv("PIPX_HOME", str(tmp_path))
    from synlynk import _get_pipx_source

    assert _get_pipx_source().startswith("git+")


def test_get_pipx_source_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("PIPX_HOME", str(tmp_path))
    from synlynk import _get_pipx_source

    assert _get_pipx_source() == ""


def test_warn_stale_script_install_no_shim(monkeypatch, tmp_path, capsys):
    import synlynk

    monkeypatch.setattr(
        synlynk.os.path,
        "expanduser",
        lambda p: str(tmp_path / p.replace("~/", "", 1)),
    )
    from synlynk import _warn_stale_script_install

    _warn_stale_script_install()
    out = capsys.readouterr().out
    assert out == ""


def test_warn_stale_script_install_with_shim_and_pipx(monkeypatch, tmp_path, capsys):
    import shutil as _shutil
    import synlynk

    shim = tmp_path / ".synlynk" / "bin" / "synlynk"
    shim.parent.mkdir(parents=True)
    shim.touch()
    monkeypatch.setattr(
        synlynk.os.path,
        "expanduser",
        lambda p: str(tmp_path / p.replace("~/", "", 1)),
    )
    monkeypatch.setattr(
        _shutil,
        "which",
        lambda name: str(tmp_path / ".local/pipx/venvs/synlynk/bin/synlynk"),
    )
    from synlynk import _warn_stale_script_install

    _warn_stale_script_install()
    out = capsys.readouterr().out
    assert "Legacy script install" in out
    assert "rm -rf" in out


def test_install_script_uses_four_tier_ladder():
    install_script = Path(__file__).resolve().parents[1] / "install.sh"
    content = install_script.read_text()
    assert 'git+https://github.com/nikhilsoman/synlynk.git' in content
    assert 'uv tool install "$CANONICAL_SPEC" --force' in content
    assert 'pipx install "$CANONICAL_SPEC" --force' in content
    assert 'python3 -m venv "$INSTALL_DIR/releases/current"' in content
    assert "exec pipx install" not in content
    assert "synlynk viz --install || true" not in content
    assert "for f in" not in content
    assert "raw.githubusercontent.com/nikhilsoman/synlynk/main/synlynk/$f" not in content


def test_upgrade_dry_run_makes_no_subprocess_calls(tmp_path, monkeypatch, capsys):
    import importlib

    upgrade_mod = importlib.import_module("synlynk.upgrade")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(upgrade_mod, "VERSION", "0.12.0")
    calls = []
    monkeypatch.setattr(
        upgrade_mod.subprocess, "run",
        lambda *a, **kw: calls.append(a) or (_ for _ in ()).throw(AssertionError("should not run")),
    )
    monkeypatch.setattr(upgrade_mod, "_detect_install_type", lambda: "pipx")

    upgrade_mod.upgrade(dry_run=True)

    assert calls == []
    captured = capsys.readouterr()
    assert "DRY RUN" in captured.out
    assert "pipx" in captured.out


def test_upgrade_installs_vizor_daemon_on_success(monkeypatch, capsys):
    import importlib
    import synlynk

    upgrade_module = importlib.import_module("synlynk.upgrade")

    monkeypatch.setattr(upgrade_module.subprocess, "run", lambda *a, **k: type(
        "R", (), {"returncode": 0, "stdout": "v99.0.0"}
    )())
    calls = []
    monkeypatch.setattr(synlynk, "_ensure_vizor_daemon_installed", lambda: calls.append(1), raising=False)
    monkeypatch.setattr(synlynk, "_run_upgrade", lambda latest: None)
    monkeypatch.setattr(synlynk, "_warn_stale_script_install", lambda: None)

    upgrade_module.upgrade(dry_run=False)

    assert calls == [1]


def test_resolve_max_semver_release_tag_fetches_all_pages(monkeypatch):
    import json
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    pages = [[{"tag_name": f"v1.0.{i}", "draft": False, "prerelease": False} for i in range(100)],
             [{"tag_name": "v9.0.0", "draft": False, "prerelease": False}]]

    def fake_run(args, **kwargs):
        data = pages if "--paginate" in args and "--slurp" in args else pages[:1]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(data), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() == "9.0.0"


def test_resolve_max_semver_release_tag_picks_highest_not_most_recent(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    list_output = (
        '[[{"tag_name":"v0.40.0","draft":false,"prerelease":false},'
        '{"tag_name":"v0.39.7","draft":false,"prerelease":false}]]'
    )

    def fake_run(args, **kwargs):
        if args[:2] == ["gh", "api"]:
            return subprocess.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() == "0.40.0"


def test_resolve_max_semver_release_tag_excludes_prereleases_and_drafts(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    list_output = (
        '[[{"tag_name":"v0.41.0-rc1","draft":false,"prerelease":true},'
        '{"tag_name":"v0.41.0","draft":true,"prerelease":false},'
        '{"tag_name":"v0.40.0","draft":false,"prerelease":false}]]'
    )

    def fake_run(args, **kwargs):
        if args[:2] == ["gh", "api"]:
            return subprocess.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() == "0.40.0"


def test_fetch_latest_remote_version_uses_max_semver_resolver(monkeypatch):
    import importlib

    # synlynk/__init__.py binds the name `upgrade` to the function, so
    # `import synlynk.upgrade as upgrade_mod` yields that function. Load the
    # module explicitly; fetch_latest_remote_version looks up the resolver there.
    upgrade_mod = importlib.import_module("synlynk.upgrade")

    monkeypatch.setattr(upgrade_mod, "resolve_max_semver_release_tag", lambda timeout=5: "0.40.0")
    assert upgrade_mod.fetch_latest_remote_version() == "0.40.0"


def test_resolve_max_semver_release_tag_returns_none_when_gh_fails(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="not authenticated")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() is None


def test_resolve_max_semver_release_tag_handles_unexpected_response_shape(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, stdout='[{"tag_name":"v1.0.0"}]', stderr=""))
    assert resolve_max_semver_release_tag() is None


def test_upgrade_dry_run_skips_daemon_install(monkeypatch):
    import importlib

    upgrade_module = importlib.import_module("synlynk.upgrade")

    calls = []
    monkeypatch.setattr(upgrade_module, "_ensure_vizor_daemon_installed", lambda: calls.append(1))

    upgrade_module.upgrade(dry_run=True)

    assert calls == []
