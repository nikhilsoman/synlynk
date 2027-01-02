"""`synlynk init` must leave a workspace that `synlynk doctor` reports clean.

A fresh init used to produce a `.synlynk/workspace.json` that failed doctor's own
`config_schema` check (unset optional string fields written as explicit nulls, and
no `billing.json`, so the billing half of the check fell back to legacy
`config.json` and reported `harness_billing` missing). No default `policy.json`
was written either, so `policy_schema` was permanently skipped.

These tests pin the greenfield and brownfield fresh-init contract, and pin that
findings which are merely *expected to be absent* on a never-dispatched workspace
are informational there while still warning on an established one.

`test_fresh_init_doctor_health_check_registry_exits_zero` is the exit-code
regression for the health-check registry: it runs the real `cmd_doctor` entry
point over the complete `HEALTH_CHECKS` registry and asserts the integer exit
code, after configuring the host-scoped prerequisites through the same paths the
supported setup uses. See that test's own docstring for exactly which branch of
`cmd_doctor` it pins.

Plain doctor on a fresh workspace uses the health report's exit code and
leaves fleet probes available through an explicit request.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import synlynk


# The doctor checks that read only repo-local `.synlynk/` state. Host-scoped
# checks (Claude hook registration, daemon liveness, network version probe) are
# deliberately excluded from *this* tuple: they describe the machine, not the
# workspace. They are not excluded from the exit-code regression below, which
# runs the whole registry.
WORKSPACE_SCOPED_CHECK_NAMES = (
    "_hc_project_init",
    "_hc_identity_slug",
    "_hc_config_schema",
    "_hc_policy_schema",
    "_hc_agent_profiles",
    "_hc_instruction_files",
    "_hc_fleet_parity",
)


def _workspace_scoped_checks():
    from synlynk import doctor

    checks = [getattr(doctor, name) for name in WORKSPACE_SCOPED_CHECK_NAMES]
    for check in checks:
        assert check in doctor.HEALTH_CHECKS, f"{check.__name__} left HEALTH_CHECKS"
    return checks


def _git_init(path) -> None:
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.invalid"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=path, check=True, capture_output=True)


def _fresh_init(tmp_path, monkeypatch, *, brownfield: bool = False):
    """Run `synlynk init` in an isolated repo with an isolated HOME."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    repo = tmp_path / "repo"
    repo.mkdir()
    if brownfield:
        # Pre-existing source tree and docs: init takes its skip-existing path.
        (repo / "src").mkdir()
        (repo / "src" / "app.py").write_text("def main():\n    return 0\n")
        (repo / "README.md").write_text("# existing project\n")
        (repo / "CLAUDE.md").write_text("# existing agent instructions\n")
    _git_init(repo)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial", "--allow-empty"], cwd=repo, check=True, capture_output=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(synlynk, "discover_agents", lambda **_: [])
    monkeypatch.setattr(synlynk, "_llm_enrich", lambda *a, **k: False)
    monkeypatch.setattr(synlynk, "probe_all_configured_harnesses", lambda agents: {})
    synlynk.init(non_interactive=True)
    return repo


_REPO_ROOT = Path(synlynk.__file__).resolve().parent.parent


