import json
import shlex
import stat
import subprocess
import sys
from pathlib import Path

import pytest


def test_install_pre_commit_hook_writes_executable_hook(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    hook_path = hook_dir / "pre-commit"
    assert hook_path.exists()
    assert hook_path.stat().st_mode & stat.S_IXUSR
    assert "-m synlynk instructions ack --pre-commit" in hook_path.read_text()


def test_generated_pre_commit_hook_stays_blocked_until_drift_is_acknowledged(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)
    instruction = tmp_path / "CLAUDE.md"
    instruction.write_text(
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "changed instruction\n<!-- synlynk:end -->\n"
    )

    from synlynk.instructions import (
        _write_instruction_manifest,
        cmd_instructions_ack,
        install_pre_commit_hook,
    )

    _write_instruction_manifest({"CLAUDE.md": {"tool": "claude", "sha": "0" * 16}})
    install_pre_commit_hook(repo_root=tmp_path)
    hook_path = hook_dir / "pre-commit"

    first = subprocess.run([str(hook_path)], cwd=tmp_path, capture_output=True, text=True)
    second = subprocess.run([str(hook_path)], cwd=tmp_path, capture_output=True, text=True)
    assert first.returncode == 1
    assert second.returncode == 1
    assert "Instruction drift detected. Commit blocked." in second.stdout

    cmd_instructions_ack("CLAUDE.md")
    acknowledged = subprocess.run(
        [str(hook_path)], cwd=tmp_path, capture_output=True, text=True
    )
    assert acknowledged.returncode == 0


def test_install_pre_commit_hook_appends_to_existing_shebang_hook(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)
    hook_path = hook_dir / "pre-commit"
    hook_path.write_text("#!/bin/sh\nexit 0\n")

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    text = hook_path.read_text()
    assert text.startswith("#!/bin/sh")
    assert "exit 0" in text
    assert text.count("-m synlynk instructions ack --pre-commit") == 1
    assert hook_path.stat().st_mode & stat.S_IXUSR


def test_install_pre_commit_hook_upgrades_legacy_status_gate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)
    hook_path = hook_dir / "pre-commit"
    import synlynk.instructions as instructions

    repo_root = shlex.quote(str(tmp_path.resolve()))
    code_root = shlex.quote(str(Path(instructions.__file__).resolve().parents[1]))
    python_exe = shlex.quote(sys.executable)
    hook_path.write_text(f'''#!/bin/sh
# Installed by synlynk init to gate instruction drift before commit.
REPO_ROOT={repo_root}
CODE_ROOT={code_root}
cd "$REPO_ROOT" || exit 1
PYTHONPATH="$CODE_ROOT${{PYTHONPATH:+:$PYTHONPATH}}" exec {python_exe} -m synlynk instructions status --pre-commit
''')

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    text = hook_path.read_text()
    assert "instructions status --pre-commit" not in text
    assert text.count("instructions ack --pre-commit") == 1
    assert text.count("--pre-commit") == 1
    assert text.count("#!/bin/sh") == 1


def test_install_pre_commit_hook_rejects_non_shebang_hook(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)
    hook_path = hook_dir / "pre-commit"
    hook_path.write_text("echo nope\n")

    from synlynk.instructions import install_pre_commit_hook

    with pytest.raises(RuntimeError, match="unexpected pre-commit hook content"):
        install_pre_commit_hook(repo_root=tmp_path)


