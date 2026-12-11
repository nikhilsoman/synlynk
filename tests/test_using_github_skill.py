from pathlib import Path


SKILL_PATH = Path("skills/synlynk/using-github/SKILL.md")


def test_using_github_skill_documents_required_gates():
    assert SKILL_PATH.is_file()

    content = SKILL_PATH.read_text()
    lines = content.splitlines()

    assert lines[0] == "---"
    assert "name: using-github" in lines
    assert any(line.startswith("description: Use before") for line in lines)

    required_guidance = [
        "synlynk gh --role <role> --",
        "Personal GitHub Token Is Strictly Off-Limits",
        "synlynk pr check",
        "Cross-Harness and Model Review",
        "gh pr review --approve",
        "synlynk policy check-merge --role <role>",
        "--requires-gh-write",
        "at most two",
    ]
    for guidance in required_guidance:
        assert guidance in content
