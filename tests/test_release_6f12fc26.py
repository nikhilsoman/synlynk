"""Non-destructive fleet upgrade for already-adopted repos (T10, #2154, #4916)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from synlynk._constants import VERSION
from synlynk.fleet import (
    apply_nondestructive_upgrade,
    plan_nondestructive_upgrade,
    rollback_nondestructive_upgrade,
)
from synlynk.upgrade import upgrade_adopted_repos


HUMAN = "# Project notes\n\nKeep this human paragraph exactly.\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _init_repo(path: Path, *, branch: str = "feat/adopted") -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(["git", "init", "-b", branch], cwd=path, stdout=subprocess.DEVNULL)
    subprocess.check_call(["git", "config", "user.email", "t@example.com"], cwd=path)
    subprocess.check_call(["git", "config", "user.name", "Test"], cwd=path)
    (path / "GROK.md").write_text(
        HUMAN
        + f'<!-- synlynk:start version="0.1.0" tool="grok" -->\n'
        + "managed body\n"
        + "<!-- synlynk:end -->\n",
        encoding="utf-8",
    )
    (path / "NOTES.md").write_text("do not touch\n", encoding="utf-8")
    subprocess.check_call(["git", "add", "GROK.md", "NOTES.md"], cwd=path)
    subprocess.check_call(["git", "commit", "-m", "seed"], cwd=path, stdout=subprocess.DEVNULL)


def test_dry_run_reports_fence_refresh_without_writing(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    plan = plan_nondestructive_upgrade(repo)

    assert plan["dry_run"] is True
    assert plan["create_ledger"] is False
    assert plan["would_commit"] is False
    actions = {item["path"]: item["action"] for item in plan["changes"]}
    assert actions["GROK.md"] == "refresh_fence"
    assert (repo / "GROK.md").read_text(encoding="utf-8") == before
    assert not (repo / ".synlynk" / "state.db").exists()
    assert _git(repo, "status", "--porcelain") == ""


def test_apply_refreshes_fence_and_preserves_human_text(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    text = (repo / "GROK.md").read_text(encoding="utf-8")
    assert text.startswith(HUMAN)
    assert f'version="{VERSION}"' in text
    assert "Keep this human paragraph exactly." in text
    assert (repo / "NOTES.md").read_text(encoding="utf-8") == "do not touch\n"
    assert result["applied"] is True
    assert result["would_commit"] is False
    assert not (repo / ".synlynk" / "state.db").exists()
    commit_count = _git(repo, "rev-list", "--count", "HEAD")
    assert commit_count == "1"


def test_apply_refuses_main_without_edits(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo, branch="main")
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    assert result["applied"] is False
    assert result["refused"] == "main"
    assert (repo / "GROK.md").read_text(encoding="utf-8") == before
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"


def test_rollback_restores_pre_upgrade_bytes(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    result = apply_nondestructive_upgrade(repo, dry_run=False)
    assert (repo / "GROK.md").read_text(encoding="utf-8") != before

    rollback_nondestructive_upgrade(repo, result["rollback"])

    assert (repo / "GROK.md").read_text(encoding="utf-8") == before


def test_apply_rolls_back_when_a_write_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    (repo / "AGENTS.md").write_text(
        HUMAN + '<!-- synlynk:start version="0.1.0" tool="codex" -->\nbody\n<!-- synlynk:end -->\n',
        encoding="utf-8",
    )
    before_grok = (repo / "GROK.md").read_text(encoding="utf-8")
    before_agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    real_write = __import__("synlynk.fleet", fromlist=["_write_upgrade_file"])._write_upgrade_file

    def exploding_write(path: Path, text: str) -> None:
        if path.name == "AGENTS.md":
            raise OSError("simulated write failure")
        real_write(path, text)

    monkeypatch.setattr("synlynk.fleet._write_upgrade_file", exploding_write)

    with pytest.raises(OSError, match="simulated write failure"):
        apply_nondestructive_upgrade(repo, dry_run=False)

    assert (repo / "GROK.md").read_text(encoding="utf-8") == before_grok
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == before_agents


def test_apply_inserts_fence_into_fenceless_file_and_preserves_human_text(tmp_path: Path) -> None:
    from synlynk.instructions import _build_templates

    repo = tmp_path / "ws"
    _init_repo(repo)
    (repo / "CLAUDE.md").write_text(HUMAN, encoding="utf-8")
    (repo / "AGENTS.md").write_text("# No trailing newline", encoding="utf-8")

    plan = plan_nondestructive_upgrade(repo)
    actions = {item["path"]: item["action"] for item in plan["changes"]}
    assert actions["CLAUDE.md"] == "insert_fence"
    assert actions["AGENTS.md"] == "insert_fence"

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    assert result["applied"] is True
    templates = _build_templates()
    claude_text = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude_text.startswith(HUMAN)
    assert f'<!-- synlynk:start version="{VERSION}" tool="claude" -->' in claude_text
    assert templates["CLAUDE.md"].strip() in claude_text
    assert "<!-- synlynk:end -->" in claude_text

    agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_text.startswith("# No trailing newline\n")
    assert f'<!-- synlynk:start version="{VERSION}" tool="codex" -->' in agents_text
    assert templates["AGENTS.md"].strip() in agents_text


def test_skips_unterminated_and_marker_variant_fences_without_aborting(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    slash_end = (
        HUMAN
        + '<!-- synlynk:start version="0.1.0" tool="grok" -->\n'
        + "body\n"
        + "<!-- /synlynk:end -->\n"
    )
    unterminated = (
        HUMAN
        + '<!-- synlynk:start version="0.1.0" tool="claude" -->\n'
        + "unterminated body\n"
    )
    second_unterminated = (
        HUMAN
        + '<!-- synlynk:start version="0.1.0" tool="codex" -->\n'
        + "ok body\n"
        + "<!-- synlynk:end -->\n"
        + '<!-- synlynk:start version="0.1.0" tool="codex" -->\n'
        + "dangling\n"
    )
    valid_with_harness = (
        HUMAN
        + '<!-- synlynk:start version="0.1.0" tool="agy" -->\n'
        + "old agy body\n"
        + "<!-- synlynk:end -->\n\n"
        + "<!-- synlynk:harness v1.0.0 verified:2026-01-01T00:00:00Z -->\n"
        + "# Harness Block\n"
        + "<!-- /synlynk:harness -->\n"
    )
    (repo / "GROK.md").write_text(slash_end, encoding="utf-8")
    (repo / "CLAUDE.md").write_text(unterminated, encoding="utf-8")
    (repo / "AGENTS.md").write_text(second_unterminated, encoding="utf-8")
    (repo / "GEMINI.md").write_text(valid_with_harness, encoding="utf-8")

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    assert result["applied"] is True
    assert (repo / "GROK.md").read_text(encoding="utf-8") == slash_end
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == unterminated
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == second_unterminated

    skipped = {item["path"]: item["reason"] for item in result.get("skipped", [])}
    assert set(skipped) == {"GROK.md", "CLAUDE.md", "AGENTS.md"}
    assert all(skipped[name] for name in ("GROK.md", "CLAUDE.md", "AGENTS.md"))

    gemini_text = (repo / "GEMINI.md").read_text(encoding="utf-8")
    assert f'version="{VERSION}"' in gemini_text
    assert "old agy body" not in gemini_text
    assert "<!-- synlynk:harness v1.0.0 verified:2026-01-01T00:00:00Z -->" in gemini_text
    assert "# Harness Block" in gemini_text


def test_apply_rerenders_managed_body_to_current_generation(tmp_path: Path) -> None:
    from synlynk.instructions import _build_templates

    repo = tmp_path / "ws"
    _init_repo(repo)
    # Even if version stamp matches VERSION, stale managed body must be re-rendered.
    (repo / "CLAUDE.md").write_text(
        HUMAN
        + f'<!-- synlynk:start version="{VERSION}" tool="claude" -->\n'
        + "stale managed body\n"
        + "<!-- synlynk:end -->\n",
        encoding="utf-8",
    )

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    templates = _build_templates()
    grok_text = (repo / "GROK.md").read_text(encoding="utf-8")
    claude_text = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert "managed body" not in grok_text
    assert templates["GROK.md"].strip() in grok_text
    assert "stale managed body" not in claude_text
    assert templates["CLAUDE.md"].strip() in claude_text
    assert result["applied"] is True

    followup = plan_nondestructive_upgrade(repo)
    assert followup["changes"] == []


def test_concurrent_upgrades_serialize_with_file_lock(tmp_path: Path) -> None:
    import json
    import sys
    import time

    repo = tmp_path / "ws"
    _init_repo(repo)

    ready_flag = tmp_path / "p1_ready"
    events_file = tmp_path / "events.jsonl"
    p2_out_file = tmp_path / "p2_out.json"

    p1_script = f"""
