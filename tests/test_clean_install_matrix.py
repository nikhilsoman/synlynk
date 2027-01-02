"""Clean-environment install matrix tests (GA T21, story-a121d6d1).

Exercises the supported first-run install paths (`install.sh` uv, pipx, and
stdlib venv tiers plus manual `pip` in a venv) against both greenfield (empty
Git repo) and brownfield (committed fixture history) workspaces in isolation.
"""

from __future__ import annotations

import ensurepip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from synlynk.install_matrix import (
    INSTALL_METHODS,
    REPO_KINDS,
    create_fixture_repo,
    run_matrix_cell,
    snapshot_workspace,
)
from synlynk.testbed.installer import build_local_wheel


REPO_ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_VERSION = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()


@pytest.fixture(scope="session")
def staged_artifacts(tmp_path_factory):
    """Build the local candidate wheel and offline wheelhouse once per session."""
    stage = tmp_path_factory.mktemp("t21-stage")
    wheelhouse = stage / "wheelhouse"
    wheelhouse.mkdir()
    wheel = build_local_wheel(REPO_ROOT, output_dir=wheelhouse)

    # Include the Python stdlib bundled pip wheel so offline pipx and
    # standalone_venv pip upgrades never require network access.
    bundled_dir = Path(ensurepip.__file__).resolve().parent / "_bundled"
    for bundled in bundled_dir.glob("*.whl"):
        shutil.copy2(bundled, wheelhouse / bundled.name)

    return {"wheel": wheel, "wheelhouse": wheelhouse}


@pytest.mark.parametrize("method", INSTALL_METHODS)
@pytest.mark.parametrize("repo_kind", REPO_KINDS)
def test_clean_install_matrix_cell(tmp_path, staged_artifacts, method, repo_kind):
    """Each supported install method initializes, passes doctor, and leaves repo unchanged on declined start."""
    if method == "installer_uv" and not shutil.which("uv"):
        pytest.skip("uv not installed in test environment")
    if method == "installer_pipx" and not shutil.which("pipx"):
        pytest.skip("pipx not installed in test environment")

    cell_root = tmp_path / f"{method}-{repo_kind}"
    result = run_matrix_cell(
        method=method,
        repo_kind=repo_kind,
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
        installer_sh=REPO_ROOT / "install.sh",
    )
    if method == "installer_pipx" and result.status == "skipped":
        pytest.skip(result.reason)

    assert result.status == "passed", f"{result.cell} failed at {result.failed_stage}: {result.reason}"
    assert result.candidate_version == CANDIDATE_VERSION
    assert [s.stage for s in result.stages] == ["install", "resolve", "version", "init", "doctor", "start"]
    assert all(s.status == "passed" for s in result.stages)
    assert all(s.exit_code == 0 for s in result.stages)

    # Installed executable must resolve inside the cell and workspace config must exist.
    repo_dir = cell_root / "repo"
    assert (repo_dir / ".synlynk" / "workspace.json").is_file()
    assert result.resolved_executable is not None
    assert Path(result.resolved_executable).resolve().is_relative_to(cell_root.resolve())

    # Serialized evidence contains sanitized metadata and no host/user/key leaks.
    payload = result.to_dict()
    encoded = json.dumps(payload)
    assert payload["cell"] == f"{method}:{repo_kind}"
    assert os.environ.get("USER", "unlikely-sentinel") not in encoded or len(os.environ.get("USER", "")) < 3


def test_shadowed_executable_fails_resolve_and_blocks_downstream(tmp_path, staged_artifacts):
    """A pre-existing synlynk earlier on PATH fails the resolve stage and blocks dependent stages."""
    shadow_dir = tmp_path / "shadow_bin"
    shadow_dir.mkdir()
    shadow_bin = shadow_dir / "synlynk"
    shadow_bin.write_text("#!/bin/sh\necho 'synlynk 0.0.0-shadow'\nexit 0\n", encoding="utf-8")
    shadow_bin.chmod(0o755)

    cell_root = tmp_path / "shadow-cell"
    result = run_matrix_cell(
        method="manual_pip",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
        shadow_bin_dir=shadow_dir,
    )

    assert result.status == "failed"
    assert result.failed_stage == "resolve"
    assert "shadow" in result.reason.lower()
    stages = {s.stage: s for s in result.stages}
    assert stages["install"].status == "passed"
    assert stages["resolve"].status == "failed"
    for blocked in ("version", "init", "doctor", "start"):
        assert stages[blocked].status == "blocked"
    assert not (cell_root / "repo" / ".synlynk").exists()


