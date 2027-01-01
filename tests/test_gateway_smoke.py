import json
import subprocess
import urllib.error
from io import BytesIO

import pytest

from synlynk import providers
from synlynk.doctor import cmd_doctor

ENDPOINT = "https://gateway.invalid/v1"
CREDENTIAL = "fake-credential-marker"
ERROR_DETAIL = f"{ENDPOINT} {CREDENTIAL}"


@pytest.mark.parametrize(
    ("url", "result", "catalog", "status", "message"),
    [
        ("", None, None, 0, "WARN"),
        (ENDPOINT, (0, "OK", ""), "healthy", 0, "PASS"),
        (ENDPOINT, (1, "", "Connection refused"), "healthy", 0, "WARN"),
        (ENDPOINT, (1, "", "401 Unauthorized"), "healthy", 1, "FAIL"),
        (ENDPOINT, (0, "unexpected reply", ""), "healthy", 1, "FAIL"),
        (ENDPOINT, subprocess.TimeoutExpired("codex", 30, stderr=ERROR_DETAIL),
         "healthy", 0, "WARN"),
        (ENDPOINT + "?invalid", None, None, 1, "FAIL"),
        (ENDPOINT, (0, "OK", ""), "missing", 0, "PASS"),
        (ENDPOINT, (0, "OK", ""), "timeout", 0, "PASS"),
    ],
)
def test_gateway_smoke(monkeypatch, capsys, tmp_path, url, result, catalog, status, message):
    from argparse import Namespace
    from pathlib import Path

    calls = []
    requests = []

    def open_request(request, timeout):
        requests.append((request.full_url, request.get_method(), timeout))
        if catalog == "missing":
            raise urllib.error.HTTPError(request.full_url, 404, ERROR_DETAIL, None, None)
        if catalog == "timeout":
            raise TimeoutError(ERROR_DETAIL)
        return BytesIO(b'{"data": [{"id": "test-model"}]}')

    def run(command, **kwargs):
        directory = Path(kwargs["cwd"])
        calls.append(directory)
        assert directory.is_dir() and directory != tmp_path
        assert kwargs["env"]["CODEX_HOME"] == str(directory)
        assert "CODEX_API_KEY" not in kwargs["env"]
        assert kwargs["env"]["OPENAI_API_KEY"] == CREDENTIAL
        assert kwargs["env"]["OPENAI_BASE_URL"] == ENDPOINT
        assert command == [
            "codex", "exec", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only", "-m", "test-model", "Reply with exactly OK.",
        ]
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["capture_output"] is True
        assert kwargs["timeout"] == 30
        if isinstance(result, Exception):
            raise result
        code, stdout, stderr = result
        return subprocess.CompletedProcess(command, code, stdout, stderr + "\n" + ERROR_DETAIL)

    monkeypatch.setattr(providers, "_open_request", open_request)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "workspace.json").write_text(json.dumps({
        "gateway_profiles": {"generic": {
            "base_url_env": "SMOKE_URL", "api_key_env": "SMOKE_KEY", "model": "test-model",
        }},
    }))
    monkeypatch.setenv("SMOKE_URL", url)
    monkeypatch.setenv("SMOKE_KEY", CREDENTIAL)
    monkeypatch.setenv("CODEX_API_KEY", "inherited")
    monkeypatch.setenv("OPENAI_API_KEY", "inherited")
    monkeypatch.setenv("OPENAI_BASE_URL", "inherited")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert cmd_doctor(Namespace(gateway_smoke="generic")) == status
    assert len(calls) == int(result is not None)
    assert all(not directory.exists() for directory in calls)
    assert len(requests) == int(catalog is not None)
    for request_url, method, timeout in requests:
        assert (request_url, method) == (ENDPOINT + "/models", "GET")
        assert 0 < timeout <= 5
    captured = capsys.readouterr()
    expected_verdicts = [message]
    if catalog in {"missing", "timeout"}:
        expected_verdicts.insert(0, "WARN")
    assert sorted(line.split(":")[0] for line in captured.out.splitlines()) == sorted(expected_verdicts)
    assert CREDENTIAL not in captured.out + captured.err
    assert ENDPOINT not in captured.out + captured.err
