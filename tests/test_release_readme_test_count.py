import pytest

from synlynk.release_readme import sync_readme_for_release, validate_readme_for_release


@pytest.mark.parametrize(
    "body",
    ["42 tests collected.", "41 tests collected.", "42 tests collected!"],
    ids=["matching", "stale-count", "edited-format"],
)
def test_check_docs_validates_generated_test_count(tmp_path, body):
    (tmp_path / "README.md").write_text(
        f"<!-- test-count:start -->\n{body}\n<!-- test-count:end -->\n"
    )
    findings = validate_readme_for_release(
        str(tmp_path), "1.0.0", collected_test_count=42, check_docs=True
    )
    assert any(f.check == "test_count" for f in findings) == (body != "42 tests collected.")


@pytest.mark.parametrize("dry_run", [True, False])
def test_sync_regenerates_entire_test_count_block(tmp_path, dry_run):
    readme = tmp_path / "README.md"
    original = "Before\n<!-- test-count:start -->\nStale text\n<!-- test-count:end -->\nAfter\n"
    readme.write_text(original)
    expected = original.replace("Stale text", "42 tests collected.")

    result = sync_readme_for_release(str(tmp_path), "1.0.0", 42, dry_run=dry_run)

    if dry_run:
        assert result == expected
        assert readme.read_text() == original
    else:
        assert result is True
        assert readme.read_text() == expected
