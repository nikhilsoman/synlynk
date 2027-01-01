"""Error-message hygiene: real-fault report banner, command suggestions, tier-0 help."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import synlynk.cli as cli_mod
from synlynk.taxonomy import COMMAND_TAXONOMY


def _tier0_parser(root, command):
    action = next(
        item for item in root._actions if isinstance(item, argparse._SubParsersAction)
    )
    parser = None
    for part in command.split():
        if not isinstance(action, argparse._SubParsersAction):
            return None
        parser = action.choices.get(part)
        if parser is None:
            return None
        action = next(
            (
                item
                for item in parser._actions
                if isinstance(item, argparse._SubParsersAction)
            ),
            None,
        )
    return parser


def test_mistyped_command_suggests_instead_of_dumping_choices():
    result = subprocess.run(
        [sys.executable, "-m", "synlynk", "statuz"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "did you mean 'status'?" in result.stderr
    assert "choose from" not in result.stderr
    assert "invalid choice: 'statuz'" in result.stderr
    assert "quickstart" not in result.stderr
    assert "report --last" not in result.stderr


def test_quoted_typo_does_not_dump_the_command_list():
    for token in ("stat'uz", 'stat"uz'):
        result = subprocess.run(
            [sys.executable, "-m", "synlynk", token],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 2
        assert "choose from" not in result.stderr
        assert token in result.stderr
        assert "report --last" not in result.stderr


def test_cost_session_empty_state_omits_report_hint(tmp_path):
    env = os.environ.copy()
    env["HOME"] = str(tmp_path)
    env["USERPROFILE"] = str(tmp_path)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["SYNLYNK_STATE_DB_PATH"] = str(tmp_path / "state.db")
    env.pop("SYNLYNK_ALLOW_CWD_FALLBACK", None)
    env.pop("SYNLYNK_ALLOW_SHARED_STATE_DB", None)
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, env=env, check=True)
    result = subprocess.run(
        [sys.executable, "-m", "synlynk", "cost", "session"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        env=env,
    )

    assert "no captured session" in result.stdout, result.stderr
    assert "report --last" not in result.stderr
    assert "report --last" not in result.stdout


def test_report_banner_appears_only_on_a_real_fault(monkeypatch, capsys):
    monkeypatch.setattr(cli_mod, "_dispatch_command", lambda _argv: 1)

    assert cli_mod.run_with_recorder(["doctor"]) == 1
    assert "synlynk report --last" in capsys.readouterr().err


def test_quickstart_and_tier0_commands_have_one_line_descriptions():
    parser = cli_mod.build_parser()
    tier0 = [entry["command"] for entry in COMMAND_TAXONOMY if entry["maturity_tier"] == 0]
    assert "quickstart" in tier0

    for command in tier0:
        sub = _tier0_parser(parser, command)
        assert sub is not None, command
        description = sub.description or ""
        assert description.strip(), command
        assert "\n" not in description, command
