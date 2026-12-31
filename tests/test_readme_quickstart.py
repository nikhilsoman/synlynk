"""The README's 60-second quickstart has to actually run.

Every shell command inside the quickstart fence is extracted and exercised:
each one must parse under the real CLI parser, and every dispatch step must
succeed in its dry-run form on a workspace that has just been initialised —
no agents registered, no network, no job or worktree created.

The regression this guards (GA task T21, gh:#6399): step 3 used
``--as-agent dev``, which fails with "No agent found matching 'dev'" on a
fresh workspace because workspace agents are opt-in at init rather than
created for you.
"""
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

import pytest

README = Path(__file__).parents[1] / "README.md"
QUICKSTART_HEADING = "## 60-second quickstart"

_FENCE_RE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.DOTALL)


def quickstart_section(text: str) -> str:
    """Return the quickstart section body, up to the next level-2 heading."""
    start = text.index(QUICKSTART_HEADING) + len(QUICKSTART_HEADING)
    rest = text[start:]
    next_heading = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: next_heading.start()] if next_heading else rest


def quickstart_commands(text: str) -> list:
    """Extract every shell command from the quickstart's fenced blocks.

    Comment-only lines are dropped and backslash continuations are folded
    back into a single command string.
    """
    commands = []
    for block in _FENCE_RE.findall(quickstart_section(text)):
        pending = ""
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.endswith("\\"):
                pending += line[:-1].strip() + " "
                continue
            commands.append((pending + line).strip())
            pending = ""
        if pending:
            commands.append(pending.strip())
    return commands


def dry_run_form(command: str) -> list:
    """Argv for the safe form of a quickstart command.

    Dispatch steps are only ever executed as previews, so a dispatch command
    written without ``--dry-run`` is exercised with the flag appended.
    """
    argv = shlex.split(command)
    assert argv and argv[0] == "synlynk", "not a synlynk command: " + command
    argv = argv[1:]
    if argv and argv[0] == "dispatch" and "--dry-run" not in argv:
        argv.append("--dry-run")
    return argv


@pytest.fixture
def readme_text() -> str:
    return README.read_text(encoding="utf-8")


def test_quickstart_commands_are_extractable(readme_text):
    commands = quickstart_commands(readme_text)

    assert len(commands) >= 4
    assert all(c.startswith("synlynk ") for c in commands)
    assert any(c.startswith("synlynk init") for c in commands)
    assert any(c.startswith("synlynk dispatch") for c in commands)


def test_quickstart_commands_parse_under_the_real_cli(readme_text):
    from synlynk import cli

    for command in quickstart_commands(readme_text):
        argv = dry_run_form(command)
        parser = cli.build_parser(argv[0] if argv else None)
        try:
            parser.parse_args(argv)
        except SystemExit as exc:  # argparse exits 2 on an unknown flag
            pytest.fail(
                "README quickstart command does not parse: %s (%s)" % (command, exc)
            )


def test_quickstart_does_not_require_an_opt_in_workspace_agent(readme_text):
    """Agents are opt-in at init, so the quickstart must not assume one."""
    for command in quickstart_commands(readme_text):
        assert "--as-agent" not in command, (
            "the 60-second quickstart must run on a freshly inited workspace, "
            "where no workspace agent exists yet: " + command
        )


def test_quickstart_dispatch_previews_run_on_a_fresh_workspace(
    readme_text, project_dir, capsys
):
    from synlynk import agent_store, cli

    # Precondition: a freshly inited workspace has no agents registered.
    assert (project_dir / ".synlynk").is_dir()
    assert agent_store.list_agents() == []

    dispatches = [
        c for c in quickstart_commands(readme_text) if c.startswith("synlynk dispatch")
    ]
    assert dispatches, "quickstart no longer previews a dispatch"

    for command in dispatches:
        argv = dry_run_form(command)
        exit_code = cli.main(argv)
        output = capsys.readouterr()
        combined = output.out + output.err
        assert exit_code == 0, (
            "README quickstart command failed: synlynk %s\n%s"
            % (" ".join(argv), combined)
        )
        assert "No agent found matching" not in combined
        assert "dry run" in combined.lower()


# ── Full quickstart walk-through ──────────────────────────────────────────
#
# Parsing and dry-run previews alone would still pass if `init --wizard`,
# `scan`, `jobs` or `status` were broken, so the whole quickstart is walked
# in README order against a throwaway git repo, with the harness itself
# replaced by a fake executable on PATH so no real backend is ever invoked.

_FAKE_HARNESS_NAMES = ("claude", "codex", "agy", "grok", "muse")


