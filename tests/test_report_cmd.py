from pathlib import Path

import pytest

from synlynk import report_cmd as rc


def _body():
    return "## What happened\nboom\n\nfingerprint: abc123abc123\n"


def test_no_y_means_nothing_filed(monkeypatch):
    calls = []
    monkeypatch.setattr(
        rc, "_gh_issue_create", lambda *args, **kwargs: calls.append(args) or "url"
    )
    assert (
        rc.confirm_and_file(_body(), "t", answer=lambda _: "n", interactive=True)
        is None
    )
    assert calls == []


def test_non_interactive_never_files(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        rc, "_gh_issue_create", lambda *args, **kwargs: calls.append(args) or "url"
    )
    out = rc.confirm_and_file(
        _body(), "t", answer=lambda _: "y", interactive=False, local_dir=tmp_path
    )
    assert calls == [] and out.endswith(".md")


def test_non_interactive_bare_directory_saves_report_to_temp(monkeypatch, tmp_path):
    """Guard against recreating the #5299 bare-directory initialization bug."""
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rc.tempfile, "gettempdir", lambda: str(temp_dir))

    out = rc.confirm_and_file(_body(), "t", interactive=False)

    assert not (tmp_path / ".synlynk").exists()
    assert out is not None and out.startswith(str(temp_dir))
    assert (temp_dir / Path(out).name).read_text() == _body()


def test_non_interactive_existing_local_directory_saves_report_there(monkeypatch, tmp_path):
    local_dir = tmp_path / ".synlynk"
    local_dir.mkdir()
    monkeypatch.chdir(tmp_path)

    out = rc.confirm_and_file(_body(), "t", interactive=False)

    assert out is not None and Path(out).resolve().parent == local_dir
    assert Path(out).read_text() == _body()


def test_gh_failure_bare_directory_saves_report_to_temp(monkeypatch, tmp_path):
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rc.tempfile, "gettempdir", lambda: str(temp_dir))
    monkeypatch.setattr(
        rc,
        "_gh_issue_create",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("gh")),
    )

    out = rc.confirm_and_file(_body(), "t", answer=lambda _: "y", interactive=True)

    assert out is not None and "issues/new" in out
    assert not (tmp_path / ".synlynk").exists()
    saved = list(temp_dir.glob("synlynk-report-*.md"))
    assert len(saved) == 1 and saved[0].read_text() == _body()


def test_secret_in_body_blocks_filing(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        rc, "_gh_issue_create", lambda *args, **kwargs: calls.append(args) or "url"
    )
    body = _body() + "password=hunter2hunter2\n"
    assert (
        rc.confirm_and_file(
            body, "t", answer=lambda _: "y", interactive=True, local_dir=tmp_path
        )
        is None
    )
    assert calls == []


def test_secret_body_is_not_printed_when_blocked(monkeypatch, capsys):
    secret = "github_pat_" + "A" * 40
    monkeypatch.setattr(rc, "_gh_issue_create", lambda *args: "unexpected")

    assert (
        rc.confirm_and_file(
            _body() + secret, "t", answer=lambda _: "y", interactive=True
        )
        is None
    )

    assert secret not in capsys.readouterr().out


def test_y_files_via_gh(monkeypatch):
    monkeypatch.setattr(
        rc,
        "_gh_issue_create",
        lambda title, body: "https://github.com/o/r/issues/1",
    )
    assert rc.confirm_and_file(
        _body(), "t", answer=lambda _: "y", interactive=True
    ).endswith("/issues/1")


def test_gh_unavailable_falls_back_to_url_and_file(monkeypatch, tmp_path):
    def unavailable(*args, **kwargs):
        raise FileNotFoundError("gh")

    monkeypatch.setattr(rc, "_gh_issue_create", unavailable)
    out = rc.confirm_and_file(
        _body(), "t", answer=lambda _: "y", interactive=True, local_dir=tmp_path
    )
    assert "issues/new" in out or out.endswith(".md")


def test_report_registered_in_taxonomy_and_parser():
    from synlynk.cli import _TOP_LEVEL_COMMANDS, build_parser
    from synlynk.taxonomy import COMMAND_TAXONOMY

    assert any(entry["command"] == "report" for entry in COMMAND_TAXONOMY)
    assert "report" in _TOP_LEVEL_COMMANDS
    assert build_parser().parse_args(["report"]).command == "report"


