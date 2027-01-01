"""The README's 60-second quickstart has to actually run.

The quickstart fence is treated as the single source of truth: every step is
parsed out of it and executed, in README order, exactly as written. Nothing
the reader needs is supplied by the test — if a command only works because
this file quietly adds an argument, the copyable recipe is wrong and these
tests fail.

The regressions this guards (GA task T21, gh:#6399):

* step 3 used ``--as-agent dev``, which fails with "No agent found matching
  'dev'" on a fresh workspace, because workspace agents are opt-in at init
  rather than created for you; and
* the executing dispatch is gated on GOVERNS linkage, so the recipe has to
  create the goal, roadmap placement and story itself and pass ``--story``.
"""
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

README = Path(__file__).parents[1] / "README.md"
QUICKSTART_HEADING = "## 60-second quickstart"

_FENCE_RE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.DOTALL)
_ASSIGNMENT_RE = re.compile(r"^(?P<var>[A-Z][A-Z0-9_]*)=(?P<value>.+)$", re.DOTALL)
_CAPTURE_RE = re.compile(r"^\$\((?P<pipeline>.+)\)$", re.DOTALL)
_VAR_RE = re.compile(r"\$\{(\w+)\}|\$(\w+)")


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


@dataclass(frozen=True)
class Step:
    """One executable line of the quickstart recipe.

    ``kind`` is ``assign`` (``VAR="literal"``), ``capture``
    (``VAR=$(synlynk ... | grep -o 'pattern')``) or ``run`` (a bare
    ``synlynk`` command). ``argv`` omits the leading ``synlynk``.
    """

    kind: str
    source: str
    var: str | None = None
    argv: tuple = field(default=())
    literal: str | None = None
    id_pattern: str | None = None


def _parse_capture(pipeline: str, source: str):
    """Split ``synlynk ... | grep -o 'pattern'`` into argv and that pattern."""
    tokens = shlex.split(pipeline)
    assert "|" in tokens, "quickstart capture is not a pipeline: " + source
    split_at = tokens.index("|")
    left, right = tokens[:split_at], tokens[split_at + 1:]
    assert left and left[0] == "synlynk", "capture does not run synlynk: " + source
    assert right[:2] == ["grep", "-o"] and len(right) == 3, (
        "quickstart capture must extract an id with `grep -o`: " + source
    )
    return tuple(left[1:]), right[2]


def quickstart_steps(text: str) -> list:
    """Parse the quickstart fence into executable steps, in README order."""
    steps = []
    for command in quickstart_commands(text):
        assignment = _ASSIGNMENT_RE.match(command)
        if assignment:
            var, value = assignment.group("var"), assignment.group("value").strip()
            capture = _CAPTURE_RE.match(value)
            if capture:
                argv, pattern = _parse_capture(capture.group("pipeline"), command)
                steps.append(
                    Step("capture", command, var=var, argv=argv, id_pattern=pattern)
                )
            else:
                literal = shlex.split(value)
                assert len(literal) == 1, "unsupported assignment: " + command
                steps.append(Step("assign", command, var=var, literal=literal[0]))
            continue
        argv = shlex.split(command)
        assert argv and argv[0] == "synlynk", "not a synlynk command: " + command
        steps.append(Step("run", command, argv=tuple(argv[1:])))
    return steps


def _expand(argv, bindings) -> list:
    """Substitute ``$VAR`` / ``${VAR}`` in *argv* from *bindings*."""

    def replace(match):
        name = match.group(1) or match.group(2)
        assert name in bindings, "quickstart uses $%s before setting it" % name
        return bindings[name]

    return [_VAR_RE.sub(replace, token) for token in argv]


def step_shape(steps) -> list:
    """A compact (kind, subject) view used to pin the recipe's structure."""
    return [(s.kind, s.var if s.var else s.argv[0]) for s in steps]


@pytest.fixture
def readme_text() -> str:
    return README.read_text(encoding="utf-8")


def test_quickstart_commands_are_extractable(readme_text):
    steps = quickstart_steps(readme_text)

    assert len(steps) >= 4
    assert any(s.kind == "run" and s.argv[0] == "init" for s in steps)
    assert any(s.kind == "run" and s.argv[0] == "dispatch" for s in steps)
    # The governed run step has to get its story id from somewhere in the
    # recipe itself, which means at least one captured id.
    assert any(s.kind == "capture" for s in steps)


def test_quickstart_commands_parse_under_the_real_cli(readme_text):
    from synlynk import cli

    bindings = {}
    for step in quickstart_steps(readme_text):
        if step.kind == "assign":
            bindings[step.var] = step.literal
            continue
        argv = _expand(step.argv, bindings)
        parser = cli.build_parser(argv[0] if argv else None)
        try:
            parser.parse_args(argv)
        except SystemExit as exc:  # argparse exits 2 on an unknown flag
            pytest.fail(
                "README quickstart command does not parse: %s (%s)"
                % (step.source, exc)
            )
        if step.kind == "capture":
            # A placeholder is enough for a parse check; the end-to-end test
            # below binds the real id the command actually prints.
            bindings[step.var] = "%s-placeholder" % step.var.lower()


