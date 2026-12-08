import pytest


def test_sweep_cli_forwards_story_to_command(monkeypatch):
    from synlynk import capability_sweep, cli

    calls = []
    monkeypatch.setattr(capability_sweep, "cmd_capability_sweep", lambda **kwargs: calls.append(kwargs))
    cli._dispatch_command(["capability", "sweep", "--story", "story-123", "--harness", "codex", "--cost-cap", "1"])
    assert calls == [{"story_id": "story-123", "harness": "codex", "cost_cap_override": 1.0}]


def test_story_claim_cli_passes_story_once(monkeypatch):
    from synlynk import cli, jobs

    calls = []
    monkeypatch.setattr(jobs, "cmd_story_claim", lambda *args, **kwargs: calls.append((args, kwargs)) or 0)
    with pytest.raises(SystemExit) as exc:
        cli._dispatch_command(["story", "claim", "story-123", "--harness", "codex"])
    assert exc.value.code == 0
    assert calls[0][0] == ("story-123",)
    assert calls[0][1]["harness"] == "codex"
    assert "story_id" not in calls[0][1]