def test_failed_command_reports_stage_and_blocks_downstream(tmp_path, staged_artifacts):
    """A failing init or doctor command reports that stage and blocks later stages."""
    cell_root = tmp_path / "failed-cmd-cell"

    def fail_on_doctor(cmd, **kwargs):
        if len(cmd) >= 2 and cmd[1] == "doctor":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="simulated doctor failure")
        return subprocess.run(cmd, **kwargs)

    result = run_matrix_cell(
        method="manual_pip",
        repo_kind="brownfield",
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
        command_runner=fail_on_doctor,
    )

    assert result.status == "failed"
    assert result.failed_stage == "doctor"
    stages = {s.stage: s for s in result.stages}
    assert stages["init"].status == "passed"
    assert stages["doctor"].status == "failed"
    assert stages["doctor"].exit_code == 1
    assert stages["start"].status == "blocked"


def test_command_timeout_reports_stage_and_blocks_downstream(tmp_path, staged_artifacts):
    """A stage timeout reports the timed-out stage and blocks all dependent stages."""
    cell_root = tmp_path / "timeout-cell"

    def timeout_on_start(cmd, **kwargs):
        if len(cmd) >= 2 and cmd[1] == "start":
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 1))
        return subprocess.run(cmd, **kwargs)

    result = run_matrix_cell(
        method="manual_pip",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
        command_runner=timeout_on_start,
    )

    assert result.status == "failed"
    assert result.failed_stage == "start"
    assert "timeout" in result.reason.lower()
    stages = {s.stage: s for s in result.stages}
    assert stages["doctor"].status == "passed"
    assert stages["start"].status == "failed"


def test_unavailable_installer_records_skipped_cell_and_blocks_stages(tmp_path, staged_artifacts, monkeypatch):
    """When a cell's package manager is unavailable, record skipped explicitly."""
    cell_root = tmp_path / "skipped-uv-cell"
    orig_which = shutil.which
    monkeypatch.setattr(
        "synlynk.install_matrix.shutil.which",
        lambda name, path=None: None if name == "uv" else orig_which(name, path=path),
    )

    result = run_matrix_cell(
        method="installer_uv",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
        installer_sh=REPO_ROOT / "install.sh",
    )

    assert result.status == "skipped"
    assert result.failed_stage == "install"
    stages = {s.stage: s for s in result.stages}
    assert stages["install"].status == "skipped"
    for blocked in ("resolve", "version", "init", "doctor", "start"):
        assert stages[blocked].status == "blocked"


def test_pipx_insufficient_offline_wheelhouse_records_skipped_cell(tmp_path, staged_artifacts, monkeypatch):
    """When offline wheelhouse lacks pip>=23.1, installer_pipx skips cleanly with a clear reason."""
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_pipx = fake_bin / "pipx"
    fake_pipx.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_pipx.chmod(0o755)

    orig_which = shutil.which
    monkeypatch.setattr(
        "synlynk.install_matrix.shutil.which",
        lambda name, path=None: str(fake_pipx) if name == "pipx" and path is None else orig_which(name, path=path),
    )

    wheelhouse = tmp_path / "wheelhouse_old_pip"
    wheelhouse.mkdir()
    shutil.copy2(staged_artifacts["wheel"], wheelhouse / staged_artifacts["wheel"].name)
    (wheelhouse / "pip-23.0.1-py3-none-any.whl").write_bytes(b"")

    cell_root = tmp_path / "skipped-pipx-wheelhouse-cell"
    result = run_matrix_cell(
        method="installer_pipx",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(wheelhouse / staged_artifacts["wheel"].name),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=wheelhouse,
        installer_sh=REPO_ROOT / "install.sh",
    )

    assert result.status == "skipped"
    assert result.failed_stage == "install"
    assert "pip" in result.reason.lower()
    assert "offline" in result.reason.lower() or "network" in result.reason.lower()
    stages = {s.stage: s for s in result.stages}
    assert stages["install"].status == "skipped"
    for blocked in ("resolve", "version", "init", "doctor", "start"):
        assert stages[blocked].status == "blocked"


