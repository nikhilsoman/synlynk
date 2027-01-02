"""Offline verification for Task 4 (story-8a6a4308): self-service sign-in and route recovery docs."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from synlynk import cli
from synlynk.docs_links import scan as scan_docs_links
from synlynk.report_scan import find_secrets

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDE_PATH = REPO_ROOT / "docs" / "guides" / "self-service-signin-and-routing.md"
QUICKSTART_PATH = REPO_ROOT / "docs" / "quickstart.md"
TROUBLESHOOTING_PATH = REPO_ROOT / "docs" / "guides" / "troubleshooting.md"
ONBOARDING_PATH = REPO_ROOT / "docs" / "onboarding" / "README.md"
DOCS_INDEX_README = REPO_ROOT / "docs" / "README.md"

_TARGET_DOCS = (
    "docs/guides/self-service-signin-and-routing.md",
    "docs/quickstart.md",
    "docs/guides/troubleshooting.md",
    "docs/onboarding/README.md",
    "docs/README.md",
)

_FENCE_RE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.DOTALL)
_VAR_RE = re.compile(r"\$\{?([A-Z][A-Z0-9_]*)\}?")


def _extract_synlynk_commands(markdown_text: str) -> list[list[str]]:
    """Extract executable `synlynk ...` argvs from bash/sh fences."""
    commands: list[list[str]] = []
    for block in _FENCE_RE.findall(markdown_text):
        pending = ""
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.endswith("\\"):
                pending += line[:-1].strip() + " "
                continue
            full_line = (pending + line).strip()
            pending = ""
            # Handle VAR=$(synlynk ... | grep ...) or direct synlynk commands.
            if full_line.startswith("synlynk "):
                cmd_part = full_line.split("|", 1)[0].strip()
                cmd_part = _VAR_RE.sub("placeholder", cmd_part)
                tokens = shlex.split(cmd_part, comments=True)
                if len(tokens) >= 2 and tokens[0] == "synlynk":
                    commands.append(tokens[1:])
            elif "$(synlynk " in full_line:
                inner = full_line.split("$(synlynk ", 1)[1].split(")", 1)[0]
                inner = inner.split("|", 1)[0].strip()
                inner = _VAR_RE.sub("placeholder", inner)
                tokens = shlex.split(inner, comments=True)
                if tokens:
                    commands.append(tokens)
    return commands


def test_self_service_signin_guide_covers_required_topics():
    assert GUIDE_PATH.is_file(), f"Missing guide: {GUIDE_PATH}"
    text = GUIDE_PATH.read_text(encoding="utf-8")

    for required in (
        "gateway_profiles",
        "base_url_env",
        "api_key_env",
        "codex_direct",
        "fail",
        "synlynk models list",
        "synlynk models discover",
        "synlynk gateway probe",
        "synlynk doctor --gateway-smoke",
        "synlynk identity init --role",
        "gh auth login",
        "unavailable",
        "installed",
        "authenticated",
        "usable",
        "PATH",
        "gh_write",
        "--story",
        "GOVERNS",
        "synlynk report --last",
    ):
        assert required in text, f"Missing required topic {required!r} in {GUIDE_PATH}"

    assert find_secrets(text) == [], "Secret-like pattern found in guide"


def test_unreachable_gateway_documents_conditional_retry_limits_and_native_recovery():
    text = GUIDE_PATH.read_text(encoding="utf-8")
    marker = "### 5.4 Unreachable Gateway"
    assert marker in text
    section = text.split(marker, 1)[1].split("\n### ", 1)[0]
    lower = section.lower()

    for phrase in (
        "conditional",
        "classified gateway failure",
        "zero upstream bytes",
        "zero job side effects",
        "cleanup",
        "coordinated",
        "containerized",
        '"enabled": false',
        "codex_direct",
        "synlynk doctor",
    ):
        assert phrase in lower, f"Section 5.4 missing required detail {phrase!r}"


def test_linked_docs_updated_for_ftue_task4():
    quickstart = QUICKSTART_PATH.read_text(encoding="utf-8")
    for token in (
        "--dry-run",
        "--story",
        "GOVERNS",
        "synlynk report --last",
        "self-service-signin-and-routing.md",
    ):
        assert token in quickstart, f"quickstart.md missing {token!r}"

    troubleshooting = TROUBLESHOOTING_PATH.read_text(encoding="utf-8")
    assert "v0.27.x" not in troubleshooting, "Stale v0.27.x banner still present"
    assert "self-service-signin-and-routing.md" in troubleshooting

    onboarding = ONBOARDING_PATH.read_text(encoding="utf-8")
    assert "self-service-signin-and-routing.md" in onboarding

    docs_readme = DOCS_INDEX_README.read_text(encoding="utf-8")
    assert "self-service-signin-and-routing.md" in docs_readme
    assert "troubleshooting.md" in docs_readme


def test_target_docs_have_no_broken_relative_links():
    findings = [
        finding
        for finding in scan_docs_links(REPO_ROOT)
        if finding.file in _TARGET_DOCS
    ]
    assert findings == [], f"Broken links in Task 4 docs: {findings}"


def test_documented_synlynk_commands_parse_under_cli():
    for path in (GUIDE_PATH, QUICKSTART_PATH, TROUBLESHOOTING_PATH, ONBOARDING_PATH):
        assert path.is_file(), f"Missing doc: {path}"
        commands = _extract_synlynk_commands(path.read_text(encoding="utf-8"))
        assert commands, f"Expected synlynk commands in {path}"
        for argv in commands:
            if argv == ["--version"]:
                continue
            parser = cli.build_parser(argv[0])
            try:
                parser.parse_args(argv)
            except SystemExit as exc:
                assert exc.code == 0, f"Command failed to parse: synlynk {' '.join(argv)}"
