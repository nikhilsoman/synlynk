import hashlib
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
ATTRIBUTION_FOOTER = (
    "\n---\n"
    "*Forked from [superpowers](https://github.com/obra/superpowers) 5.1.0, "
    "unmodified.*\n"
)


def test_brainstorming_skill_is_verbatim_upstream_with_footer():
    skill_path = REPO_ROOT / "skills" / "synlynk" / "brainstorming" / "SKILL.md"
    content = skill_path.read_text(encoding="utf-8")

    assert content.endswith(ATTRIBUTION_FOOTER)
    upstream_content = content[: -len(ATTRIBUTION_FOOTER)]
    assert hashlib.sha256(upstream_content.encode()).hexdigest() == (
        "bba47904a7f6bbee3bf8a107ebbe84e65d392be683bbb898ded736b29e415f90"
    )
