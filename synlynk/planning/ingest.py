"""Safe parsing of role directives in tracker comments."""
from dataclasses import dataclass
import re

ROLES = {'tpm','architect','dev','qa','pm','designer','marketing'}
@dataclass(frozen=True)
class RoleDirective:
    role: str
    instruction: str
    author: str
    authorized: bool

def parse_role_directive(body, *, author, owner):
    lines = []
    fence = None
    for line in (body or "").splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        else:
            lines.append(line)
    match = re.search(r"(?im)^[ \t]*@([\w-]+)[ \t]+(\S.*)$", "\n".join(lines))
    if not match: return None
    handle = match.group(1).lower()
    role = handle.rsplit('-', 1)[-1] if handle.startswith('synlynk-') else handle
    if role not in ROLES: return None
    return RoleDirective(role, match.group(2).strip(), author, bool(owner) and author == owner)