@pytest.fixture
def fresh_repo(tmp_path, monkeypatch):
    """A clean, committed git repo standing in for a user's own project."""
    repo = tmp_path / "quickstart-repo"
    repo.mkdir()
    (repo / "app.py").write_text("def main():\n    return 'hello'\n")
    (repo / "README.md").write_text("# quickstart repo\n")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig-none")}
    for argv in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.email", "quickstart@example.invalid"],
        ["git", "config", "user.name", "Quickstart"],
        ["git", "config", "commit.gpgsign", "false"],
        ["git", "add", "-A"],
        ["git", "commit", "-m", "initial commit"],
    ):
        subprocess.run(argv, cwd=repo, env=env, capture_output=True, check=True)
    monkeypatch.chdir(repo)
    return repo


@pytest.fixture
def fake_harness_backend(tmp_path, monkeypatch):
    """Put a fake execution backend ahead of every real harness on PATH.

    Each invocation appends its argv to a receipts file, so the test can tell
    which backend a dispatched job reached — never a real harness, and never
    the network.
    """
    bin_dir = tmp_path / "fake-harness-bin"
    bin_dir.mkdir()
    receipts = tmp_path / "fake-harness-invocations.log"
    for name in _FAKE_HARNESS_NAMES:
        script = bin_dir / name
        script.write_text(
            "#!/bin/sh\n"
            'printf "%s %s\\n" "' + name + '" "$*" >> "' + str(receipts) + '"\n'
            'printf "fake harness %s completed the task\\n" "' + name + '"\n'
            "exit 0\n"
        )
        script.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    # Satisfy the auth-state preflight inside this test's isolated HOME, so the
    # dispatch exercises routing and execution rather than failing on an
    # unauthenticated real harness.
    home = Path(os.environ["HOME"])
    agy_state = home / ".gemini" / "antigravity-cli" / "jetski_state.pbtxt"
    agy_state.parent.mkdir(parents=True, exist_ok=True)
    agy_state.write_text("fake-auth-state\n")
    return receipts