import json, time
from pathlib import Path
import synlynk.fleet as fleet
from synlynk.upgrade import upgrade_adopted_repos

real_write = fleet._write_upgrade_file
events_path = Path({str(events_file)!r})
ready_path = Path({str(ready_flag)!r})

def slow_write(path, text):
    with events_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({{"event": "p1_enter", "ts": time.monotonic()}}) + "\\n")
    ready_path.write_text("1", encoding="utf-8")
    time.sleep(0.25)
    real_write(path, text)
    with events_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({{"event": "p1_exit", "ts": time.monotonic()}}) + "\\n")

fleet._write_upgrade_file = slow_write
upgrade_adopted_repos([{str(repo)!r}], dry_run=False)
"""

    p2_script = f"""
import json, time
from pathlib import Path
from synlynk.upgrade import upgrade_adopted_repos

res = upgrade_adopted_repos([{str(repo)!r}], dry_run=False)
Path({str(p2_out_file)!r}).write_text(
    json.dumps({{"ts": time.monotonic(), "res": res}}),
    encoding="utf-8",
)
"""

    p1 = subprocess.Popen([sys.executable, "-c", p1_script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 10.0
        while not ready_flag.exists():
            if p1.poll() is not None:
                out, err = p1.communicate()
                raise AssertionError(f"p1 exited early ({p1.returncode}): {out}\n{err}")
            if time.monotonic() > deadline:
                raise AssertionError("timed out waiting for p1 to enter critical section")
            time.sleep(0.01)

        p2 = subprocess.Popen([sys.executable, "-c", p2_script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out1, err1 = p1.communicate(timeout=15)
        out2, err2 = p2.communicate(timeout=15)
    finally:
        if p1.poll() is None:
            p1.kill()

    assert p1.returncode == 0, f"p1 failed: {out1}\n{err1}"
    assert p2.returncode == 0, f"p2 failed: {out2}\n{err2}"

    events = [json.loads(line) for line in events_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_event = {item["event"]: item["ts"] for item in events}
    p2_data = json.loads(p2_out_file.read_text(encoding="utf-8"))

    assert p2_data["ts"] >= by_event["p1_exit"]
    assert p2_data["res"][0]["changes"] == []
    assert f'version="{VERSION}"' in (repo / "GROK.md").read_text(encoding="utf-8")
    assert not (repo / ".synlynk" / "state.db").exists()


def test_surface_binding_preserves_existing_files_and_is_idempotent(tmp_path):
    from synlynk.surface import bind_surface_rules

    originals = {
        'GEMINI.md': '# Custom\n\n## Project\nKeep every line.\n',
        '.replitrules': '# Custom\n\n## Project\nKeep every line.\n',
        '.cursor/rules/synlynk.mdc': 'custom cursor rules\n',
        '.warp/workflows/synlynk.yaml': 'custom: warp\n',
        '.emergent/synlynk.json': '{"custom": true}\n',
    }
    for name, content in originals.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    surfaces = ['antigravity', 'replit', 'cursor', 'warp', 'emergent']
    bind_surface_rules(str(tmp_path), surfaces)
    first = {name: (tmp_path / name).read_text() for name in originals}
    for name, content in originals.items():
        assert content in first[name]
    for name in ('GEMINI.md', '.replitrules'):
        assert first[name].count('<!-- synlynk:harness -->') == 1
    bind_surface_rules(str(tmp_path), surfaces)
    assert first == {name: (tmp_path / name).read_text() for name in originals}


def test_surface_binding_new_files_are_idempotent(tmp_path):
    from synlynk.surface import bind_surface_rules

    names = ('GEMINI.md', '.replitrules')
    surfaces = ['antigravity', 'replit']
    bind_surface_rules(str(tmp_path), surfaces)
    first = {name: (tmp_path / name).read_bytes() for name in names}
    bind_surface_rules(str(tmp_path), surfaces)
    assert first == {name: (tmp_path / name).read_bytes() for name in names}
    for content in first.values():
        assert content.count(b'<!-- synlynk:harness -->') == 1
        assert content.count(b'<!-- /synlynk:harness -->') == 1


def test_release_imports_without_repo_scripts(tmp_path: Path) -> None:
    import shutil
    import sys

    package = Path(__file__).resolve().parents[1] / 'synlynk'
    shutil.copytree(package, tmp_path / 'synlynk')
    shutil.copy(package.parent / 'VERSION', tmp_path / 'VERSION')
    code = '''
import synlynk.cli, synlynk.release_publish, synlynk.release_readme, synlynk.instructions
from synlynk.release_readme import _generated_command_section, _generated_command_reference
_generated_command_section()
_generated_command_reference()
'''
    result = subprocess.run([sys.executable, '-I', '-c', "import sys; sys.path.insert(0, " + repr(str(tmp_path)) + "); " + code], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
