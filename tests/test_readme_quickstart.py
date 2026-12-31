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
import re
import shlex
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