def test_issue_form_has_required_bundle_field():
    import json
    from pathlib import Path
    import subprocess

    path = Path(".github/ISSUE_TEMPLATE/bug_report.yml")
    result = subprocess.run(
        ["ruby", "-rjson", "-ryaml", "-e",
         "puts JSON.generate(YAML.safe_load(File.read(ARGV[0])))", str(path)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    form = json.loads(result.stdout)
    bundle = next(field for field in form["body"] if field.get("id") == "bundle")
    assert bundle["validations"]["required"] is True
    assert not Path(".github/ISSUE_TEMPLATE/bug_report.md").exists()


def test_cli_reconciliation_does_not_initialize_bare_directory(monkeypatch, tmp_path):
    from synlynk.jobs import _reconcile_jobs

    monkeypatch.chdir(tmp_path)
    _reconcile_jobs()

    assert not (tmp_path / ".synlynk").exists()


def test_redirected_preview_never_files(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(rc.sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(rc, "_gh_issue_create", lambda *args: calls.append(args) or "url")

    out = rc.confirm_and_file(_body(), "t", local_dir=tmp_path)

    assert calls == []
    assert out.endswith(".md")


def test_cmd_report_can_withhold_remote(monkeypatch):
    bundle = {"remote": "github.com/private/repo", "fingerprint": "abc123abc123"}
    answers = iter(["boom", "n"])
    captured = {}
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(rc, "_input", lambda _: next(answers))
    monkeypatch.setattr(rc, "collect_bundle", lambda: bundle.copy())
    monkeypatch.setattr(
        rc,
        "confirm_and_file",
        lambda body, title: captured.update(body=body, title=title),
    )

    assert rc.cmd_report() == 1
    assert "github.com/private/repo" not in captured["body"]
    assert "Withheld: remote." in captured["body"]


def test_noninteractive_cmd_report_withholds_remote(monkeypatch):
    bundle = {"remote": "github.com/private/repo", "fingerprint": "abc123abc123"}
    captured = {}
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(rc, "collect_bundle", lambda: bundle.copy())
    monkeypatch.setattr(
        rc,
        "confirm_and_file",
        lambda body, title: captured.update(body=body, title=title),
    )

    assert rc.cmd_report() == 1
    assert "github.com/private/repo" not in captured["body"]
    assert "Withheld: remote." in captured["body"]


def test_remote_consent_prompt_does_not_echo_remote(monkeypatch):
    bundle = {"remote": "github.com/private/repo", "fingerprint": "abc123abc123"}
    prompts = []
    answers = iter(["boom", "n"])
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(
        rc, "_input", lambda prompt: prompts.append(prompt) or next(answers)
    )
    monkeypatch.setattr(rc, "collect_bundle", lambda: bundle.copy())
    monkeypatch.setattr(rc, "confirm_and_file", lambda body, title: None)

    rc.cmd_report()

    assert all("github.com/private/repo" not in prompt for prompt in prompts)


def test_last_uses_most_recent_failed_record(tmp_path, monkeypatch):
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.chdir(tmp_path)
    from synlynk import flight_recorder as fr

    fr.record(tmp_path, "dispatch", ["--task"], 1, 1.0, "boom at /x/y line 7")
    seen = {}
    monkeypatch.setattr(
        rc,
        "confirm_and_file",
        lambda body, title, **kwargs: seen.update(body=body) or "url",
    )
    from types import SimpleNamespace

    assert rc.cmd_report(SimpleNamespace(last=True, clear_flight=False)) == 0
    assert "dispatch" in seen["body"]
    assert "fingerprint: " in seen["body"]


def test_clear_flight_deletes_buffer(tmp_path, monkeypatch):
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.chdir(tmp_path)
    from synlynk import flight_recorder as fr

    fr.record(tmp_path, "c", [], 1, 0.0, "e")
    from types import SimpleNamespace

    assert rc.cmd_report(SimpleNamespace(last=False, clear_flight=True)) == 0
    assert not (tmp_path / ".synlynk" / "flight.jsonl").exists()


def test_last_without_failed_record_returns_one(tmp_path, monkeypatch, capsys):
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.chdir(tmp_path)
    from types import SimpleNamespace

    assert rc.cmd_report(SimpleNamespace(last=True, clear_flight=False)) == 1
    assert "No failed command recorded" in capsys.readouterr().out


def test_last_redacts_home_paths_and_secrets_from_flight_log(
    tmp_path, monkeypatch, capsys
):
    import json
    from types import SimpleNamespace

    (tmp_path / ".synlynk").mkdir()
    secret = "github_pat_" + "A" * 40
    (tmp_path / ".synlynk" / "flight.jsonl").write_text(
        json.dumps(
            {
                "ts": 1,
                "command": "doctor",
                "flags": [],
                "exit_code": 1,
                "duration": 0.1,
                "error": f"boom in /Users/alice/private/repo and /home/bob/work/app.py {secret}",
                "failed": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", "/Users/alice")
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(rc.sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(
        rc,
        "_gh_issue_create",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not file")),
    )

    assert rc.cmd_report(SimpleNamespace(last=True, clear_flight=False)) == 0
    out = capsys.readouterr().out
    assert rc.PUBLIC_NOTICE in out
    assert "/Users/alice" not in out
    assert "/home/bob" not in out
    assert secret not in out
    assert "~/private/repo" in out
    assert "~/work/app.py" in out
    assert "Withheld:" in out


def test_noninteractive_last_in_bare_dir_withholds_remote_and_saves_to_temp(
    tmp_path, monkeypatch, capsys
):
    import subprocess
    from types import SimpleNamespace

    repo = tmp_path / "bare_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://tok:pw@github.com/acme/demo.git"],
        cwd=repo,
        check=True,
    )
    temp_dir = tmp_path / "tmp"
    temp_dir.mkdir()
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    monkeypatch.chdir(repo)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setattr(rc.tempfile, "gettempdir", lambda: str(temp_dir))
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(rc.sys.stdout, "isatty", lambda: False)
    calls = []
    monkeypatch.setattr(
        rc, "_gh_issue_create", lambda *args, **kwargs: calls.append(args) or "url"
    )
    monkeypatch.setattr(
        "synlynk.flight_recorder.last_failed",
        lambda _root: {
            "command": "doctor",
            "exit_code": 2,
            "error": "failed at /Users/alice/repo",
        },
    )

    assert rc.cmd_report(SimpleNamespace(last=True, clear_flight=False)) == 0
    assert calls == []
    assert not (repo / ".synlynk").exists()
    out = capsys.readouterr().out
    assert rc.PUBLIC_NOTICE in out
    assert "Withheld: remote." in out
    assert "github.com/acme/demo" not in out
    assert "db_shape: unavailable" in out
    assert "config_schema: unavailable" in out
    assert "policy_schema: unavailable" in out
    assert str(temp_dir) in out
    assert len(list(temp_dir.glob("synlynk-report-*.md"))) == 1


def test_report_last_no_record_cli_exits_one_without_nested_hint(
    tmp_path, monkeypatch, capsys
):
    import pytest
    import synlynk.cli as cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    with pytest.raises(SystemExit) as raised:
        cli.main(["report", "--last"])

    assert raised.value.code == 1
    captured = capsys.readouterr()
    assert "No failed command recorded" in captured.out
    assert "report --last" not in captured.err
    assert not (tmp_path / ".synlynk").exists()


@pytest.mark.parametrize("destination", ["devbox.example.test", "unknown"])
def test_last_preview_and_saved_draft_redact_hosts_emails_and_file_urls(
    tmp_path, monkeypatch, capsys, destination
):
    import json
    from types import SimpleNamespace

    (tmp_path / ".synlynk").mkdir()
    raw_error = (
        f"ssh: connect to host {destination}: Permission denied for "
        "alice@example.test; file:///home/other/private.txt"
    )
    (tmp_path / ".synlynk" / "flight.jsonl").write_text(
        json.dumps(
            {
                "ts": 1,
                "command": "doctor",
                "flags": [],
                "exit_code": 1,
                "duration": 0.1,
                "error": raw_error,
                "failed": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", "/Users/alice")
    monkeypatch.setattr(rc.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(rc.sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(
        rc,
        "_gh_issue_create",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not file")),
    )

    assert rc.cmd_report(SimpleNamespace(last=True, clear_flight=False)) == 0
    out = capsys.readouterr().out
    saved = list((tmp_path / ".synlynk").glob("synlynk-report-*.md"))
    assert len(saved) == 1
    draft = saved[0].read_text(encoding="utf-8")

    for surface in (out, draft):
        assert rc.PUBLIC_NOTICE in surface or surface is draft
        assert "fingerprint: " in surface
        for leaked in (
            destination,
            "alice@example.test",
            "alice",
            "example.test",
            "file://",
            "/home/other",
            "private.txt",
        ):
            assert leaked not in surface
        assert "[redacted]" in surface
