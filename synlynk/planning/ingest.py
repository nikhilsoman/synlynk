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
    clean = re.sub(r'```.*?```', '', body or '', flags=re.S)
    match = re.search(r'(?im)^\s*@([\w-]+)\s+(.+?)\s*$', clean)
    if not match: return None
    handle = match.group(1).lower()
    role = handle.rsplit('-', 1)[-1] if handle.startswith('synlynk-') else handle
    if role not in ROLES: return None
    return RoleDirective(role, match.group(2).strip(), author, author == owner)
