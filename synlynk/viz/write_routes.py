"""Classification of Vizor's v0.26.7 write surfaces."""

import json
import re


def replace_instructions(content: str, instructions: str) -> str:
    if any(line.startswith(("## ", "---")) for line in instructions.splitlines()):
        raise ValueError("Instructions must not introduce charter sections")
    updated, count = re.subn(
        r"(^## Instructions[ \t]*\n).*?(?=^## |\Z)",
        lambda match: match[1] + "\n" + instructions + "\n\n",
        content, count=1, flags=re.M | re.S,
    )
    if not count:
        raise ValueError("Charter has no Instructions section")
    return updated


CHARTER_FIELDS = {"display_name", "description", "cycle_sla_hours", "mandate", "instructions"}


def public_charter_text(text: str) -> str:
    """Remove restricted material before charter text reaches the browser."""
    from synlynk.logs import _redact_secret_patterns

    text = re.sub(r"-----BEGIN [^-]+-----.*?(?:-----END [^-]+-----|\Z)",
                  "[redacted]", text, flags=re.S)
    text = _redact_secret_patterns(text)
    text = re.sub(r"(?i)\b(?:worktree_path|log_path|dispatch_context|gh_host_auth_audit|"
                  r"private_key_path|credentials|client_secret|password|token)\b[^\n]*",
                  "[redacted]", text)
    text = re.sub(r"(?i)(?:~[/\\]|/(?:Users|home|private|var|tmp|Volumes)/|[A-Z]:\\)\S+",
                  "[redacted]", text)
    return re.sub(r"(?i)\b(?:[a-z0-9-]+\.)+[a-z]{2,63}\b", "[redacted]", text)


def apply_charter_fields(content: str, payload: dict) -> str:
    """Patch only editable top-level fields, retaining opaque governance blocks."""
    from synlynk.charter_schema import split_frontmatter
    from synlynk.hud import CYCLES

    frontmatter, body = split_frontmatter(content)
    if frontmatter is None:
        raise ValueError("Charter metadata is missing")
    for field in ("display_name", "description", "cycle_sla_hours"):
        if field not in payload:
            continue
        value = payload[field]
        if field == "cycle_sla_hours":
            if not isinstance(value, dict) or any(
                cycle not in CYCLES or type(hours) is not int or hours <= 0
                for cycle, hours in value.items()
            ):
                raise ValueError("Cycle SLA must map GOVERNS cycles to positive whole hours")
            encoded = json.dumps(value, sort_keys=True)
        else:
            if not isinstance(value, str) or not value.strip() or any(
                not char.isprintable() for char in value
            ):
                raise ValueError(f"Invalid {field}")
            encoded = f'"{value.strip()}"'
        line = f"{field}: {encoded}"
        pattern = rf"^{field}:[^\n]*(?:\n[ \t]+[^\n]*)*"
        frontmatter, count = re.subn(pattern, lambda _: line, frontmatter, count=1, flags=re.M)
        if not count:
            frontmatter += "\n" + line
    instructions = payload.get("instructions", payload.get("mandate"))
    if "instructions" in payload or "mandate" in payload:
        if not isinstance(instructions, str) or not instructions.strip():
            raise ValueError("Mandate must not be empty")
        body = replace_instructions(body, instructions.strip())
    return f"---\n{frontmatter}\n---{body}"


WRITE_ROUTES = {
    "board/stage": "keep",
    "board/status": "keep",
    "roadmap_studio/approve": "keep",
    "roadmap_studio/hold": "keep",
    "roadmap_studio/revise": "keep",
    "roadmap_studio/drop": "keep",
    "roadmap_studio/reorder": "keep",
    "roadmap_studio/pin": "keep",
    "note": "proxy",
    "sentinel/ack": "keep",
    "sentinel/issue": "keep",
    "intent/capture": "keep",
    "roles/create": "keep",
    "roles/charter/update": "keep",
    "roles/ops/update": "keep",
    "dispatch": "hide",
    "approve": "hide",
    "kill": "hide",
    "worktrees/clean": "hide",
    "architect-map/view-pref": "hide",
    "graph/refresh": "hide",
    "tools/install": "hide",
}
