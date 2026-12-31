import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"
RUN_HOOK = REPO_ROOT / "hooks" / "run-hook.sh"


def test_hooks_json_session_start_references_run_hook():
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    session_start = data["hooks"]["SessionStart"]
    assert isinstance(session_start, list) and session_start
    commands = [
        hook.get("command", "")
        for entry in session_start
        for hook in entry.get("hooks", [])
    ]
    assert any("run-hook.sh" in cmd for cmd in commands)


def test_run_hook_unknown_action_exits_one():
    result = subprocess.run(
        ["sh", str(RUN_HOOK), "unknown-action"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
