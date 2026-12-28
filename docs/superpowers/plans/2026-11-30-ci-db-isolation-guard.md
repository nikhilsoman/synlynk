---
status: implemented
---

# Faster database-isolation guard implementation plan

> **For agentic workers:** Use superpowers:executing-plans and TDD.

**Goal:** Reduce repeated AST source extraction cost without changing findings.

**Architecture:** Cache the parser's newline-separated UTF-8 source lines per
file and extract segments by AST byte offsets, matching `ast.get_source_segment`.

**Tech Stack:** Python 3.10+, ast, pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-ci-db-isolation-guard-design.md`

## Global Constraints

- Preserve current detection policy, ordering, errors, matrix and coverage.
- Preserve Unicode byte offsets, LF, CRLF, CR, form feed and missing positions.

## Review Focus

- Multibyte characters before and inside AST segments.
- Multiline segments with all supported newline forms and form feeds.
- Missing end positions return None.
- Fixture and global-fixture behavior remains unchanged.
- Synthetic real offenders and the full repository yield the same findings.

### Task 1: Cached source extraction

**Files:** Modify `tests/test_db_isolation_hygiene.py`.

**Interfaces:** `_SourceSegments(source: str).get(node: ast.AST) -> str | None`;
guard consumes the cached extractor once per file.

- [ ] Add tests comparing extracted segments to the stdlib for all review-focus
  inputs and tests comparing real and synthetic guard findings to a captured
  baseline. Add a test that repeated extraction does not re-split the source.
- [ ] Run the new tests; verify the cache requirement fails before implementation.
- [ ] Implement cached extraction and wire all guard extraction sites to it.
- [ ] Run the full guard tests and compare baseline/new offender lists.
- [ ] Benchmark the guard on Python 3.10 and 3.12, then run appropriate CI checks.
- [ ] Review the diff and commit with the Codex trailer.
