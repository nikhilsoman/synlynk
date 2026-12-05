"""Bounded, observe-only receipt observations for structured harness output.

Spec: ``docs/superpowers/specs/2026-12-04-structured-receipt-evidence-design.md``
Plan: ``docs/superpowers/plans/2026-12-04-structured-receipt-evidence.md`` (Task 1)

This module records *truthful observations* of receipt markers in a captured
harness artifact.  It is deliberately not a trust decision:

* It never returns ``first_observed`` or ``late_observed``.  Claude's current
  ``--output-format json`` capture is terminal-only, so first-output timing
  cannot be reconstructed from it at all.
* Captured logs and prompts live in the job's own writable worktree, so even a
  matching marker is non-adversarial diagnostic evidence, never proof.
* Ambiguous, malformed, oversized or unsupported artifacts are
  ``unverifiable`` — never ``absent`` and never a match.
* Nothing from the artifact's text is placed in the returned reason or payload.

The legacy ``_check_task_receipt`` / ``_check_instruction_receipt`` statuses in
``synlynk.jobs`` remain authoritative for existing gates and are untouched by
this module.
"""

import json
import re
from typing import Optional, Union

PARSER_VERSION = "claude-terminal-v1"

#: Classifications this parser can emit.  A terminal-only capture cannot
#: establish ordering, so ``first_observed``/``late_observed`` are absent by
#: construction.  Any future gate consuming these must enumerate every value
#: and fail closed, treating ``unverifiable`` at least as restrictively as
#: ``absent`` and conflicting markers at least as restrictively as
#: ``mismatch``.
TASK_CLASSIFICATIONS = frozenset({"final_only", "absent", "mismatch", "unverifiable"})

#: Instruction observations are a separate dimension from task evidence and
#: never upgrade (or are upgraded by) it.
INSTRUCTION_OBSERVATIONS = frozenset(
    {"matching", "mismatch", "none", "absent", "unverifiable", "not_applicable"}
)

# Bounds.  Streamed capture is future work: over-limit input is rejected rather
# than truncated, because a truncated artifact cannot support any outcome.
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_LINE_BYTES = 8 * 1024 * 1024
MAX_RESULT_TEXT_BYTES = 4 * 1024 * 1024

_TASK_MARKER = "SYNLYNK_TASK_RECEIVED:"
_INSTRUCTION_MARKER = "SYNLYNK_INSTRUCTION_VERSION:"

_DIGEST_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_TASK_LINE_RE = re.compile(r"\A" + _TASK_MARKER + r"[ \t]+([0-9A-Za-z]+)\Z")
_INSTRUCTION_LINE_RE = re.compile(
    r"\A" + _INSTRUCTION_MARKER + r"[ \t]+([0-9A-Za-z<][0-9A-Za-z._+\-<>]*)\Z"
)
_FENCE_RE = re.compile(r"\A(?:```|~~~)")

_MISSING = object()


def _observation(
    task_classification: str,
    reason: str,
    *,
    source_shape: str = "unknown",
    instruction_observation: str = "unverifiable",
    task_marker_count: int = 0,
    duplicate_task_markers: bool = False,
) -> dict:
    return {
        "parser_version": PARSER_VERSION,
        "task_classification": task_classification,
        "reason": reason,
        "source_shape": source_shape,
        "instruction_observation": instruction_observation,
        "task_marker_count": task_marker_count,
        "duplicate_task_markers": duplicate_task_markers,
        # Terminal-only capture does not cover process start, so no first/late
        # claim is ever available from this parser.
        "capture_covers_start": False,
    }


def _strip_single_bold_pair(line: str) -> str:
    """Removes at most one matched pair of Markdown bold delimiters."""
    for delim in ("**", "__"):
        if (
            len(line) > 2 * len(delim)
            and line.startswith(delim)
            and line.endswith(delim)
            and delim not in line[len(delim) : -len(delim)]
        ):
            return line[len(delim) : -len(delim)].strip()
    return line


def _receipt_lines(text: str):
    """Yields candidate receipt lines from result text, outside code fences.

    Fenced blocks, quotations, list framing, prose and links are excluded by
    requiring a complete line that is nothing but the marker (optionally
    wrapped in a single matched pair of bold delimiters).
    """
    in_fence = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or not line:
            continue
        yield _strip_single_bold_pair(line)


