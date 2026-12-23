import pytest


@pytest.mark.parametrize(
    "status",
    [
        "proposed",
        "approved",
        "implemented",
        "superseded",
        "abandoned",
        "live-intent",
        "future-intent",
        "retired",
    ],
)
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
            ["Unknown key: extra", "code_refs must be a list"],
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


@pytest.mark.parametrize("content", [
    "---\nstatus: Approved\nsupersedes: old.md\n---\n",
    "\ufeff---\r\nstatus: approved\r\n---\r\n",
])
def test_accepted_variants(tmp_path, content):
    from synlynk.doc_status import validate
    path = tmp_path / "doc.md"
    path.write_bytes(content.encode("utf-8"))
    assert validate(path) == []


def test_header_edge_cases(tmp_path):
    from synlynk.doc_status import validate
    path = tmp_path / "doc.md"
    for content, error in [
        ("---\nstatus: approved\ngoal: wrong\n---\n", "Invalid goal"),
        ("---\nstatus: approved\nstatus: proposed\n---\n", "Malformed front matter"),
        ("---\nordinary text\n", "Malformed front matter"),
    ]:
        path.write_text(content)
        assert any(item.startswith(error) for item in validate(path))
    path.write_text("---\nstatus: approved\n" + "x" * 200 + ": value\n---\n")
    assert len(validate(path)[0].removeprefix("Unknown key: ")) <= 60