def test_pipx_offline_bootstrap_failure_records_skipped_cell(tmp_path, staged_artifacts, monkeypatch):
    """When pipx cannot bootstrap shared libs offline, record skipped instead of failing CI."""
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_pipx = fake_bin / "pipx"
    fake_pipx.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_pipx.chmod(0o755)

    orig_which = shutil.which
    monkeypatch.setattr(
        "synlynk.install_matrix.shutil.which",
        lambda name, path=None: str(fake_pipx) if name == "pipx" and path is None else orig_which(name, path=path),
    )

    wheelhouse = tmp_path / "wheelhouse_pip24"
    wheelhouse.mkdir()
    shutil.copy2(staged_artifacts["wheel"], wheelhouse / staged_artifacts["wheel"].name)
    (wheelhouse / "pip-24.3.1-py3-none-any.whl").write_bytes(b"")

    def fail_pipx_shared_libs(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd,
            1,
            stdout="",
            stderr="ERROR: No matching distribution found for wheel\npipx >(upgrade:207): Failed to upgrade shared libraries\n",
        )

    cell_root = tmp_path / "skipped-pipx-bootstrap-cell"
    result = run_matrix_cell(
        method="installer_pipx",
        repo_kind="brownfield",
        cell_root=cell_root,
        install_spec=str(wheelhouse / staged_artifacts["wheel"].name),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=wheelhouse,
        installer_sh=REPO_ROOT / "install.sh",
        command_runner=fail_pipx_shared_libs,
    )

    assert result.status == "skipped"
    assert result.failed_stage == "install"
    assert "pipx" in result.reason.lower()
    stages = {s.stage: s for s in result.stages}
    assert stages["install"].status == "skipped"
    for blocked in ("resolve", "version", "init", "doctor", "start"):
        assert stages[blocked].status == "blocked"


def test_pipx_real_install_failure_still_fails_cell(tmp_path, staged_artifacts, monkeypatch):
    """Non-bootstrap install failures in installer_pipx must still fail the cell."""
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_pipx = fake_bin / "pipx"
    fake_pipx.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_pipx.chmod(0o755)

    orig_which = shutil.which
    monkeypatch.setattr(
        "synlynk.install_matrix.shutil.which",
        lambda name, path=None: str(fake_pipx) if name == "pipx" and path is None else orig_which(name, path=path),
    )

    wheelhouse = tmp_path / "wheelhouse_pip24"
    wheelhouse.mkdir()
    shutil.copy2(staged_artifacts["wheel"], wheelhouse / staged_artifacts["wheel"].name)
    (wheelhouse / "pip-24.3.1-py3-none-any.whl").write_bytes(b"")

    def fail_synlynk_wheel(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd,
            1,
            stdout="",
            stderr="ERROR: synlynk-0.0.0-py3-none-any.whl is not a supported wheel on this platform.\n",
        )

    cell_root = tmp_path / "failed-pipx-real-cell"
    result = run_matrix_cell(
        method="installer_pipx",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(wheelhouse / staged_artifacts["wheel"].name),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=wheelhouse,
        installer_sh=REPO_ROOT / "install.sh",
        command_runner=fail_synlynk_wheel,
    )

    assert result.status == "failed"
    assert result.failed_stage == "install"