def test_quickstart_does_not_require_an_opt_in_workspace_agent(readme_text):
    """Agents are opt-in at init, so the quickstart must not assume one."""
    for step in quickstart_steps(readme_text):
        assert "--as-agent" not in step.source, (
            "the 60-second quickstart must run on a freshly inited workspace, "
            "where no workspace agent exists yet: " + step.source
        )


def test_readme_introduces_each_capability(readme_text):
    """S10 discovery copy states what, when, and the first command."""
    from synlynk.taxonomy import format_capability_introductions

    start = readme_text.index("<!-- capabilities:start -->")
    end = readme_text.index("<!-- capabilities:end -->")
    section = readme_text[start:end]
    for line in format_capability_introductions(indent=""):
        assert line in section


def test_quickstart_dispatch_preview_runs_on_a_fresh_workspace(
    readme_text, project_dir, capsys
):
    """The preview step needs no governance and no agent — exactly as written."""
    from synlynk import agent_store, cli

    # Precondition: a freshly inited workspace has no agents registered.
    assert (project_dir / ".synlynk").is_dir()
    assert agent_store.list_agents() == []

    bindings = {}
    previews = 0
    for step in quickstart_steps(readme_text):
        if step.kind == "assign":
            bindings[step.var] = step.literal
            continue
        if step.kind != "run" or step.argv[0] != "dispatch":
            continue
        if "--dry-run" not in step.argv:
            continue
        argv = _expand(step.argv, bindings)
        exit_code = cli.main(argv)
        output = capsys.readouterr()
        combined = output.out + output.err
        assert exit_code == 0, (
            "README quickstart command failed: %s\n%s" % (step.source, combined)
        )
        assert "No agent found matching" not in combined
        assert "dry run" in combined.lower()
        previews += 1

    assert previews == 1, "quickstart no longer previews exactly one dispatch"


# ── Full quickstart walk-through ──────────────────────────────────────────
#
# Parsing and dry-run previews alone would still pass if `init --wizard`,
# `scan`, the governance steps, `jobs` or `status` were broken, so the whole
# quickstart is walked in README order against a throwaway git repo, with the
# harness itself replaced by a fake executable on PATH so no real backend is
# ever invoked.

_FAKE_HARNESS_NAMES = ("claude", "codex", "agy", "grok", "muse")

# Each invocation lands in its own file: first line the backend name, the rest
# its argv. One file per run keeps multi-line prompts unambiguous.
_FAKE_HARNESS_SCRIPT = """#!/bin/sh
record="$(mktemp "@DIR@/invocation.XXXXXXXX")"
{
  printf '%s\\n' "@NAME@"
  for argument in "$@"; do printf '%s\\n' "$argument"; done
} > "$record"
printf 'fake harness @NAME@ completed the task\\n'
exit 0
"""

# Harnesses are probed for availability before any task runs; those calls are
# not dispatches and must not be mistaken for one.
_PROBE_ARGV = ("--version", "--help")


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

    Returns the directory the fakes record their invocations in, so a test can
    tell which backend a dispatched job actually reached — never a real
    harness, and never the network.
    """
    bin_dir = tmp_path / "fake-harness-bin"
    bin_dir.mkdir()
    receipts_dir = tmp_path / "fake-harness-invocations"
    receipts_dir.mkdir()
    for name in _FAKE_HARNESS_NAMES:
        script = bin_dir / name
        script.write_text(
            _FAKE_HARNESS_SCRIPT.replace("@DIR@", str(receipts_dir)).replace(
                "@NAME@", name
            )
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
    return receipts_dir


def _read_invocations(receipts_dir):
    """Every recorded fake-backend invocation, as (backend, argv_text)."""
    invocations = []
    for record in sorted(receipts_dir.glob("invocation.*")):
        text = record.read_text(errors="replace")
        backend, _, argv_text = text.partition("\n")
        invocations.append((backend.strip(), argv_text.strip("\n")))
    return invocations


def _wait_for_dispatched_invocation(receipts_dir, timeout=60.0):
    """The first non-probe invocation recorded within *timeout*, else None.

    The job is spawned detached, so the dispatch does not reach the backend
    instantly, and a run of availability probes is recorded ahead of it.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for backend, argv_text in _read_invocations(receipts_dir):
            if argv_text not in _PROBE_ARGV:
                return backend, argv_text
        time.sleep(0.25)
    return None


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


def _walk_quickstart(steps, capsys):
    """Execute *steps* as written; return (bindings, outputs-by-command)."""
    bindings, outputs = {}, {}
    for step in steps:
        if step.kind == "assign":
            bindings[step.var] = step.literal
            continue
        argv = _expand(step.argv, bindings)
        exit_code, output = _run_step(argv, capsys)
        assert exit_code == 0, "README step failed: %s\n%s" % (step.source, output)
        assert "Traceback (most recent call last)" not in output, (
            "README step raised: %s\n%s" % (step.source, output)
        )
        assert "No agent found matching" not in output, (
            "README step needs an opt-in agent: %s\n%s" % (step.source, output)
        )
        if step.kind == "capture":
            match = re.search(step.id_pattern, output)
            assert match, "no id matching %r in output of: %s\n%s" % (
                step.id_pattern,
                step.source,
                output,
            )
            bindings[step.var] = match.group(0)
        outputs.setdefault(" ".join(argv[:2]), []).append(output)
    return bindings, outputs


