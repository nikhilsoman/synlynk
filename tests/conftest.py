import os
import json
import sys
import subprocess
import shutil
import tempfile
import atexit
import pytest

os.environ.setdefault("SYNLYNK_REGISTRY_PATH", f"/tmp/synlynk-test-reg-{os.getpid()}.json")
os.environ["SYNLYNK_ALLOW_TEMP_WORKSPACE"] = "1"


@pytest.fixture(autouse=True)
def isolate_instruction_receipt_environment(monkeypatch):
    """Keep dispatched-job receipt state from affecting unrelated tests."""
    for key in (
        "SYNLYNK_EXPECTED_INSTRUCTION_VERSION",
        "SYNLYNK_JOB_LOG",
        "SYNLYNK_INSTRUCTION_RECEIPT_FILE",
        "SYNLYNK_INSTRUCTION_RECEIPT_WAIVER",
    ):
        monkeypatch.delenv(key, raising=False)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

_collection_home = tempfile.mkdtemp(prefix="synlynk-test-home-")
atexit.register(shutil.rmtree, _collection_home, ignore_errors=True)
os.environ["HOME"] = _collection_home
os.environ["USERPROFILE"] = _collection_home

@pytest.fixture(autouse=True)
def isolate_user_home(tmp_path_factory, monkeypatch):
    """Give every test a fresh home before other autouse fixtures run."""
    home = tmp_path_factory.mktemp("home") / "isolated-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    yield

@pytest.fixture(autouse=True)
def _reset_routing_fallback():
    """Drop a routing decision left behind by an earlier test."""
    from synlynk import dispatch

    dispatch._pending_routing_fallback = None
    yield
    dispatch._pending_routing_fallback = None


