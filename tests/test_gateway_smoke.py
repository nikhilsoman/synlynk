import json
import subprocess

import pytest

from synlynk.doctor import cmd_doctor


@pytest.mark.parametrize(
    ("configured", "result", "status", "message"),
    [
        (False, None, 0, "WARN"),
        (True, (0, "OK", ""), 0, "PASS"),
        (True, (1, "", "Connection refused"), 0, "WARN"),
        (True, (1, "", "401 Unauthorized"), 1, "FAIL"),
        (True, (0, "unexpected reply", ""), 1, "FAIL"),
        (True, subprocess.TimeoutExpired("codex", 30), 0, "WARN"),
    ],
)
def test_gateway_smoke(monkeypatch, capsys, tmp_path, configured, result, status, message):
    from argparse import Namespace

    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["env"]["SMOKE_KEY"] == "private-key"
        assert kwargs["env"]["OPENAI_API_KEY"] == "private-key"
        assert kwargs["env"]["OPENAI_BASE_URL"] == "https://gateway.example/v1"
        assert "private-key" not in repr(command)
        if isinstance(result, Exception):
            raise result
        code, stdout, stderr = result
        return subprocess.CompletedProcess(command, code, stdout, stderr + "\nprivate-key")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "workspace.json").write_text(json.dumps({
        "gateway_profiles": {"generic": {
            "base_url_env": "SMOKE_URL", "api_key_env": "SMOKE_KEY", "model": "test-model",
        }},
    }))
    monkeypatch.setenv("SMOKE_URL", "https://gateway.example/v1" if configured else "")
    monkeypatch.setenv("SMOKE_KEY", "private-key")
    assert cmd_doctor(Namespace(gateway_smoke="generic")) == status
    assert bool(calls) is configured
    captured = capsys.readouterr()
    assert message in captured.out
    assert "private-key" not in captured.out + captured.err