def test_headless_cli_bootstraps_canonical_state(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    registry = home / "registry.json"
    empty_registry = '{"version": 1, "products": {}}'
    registry.write_text(empty_registry)
    repo = tmp_path / "fresh-product"
    repo.mkdir()
    _git_init(repo)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "initial"],
        cwd=repo, check=True, capture_output=True,
    )
    monkeypatch.chdir(repo)
    env = {
        "HOME": str(home),
        "PATH": os.defpath,
        "SYNLYNK_REGISTRY_PATH": str(home / "registry.json"),
    }
    results = {}
    for args in (("init", "--non-interactive"), ("doctor",),
                 ("capability", "report"), ("status",)):
        results[args[0]] = subprocess.run(
            [sys.executable, str(_REPO_ROOT / "bin" / "synlynk.py"), *args],
            env=env, capture_output=True, text=True, timeout=60,
        )
    init = results["init"]
    assert init.returncode == 0, init.stdout + init.stderr
    for result in results.values():
        output = result.stdout + result.stderr
        assert "Traceback" not in output and "StateRegistryError" not in output, output
    from synlynk.doctor import _hc_config_schema

    schema = _hc_config_schema()
    assert schema.status == "ok", schema

    assert "fresh-product" in json.loads(registry.read_text())["products"]
    registry.write_text(empty_registry)
    for args in (("doctor",), ("capability", "report")):
        result = subprocess.run(
            [sys.executable, str(_REPO_ROOT / "bin" / "synlynk.py"), *args],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 1
        assert len(result.stderr.splitlines()) == 1, result.stderr
        assert "synlynk state register --slug fresh-product" in result.stderr


def _install_cli_entrypoint(tmp_path, monkeypatch) -> Path:
    """Install this source tree's `synlynk` CLI into the fixture's isolated HOME.

    `cli_entrypoint_health` resolves `synlynk` on PATH and requires it to be
    executable, to run `--version` cleanly, to be owned by the current user, to
    be user-local rather than shadowed by a shared path, and to report the
    package's own VERSION. The supported setup satisfies all five by installing
    the package so its console script lands in `$HOME/.local/bin` (see
    `install.sh`: `BIN_DIR="$HOME/.local/bin"`).

    This does the same thing hermetically: it writes that console script into the
    isolated HOME's `.local/bin` and points it at this checkout's real
    `bin/synlynk.py` with the running interpreter, then prepends that directory to
    PATH. No check is weakened or stubbed — the binary doctor finds is this
    repository's actual CLI, and every assertion above is evaluated for real.
    """
    bin_dir = tmp_path / "home" / ".local" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    launcher = bin_dir / "synlynk"
    launcher.write_text(
        "#!/bin/sh\n"
        f'exec "{sys.executable}" "{_REPO_ROOT / "bin" / "synlynk.py"}" "$@"\n'
    )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return launcher


@pytest.fixture(scope="session")
def graphify_prerequisite(tmp_path_factory):
    """Make the real `graphify` binary resolvable, via the supported install path.

    `graphify_dependency` shells out to `graphify --version`; the supported way to
    provide it is `synlynk doctor --fix graphify`, which pip-installs the
    `graphifyy` package. This fixture reuses an already-installed `graphify` when
    the host has one, and otherwise pip-installs it once per session into an
    isolated venv — install.sh's own zero-pollution fallback tier — so the cost is
    paid at most once, the console script stays self-contained, and nothing leaks
    into the developer's own environment. (A `pip install --user` into a scratch
    `PYTHONUSERBASE` is not usable here: the console script it writes cannot
    import its package unless every later caller re-exports that variable, and
    doctor shells out with the ambient environment.)

    The version installed is the one this repo already pins for the real
    extractor, `SUPPORTED_GRAPHIFY_VERSIONS` — the same pin
    `.github/workflows/graph-fidelity.yml` installs — and it supports every Python
    version the CI matrix runs, so no leg is left without the real binary.

    Doctor runs the genuine `graphify --version`. Provisioning failures fail
    the regression with the failed step and its exit status.
    """
    from synlynk._constants import SUPPORTED_GRAPHIFY_VERSIONS

    existing = shutil.which("graphify")
    if existing:
        return str(Path(existing).parent)

    venv = tmp_path_factory.mktemp("graphify-install") / "venv"
    created = subprocess.run(
        [sys.executable, "-m", "venv", str(venv)], capture_output=True, text=True
    )
    if created.returncode:
        pytest.fail(f"Graphify prerequisite: venv creation failed (exit {created.returncode})")
    venv_pip = venv / "bin" / "pip"
    if not venv_pip.is_file():
        pytest.fail("Graphify prerequisite: isolated venv has no pip executable")
    installed = subprocess.run(
        [str(venv_pip), "install", f"graphifyy=={SUPPORTED_GRAPHIFY_VERSIONS[0]}"],
        capture_output=True,
        text=True,
    )
    if installed.returncode:
        pytest.fail(f"Graphify prerequisite: graphifyy install failed (exit {installed.returncode})")
    venv_graphify = venv / "bin" / "graphify"
    if not venv_graphify.is_file():
        pytest.fail("Graphify prerequisite: graphifyy install produced no graphify executable")
    return str(venv_graphify.parent)


def _configure_host_prerequisites(tmp_path, monkeypatch, graphify_bin_dir):
    """Satisfy the host-scoped prerequisite `native_capture` checks, the supported way.

    `native_capture` requires Claude's Stop/SessionEnd hooks to be registered in
    `~/.claude/settings.json`. The documented way to register them is
    `synlynk doctor --fix native_capture`, which is exactly what this calls — no
    check is weakened, skipped or special-cased; its own remedy is simply run.

    doctor binds the Claude paths at import time from `$HOME`, so the fixture
    redirects the module attributes rather than relying on the env var alone.
    `session_hooks.ERROR_LOG` is bound the same way and would otherwise let a real
    error log on the developer's machine turn the check into a warning.

    The other two host-scoped checks need no setup on a clean fixture and are
    asserted here so a fixture regression cannot silently hide them:
    `daemon_service` and `daemon_liveness` resolve `$HOME` and the repo at call
    time, so with no launchd/systemd unit and no pidfile both report `warn`,
    which is not a failure.

    The two PATH-scoped prerequisites — the `synlynk` CLI entry point and
    `graphify` — are provisioned the same way the supported setup provides them
    (`_install_cli_entrypoint` and the `graphify_prerequisite` fixture), and both
    of their checks are asserted here so a provisioning regression cannot
    silently turn into a weakened check.
    """
    from synlynk import doctor, session_hooks

    synlynk._update_config({"workgroup_agents": ["claude"]})
    home = tmp_path / "home"
    claude_dir = home / ".claude"
    claude_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(doctor, "_CLAUDE_SETTINGS_PATH", claude_dir / "settings.json")
    monkeypatch.setattr(doctor, "_CLAUDE_PROJECTS_DIR", claude_dir / "projects")
    monkeypatch.setattr(
        session_hooks, "ERROR_LOG", home / ".synlynk" / "native_capture_errors.log"
    )

    assert doctor._hc_native_capture().status == "warn", (
        "fixture precondition: capture hooks must start unregistered"
    )
    rc = doctor.cmd_doctor(args=SimpleNamespace(fix="native_capture", yes=True))
    assert rc == 0, "synlynk doctor --fix native_capture failed in the fixture"
    assert doctor._hc_native_capture().status == "ok"
    assert doctor._hc_daemon_liveness().status == "warn"

    # graphify's directory goes on PATH first, so that installing the CLI entry
    # point last keeps it the *first* synlynk on PATH. On a developer machine
    # graphify often lives in the real `~/.local/bin`, which also holds their own
    # synlynk; putting it ahead of the fixture's bin would make doctor resolve
    # that one and legitimately report PATH shadowing.
    monkeypatch.setenv("PATH", f"{graphify_bin_dir}{os.pathsep}{os.environ['PATH']}")
    _install_cli_entrypoint(tmp_path, monkeypatch)

    cli = doctor._hc_cli_entrypoint_health()
    assert cli.status == "ok", cli.message
    graphify = doctor._hc_graphify_dependency()
    assert graphify.status == "ok", graphify.message


# ── init writes schema-valid config ────────────────────────────────────────


@pytest.mark.parametrize("brownfield", [False, True])
def test_fresh_init_passes_config_schema_check(tmp_path, monkeypatch, brownfield):
    _fresh_init(tmp_path, monkeypatch, brownfield=brownfield)

    from synlynk.doctor import _hc_config_schema

    result = _hc_config_schema()
    assert result.status == "ok", result.message


@pytest.mark.parametrize("brownfield", [False, True])
def test_fresh_init_passes_policy_schema_check(tmp_path, monkeypatch, brownfield):
    repo = _fresh_init(tmp_path, monkeypatch, brownfield=brownfield)

    from synlynk.doctor import _hc_policy_schema

    assert (repo / ".synlynk" / "policy.json").exists()
    result = _hc_policy_schema()
    assert result.status == "ok", result.message


def test_fresh_init_writes_billing_file_with_harness_billing(tmp_path, monkeypatch):
    repo = _fresh_init(tmp_path, monkeypatch)

    billing = json.loads((repo / ".synlynk" / "billing.json").read_text())
    assert billing["schema_version"] == 1
    assert isinstance(billing["harness_billing"], dict)
    assert billing["budget"]["limit_usd"] > 0


def test_fresh_init_workspace_json_omits_unset_optional_strings(tmp_path, monkeypatch):
    repo = _fresh_init(tmp_path, monkeypatch)

    workspace = json.loads((repo / ".synlynk" / "workspace.json").read_text())
    for key in ("org", "owner", "repo", "project_id", "identity_slug", "repo_id", "dr_sync_path"):
        assert workspace.get(key, "unset") is not None, f"{key} written as an explicit null"


def test_default_policy_does_not_declare_a_gh_write_route(tmp_path, monkeypatch):
    """A default policy must not imply durable-role GitHub App material is required.

    `readiness._policy_requires_gh_write` treats any `gh_write` key anywhere in
    policy.json as a declared GitHub-write route, which escalates the
    `identity_roles` check from a warning to a hard failure. A fresh init must
    not trip that.
    """
    from synlynk.readiness import _policy_requires_gh_write

    repo = _fresh_init(tmp_path, monkeypatch)

    assert _policy_requires_gh_write(str(repo)) is False


def test_capability_report_accepts_fresh_policy(tmp_path, monkeypatch, capsys):
    from synlynk.capability_report import cmd_capability_report

    _fresh_init(tmp_path, monkeypatch)
    capsys.readouterr()

    cmd_capability_report(as_json=True)

    assert json.loads(capsys.readouterr().out)["proposals"] == []


def test_plain_doctor_on_fresh_workspace_without_optional_tools(tmp_path, monkeypatch):
    from synlynk import doctor

    _fresh_init(tmp_path, monkeypatch)
    synlynk._update_config({"workgroup_agents": ["claude"]})
    monkeypatch.setattr(doctor, "_CLAUDE_SETTINGS_PATH", tmp_path / "missing-settings.json")
    monkeypatch.setattr("synlynk.tool_installer.is_tool_available", lambda name: False)
    checks = [
        (doctor._hc_native_capture, "native_capture"),
        (doctor._hc_graphify_dependency, "graphify"),
    ]
    for check_fn, fix_target in checks:
        check = check_fn()
        assert check.status == "warn"
        assert f"synlynk doctor --fix {fix_target}" in check.fix
    for check_fn in (doctor._hc_docgraph_freshness, doctor._hc_todo_drift, doctor._hc_sweep_health):
        assert check_fn().status in {"ok", "info"}

    monkeypatch.setattr(doctor, "HEALTH_CHECKS", [fn for fn, _ in checks])
    monkeypatch.setattr(synlynk, "_run_tc0", lambda *args: pytest.fail("unexpected harness probe"))
    assert doctor.cmd_doctor() == 0


@pytest.mark.parametrize("brownfield", [False, True])
def test_fresh_init_doctor_health_check_registry_exits_zero(
    tmp_path, monkeypatch, capsys, brownfield, graphify_prerequisite
):
    """init → `cmd_doctor(checks=HEALTH_CHECKS)` exits 0, greenfield and brownfield.

    The boundary this pins, precisely: `cmd_doctor` with an explicit `checks=`
    argument runs every registered health check and returns the integer exit code
    of that health-check-only branch — `return 1 if _print_health_check_report(...)
    else 0`. The separate plain doctor test exercises automatic selection of
    the fresh-workspace path.
    """
    _fresh_init(tmp_path, monkeypatch, brownfield=brownfield)
    _configure_host_prerequisites(tmp_path, monkeypatch, graphify_prerequisite)
    capsys.readouterr()

    from synlynk import doctor

    exit_code = doctor.cmd_doctor(checks=doctor.HEALTH_CHECKS)
    assert exit_code == 0, capsys.readouterr().out


@pytest.mark.parametrize("brownfield", [False, True])
def test_fresh_init_doctor_runs_the_whole_registry(
    tmp_path, monkeypatch, capsys, brownfield, graphify_prerequisite
):
    """The exit-0 run above must cover every registered check, host-scoped included."""
    _fresh_init(tmp_path, monkeypatch, brownfield=brownfield)
    _configure_host_prerequisites(tmp_path, monkeypatch, graphify_prerequisite)
    capsys.readouterr()

    from synlynk import doctor

    for check in _workspace_scoped_checks():
        assert check in doctor.HEALTH_CHECKS
    for name in (
        "_hc_native_capture",
        "_hc_daemon_liveness",
        "_hc_daemon_service",
        "_hc_cli_entrypoint_health",
        "_hc_graphify_dependency",
    ):
        assert getattr(doctor, name) in doctor.HEALTH_CHECKS, f"{name} left HEALTH_CHECKS"

    doctor.cmd_doctor(checks=doctor.HEALTH_CHECKS)
    out = capsys.readouterr().out
    assert "native_capture" in out
    assert "daemon_liveness" in out
    assert "cli_entrypoint_health" in out
    assert "graphify_dependency" in out
    assert "check(s) failed" not in out


# ── pruning does not change the read-side API ─────────────────────────────


def test_load_workspace_still_exposes_unset_fields_as_none(tmp_path, monkeypatch):
    """Omitting null keys on write must not change what readers see."""
    _fresh_init(tmp_path, monkeypatch)

    workspace = synlynk.load_workspace()
    for key in ("org", "owner", "repo", "project_id", "identity_slug", "repo_id", "dr_sync_path"):
        assert key in workspace
        assert workspace[key] is None


def test_workspace_write_keeps_set_optional_strings(tmp_path, monkeypatch):
    """Only unset (None) optional strings are dropped — real values survive."""
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk")
    synlynk._update_config({"identity_slug": "demo", "org": None})

    workspace = json.loads(open(".synlynk/workspace.json").read())
    assert workspace["identity_slug"] == "demo"
    assert "org" not in workspace


# ── expected-absent findings are informational only while fresh ───────────


EXPECTED_ABSENT_CHECK_NAMES = (
    "_hc_identity_slug",
    "_hc_identity_key",
    "_hc_identity_roles",
    "_hc_agent_profiles",
    "_hc_fleet_parity",
)


def test_expected_absent_findings_are_informational_on_a_fresh_workspace(tmp_path, monkeypatch):
    from synlynk import doctor

    _fresh_init(tmp_path, monkeypatch)

    for name in EXPECTED_ABSENT_CHECK_NAMES:
        result = getattr(doctor, name)()
        assert result.status in ("ok", "info"), f"{name}: {result.status} — {result.message}"


def test_expected_absent_findings_still_warn_on_an_established_workspace(tmp_path, monkeypatch):
    """The same findings must remain warnings once the workspace has history."""
    from synlynk import doctor

    repo = _fresh_init(tmp_path, monkeypatch)
    # Dispatch telemetry is the marker that this workspace is no longer fresh.
    (repo / ".synlynk" / "telemetry.json").write_text(json.dumps([{"cmd": "dispatch"}]))

    assert doctor._workspace_is_fresh() is False
    statuses = {name: getattr(doctor, name)().status for name in EXPECTED_ABSENT_CHECK_NAMES}
    assert "warn" in statuses.values(), statuses
    assert "info" not in statuses.values(), statuses


def test_informational_status_does_not_count_as_a_warning_or_failure(capsys):
    from synlynk.doctor import HealthCheck, _print_health_check_report

    def _info():
        return HealthCheck("expected_absent", "info", "not configured yet")

    assert _print_health_check_report([_info]) is False
    out = capsys.readouterr().out
    assert "expected_absent" in out
    assert "ℹ" in out, "informational findings need their own marker, not the unknown-status '?'"
    assert "?  expected_absent" not in out
    assert "advisory warning" not in out
    assert "check(s) failed" not in out