def test_quickstart_runs_end_to_end_on_a_fresh_repo(
    readme_text, fresh_repo, fake_harness_backend, monkeypatch, capsys
):
    """Every documented quickstart command runs, in README order, as written."""
    import synlynk

    steps = quickstart_steps(readme_text)
    assert step_shape(steps) == [
        ("run", "init"),
        ("run", "scan"),
        ("assign", "TASK"),
        ("run", "dispatch"),
        ("capture", "GOAL_ID"),
        ("run", "roadmap"),
        ("run", "roadmap"),
        ("capture", "STORY_ID"),
        ("run", "goal"),
        ("run", "dispatch"),
        ("run", "jobs"),
        ("run", "status"),
    ], "quickstart steps changed; update this walk-through: %r" % (step_shape(steps),)

    _stub_wizard_screens(monkeypatch)
    jobs_before = {job["id"] for job in synlynk._load_jobs()}

    bindings, outputs = _walk_quickstart(steps, capsys)
    story_id = bindings["STORY_ID"]

    # Step 1: the wizard wrote a real workspace into the fresh repo.
    assert (fresh_repo / ".synlynk" / "workspace.json").is_file()

    # Step 3: the preview announced itself as a preview.
    preview_output = outputs["dispatch auto"][0]
    assert "dry run" in preview_output.lower()

    # Step 5: the real dispatch created exactly one new job, linked to the
    # story the recipe itself created.
    new_jobs = [j for j in synlynk._load_jobs() if j["id"] not in jobs_before]
    assert len(new_jobs) == 1, "expected one dispatched job, got %r" % (new_jobs,)
    job = new_jobs[0]
    job_id = job["id"]
    assert job["agent"] in _FAKE_HARNESS_NAMES
    assert job["story_id"] == story_id
    assert job.get("worktree_path"), "the dispatch created no worktree"

    # ...and the job actually reached its execution backend. A job record and
    # a worktree can both exist while the harness is never invoked, so require
    # a real invocation, from the backend this job was routed to, carrying
    # this dispatch's own identity rather than some earlier availability probe.
    dispatched = _wait_for_dispatched_invocation(fake_harness_backend)
    assert dispatched is not None, (
        "the dispatch never reached a fake execution backend; only probes were "
        "recorded: %r" % (_read_invocations(fake_harness_backend),)
    )
    backend, argv_text = dispatched
    assert backend == job["agent"], (
        "job %s was routed to %r but %r ran" % (job_id, job["agent"], backend)
    )
    assert job_id in argv_text, (
        "the backend invocation does not correspond to dispatch %s" % job_id
    )
    assert story_id in argv_text, (
        "the backend invocation does not carry story %s" % story_id
    )

    # Steps 6 and 7: the follow-up commands can see that job.
    assert job_id in outputs["jobs"][0], (
        "synlynk jobs does not show the dispatched job %s:\n%s"
        % (job_id, outputs["jobs"][0])
    )
    assert outputs["status"][0].strip(), "synlynk status printed nothing"


def test_quickstart_run_step_needs_the_documented_story_linkage(
    readme_text, fresh_repo, fake_harness_backend, monkeypatch, capsys
):
    """Drop the recipe's ``--story`` argument and the run step is refused.

    Pins why the quickstart spends steps on a goal, a roadmap placement and a
    story: a dispatch that executes (rather than previews) is rejected unless
    the task is linked to a GOVERNS story. If this ever stops being true, the
    recipe is carrying setup the reader does not need.
    """
    import synlynk

    _stub_wizard_screens(monkeypatch)
    for argv in (["init", "--wizard"], ["scan"]):
        exit_code, output = _run_step(argv, capsys)
        assert exit_code == 0, "setup step failed: synlynk %s\n%s" % (
            " ".join(argv),
            output,
        )

    run_steps = [
        s
        for s in quickstart_steps(readme_text)
        if s.kind == "run" and s.argv[0] == "dispatch" and "--dry-run" not in s.argv
    ]
    assert len(run_steps) == 1, "quickstart no longer has a single run step"
    argv = list(run_steps[0].argv)
    assert "--story" in argv, (
        "the quickstart's run step must pass --story in the copyable recipe: %s"
        % (run_steps[0].source,)
    )
    story_flag = argv.index("--story")
    del argv[story_flag:story_flag + 2]

    # Whatever is left must not depend on an id the recipe never bound.
    argv = _expand(argv, {"TASK": "Add a health-check command and tests"})

    jobs_before = {job["id"] for job in synlynk._load_jobs()}
    exit_code, output = _run_step(argv, capsys)

    assert exit_code != 0
    assert "not linked to a GOVERNS story" in output
    assert [j for j in synlynk._load_jobs() if j["id"] not in jobs_before] == []
