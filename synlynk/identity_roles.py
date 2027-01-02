"""Project-declared identity roles for GitHub App provisioning (.synlynk/roles.yaml).

Distinct from _ROLE_PERMISSION_DEFAULTS (agent permission scopes) and the
stories.role taxonomy column — see docs/superpowers/plans/2026-07-24-agent-github-identity-design.md
"Naming Collision" section.
"""

import os

DEFAULT_ROLES = ("dev", "qa")

ROLES_YAML_PATH = os.path.join(".synlynk", "roles.yaml")


def load_declared_roles(repo_root=".") -> list:
    """Read .synlynk/roles.yaml's flat `roles:` list or mapping; fall back to DEFAULT_ROLES."""
    path = os.path.join(repo_root, ROLES_YAML_PATH)
    if not os.path.exists(path):
        return list(DEFAULT_ROLES)
    try:
        with open(path) as fh:
            lines = fh.readlines()
    except OSError:
        return list(DEFAULT_ROLES)
    roles = []
    in_roles_block = False
    for line in lines:
        stripped = line.strip()
        if stripped == "roles:":
            in_roles_block = True
            continue
        if in_roles_block:
            if stripped.startswith("- "):
                roles.append(stripped[2:].strip())
            elif stripped.endswith(":") and not stripped.startswith("#"):
                indent = len(line) - len(line.lstrip())
                if indent == 2:
                    roles.append(stripped[:-1].strip())
                elif indent == 0:
                    break
            elif stripped and not stripped.startswith("#"):
                indent = len(line) - len(line.lstrip())
                if indent == 0:
                    break
    return roles if roles else list(DEFAULT_ROLES)


def write_declared_roles(roles: list) -> None:
    """Write .synlynk/roles.yaml as a flat `roles:` list. Overwrites any existing file."""
    os.makedirs(".synlynk", exist_ok=True)
    lines = ["roles:\n"] + [f"  - {role}\n" for role in roles]
    with open(ROLES_YAML_PATH, "w") as fh:
        fh.writelines(lines)


def record_role_installation(role: str, installation_id: int, repo_root=".") -> None:
    """Upsert one installation while retaining existing role declarations."""
    import re
    from pathlib import Path
    from synlynk.graph_generation import atomic_write_text

    path = Path(repo_root) / ROLES_YAML_PATH
    text = path.read_text(encoding="utf-8") if path.exists() else "roles:\n"
    lines = text.splitlines()
    try:
        start = lines.index("roles:") + 1
    except ValueError:
        lines.append("roles:")
        start = len(lines)
    end = next((i for i in range(start, len(lines))
                if re.match(r"^[^ #\s].*:", lines[i])), len(lines))
    role_line = re.compile(rf"\s*(?:- {re.escape(role)}|{re.escape(role)}:)\s*$")
    for index in range(start, end):
        if not role_line.fullmatch(lines[index]):
            continue
        lines[index] = f"  {role}:"
        for setting in range(index + 1, end):
            if lines[setting].strip() and not lines[setting].startswith("    "):
                break
            if lines[setting].startswith("    installation_id:"):
                lines[setting] = f"    installation_id: {installation_id}"
                break
        else:
            setting = end
        if setting >= len(lines) or not lines[setting].startswith("    installation_id:"):
            lines.insert(index + 1, f"    installation_id: {installation_id}")
        break
    else:
        lines[end:end] = [f"  {role}:", f"    installation_id: {installation_id}"]
    # YAML cannot mix a sequence and mapping in the same roles block.
    for index in range(start, len(lines)):
        if re.match(r"^[^ #\s].*:", lines[index]):
            break
        if match := re.fullmatch(r"  - ([a-z0-9-]+)", lines[index]):
            lines[index] = f"  {match[1]}:"
    atomic_write_text(path, "\n".join(lines) + "\n")
