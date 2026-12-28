from pathlib import Path

from synlynk.decision_paths import rewrite_decision_paths


def test_rewrite_decision_paths_updates_only_leaky_records(tmp_path: Path):
    decisions = tmp_path / "project-docs" / "decisions"
    decisions.mkdir(parents=True)
    clean = decisions / "clean.md"
    leaky = decisions / "leaky.json"
    clean.write_text("docs/design.md\n", encoding="utf-8")
    leaky.write_text(
        '{"link": "file:///Users/example/dev/synlynk/docs/design.md"}\n',
        encoding="utf-8",
    )

    assert rewrite_decision_paths(decisions) == 1
    assert clean.read_text(encoding="utf-8") == "docs/design.md\n"
    assert leaky.read_text(encoding="utf-8") == '{"link": "docs/design.md"}\n'
