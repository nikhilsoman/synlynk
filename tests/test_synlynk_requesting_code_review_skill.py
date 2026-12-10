from pathlib import Path


SKILL_PATH = Path("skills/synlynk/requesting-code-review/SKILL.md")
REQUIREMENT_HEADING = "## synlynk Cross-Harness+Model Review Requirement"


def test_requesting_code_review_skill_includes_synlynk_review_requirement():
    content = SKILL_PATH.read_text()

    assert content.count(REQUIREMENT_HEADING) == 1
    assert content.index("## How to Request") < content.index(REQUIREMENT_HEADING)
    assert content.index(REQUIREMENT_HEADING) < content.index("## Example")
    assert "differ from the implementer in both harness *and* model" in content
    assert "`synlynk pr check`" in content
    assert "The reviewer's own dispatched job performs the merge itself" in content
    assert content.endswith(
        "*Forked from [superpowers](https://github.com/obra/superpowers) 5.1.0; "
        "synlynk Cross-Harness+Model Review Requirement section added.*\n"
    )