def test_pipx_cell_hermetic_env_isolation(tmp_path, staged_artifacts, monkeypatch):
    """installer_pipx isolates PIPX/XDG/PIP state inside cell_root and excludes uv."""
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_pipx = fake_bin / "pipx"
    fake_pipx.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_pipx.chmod(0o755)

    orig_which = shutil.which
    monkeypatch.setattr(
        "synlynk.install_matrix.shutil.which",
        lambda name, path=None: str(fake_pipx) if name == "pipx" and path is None else orig_which(name, path=path),
    )

    wheelhouse = tmp_path / "wheelhouse_pip24"
    wheelhouse.mkdir()
    shutil.copy2(staged_artifacts["wheel"], wheelhouse / staged_artifacts["wheel"].name)
    (wheelhouse / "pip-24.3.1-py3-none-any.whl").write_bytes(b"")

    captured_env = {}

    def capture_install(cmd, **kwargs):
        if cmd[:2] == ["/bin/sh", str(REPO_ROOT / "install.sh")]:
            captured_env.update(kwargs["env"])
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="simulated stop")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    cell_root = tmp_path / "hermetic-pipx-cell"
    run_matrix_cell(
        method="installer_pipx",
        repo_kind="greenfield",
        cell_root=cell_root,
        install_spec=str(wheelhouse / staged_artifacts["wheel"].name),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=wheelhouse,
        installer_sh=REPO_ROOT / "install.sh",
        command_runner=capture_install,
    )

    home_dir = (cell_root / "home").resolve()
    for key in ("PIPX_HOME", "PIPX_BIN_DIR", "PIPX_SHARED_LIBS", "PIPX_MAN_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        assert key in captured_env, f"missing {key} in pipx install env"
        assert Path(captured_env[key]).resolve().is_relative_to(home_dir), f"{key} escaped cell home"
    assert captured_env["PIPX_DEFAULT_BACKEND"] == "pip"
    assert captured_env["PIP_NO_INDEX"] == "1"
    assert captured_env["PIP_CONFIG_FILE"] == os.devnull
    assert not (cell_root / "tools_bin" / "uv").exists()


def test_non_pipx_cells_do_not_skip_on_bootstrap_errors(tmp_path, staged_artifacts):
    """Non-pipx cells must still fail rather than skip on wheel/dependency errors."""
    cell_root = tmp_path / "non-pipx-fail-cell"

    def fail_bootstrap(cmd, **kwargs):
        if any("pip" in str(part) for part in cmd) or cmd[:2] == ["/bin/sh", str(REPO_ROOT / "install.sh")]:
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout="",
                stderr="ERROR: No matching distribution found for wheel\n",
            )
        return subprocess.run(cmd, **kwargs)

    for method in ("installer_stdlib_venv", "manual_pip"):
        result = run_matrix_cell(
            method=method,
            repo_kind="greenfield",
            cell_root=cell_root / method,
            install_spec=str(staged_artifacts["wheel"]),
            candidate_version=CANDIDATE_VERSION,
            wheelhouse=staged_artifacts["wheelhouse"],
            installer_sh=REPO_ROOT / "install.sh",
            command_runner=fail_bootstrap,
        )
        assert result.status == "failed"
        assert result.failed_stage == "install"


def test_declining_start_leaves_fixture_workspace_unchanged(tmp_path, staged_artifacts):
    """Explicitly answering 'n' to synlynk start leaves every workspace file byte-identical."""
    cell_root = tmp_path / "start-decline-cell"
    result = run_matrix_cell(
        method="manual_pip",
        repo_kind="brownfield",
        cell_root=cell_root,
        install_spec=str(staged_artifacts["wheel"]),
        candidate_version=CANDIDATE_VERSION,
        wheelhouse=staged_artifacts["wheelhouse"],
    )
    assert result.status == "passed"
    stages = {s.stage: s for s in result.stages}
    assert "unchanged" in stages["start"].outcome.lower()

    # Re-run start directly against the initialized repo and verify snapshot invariance.
    repo_dir = cell_root / "repo"
    before = snapshot_workspace(repo_dir)
    synlynk_bin = result.resolved_executable
    env = {
        "PATH": f"{Path(synlynk_bin).parent}:/usr/bin:/bin",
        "HOME": str(cell_root / "home"),
        "SYNLYNK_ALLOW_TEMP_WORKSPACE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(cell_root / "gitconfig"),
    }
    proc = subprocess.run(
        [synlynk_bin, "start"],
        cwd=repo_dir,
        env=env,
        input="n\n",
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert "already exists" in proc.stdout
    assert "Left project unchanged." in proc.stdout
    assert snapshot_workspace(repo_dir) == before


def test_readme_quickstart_preview_integration_gate(tmp_path, monkeypatch, capsys):
    """Reuse the README walk-through gate for the dispatch --dry-run preview path."""
    from tests.test_readme_quickstart import test_quickstart_dispatch_preview_runs_on_a_fresh_workspace
    import synlynk

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    repo = tmp_path / "preview-repo"
    create_fixture_repo(repo, "brownfield")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(synlynk, "discover_agents", lambda **_: [])
    monkeypatch.setattr(synlynk, "_llm_enrich", lambda *a, **k: False)
    monkeypatch.setattr(synlynk, "probe_all_configured_harnesses", lambda agents: {})
    synlynk.init(non_interactive=True)
    capsys.readouterr()

    readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    test_quickstart_dispatch_preview_runs_on_a_fresh_workspace(readme_text, repo, capsys)