def _classify_task_markers(result_text: str, expected_task: str):
    matching = 0
    conflicting = 0
    for line in _receipt_lines(result_text):
        match = _TASK_LINE_RE.match(line)
        if not match:
            continue
        digest = match.group(1)
        if digest == expected_task:
            matching += 1
        elif _DIGEST_RE.match(digest):
            # A complete marker line carrying a different 64-hex digest.
            conflicting += 1
        # Anything else (partial hash, non-hex token) is not a complete
        # receipt marker and is deliberately ignored.
    if matching and conflicting:
        return "unverifiable", "conflicting_markers", matching
    if matching:
        return "final_only", "final_result_marker", matching
    if conflicting:
        return "mismatch", "wrong_digest", 0
    return "absent", "no_marker_in_result", 0


def _observe_instruction(result_text: str, expected_instruction: Optional[str]) -> str:
    if not expected_instruction:
        return "not_applicable"
    values = []
    for line in _receipt_lines(result_text):
        match = _INSTRUCTION_LINE_RE.match(line)
        if match:
            values.append(match.group(1))
    if not values:
        return "absent"
    if any(value == expected_instruction for value in values):
        return "matching"
    if values[-1].lower() == "none":
        return "none"
    return "mismatch"


def _decode(raw: Union[bytes, bytearray, str]) -> Optional[str]:
    if isinstance(raw, str):
        return raw
    try:
        return bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return None


def _find_terminal_candidates(text: str):
    """Returns (candidates, error_reason).

    Scans complete physical lines for single-line JSON objects, using a JSON
    decoder rather than a regex.  A line that looks like the start of a JSON
    object but does not decode is a malformed candidate (this also covers
    truncated objects and unsupported multi-line JSON); ordinary non-JSON
    noise is ignored.  JSON shape is not authentication: noise on a merged
    stdout/stderr stream can forge a result-shaped line, which is exactly why
    more than one candidate is ambiguous rather than trusted.
    """
    candidates = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        if len(stripped.encode("utf-8", "surrogatepass")) > MAX_LINE_BYTES:
            return [], "line_too_large"
        try:
            obj = json.loads(stripped)
        except ValueError:
            return [], "malformed_json_candidate"
        if isinstance(obj, dict) and obj.get("type") == "result":
            candidates.append(obj)
    return candidates, None


def classify_claude_receipts(
    raw: Union[bytes, bytearray, str, None],
    expected_task: Optional[str],
    expected_instruction: Optional[str] = None,
) -> dict:
    """Observes receipt markers in a captured Claude terminal JSON artifact.

    Returns a dict with ``task_classification`` (one of
    :data:`TASK_CLASSIFICATIONS`), ``reason``, ``source_shape``,
    ``instruction_observation`` (one of :data:`INSTRUCTION_OBSERVATIONS`) and
    ``parser_version``.  No artifact content is included in the result.
    """
    if not raw:
        return _observation("unverifiable", "empty_input")
    total_bytes = (
        len(raw.encode("utf-8", "surrogatepass")) if isinstance(raw, str) else len(raw)
    )
    if total_bytes > MAX_TOTAL_BYTES:
        return _observation("unverifiable", "input_too_large")
    if not expected_task or not _DIGEST_RE.match(expected_task):
        return _observation("unverifiable", "invalid_expected_digest")

    text = _decode(raw)
    if text is None:
        return _observation("unverifiable", "invalid_utf8")

    candidates, error_reason = _find_terminal_candidates(text)
    if error_reason:
        return _observation("unverifiable", error_reason)
    if not candidates:
        return _observation("unverifiable", "no_terminal_result")
    if len(candidates) > 1:
        return _observation("unverifiable", "multiple_terminal_candidates")

    terminal = candidates[0]
    is_error = terminal.get("is_error", _MISSING)
    if is_error is True:
        return _observation("unverifiable", "error_terminal_result")
    if is_error is not False:
        # Missing or non-boolean: an unknown schema, not a success.
        return _observation("unverifiable", "unsupported_schema")
    subtype = terminal.get("subtype")
    if not isinstance(subtype, str):
        return _observation("unverifiable", "unsupported_schema")
    if subtype != "success":
        return _observation("unverifiable", "error_terminal_result")
    result_text = terminal.get("result")
    if not isinstance(result_text, str):
        return _observation("unverifiable", "unsupported_schema")
    if len(result_text.encode("utf-8", "surrogatepass")) > MAX_RESULT_TEXT_BYTES:
        return _observation("unverifiable", "result_text_too_large")

    classification, reason, matching = _classify_task_markers(result_text, expected_task)
    return _observation(
        classification,
        reason,
        source_shape="claude_terminal_json",
        instruction_observation=_observe_instruction(result_text, expected_instruction),
        task_marker_count=matching,
        duplicate_task_markers=matching > 1,
    )
