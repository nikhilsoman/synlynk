"""T27 pilot: the skill pack carries the managed fence, and Codex must follow it.

Other harnesses fail soft. This file does not install skills or touch instruction files.
"""
from pathlib import Path

from synlynk.native_skill_fence import adherence_check, managed_fence_text


PACK = Path("skills/synlynk/following-the-fence/SKILL.md")


def test_skill_pack_carries_managed_fence_text():
    text = managed_fence_text()
    body = PACK.read_text()
    assert "<!-- synlynk:native-skill-fence -->" in text
    assert "skills/synlynk/using-synlynk" in text
    assert "Do not commit to main." in text
    for phase in ("ideate", "build", "operate", "sustain"):
        assert phase in text
    assert text in body


def test_codex_adherence_requires_the_fence():
    text = PACK.read_text()
    followed = adherence_check("codex", text)
    assert followed["ok"] is True
    assert followed["soft"] is False
    assert followed["missing"] == []

    missed = adherence_check("codex", "no fence here")
    assert missed["ok"] is False
    assert missed["soft"] is False
    assert missed["missing"]


def test_non_codex_adherence_fails_soft():
    for harness in ("claude", "agy", "grok", "local"):
        result = adherence_check(harness, "")
        assert result["ok"] is True
        assert result["soft"] is True
        assert result["harness"] == harness
