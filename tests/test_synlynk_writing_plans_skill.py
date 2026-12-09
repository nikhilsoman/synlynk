from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL_PATH = ROOT / "skills" / "synlynk" / "writing-plans" / "SKILL.md"


def test_writing_plans_skill_contains_governs_linkage_before_file_structure():
    content = SKILL_PATH.read_text(encoding="utf-8")

    linkage = """## synlynk GOVERNS Linkage

Once this plan is committed, generate GOVERNS-linked stories for every task immediately
and autonomously — this does not require separate user approval. The milestone/
release-proposal review (Roadmap Studio) is the approval gate, and it acts granularly
on these stories (approve/hold/revise/drop/reorder/pin) — they must already exist for
that review to have anything to act on. Approval gates *dispatch* of a story, not its
creation. Every dispatched job behind this plan must be linked to a GOVERNS goal/story;
`synlynk pr check` and dispatch preflight enforce this gate.
"""

    assert linkage in content
    assert content.index("## Scope Check") < content.index(linkage)
    assert content.index(linkage) < content.index("## File Structure")
    assert content.endswith(
        "\n---\n"
        "*Forked from [superpowers](https://github.com/obra/superpowers) 5.1.0; "
        "synlynk GOVERNS Linkage section added.*\n"
    )
