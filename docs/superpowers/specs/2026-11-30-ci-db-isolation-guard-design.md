---
status: proposed
---

# Faster database-isolation test guard

## Intent

Reduce the Python 3.10 CI critical path while preserving the existing database
isolation guard and required Python-version matrix. Tracked by #3079 and #5608.

## Evidence

On PR #5600, the guard took 130.72s on Python 3.10 and 3.49s on 3.12. On the
same local checkout it took 23.83s and 6.82s respectively. A throwaway 3.10
experiment with a faster line splitter took 4.32s with the same zero-offender
result. It is evidence of repeated source extraction cost, not a proposed patch.

## Requirements

- Split each source file into lines at most once for repeated AST source-segment
  extraction; preserve `ast.get_source_segment` behavior for Unicode byte
  offsets, LF, CRLF, CR, form feeds, missing positions, and multiline nodes.
- Preserve the existing detection policy, output order, fixture and marker
  handling, and errors; do not skip whole files merely to speed up the test.
- Preserve both Python 3.10 and 3.12 required checks, `-n 4`, and coverage.
- Do not change the global-fixture detection policy in this performance fix;
  its assumption that an existing conftest supplies isolation is a separate
  correctness question and must not silently become weaker.

## Verification

Compare the old and new offender lists on the real suite and synthetic cases
covering isolated and unisolated calls, fixtures, multiline Unicode source,
all relevant line endings, missing positions and AST byte offsets. Run the
guard on both Python 3.10 and 3.12 and record elapsed times; compare the full
CI matrix on the PR, without treating individual test durations as additive
wall-clock savings. Instrument packaging and upgrade tests separately if their
latency remains material; they are not modified in this change.