def _wait_for_backend_invocation(receipts, timeout=20.0):
    """First fake-backend invocation recorded within *timeout*, else None.

    The job is spawned detached, so the receipt is not instantaneous; a run
    that never records one is not a failure here (the job record is the
    assertion), but anything recorded must be the fake backend.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if receipts.exists():
            lines = [l for l in receipts.read_text().splitlines() if l.strip()]
            if lines:
                return lines[0]
        time.sleep(0.25)
    return None


def _task_of(command: str) -> str:
    """The ``--task`` value of a quickstart dispatch command."""
    argv = shlex.split(command)
    return argv[argv.index("--task") + 1]


def _run_step(argv, capsys):
    """Run one quickstart command through the real CLI; return (code, output)."""
    from synlynk import cli

    try:
        exit_code = cli.main(list(argv))
    except SystemExit as exc:  # a handler that exits instead of returning
        exit_code = exc.code if isinstance(exc.code, int) else 0
    captured = capsys.readouterr()
    return exit_code or 0, captured.out + captured.err


def _stub_wizard_screens(monkeypatch):
    """Answer the wizard's interactive screens without a TTY.

    Only the keypress-driven screens are replaced; the wizard's own scan,
    validation and commit-on-complete path all still run for real.
    """
    import synlynk

    answers = {
        "_wiz_screen_landing": lambda *a, **k: None,
        "_wiz_screen_harness": lambda scan: "claude",
        "_wiz_screen_topology": lambda scan: "single",
        "_wiz_screen_skills": lambda scan: None,
        "_wiz_screen_agents": lambda scan: None,
        "_wiz_screen_roles": lambda scan: {},
        # Returning True accepts the cheat sheet without auto-launching a job,
        # so the quickstart's own dispatch step stays the first one.
        "_wiz_screen_launch": lambda workspace, scan, auto_launch=True: True,
    }
    for name, answer in answers.items():
        monkeypatch.setattr(synlynk, name, answer, raising=False)


def _govern_the_quickstart_task(task, capsys):
    """Create the goal-linked, roadmap-placed story a real dispatch requires.

    A dry-run preview needs nothing, but an executing dispatch is gated on
    GOVERNS linkage, which is why the README's run step tells the reader to
    link the task to a story first. This walks that documented preparation
    with the real CLI and returns the story id.
    """
    def run(argv, id_pattern=None):
        exit_code, output = _run_step(argv, capsys)
        assert exit_code == 0, "quickstart preparation failed: synlynk %s\n%s" % (
            " ".join(argv),
            output,
        )
        if id_pattern is None:
            return None
        match = re.search(id_pattern, output)
        assert match, "no id in output of synlynk %s:\n%s" % (" ".join(argv), output)
        return match.group(0)

    goal_id = run(
        ["goal", "create", "--outcome", task, "--criterion", "the command runs"],
        r"goal-[0-9a-f]+",
    )
    run(["roadmap", "add", "--version", "v0.1.0", "--title", "Quickstart arc"])
    run(
        ["roadmap", "add", "--version", "v0.1.0",
         "--phase-title", "Quickstart phase", "--goal-id", goal_id]
    )
    story_id = run(["story", "create", "--title", task], r"story-[0-9a-f]+")
    run(["goal", "link", story_id, "--goal", goal_id])
    return story_id


def test_quickstart_runs_end_to_end_on_a_fresh_repo(
    readme_text, fresh_repo, fake_harness_backend, monkeypatch, capsys
):
    """Every documented quickstart command runs, in README order, for real."""
    import synlynk

    commands = quickstart_commands(readme_text)
    assert [c.split()[1] for c in commands] == [
        "init",
        "scan",
        "dispatch",
        "dispatch",
        "jobs",
        "status",
    ], "quickstart steps changed; update this walk-through: %r" % (commands,)

    _stub_wizard_screens(monkeypatch)
    jobs_before = {job["id"] for job in synlynk._load_jobs()}
    outputs = {}
    story_id = None

    for command in commands:
        argv = shlex.split(command)[1:]
        if argv[0] == "dispatch" and "--dry-run" not in argv:
            # The run step executes for real, so it needs the GOVERNS linkage
            # the README points the reader at; the preview above needs none.
            story_id = _govern_the_quickstart_task(_task_of(command), capsys)
            argv += ["--story", story_id]
        exit_code, output = _run_step(argv, capsys)
        assert exit_code == 0, "README step failed: %s\n%s" % (command, output)
        assert "Traceback (most recent call last)" not in output, (
            "README step raised: %s\n%s" % (command, output)
        )
        assert "No agent found matching" not in output, (
            "README step needs an opt-in agent: %s\n%s" % (command, output)
        )
        outputs.setdefault(" ".join(argv[:2]), []).append(output)

    # Step 1: the wizard wrote a real workspace into the fresh repo.
    assert (fresh_repo / ".synlynk" / "workspace.json").is_file()

    # Step 3: the preview announced itself as a preview and created no job.
    preview_output = outputs["dispatch auto"][0]
    assert "dry run" in preview_output.lower()

    # Step 4: the real dispatch created exactly one new job, and it reached
    # the fake execution backend rather than any real harness.
    new_jobs = [j for j in synlynk._load_jobs() if j["id"] not in jobs_before]
    assert len(new_jobs) == 1, "expected one dispatched job, got %r" % (new_jobs,)
    job_id = new_jobs[0]["id"]
    assert new_jobs[0]["agent"] in _FAKE_HARNESS_NAMES

    assert new_jobs[0]["story_id"] == story_id
    assert new_jobs[0].get("worktree_path"), "the dispatch created no worktree"
    invoked = _wait_for_backend_invocation(fake_harness_backend)
    assert invoked is None or invoked.split()[0] in _FAKE_HARNESS_NAMES, (
        "the dispatch reached something other than the fake backend: %r" % (invoked,)
    )

    # Steps 5 and 6: the follow-up commands can see that job.
    assert job_id in outputs["jobs"][0], (
        "synlynk jobs does not show the dispatched job %s:\n%s"
        % (job_id, outputs["jobs"][0])
    )
    assert outputs["status"][0].strip(), "synlynk status printed nothing"


def test_quickstart_run_step_needs_the_documented_story_linkage(
    readme_text, fresh_repo, fake_harness_backend, monkeypatch, capsys
):
    """Without linkage the run step is refused — which is why the README says so.

    Pins the behaviour the walk-through above works around: a dispatch that
    executes (rather than previews) is rejected on a workspace whose task is
    not linked to a GOVERNS story, so the README must keep pointing the
    reader at that step.
    """
    import synlynk

    _stub_wizard_screens(monkeypatch)
    for argv in (["init", "--wizard"], ["scan"]):
        exit_code, output = _run_step(argv, capsys)
        assert exit_code == 0, "setup step failed: synlynk %s\n%s" % (
            " ".join(argv),
            output,
        )

    run_step = [
        c
        for c in quickstart_commands(readme_text)
        if c.startswith("synlynk dispatch") and "--dry-run" not in c
    ]
    assert len(run_step) == 1, "quickstart no longer has a single run step"

    jobs_before = {job["id"] for job in synlynk._load_jobs()}
    exit_code, output = _run_step(shlex.split(run_step[0])[1:], capsys)

    assert exit_code != 0
    assert "not linked to a GOVERNS story" in output
    assert [j for j in synlynk._load_jobs() if j["id"] not in jobs_before] == []