def test_install_pre_commit_hook_configures_versioned_hooks_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / ".git" / "hooks").mkdir(exist_ok=True)
    (tmp_path / "githooks").mkdir()
    (tmp_path / "githooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    configured = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert configured.stdout.strip() == "githooks"


def test_install_pre_commit_hook_preserves_existing_hooks_path(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "core.hooksPath", "custom-hooks"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "githooks").mkdir()
    (tmp_path / "githooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    configured = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert configured.stdout.strip() == "custom-hooks"
    out = capsys.readouterr().out
    assert "leaving it unchanged" in out
    # The commit-msg identity gate lives in githooks/, so a foreign hooksPath must be told.
    assert "githooks/commit-msg" in out
    assert "'custom-hooks'" in out


def test_install_pre_commit_hook_does_not_warn_when_hooks_path_is_githooks(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "core.hooksPath", "githooks"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "githooks").mkdir()
    (tmp_path / "githooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")

    from synlynk.instructions import install_pre_commit_hook

    install_pre_commit_hook(repo_root=tmp_path)

    out = capsys.readouterr().out
    assert "leaving it unchanged" in out
    assert "githooks/commit-msg" not in out


def test_tier0_fixture_only_gets_tier0_and_gateway_phrases():
    from synlynk.instructions import render_trigger_phrase_section

    section = render_trigger_phrase_section(current_tier=0)
    assert "let's build X" not in section
    assert "set up synlynk here" in section
    assert "where are we" in section


def test_tier2_fixture_gets_tier0_through_tier2_phrases():
    from synlynk.instructions import render_trigger_phrase_section

    section = render_trigger_phrase_section(current_tier=2)
    assert "let's build X" in section
    assert "set up synlynk here" in section
    assert "rate this agent's output" not in section


def test_fenced_ai_instructions_contains_tier_scoped_trigger_registry(tmp_path, monkeypatch):
    from synlynk.instructions import (
        _build_templates,
        _extract_synlynk_section,
        _write_instruction_manifest,
        cmd_instructions_update,
    )

    tier0 = _build_templates(trigger_tier=0)["AI_INSTRUCTIONS.md"]
    assert "## Trigger registry" in tier0
    tier0_registry = tier0.split("## Trigger registry", 1)[1].split(
        "## Lifecycle checkpoint directives", 1
    )[0]
    assert "set up synlynk here" in tier0_registry
    assert "where are we" in tier0_registry
    assert "let's build X" not in tier0_registry
    assert "rate this agent's output" not in tier0_registry
    assert "`synlynk instructions ack`" not in tier0_registry
    assert "`synlynk checkpoint`" not in tier0_registry

    default_tmpl = _build_templates()["AI_INSTRUCTIONS.md"]
    assert "## Trigger registry" in default_tmpl
    assert "let's build X" in default_tmpl
    assert "rate this agent's output" not in default_tmpl

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    ai_path = tmp_path / "AI_INSTRUCTIONS.md"
    ai_path.write_text(
        "# User Header\n"
        '<!-- synlynk:start version="0.1.0" tool="universal" -->\n'
        "stale body\n"
        "<!-- synlynk:end -->\n"
        "# User Footer\n",
        encoding="utf-8",
    )
    _write_instruction_manifest({"AI_INSTRUCTIONS.md": {"tool": "universal", "sha": "0" * 16}})

    cmd_instructions_update("AI_INSTRUCTIONS.md")

    updated = ai_path.read_text(encoding="utf-8")
    assert "# User Header" in updated
    assert "# User Footer" in updated
    fenced = _extract_synlynk_section(updated, "html")
    assert fenced is not None
    assert "## Trigger registry" in fenced
    assert "let's build X" in fenced
    assert "set up synlynk here" in fenced
    assert "where are we" in fenced
    assert "rate this agent's output" not in fenced


def test_render_lifecycle_checkpoint_section_returns_fixed_block():
    from synlynk.instructions import render_lifecycle_checkpoint_section

    section = render_lifecycle_checkpoint_section()
    assert section == (
        "## Lifecycle checkpoint directives\n"
        "\n"
        "- When a brainstorming session (per the brainstorming skill) concludes with\n"
        "  an approved, written spec, and no active GOVERNS goal is linked to the\n"
        "  work: suggest `synlynk goal create --outcome <spec's one-line thesis>\n"
        "  --criterion <spec's stated success condition>` before transitioning to\n"
        "  implementation planning. This is a suggestion, not a gate — proceed if\n"
        "  the user declines or the work is explicitly one-shot/maintenance.\n"
        "- When an implementation plan (per the writing-plans skill) is approved\n"
        "  and about to enter execution, and the plan's spec has no linked goal:\n"
        "  same suggestion, offered once.\n"
        "- Do not suggest goal creation at any other point in a session (not on\n"
        "  ordinary command usage, not on phrase matches, not mid-brainstorm)."
    )


def test_instructions_status_pre_commit_exits_on_drift(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    hook_dir = tmp_path / ".git" / "hooks"
    hook_dir.mkdir(parents=True)

    instruction_text = (
        "# Title\n"
        "<!-- synlynk:start version=\"0.4.1\" tool=\"claude\" -->\n"
        "old instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(instruction_text)

    from synlynk.instructions import (
        _compute_section_sha,
        _extract_synlynk_section,
        _write_instruction_manifest,
        cmd_instructions_status,
    )

    section = _extract_synlynk_section(instruction_text, "html")
    _write_instruction_manifest(
        {"CLAUDE.md": {"tool": "claude", "sha": "0" * 16}}
    )
    assert _compute_section_sha(section) != "0" * 16

    with pytest.raises(SystemExit) as exc:
        cmd_instructions_status(pre_commit=True)

    assert exc.value.code == 1
    output = capsys.readouterr().out
    assert "Instruction drift detected. Commit blocked." in output
    assert "synlynk instructions diff CLAUDE.md" in output
    assert "synlynk instructions update CLAUDE.md" in output
    assert "synlynk instructions ack CLAUDE.md" in output


def test_register_backfills_existing_fenced_file_without_rewriting_content(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction = tmp_path / "CLAUDE.md"
    original = (
        "# Project instructions\n"
        "Keep this content exactly as written.\n"
        "<!-- synlynk:start version=\"0.4.1\" tool=\"claude\" -->\n"
        "existing synlynk instructions\n"
        "<!-- synlynk:end -->\n"
    )
    instruction.write_text(original)

    from synlynk.instructions import (
        _compute_section_sha,
        _extract_synlynk_section,
        cmd_instructions_register,
    )

    cmd_instructions_register("CLAUDE.md")
    assert instruction.read_text() == original
    manifest = json.loads((tmp_path / ".synlynk" / "instructions.json").read_text())
    assert manifest["files"]["CLAUDE.md"] == {
        "tool": "claude",
        "sha": _compute_section_sha(_extract_synlynk_section(original)),
        "last_checked": manifest["files"]["CLAUDE.md"]["last_checked"],
    }


def test_register_is_idempotent_and_scans_known_fenced_targets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / "GEMINI.md").write_text(
        '<!-- synlynk:start version="0.4.1" tool="agy" -->\n'
        "agy instructions\n<!-- synlynk:end -->\n"
    )
    (tmp_path / ".windsurfrules").write_text(
        '# synlynk:start version="0.4.1"\n'
        "windsurf instructions\n# synlynk:end\n"
    )

    from synlynk.instructions import cmd_instructions_register

    cmd_instructions_register()
    first_manifest = (tmp_path / ".synlynk" / "instructions.json").read_text()
    first_gemini = (tmp_path / "GEMINI.md").read_text()
    first_windsurf = (tmp_path / ".windsurfrules").read_text()
    cmd_instructions_register()
    assert (tmp_path / ".synlynk" / "instructions.json").read_text() == first_manifest
    assert (tmp_path / "GEMINI.md").read_text() == first_gemini
    assert (tmp_path / ".windsurfrules").read_text() == first_windsurf


def test_register_sniffs_tool_from_marker_on_nonstandard_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    custom = tmp_path / "docs" / "CUSTOM_INSTRUCTIONS.md"
    custom.parent.mkdir()
    custom.write_text(
        '  <!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "custom instructions\n<!-- synlynk:end -->\n"
    )

    from synlynk.instructions import cmd_instructions_register

    cmd_instructions_register(str(custom))
    manifest = json.loads((tmp_path / ".synlynk" / "instructions.json").read_text())
    assert manifest["files"][str(custom)]["tool"] == "claude"


def test_extract_instruction_version_html_marker():
    from synlynk.instructions import extract_instruction_version

    content = '<!-- synlynk:start version="0.9.4" tool="agy" -->\nmanaged\n<!-- synlynk:end -->'
    assert extract_instruction_version(content) == "0.9.4"


def test_extract_instruction_version_hash_marker():
    from synlynk.instructions import extract_instruction_version

    content = '# synlynk:start version="0.13.0"\nmanaged\n# synlynk:end'
    assert extract_instruction_version(content) == "0.13.0"


def test_extract_instruction_version_harness_marker():
    from synlynk.instructions import extract_instruction_version

    content = '<!-- synlynk:harness v2.0.0 verified:2026-08-29T18:53:59Z -->\nmanaged\n<!-- /synlynk:harness -->'
    assert extract_instruction_version(content) == "v2.0.0"

    content_named = '<!-- synlynk:harness vsop-repair verified:2026-08-29T07:09:44Z -->\nmanaged'
    assert extract_instruction_version(content_named) == "vsop-repair"


def test_extract_instruction_version_missing():
    from synlynk.instructions import extract_instruction_version

    assert extract_instruction_version("Just normal content without markers") is None
    assert extract_instruction_version("") is None


def test_instruction_templates_prohibit_direct_todo_edits():
    from synlynk.instructions import (
        _build_templates,
        _build_cursor_mdc,
        _build_copilot_instructions,
        _build_windsurf_rules,
    )

    templates_dict = _build_templates()
    templates = [
        templates_dict["CLAUDE.md"],
        templates_dict["GEMINI.md"],
        templates_dict["AGENTS.md"],
        templates_dict["GROK.md"],
        templates_dict["AI_INSTRUCTIONS.md"],
        _build_cursor_mdc(),
        _build_copilot_instructions(),
        _build_windsurf_rules(),
    ]

    for tmpl in templates:
        assert "[ ] active" not in tmpl
        assert "Update task status in project-docs/todo.md" not in tmpl
        assert "Update task status in `project-docs/todo.md`" not in tmpl
        if "todo.md" in tmpl:
            assert "state.db" in tmpl
            assert "synlynk story done" in tmpl or "synlynk checkpoint" in tmpl


def test_tool_templates_point_to_canonical_shared_protocol():
    from synlynk.instructions import _build_templates

    templates = _build_templates()
    for name in ("CLAUDE.md", "GEMINI.md", "GROK.md"):
        tmpl = templates[name]
        assert "## Identity & Attribution" in tmpl
        assert "## Shared synlynk Protocol" in tmpl
        assert "Load `AI_INSTRUCTIONS.md` for the full shared synlynk protocol" in tmpl
        assert "## Operating Mode: Home vs. Away" not in tmpl
        assert "## Live Issues SOP" not in tmpl
    # AGENTS.md is shared: identity resolves per-harness from its own block.
    agents_tmpl = templates["AGENTS.md"]
    assert "## Harness resolution (read first)" in agents_tmpl
    assert "## Shared synlynk Protocol" in agents_tmpl
    assert "## Identity & Attribution" not in agents_tmpl


def test_tool_templates_preserve_harness_branch_naming_and_format_prefixes():
    from synlynk.instructions import _build_templates

    templates = _build_templates()
    expected = {
        "CLAUDE.md": "claude",
        "GEMINI.md": "agy",
        "GROK.md": "grok",
    }

    for name, harness in expected.items():
        tmpl = templates[name]
        assert (
            f"## Branch Naming\n"
            f"- `feat/{harness}/<description>` — new functionality\n"
            f"- `fix/{harness}/<description>` — bug fixes\n"
            "- `chore/<description>` — deps, docs, config\n"
        ) in tmpl
        assert f"- **Branch prefix:** `feat/{harness}/` or `fix/{harness}/`\n" in tmpl
        assert f"- **Branch prefix:** ``feat/{harness}/` or `fix/{harness}/``" not in tmpl


def test_tool_templates_are_substantially_smaller_than_canonical_protocol():
    from synlynk.instructions import _build_templates

    templates = _build_templates()
    tool_sizes = [len(templates[name].encode()) for name in ("CLAUDE.md", "GEMINI.md", "AGENTS.md", "GROK.md")]
    canonical = templates["AI_INSTRUCTIONS.md"]
    assert max(tool_sizes) < 5000
    assert len(canonical.encode()) > sum(tool_sizes)
    for section in (
        "## Operating Mode: Home vs. Away",
        "## Git Worktree-First Policy",
        "## Live Issues SOP",
        "## Mid-Session Anti-Amnesia Protocol",
        "## Mandatory 4-Doc Discipline",
        "## GitHub Projects v2 Integration",
        "## PR Review Discipline",
    ):
        assert section in canonical

def test_write_instruction_manifest_noop_when_shas_identical(tmp_path, monkeypatch):
    """Verify _write_instruction_manifest skips writing when SHAs match (gh:#5168)."""
    from pathlib import Path
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()

    from synlynk.instructions import _write_instruction_manifest, _INSTRUCTIONS_MANIFEST

    entries = {
        "CLAUDE.md": {"tool": "claude", "sha": "a" * 16},
        "GEMINI.md": {"tool": "gemini", "sha": "b" * 16},
    }

    # Initial write creates manifest
    _write_instruction_manifest(entries)
    manifest_path = Path(_INSTRUCTIONS_MANIFEST)
    assert manifest_path.exists()
    first_mtime = manifest_path.stat().st_mtime_ns
    first_content = manifest_path.read_text(encoding="utf-8")

    # Second write with identical SHAs must be a no-op
    _write_instruction_manifest(entries)
    assert manifest_path.stat().st_mtime_ns == first_mtime
    assert manifest_path.read_text(encoding="utf-8") == first_content

    # Third write with modified SHA should update manifest
    modified_entries = {
        "CLAUDE.md": {"tool": "claude", "sha": "c" * 16},
        "GEMINI.md": {"tool": "gemini", "sha": "b" * 16},
    }
    _write_instruction_manifest(modified_entries)
    assert manifest_path.read_text(encoding="utf-8") != first_content


def test_cmd_instructions_ack_pre_commit_exits_on_drift(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction_text = (
        "# Title\n"
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "modified instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(instruction_text)

    from synlynk.instructions import _write_instruction_manifest, cmd_instructions_ack

    _write_instruction_manifest(
        {"CLAUDE.md": {"tool": "claude", "sha": "0" * 16}}
    )

    with pytest.raises(SystemExit) as exc:
        cmd_instructions_ack(pre_commit=True)

    assert exc.value.code == 1
    output = capsys.readouterr().out
    assert "Commit blocked." in output
    assert "synlynk instructions ack CLAUDE.md" in output
    sentinel_text = (tmp_path / ".synlynk" / "sentinel.md").read_text()
    assert "INSTRUCTION_DRIFT" in sentinel_text
    assert "CLAUDE.md" in sentinel_text


def test_cmd_instructions_ack_pre_commit_blocks_until_acknowledged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction_text = (
        "# Title\n"
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "modified instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(instruction_text)

    from synlynk.instructions import _write_instruction_manifest, cmd_instructions_ack

    _write_instruction_manifest(
        {"CLAUDE.md": {"tool": "claude", "sha": "0" * 16}}
    )

    # First pre-commit check detects drift and records INSTRUCTION_DRIFT in sentinel.md.
    with pytest.raises(SystemExit) as exc1:
        cmd_instructions_ack(pre_commit=True)
    assert exc1.value.code == 1

    # Second check must still block while INSTRUCTION_DRIFT remains unacknowledged in sentinel.md.
    with pytest.raises(SystemExit) as exc2:
        cmd_instructions_ack(pre_commit=True)
    assert exc2.value.code == 1

    # Acknowledging clears the sentinel alert and unblocks pre-commit.
    cmd_instructions_ack("CLAUDE.md")
    cmd_instructions_ack(pre_commit=True)


def test_instructions_update_clears_matching_drift_alert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction = tmp_path / "CLAUDE.md"
    instruction.write_text(
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "modified instruction text\n<!-- synlynk:end -->\n"
    )

    from synlynk.instructions import (
        _write_instruction_manifest,
        cmd_instructions_ack,
        cmd_instructions_update,
    )

    _write_instruction_manifest({"CLAUDE.md": {"tool": "claude", "sha": "0" * 16}})
    with pytest.raises(SystemExit):
        cmd_instructions_ack(pre_commit=True)
    cmd_instructions_update("CLAUDE.md", new_content="updated")
    cmd_instructions_ack(pre_commit=True)


def test_pre_commit_drift_matching_uses_complete_file_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction = '<!-- synlynk:start version="0.4.1" tool="claude" -->\nchanged\n<!-- synlynk:end -->\n'
    (tmp_path / "CLAUDE.md").write_text(instruction)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "CLAUDE.md").write_text(instruction)
    from synlynk.instructions import _write_instruction_manifest, cmd_instructions_ack

    _write_instruction_manifest({
        "CLAUDE.md": {"tool": "claude", "sha": "0" * 16},
        "docs/CLAUDE.md": {"tool": "claude", "sha": "0" * 16},
    })
    with pytest.raises(SystemExit):
        cmd_instructions_ack(pre_commit=True)
    cmd_instructions_ack("CLAUDE.md")
    with pytest.raises(SystemExit):
        cmd_instructions_ack(pre_commit=True)


def test_cmd_instructions_ack_pre_commit_passes_when_clean(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction_text = (
        "# Title\n"
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "clean instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(instruction_text)

    from synlynk.instructions import (
        _compute_section_sha,
        _extract_synlynk_section,
        _write_instruction_manifest,
        cmd_instructions_ack,
    )

    section = _extract_synlynk_section(instruction_text, "html")
    _write_instruction_manifest(
        {"CLAUDE.md": {"tool": "claude", "sha": _compute_section_sha(section)}}
    )

    cmd_instructions_ack(pre_commit=True)


def test_cli_instructions_ack_pre_commit_wired(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    instruction_text = (
        "# Title\n"
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "clean instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(instruction_text)

    import importlib
    from synlynk.cli import build_parser, main
    from synlynk.instructions import (
        _compute_section_sha,
        _extract_synlynk_section,
        _write_instruction_manifest,
    )

    upgrade_mod = importlib.import_module("synlynk.upgrade")
    monkeypatch.setattr(upgrade_mod, "check_for_updates_background", lambda *a, **kw: None)

    parser = build_parser()
    args = parser.parse_args(["instructions", "ack", "--pre-commit"])
    assert args.pre_commit is True
    assert args.file is None

    # Missing file without --pre-commit must still fail as usage error (exit 2).
    with pytest.raises(SystemExit) as exc:
        main(["instructions", "ack"])
    assert exc.value.code == 2

    # Clean repo with --pre-commit passes via CLI main().
    section = _extract_synlynk_section(instruction_text, "html")
    _write_instruction_manifest(
        {"CLAUDE.md": {"tool": "claude", "sha": _compute_section_sha(section)}}
    )
    main(["instructions", "ack", "--pre-commit"])

    # Drifted repo with --pre-commit exits 1 via CLI main().
    (tmp_path / "CLAUDE.md").write_text(
        "# Title\n"
        '<!-- synlynk:start version="0.4.1" tool="claude" -->\n'
        "drifted instruction text\n"
        "<!-- synlynk:end -->\n"
    )
    with pytest.raises(SystemExit) as drift_exc:
        main(["instructions", "ack", "--pre-commit"])
    assert drift_exc.value.code == 1


def test_synlynk_init_installs_pre_commit_hook(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "seed", "-q"], cwd=tmp_path, check=True)

    import synlynk as sl

    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr(sl, "discover_agents", lambda **kw: [])
    monkeypatch.setattr(sl, "_llm_enrich", lambda *a, **kw: False)

    sl.init(agents=["claude"], mode="solo", non_interactive=True, quiet=True)

    hook_path = tmp_path / ".git" / "hooks" / "pre-commit"
    assert hook_path.exists()
    assert hook_path.stat().st_mode & stat.S_IXUSR
    assert "-m synlynk instructions ack --pre-commit" in hook_path.read_text()
    assert (tmp_path / ".synlynk" / "instructions.json").exists()

def test_agents_md_is_harness_neutral_with_resolution_block(tmp_path, monkeypatch):
    """Shared AGENTS.md carries a resolution block, not one harness's identity."""
    monkeypatch.chdir(tmp_path)
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES
    from synlynk.instructions import _build_templates, _write_instruction_file

    tmpl = _build_templates()["AGENTS.md"]
    assert "## Harness resolution (read first)" in tmpl
    assert "SYNLYNK_HARNESS_NAME" in tmpl
    assert "Muse: also load MUSE.md." not in tmpl
    # No single-harness operational directives.
    assert "synlynk Codex Instructions" not in tmpl
    assert "Co-Authored-By: Codex <noreply@openai.com>" not in tmpl.split("|")[0]
    assert "## Your Role" not in tmpl
    # One row per AGENTS.md-loading harness with an identity convention.
    loaders = sorted(
        name for name, base in HARNESS_CAPABILITY_BASELINES.items()
        if base.get("instruction_file") == "AGENTS.md"
    )
    assert set(loaders) >= {"codex", "muse"}
    assert "| codex | Codex (openai-codex) |" in tmpl
    assert "| muse" in tmpl and "Muse (muse-spark)" in tmpl
    assert "Co-Authored-By: Muse Spark <noreply@meta.com>" in tmpl
    assert "feat/codex/" in tmpl and "feat/muse/" in tmpl

    # The generated output keeps its constitution citation for the gate.
    from synlynk.constitution_gate import scan_file_for_citations

    _write_instruction_file("AGENTS.md", "codex", tmpl, "html")
    assert "law-1" in scan_file_for_citations("AGENTS.md")

    # Doctor reports no drift and no sharing warning for the new output.
    from synlynk.doctor import _hc_instruction_files, _hc_instruction_file_sharing

    for fname, tool in (("CLAUDE.md", "claude"), ("GEMINI.md", "agy"), ("GROK.md", "grok")):
        with open(fname, "w", encoding="utf-8") as f:
            f.write(f"<!-- synlynk:start version=\"test\" tool=\"{tool}\" -->\n# {fname}\n<!-- synlynk:end -->\n")
    assert _hc_instruction_files().status == "ok"
    assert _hc_instruction_file_sharing().status == "ok"
