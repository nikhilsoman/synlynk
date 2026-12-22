import pytest


@pytest.mark.parametrize("status", ["proposed", "approved", "implemented", "superseded", "abandoned"])
def test_valid_front_matter(tmp_path, status):
    from synlynk.doc_status import parse, validate

    path = tmp_path / "doc.md"
    path.write_text(
        f"---\nstatus: {status} # current state\ngoal: goal-12345678\n"
        "supersedes:\n  - docs/old.md\n"
        "code_refs: [synlynk/cli.py, 'tests/test_cli.py']\n---\n# Body\n",
        encoding="utf-8",
    )
    assert parse(path) == {
        "status": status,
        "goal": "goal-12345678",
        "supersedes": ["docs/old.md"],
        "code_refs": ["synlynk/cli.py", "tests/test_cli.py"],
    }
    assert validate(path) == []


@pytest.mark.parametrize(
    ("content", "errors"),
    [
        ("# No header\n", ["Missing status"]),
        ("---\ngoal: goal-12345678\n---\n", ["Missing status"]),
        ("---\nstatus: draft\n---\n", ["Invalid status"]),
        ("---\nstatus: [approved]\n---\n", ["Invalid status"]),
        (
            "---\nstatus: approved\nextra: value\nsupersedes: old.md\ncode_refs: cli.py\n---\n",
            ["Unknown key: extra", "supersedes must be a list", "code_refs must be a list"],
        ),
        ("---\nstatus: approved\n", ["Unterminated front matter"]),
        ("---\nstatus: approved\ninvalid line\n---\n", ["Malformed front matter"]),
        ("---\nstatus: approved\ncode_refs: [cli.py\n---\n", ["Malformed front matter"]),
        (
            "---\nstatus: approved\ncode_refs: [cli.py]\n  - other.py\n---\n",
            ["Malformed front matter"],
        ),
    ],
)
def test_validation_errors(tmp_path, content, errors):
    from synlynk.doc_status import validate

    path = tmp_path / "doc.md"
    path.write_text(content, encoding="utf-8")
    actual = validate(path)
    assert len(actual) == len(errors)
    assert all(any(message.startswith(error) for message in actual) for error in errors)
