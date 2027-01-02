"""Offline clean-environment install matrix runner and sanitized evidence emitter."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Mapping

INSTALL_METHODS = (
    "installer_uv",
    "installer_pipx",
    "installer_stdlib_venv",
    "manual_pip",
)
REPO_KINDS = ("greenfield", "brownfield")
STAGES = ("install", "resolve", "version", "init", "doctor", "start")

_POSIX_TOOLS = (
    "git",
    "sh",
    "grep",
    "cut",
    "printf",
    "mkdir",
    "ln",
    "rm",
    "uname",
    "cat",
    "env",
    "dirname",
    "basename",
    "tr",
    "sed",
    "chmod",
    "head",
    "tail",
    "wc",
    "sort",
    "uniq",
)

_STRIPPED_ENV_KEYS = frozenset({
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN",
    "GH_CONFIG_DIR",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "CODEX_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "VIRTUAL_ENV",
    "PYTHONPATH",
    "PYTHONHOME",
    "CODEX_HOME",
})


@dataclass(frozen=True)
class StageResult:
    stage: str
    status: str  # "passed" | "failed" | "blocked" | "skipped"
    exit_code: int | None
    outcome: str


@dataclass(frozen=True)
class CellResult:
    cell: str
    method: str
    repo_kind: str
    status: str  # "passed" | "failed" | "blocked" | "skipped"
    candidate_version: str
    failed_stage: str | None
    reason: str
    stages: list[StageResult] = field(default_factory=list)
    resolved_executable: str | None = None

    def to_dict(self) -> dict:
        return {
            "cell": self.cell,
            "method": self.method,
            "repo_kind": self.repo_kind,
            "status": self.status,
            "candidate_version": self.candidate_version,
            "failed_stage": self.failed_stage,
            "reason": self.reason,
            "stages": [asdict(stage) for stage in self.stages],
        }


def clean_subprocess_env(
    base_env: Mapping[str, str] | None = None,
    *,
    home: Path,
    path: str,
    gitconfig: Path,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return an isolated environment with Synlynk job markers and auth stripped."""
    source = os.environ if base_env is None else base_env
    env: dict[str, str] = {}
    for key in ("LANG", "LC_ALL", "LC_CTYPE", "TMPDIR"):
        value = source.get(key)
        if value:
            env[key] = value
    env.update({
        "HOME": str(home),
        "PATH": path,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(gitconfig),
        "SYNLYNK_ALLOW_TEMP_WORKSPACE": "1",
        "PYTHONUNBUFFERED": "1",
        "PIP_NO_INDEX": "1",
        "UV_OFFLINE": "1",
        "UV_NO_INDEX": "1",
    })
    if extra:
        for key, value in extra.items():
            if key not in _STRIPPED_ENV_KEYS:
                env[key] = value
    return env


def create_fixture_repo(repo_dir: Path, kind: str) -> None:
    """Create an isolated greenfield (0 commits) or brownfield (committed) Git repo."""
    if kind not in REPO_KINDS:
        raise ValueError(f"Unsupported repo kind: {kind!r}")
    repo_dir.mkdir(parents=True, exist_ok=True)
    gitconfig = repo_dir.parent / ".fixture-gitconfig"
    gitconfig.write_text("", encoding="utf-8")
    git_env = clean_subprocess_env(
        home=repo_dir.parent,
        path=os.environ.get("PATH", "/usr/bin:/bin"),
        gitconfig=gitconfig,
    )
    for argv in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.email", "fixture@example.invalid"],
        ["git", "config", "user.name", "Fixture"],
        ["git", "config", "commit.gpgsign", "false"],
    ):
        subprocess.run(argv, cwd=repo_dir, env=git_env, check=True, capture_output=True)

    if kind == "brownfield":
        (repo_dir / "README.md").write_text("# Fixture Repo\n", encoding="utf-8")
        (repo_dir / "src").mkdir(exist_ok=True)
        (repo_dir / "src" / "app.py").write_text("def main() -> int:\n    return 0\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo_dir, env=git_env, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "feat: initial fixture"],
            cwd=repo_dir,
            env=git_env,
            check=True,
            capture_output=True,
        )