@pytest.fixture(autouse=True)
def allow_cwd_fallback_in_tests(monkeypatch):
    """Default tests to the explicit CWD-fallback override for gh:#1831's
    hardened _project_root().

    Full-suite audit (2026-10-09) found hundreds of pre-existing
    `monkeypatch.chdir(tmp_path)` call sites across 29+ test files (not just
    a couple of legacy files) that chdir into a bare, non-git tmp_path and
    rely on the old silent-getcwd()-fallback behavior. Rewriting every call
    site to git-init its tmp_path is out of scope for this hardening task.

    This default does NOT mask the hardening itself: the dedicated negative
    tests in tests/test_project_root_hardening.py mock subprocess directly
    and explicitly delenv/setenv this var themselves, so they exercise the
    strict-raise path regardless of this fixture's default.
    """
    monkeypatch.setenv("SYNLYNK_ALLOW_CWD_FALLBACK", "1")


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Redirect DB_PATH to a per-test temp file and mark docs as isolated."""
    import synlynk

    monkeypatch.setattr(synlynk, "DB_PATH", str(tmp_path / "state.db"))
    monkeypatch.setenv("SYNLYNK_TEST_ISOLATED_DB", "1")
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(tmp_path / "registry.json"))


@pytest.fixture(autouse=True)
def isolate_local_http_token(tmp_path, monkeypatch):
    """Keep daemon/Vizor HTTP tokens out of the real home directory."""
    import synlynk.local_http_auth as http_auth

    token_path = str(tmp_path / ".synlynk-http" / "daemon.token")
    monkeypatch.setattr(http_auth, "http_token_path", lambda: token_path)


@pytest.fixture
def git_worktree_repo(project_dir):
    """Create a real git repo for worktree-isolation tests."""
    subprocess.run(["git", "init"], cwd=project_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "codex@example.com"], cwd=project_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Codex"], cwd=project_dir, capture_output=True, check=True)
    subprocess.run(["git", "add", "."], cwd=project_dir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=project_dir, capture_output=True, check=True)
    return project_dir


@pytest.fixture(autouse=True)
def stub_staleness_check_thread(monkeypatch):
    """Prevent cli.py's real background staleness-probe thread from firing in tests.

    Without this, any test that invokes cli.py's main() spawns a real thread that
    calls subprocess.run() against real agent CLIs, racing unrelated tests' own
    subprocess mocks and causing nondeterministic collisions/failures.
    """
    import synlynk.capability_watch as capability_watch_mod

    monkeypatch.setattr(capability_watch_mod, "spawn_staleness_check_thread", lambda *a, **k: None)


@pytest.fixture
def no_stub_graphify_extract():
    """Marker fixture to disable stub_graphify_extract for a test."""
    pass


@pytest.fixture(autouse=True)
def stub_graphify_extract(monkeypatch, request):
    """Prevent slow graphify extract subprocesses from spawning across tests.

    Tests that specifically exercise _run_graphify_extract or need to test the
    extract-on-missing-graph path with a mock subprocess can opt out by requesting
    the no_stub_graphify_extract fixture.
    """
    if "no_stub_graphify_extract" in request.fixturenames:
        return
    import synlynk.scan as scan_mod

    monkeypatch.setattr(scan_mod, "_run_graphify_extract", lambda repo_root: True)


@pytest.fixture(autouse=True)
def stub_dispatch_worktree(monkeypatch, request):
    """Avoid real git worktree creation unless a test asks for it explicitly."""
    if "git_worktree_repo" in request.fixturenames:
        return
    import synlynk.dispatch as dispatch_mod
    import synlynk

    monkeypatch.setattr(
        dispatch_mod,
        "_create_job_worktree",
        lambda job_id, agent, base=None: {
            "path": os.path.abspath(os.path.join("worktrees", job_id)),
            "branch": f"dispatch/{agent}/{job_id}",
            "base_branch": None,
            "base_sha": None,
        },
    )
    # The CLI fast path intentionally leaves legacy package exports unloaded.
    # Dispatch resolves this helper from its owning module when it is absent.
    monkeypatch.setattr(
        synlynk, "_inspect_worktree_git_state", lambda *args, **kwargs: None,
        raising=False,
    )
    monkeypatch.setattr(dispatch_mod, "_worktree_files_touched", lambda worktree_path, base_sha=None: [])

    import synlynk.dispatch_circuit_breaker as dcb_mod

    real_cb = dcb_mod.check_dispatch_worktree_circuit_breaker

    def _isolated_cb(repo_root, min_free_gb=20.0, max_worktrees=150, **kwargs):
        if kwargs.get("free_gb_override") is None:
            kwargs["free_gb_override"] = max(min_free_gb + 1.0, 100.0)
        if kwargs.get("worktree_count_override") is None:
            kwargs["worktree_count_override"] = 0
        return real_cb(repo_root, min_free_gb=min_free_gb, max_worktrees=max_worktrees, **kwargs)

    monkeypatch.setattr(dcb_mod, "check_dispatch_worktree_circuit_breaker", _isolated_cb)


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    """Creates a minimal synlynk project structure and chdirs into it."""
    (tmp_path / "project-docs").mkdir(exist_ok=True)
    (tmp_path / "project-docs" / "devlogs").mkdir()
    (tmp_path / ".synlynk").mkdir()
    shutil.copyfile(
        os.path.join(os.path.dirname(__file__), "..", ".gitignore"),
        tmp_path / ".gitignore",
    )

    (tmp_path / "project-docs" / "todo.md").write_text(
        "# Project Todo List\n## Active Tasks\n"
        "- [ ] Task one <!-- id: 1 -->\n"
        "- [ ] Task two <!-- id: 2 -->\n"
    )
    (tmp_path / "project-docs" / "memory.md").write_text("# synlynk Memory\n\n## Decisions\n- Decision A\n")
    (tmp_path / "project-docs" / "roadmap.md").write_text(
        "# synlynk Roadmap\n\n"
        "| Priority | Feature | Description | Status | Target Release | Owner |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| P0 | Feature A | Desc A | In Progress | v1.2.1 | [Unassigned] |\n"
        "| P1 | Feature B | Desc B | Planned | v1.3.0 | [Unassigned] |\n"
    )
    (tmp_path / "project-docs" / "costs.md").write_text(
        "# Project Costs Tracking\n"
        "## Session Summary\n"
        "| Date | User | Requests | Tokens (In/Out) | Estimated Cost (USD) | Summary |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| 2026-05-17 10:00 | nikhilsoman | 1 | 1000/500 | $0.50 | session 1 |\n"
        "| 2026-05-17 11:00 | nikhilsoman | 1 | 800/400 | $0.74 | session 2 |\n"
    )
    config = {
        "schema_version": 1,
        "budget": {"limit_usd": 10.0, "limit_requests": 100},
        "watch_interval_seconds": 30,
        "org": None, "team": None, "sync_endpoint": None,
        "exec_timeout_minutes": 30
    }
    (tmp_path / ".synlynk" / "config.json").write_text(json.dumps(config))
    (tmp_path / "project-docs" / ".synlynk_config.json").write_text(
        json.dumps({"mode": "single", "version": "1.1.0"})
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNLYNK_TEST_PROJECT_DIR", "1")
    return tmp_path


@pytest.fixture
def daemon_workspace_root(request, monkeypatch):
    """Give daemon tests using project_dir the same explicit root as launchers."""
    if "project_dir" in request.fixturenames:
        project_dir = request.getfixturevalue("project_dir")
        monkeypatch.setenv("SYNLYNK_DAEMON_WORKSPACE_ROOT", str(project_dir))


@pytest.fixture(autouse=True)
def isolate_review_gh_runner(monkeypatch):
    """Review preflight must not contact GitHub during unrelated tests."""
    import subprocess
    from synlynk import review_fallback

    def unavailable(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(review_fallback, "_gh_runner", unavailable)


@pytest.fixture(autouse=True)
def isolate_wip_gh_runner(monkeypatch):
    """Dispatch WIP checks must not contact GitHub during unrelated tests."""
    import subprocess
    from synlynk import wip_limit

    def unavailable(args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(wip_limit, "_gh_runner", unavailable)


@pytest.fixture(autouse=True)
def isolate_stale_pr_gh_runner(monkeypatch):
    """Keep stale sweeps offline unless a test supplies its own GitHub runner."""
    from synlynk import pr_staleness

    def unavailable(args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(pr_staleness, "_gh_runner", unavailable)


@pytest.fixture(autouse=True)
def stub_webbrowser_open(monkeypatch):
    """Prevent tests from launching browser windows on developer or CI machines.

    Tests that intentionally exercise browser opening must explicitly monkeypatch
    or spy on webbrowser.open.
    """
    import webbrowser

    def _fail_on_open(url, *args, **kwargs):
        pytest.fail(
            f"webbrowser.open({url!r}) was called during test execution without being mocked. "
            "Please monkeypatch webbrowser.open in your test."
        )

    monkeypatch.setattr(webbrowser, "open", _fail_on_open)
