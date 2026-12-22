import json
import subprocess

import pytest

@pytest.mark.parametrize(
    ("mode", "check_status", "expected_status", "warns"),
    [
        ("observe", 0, 0, False),
        ("observe", 1, 0, True),
        ("enforce", 1, 1, False),
        (None, 1, 0, True),
    ],
    ids=["observe-pass", "observe-warn", "enforce-fail", "default-observe"],
)
def test_freshness_mode(tmp_path, monkeypatch, capsys, mode, check_status, expected_status, warns):
    from synlynk import docs_index_freshness

    monkeypatch.chdir(tmp_path)
    if mode is not None:
        policy = tmp_path / ".synlynk" / "policy.json"
        policy.parent.mkdir()
        policy.write_text(json.dumps({
            "overrides": {"docs_authority": {"docs_index_freshness_mode": mode}},
        }), encoding="utf-8")

    def run_check(args):
        assert args[1:] == ["bin/synlynk.py", "docs", "index", "--check"]
        return subprocess.CompletedProcess(args, check_status)

    monkeypatch.setattr(docs_index_freshness.subprocess, "run", run_check)

    assert docs_index_freshness.main() == expected_status
    assert ("::warning file=docs/INDEX.md::" in capsys.readouterr().out) is warns