def snapshot_workspace(repo_dir: Path) -> dict[str, bytes]:
    """Capture a byte-exact snapshot of workspace files outside `.git` and CLI flight logs."""
    files: dict[str, bytes] = {}
    for path in sorted(repo_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_dir)
        if ".git" in rel.parts or rel.as_posix() == ".synlynk/flight.jsonl":
            continue
        files[rel.as_posix()] = path.read_bytes()
    return files


def _build_controlled_tools_dir(tools_dir: Path, method: str) -> tuple[bool, str]:
    """Populate *tools_dir* with python3, POSIX tools, and only the cell's tier tool."""
    tools_dir.mkdir(parents=True, exist_ok=True)
    python_link = tools_dir / "python3"
    if not python_link.exists():
        python_link.symlink_to(sys.executable)

    for tool in _POSIX_TOOLS:
        found = shutil.which(tool)
        if found and not (tools_dir / tool).exists():
            (tools_dir / tool).symlink_to(found)

    if method == "installer_uv":
        uv_exe = shutil.which("uv")
        if not uv_exe:
            return False, "uv is not installed"
        (tools_dir / "uv").symlink_to(uv_exe)
    elif method == "installer_pipx":
        pipx_exe = shutil.which("pipx")
        if not pipx_exe:
            return False, "pipx is not installed"
        (tools_dir / "pipx").symlink_to(pipx_exe)
    return True, "tools staged"


def _blocked_tail(stages: list[StageResult], from_index: int) -> list[StageResult]:
    out = list(stages)
    for stage in STAGES[from_index:]:
        out.append(StageResult(stage, "blocked", None, "blocked by earlier stage"))
    return out


_PIP_WHEEL_RE = re.compile(r"^pip-(\d+(?:\.\d+)*)(?:[-+.]|$)")
_PIPX_BOOTSTRAP_PKG_RE = re.compile(
    r"\b(?:pip|wheel|setuptools|packaging|userpath|platformdirs|argcomplete)\b"
)
_PIPX_OFFLINE_MARKERS = (
    "failed to upgrade shared libraries",
    "no module named 'pipx'",
    'no module named "pipx"',
    "no module named 'ensurepip'",
    "ensurepip is not available",
    "temporary failure in name resolution",
    "nameresolutionerror",
    "newconnectionerror",
    "maxretryerror",
    "failed to establish a new connection",
    "could not resolve host",
    "network is unreachable",
)


def _parse_pip_wheel_version(filename: str) -> tuple[int, ...] | None:
    """Return numeric version tuple from a ``pip-*.whl`` filename, or None."""
    match = _PIP_WHEEL_RE.match(filename)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _check_pipx_offline_prereqs(wheelhouse: Path | None) -> str | None:
    """Return a skip reason when an offline wheelhouse cannot satisfy pipx bootstrap."""
    if wheelhouse is None or not wheelhouse.is_dir():
        return None
    pip_versions = [
        ver
        for whl in wheelhouse.glob("pip-*.whl")
        if (ver := _parse_pip_wheel_version(whl.name)) is not None
    ]
    if pip_versions and max(pip_versions) < (23, 1):
        return (
            "pipx offline install skipped: offline wheelhouse lacks pip>=23.1 "
            "and network is unavailable"
        )
    return None


def _pipx_offline_skip_reason(proc: subprocess.CompletedProcess) -> str | None:
    """Return a sanitized skip reason if *proc* failed due to offline pipx bootstrap."""
    combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".lower()
    if any(marker in combined for marker in _PIPX_OFFLINE_MARKERS):
        return "pipx offline install skipped: pipx bootstrap or network unavailable"
    for line in combined.splitlines():
        if (
            "could not find a version that satisfies the requirement" in line
            or "no matching distribution found for" in line
        ) and _PIPX_BOOTSTRAP_PKG_RE.search(line):
            return "pipx offline install skipped: pipx bootstrap wheels or network unavailable"
    return None


