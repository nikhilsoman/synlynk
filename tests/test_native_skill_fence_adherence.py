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


def test_codex_rejects_markerless_and_reversed_fence():
    prose_lines = [
        line for line in managed_fence_text().splitlines() if not line.startswith("<!--")
    ]
    markerless_in_order = "\n".join(prose_lines)
    markerless_reversed = "\n".join(reversed(prose_lines))

    for malformed in (markerless_in_order, markerless_reversed):
        codex = adherence_check("codex", malformed)
        assert codex["ok"] is False
        assert codex["soft"] is False
        assert codex["missing"]

        for harness in ("claude", "agy", "grok", "local"):
            soft_result = adherence_check(harness, malformed)
            assert soft_result["ok"] is True
            assert soft_result["soft"] is True
            assert soft_result["missing"]


def test_codex_rejects_reordered_or_noncontiguous_marked_fence():
    lines = managed_fence_text().splitlines()
    start_marker, body, end_marker = lines[0], lines[1:-1], lines[-1]

    reversed_inside_markers = "\n".join([start_marker, *reversed(body), end_marker])
    noncontiguous_inside_markers = "\n".join([start_marker, body[0], "interleaved line", *body[1:], end_marker])
    missing_end_marker = "\n".join([start_marker, *body])

    for malformed in (reversed_inside_markers, noncontiguous_inside_markers, missing_end_marker):
        codex = adherence_check("codex", malformed)
        assert codex["ok"] is False
        assert codex["soft"] is False
        assert codex["missing"]

        for harness in ("claude", "agy", "grok", "local"):
            soft_result = adherence_check(harness, malformed)
            assert soft_result["ok"] is True
            assert soft_result["soft"] is True
            assert soft_result["missing"]