def _run_stage_command(
    runner: Callable[..., subprocess.CompletedProcess],
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    input_text: str | None = None,
) -> tuple[subprocess.CompletedProcess | None, str | None]:
    kwargs: dict = {
        "cwd": str(cwd),
        "env": env,
        "capture_output": True,
        "text": True,
        "timeout": timeout,
    }
    if input_text is not None:
        kwargs["input"] = input_text
    else:
        kwargs["stdin"] = subprocess.DEVNULL
    try:
        proc = runner(cmd, **kwargs)
        return proc, None
    except subprocess.TimeoutExpired:
        return None, f"command timeout after {timeout}s"
    except OSError as exc:
        return None, f"os error ({type(exc).__name__})"


def run_matrix_cell(
    *,
    method: str,
    repo_kind: str,
    cell_root: Path,
    install_spec: str,
    candidate_version: str,
    wheelhouse: Path | None = None,
    installer_sh: Path | None = None,
    shadow_bin_dir: Path | None = None,
    command_runner: Callable[..., subprocess.CompletedProcess] | None = None,
    stage_timeout: float = 60.0,
) -> CellResult:
    """Execute one clean-environment install matrix cell with strict stage gating."""
    if method not in INSTALL_METHODS:
        raise ValueError(f"Unsupported install method: {method!r}")
    if repo_kind not in REPO_KINDS:
        raise ValueError(f"Unsupported repo kind: {repo_kind!r}")

    cell_name = f"{method}:{repo_kind}"
    runner = command_runner or subprocess.run
    cell_root.mkdir(parents=True, exist_ok=True)
    home_dir = cell_root / "home"
    home_dir.mkdir(exist_ok=True)
    repo_dir = cell_root / "repo"
    create_fixture_repo(repo_dir, repo_kind)

    gitconfig = cell_root / "gitconfig"
    gitconfig.write_text("", encoding="utf-8")
    tools_dir = cell_root / "tools_bin"
    available, avail_reason = _build_controlled_tools_dir(tools_dir, method)
    if not available:
        stages = [StageResult("install", "skipped", None, avail_reason)]
        return CellResult(
            cell=cell_name,
            method=method,
            repo_kind=repo_kind,
            status="skipped",
            candidate_version=candidate_version,
            failed_stage="install",
            reason=avail_reason,
            stages=_blocked_tail(stages, 1),
        )

    if method == "installer_pipx":
        skip_reason = _check_pipx_offline_prereqs(wheelhouse)
        if skip_reason:
            stages = [StageResult("install", "skipped", None, skip_reason)]
            return CellResult(
                cell=cell_name,
                method=method,
                repo_kind=repo_kind,
                status="skipped",
                candidate_version=candidate_version,
                failed_stage="install",
                reason=skip_reason,
                stages=_blocked_tail(stages, 1),
            )

    if method == "manual_pip":
        expected_bin_dir = cell_root / "manual_venv" / "bin"
    else:
        expected_bin_dir = home_dir / ".local" / "bin"
    expected_bin_dir.mkdir(parents=True, exist_ok=True)

    install_extra: dict[str, str] = {
        "SYNLYNK_INSTALL_SPEC": install_spec,
        "SYNLYNK_HOME": str(home_dir / ".synlynk"),
        "XDG_BIN_HOME": str(expected_bin_dir),
        "XDG_DATA_HOME": str(home_dir / ".local" / "share"),
        "XDG_CONFIG_HOME": str(home_dir / ".config"),
        "XDG_CACHE_HOME": str(home_dir / ".cache"),
        "UV_TOOL_DIR": str(home_dir / "uv_tools"),
        "UV_TOOL_BIN_DIR": str(expected_bin_dir),
        "UV_CACHE_DIR": str(home_dir / "uv_cache"),
        "UV_PYTHON": sys.executable,
        "PIPX_HOME": str(home_dir / "pipx"),
        "PIPX_BIN_DIR": str(expected_bin_dir),
        "PIPX_SHARED_LIBS": str(home_dir / "pipx" / "shared"),
        "PIPX_MAN_DIR": str(home_dir / ".local" / "share" / "man"),
        "PIPX_DEFAULT_PYTHON": sys.executable,
        "PIPX_DEFAULT_BACKEND": "pip",
        "PIPX_USE_EMOJI": "0",
        "PIP_CONFIG_FILE": os.devnull,
        "PIP_CACHE_DIR": str(home_dir / ".cache" / "pip"),
    }
    if wheelhouse is not None:
        install_extra["PIP_FIND_LINKS"] = str(wheelhouse)
        install_extra["UV_FIND_LINKS"] = str(wheelhouse)

    install_path = f"{expected_bin_dir}:{tools_dir}:/usr/bin:/bin"
    install_env = clean_subprocess_env(
        home=home_dir,
        path=install_path,
        gitconfig=gitconfig,
        extra=install_extra,
    )

    stages: list[StageResult] = []

    # 1. Install stage (invoked outside the source checkout)
    if method == "manual_pip":
        venv_dir = cell_root / "manual_venv"
        venv_proc, venv_err = _run_stage_command(
            runner,
            [sys.executable, "-m", "venv", str(venv_dir)],
            cwd=home_dir,
            env=install_env,
            timeout=stage_timeout,
        )
        if venv_err or venv_proc is None or venv_proc.returncode != 0:
            code = venv_proc.returncode if venv_proc is not None else None
            reason = venv_err or f"venv creation failed (exit {code})"
            stages.append(StageResult("install", "failed", code, reason))
            return CellResult(
                cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
                candidate_version=candidate_version, failed_stage="install", reason=reason,
                stages=_blocked_tail(stages, 1),
            )
        pip_exe = venv_dir / "bin" / "pip"
        install_cmd = [str(pip_exe), "install", install_spec]
    else:
        script = installer_sh or (Path(__file__).resolve().parents[1] / "install.sh")
        install_cmd = ["/bin/sh", str(script)]

    inst_proc, inst_err = _run_stage_command(
        runner,
        install_cmd,
        cwd=home_dir,
        env=install_env,
        timeout=stage_timeout,
    )
    if inst_err or inst_proc is None or inst_proc.returncode != 0:
        if method == "installer_pipx" and inst_proc is not None and not inst_err:
            skip_reason = _pipx_offline_skip_reason(inst_proc)
            if skip_reason:
                stages.append(StageResult("install", "skipped", inst_proc.returncode, skip_reason))
                return CellResult(
                    cell=cell_name,
                    method=method,
                    repo_kind=repo_kind,
                    status="skipped",
                    candidate_version=candidate_version,
                    failed_stage="install",
                    reason=skip_reason,
                    stages=_blocked_tail(stages, 1),
                )
        code = inst_proc.returncode if inst_proc is not None else None
        reason = inst_err or f"installer failed (exit {code})"
        stages.append(StageResult("install", "failed", code, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="install", reason=reason,
            stages=_blocked_tail(stages, 1),
        )
    stages.append(StageResult("install", "passed", 0, f"installed via {method}"))

    # 2. Resolve & shadowing check
    runtime_path_parts = []
    if shadow_bin_dir is not None:
        runtime_path_parts.append(str(shadow_bin_dir))
    runtime_path_parts.extend([str(expected_bin_dir), str(tools_dir), "/usr/bin", "/bin"])
    runtime_path = os.pathsep.join(runtime_path_parts)

    resolved_str = shutil.which("synlynk", path=runtime_path)
    if not resolved_str:
        reason = "synlynk executable not found on cell PATH"
        stages.append(StageResult("resolve", "failed", None, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="resolve", reason=reason,
            stages=_blocked_tail(stages, 2),
        )

    resolved_path = Path(resolved_str)
    expected_resolved = (expected_bin_dir / "synlynk").resolve()
    if resolved_path.parent.resolve() != expected_bin_dir.resolve() or resolved_path.resolve() != expected_resolved:
        reason = "shadowed synlynk executable precedes cell installation on PATH"
        stages.append(StageResult("resolve", "failed", 1, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="resolve", reason=reason,
            stages=_blocked_tail(stages, 2),
            resolved_executable=str(resolved_path),
        )
    stages.append(StageResult("resolve", "passed", 0, "resolved inside cell without shadowing"))

    runtime_env = clean_subprocess_env(
        home=home_dir,
        path=runtime_path,
        gitconfig=gitconfig,
    )

    # 3. Version check
    ver_proc, ver_err = _run_stage_command(
        runner,
        [resolved_str, "--version"],
        cwd=repo_dir,
        env=runtime_env,
        timeout=stage_timeout,
    )
    if ver_err or ver_proc is None or ver_proc.returncode != 0:
        code = ver_proc.returncode if ver_proc is not None else None
        reason = ver_err or f"version command failed (exit {code})"
        stages.append(StageResult("version", "failed", code, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="version", reason=reason,
            stages=_blocked_tail(stages, 3),
            resolved_executable=resolved_str,
        )
    ver_out = (ver_proc.stdout or ver_proc.stderr or "").strip()
    if candidate_version not in ver_out:
        reason = f"version mismatch (expected {candidate_version})"
        stages.append(StageResult("version", "failed", 1, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="version", reason=reason,
            stages=_blocked_tail(stages, 3),
            resolved_executable=resolved_str,
        )
    stages.append(StageResult("version", "passed", 0, f"matched {candidate_version}"))

    # 4. Init stage
    init_proc, init_err = _run_stage_command(
        runner,
        [resolved_str, "init", "--non-interactive"],
        cwd=repo_dir,
        env=runtime_env,
        timeout=stage_timeout,
    )
    if init_err or init_proc is None or init_proc.returncode != 0:
        code = init_proc.returncode if init_proc is not None else None
        reason = init_err or f"init failed (exit {code})"
        stages.append(StageResult("init", "failed", code, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="init", reason=reason,
            stages=_blocked_tail(stages, 4),
            resolved_executable=resolved_str,
        )
    if not (repo_dir / ".synlynk" / "workspace.json").is_file():
        reason = "init did not write .synlynk/workspace.json"
        stages.append(StageResult("init", "failed", 1, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="init", reason=reason,
            stages=_blocked_tail(stages, 4),
            resolved_executable=resolved_str,
        )
    stages.append(StageResult("init", "passed", 0, "workspace initialized"))

    # 5. Baseline doctor stage
    doc_proc, doc_err = _run_stage_command(
        runner,
        [resolved_str, "doctor"],
        cwd=repo_dir,
        env=runtime_env,
        timeout=stage_timeout,
    )
    if doc_err or doc_proc is None or doc_proc.returncode != 0:
        code = doc_proc.returncode if doc_proc is not None else None
        reason = doc_err or f"doctor failed (exit {code})"
        stages.append(StageResult("doctor", "failed", code, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="doctor", reason=reason,
            stages=_blocked_tail(stages, 5),
            resolved_executable=resolved_str,
        )
    stages.append(StageResult("doctor", "passed", 0, "baseline doctor passed"))

    # 6. Start stage (explicit 'n' at initialized-workspace prompt)
    before = snapshot_workspace(repo_dir)
    start_proc, start_err = _run_stage_command(
        runner,
        [resolved_str, "start"],
        cwd=repo_dir,
        env=runtime_env,
        timeout=stage_timeout,
        input_text="n\n",
    )
    if start_err or start_proc is None or start_proc.returncode != 0:
        code = start_proc.returncode if start_proc is not None else None
        reason = start_err or f"start failed (exit {code})"
        stages.append(StageResult("start", "failed", code, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="start", reason=reason,
            stages=stages,
            resolved_executable=resolved_str,
        )
    start_out = start_proc.stdout or ""
    if "already exists" not in start_out or "Left project unchanged." not in start_out:
        reason = "start did not reach initialized-workspace prompt or decline cleanly"
        stages.append(StageResult("start", "failed", 1, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="start", reason=reason,
            stages=stages,
            resolved_executable=resolved_str,
        )
    if snapshot_workspace(repo_dir) != before:
        reason = "declining start modified workspace files"
        stages.append(StageResult("start", "failed", 1, reason))
        return CellResult(
            cell=cell_name, method=method, repo_kind=repo_kind, status="failed",
            candidate_version=candidate_version, failed_stage="start", reason=reason,
            stages=stages,
            resolved_executable=resolved_str,
        )
    stages.append(StageResult("start", "passed", 0, "declined prompt; workspace unchanged"))

    return CellResult(
        cell=cell_name,
        method=method,
        repo_kind=repo_kind,
        status="passed",
        candidate_version=candidate_version,
        failed_stage=None,
        reason="all stages passed",
        stages=stages,
        resolved_executable=resolved_str,
    )


def run_install_matrix(
    *,
    work_root: Path,
    install_spec: str,
    candidate_version: str,
    wheelhouse: Path | None = None,
    installer_sh: Path | None = None,
    methods: Iterable[str] = INSTALL_METHODS,
    repo_kinds: Iterable[str] = REPO_KINDS,
    revision: str = "unknown",
    stage_timeout: float = 60.0,
) -> dict:
    """Run all requested install matrix cells and return a sanitized report dict."""
    results: list[CellResult] = []
    for method in methods:
        for repo_kind in repo_kinds:
            cell_dir = work_root / f"{method}-{repo_kind}"
            results.append(
                run_matrix_cell(
                    method=method,
                    repo_kind=repo_kind,
                    cell_root=cell_dir,
                    install_spec=install_spec,
                    candidate_version=candidate_version,
                    wheelhouse=wheelhouse,
                    installer_sh=installer_sh,
                    stage_timeout=stage_timeout,
                )
            )
    return {
        "revision": revision,
        "candidate_version": candidate_version,
        "os": platform.system().lower(),
        "python": platform.python_version(),
        "cells": [cell.to_dict() for cell in results],
    }


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run offline clean-environment install matrix.")
    parser.add_argument("--spec", required=True, help="Local wheel or package spec for SYNLYNK_INSTALL_SPEC.")
    parser.add_argument("--version", required=True, help="Expected candidate version string.")
    parser.add_argument("--work-root", required=True, help="Disposable work root outside source checkout.")
    parser.add_argument("--wheelhouse", default=None, help="Offline wheelhouse directory.")
    parser.add_argument("--installer-sh", default=None, help="Path to install.sh.")
    parser.add_argument("--revision", default="unknown", help="Candidate revision identifier.")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-command timeout in seconds.")
    parser.add_argument("--output-json", default=None, help="Write sanitized evidence JSON to this path.")
    args = parser.parse_args(argv)

    report = run_install_matrix(
        work_root=Path(args.work_root),
        install_spec=args.spec,
        candidate_version=args.version,
        wheelhouse=Path(args.wheelhouse) if args.wheelhouse else None,
        installer_sh=Path(args.installer_sh) if args.installer_sh else None,
        revision=args.revision,
        stage_timeout=args.timeout,
    )
    encoded = json.dumps(report, indent=2)
    if args.output_json:
        out_path = Path(args.output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    failed = [c for c in report["cells"] if c["status"] == "failed"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_main())
