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
  ``unverifiable`` — never ``absent`` and never a match.  That includes a
  terminal object that repeats a key (two ``result`` fields, say): the decoder
  refuses it rather than silently taking the last duplicate.
* Nothing from the artifact's text is placed in the returned reason or payload.

Markers inside code fences, indented code blocks and list/blockquote framing
are *excluded from evidence entirely* by spec — they are quotations of a
receipt, not a receipt.  Excluded is not the same as conflicting: a fenced
wrong digest must not downgrade a genuine marker observed outside the fence to
``unverifiable`` (reviewer finding A, QA job-e1abdf9c, dispositioned as
no-change).  Admitting excluded content as a conflict signal would let any
artifact that merely quotes a digest — a pasted transcript, a docs excerpt —
destroy real evidence.  Conflict detection therefore applies only to complete
marker lines that are themselves observable.  Ambiguous container/fence
boundaries stay hidden, which can yield ``absent`` but never a match.

The legacy ``_check_task_receipt`` / ``_check_instruction_receipt`` statuses in
``synlynk.jobs`` remain authoritative for existing gates and are untouched by
this module.
"""

import json
import re
from typing import Optional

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
#
# ``MAX_LINE_BYTES`` deliberately equals ``MAX_TOTAL_BYTES``: Claude's terminal
# JSON envelope is a single physical line, so the entire accepted artifact can
# legitimately *be* one line.  Any tighter per-line bound would reject valid
# captures.  The per-line check is therefore belt-and-braces only — it bounds
# JSON-decoding work on a pathological line if the two limits ever diverge, and
# is unreachable while they are equal.  Lower it only together with a streamed
# (chunked) reader that does not need the whole line in memory.
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_LINE_BYTES = 8 * 1024 * 1024
MAX_RESULT_TEXT_BYTES = 4 * 1024 * 1024

#: Capture types this parser accepts.  Anything else is ``unverifiable`` with
#: an ``unsupported_input_type`` reason rather than a raised exception, so a
#: caller mis-wiring the seam cannot crash a job or leak the object's content.
_SUPPORTED_RAW_TYPES = (str, bytes, bytearray, memoryview)

_TASK_MARKER = "SYNLYNK_TASK_RECEIVED:"
_INSTRUCTION_MARKER = "SYNLYNK_INSTRUCTION_VERSION:"

#: The expected digest is always produced lowercase by synlynk itself.
_DIGEST_RE = re.compile(r"\A[0-9a-f]{64}\Z")
#: Digest *shape* in any hex case.  A complete marker line carrying a 64-hex
#: token that is not the expected digest is a wrong digest (``mismatch``), not
#: "no marker at all" — case must not downgrade that to ``absent``.
_HEX64_SHAPE_RE = re.compile(r"\A[0-9a-fA-F]{64}\Z")
_TASK_LINE_RE = re.compile(r"\A" + _TASK_MARKER + r"[ \t]+([0-9A-Za-z]+)\Z")
_INSTRUCTION_LINE_RE = re.compile(
    r"\A" + _INSTRUCTION_MARKER + r"[ \t]+([0-9A-Za-z<][0-9A-Za-z._+\-<>]*)\Z"
)
#: Container markers: list items (-, *, +, ordered) and blockquotes (>).
#: Must have 0-3 leading spaces. Blockquotes can be nested (> >, > > >, etc).
#: Ordered-list markers accept both CommonMark delimiters, ``N.`` and ``N)``:
#: treating only ``N.`` as a container let a fence opened on a ``1) ``` `` line
#: fail to open at all, exposing the marker quoted inside it as evidence.
#: If a fence delimiter appears on a line after stripping but the original line
#: has a container marker, the fence is inside the container and should be treated
#: as content, not a top-level fence.
_CONTAINER_MARKER_RE = re.compile(
    r"\A(?: {0,3}(?:[-*+]|(?:>[ \t]*)+|(?:\d+[.)])))(?:[ \t]|$)"
)
#: One container prefix, stripped repeatedly so mixed/nested framing such as
#: ``> - ``` `` or ``> > ``` `` reduces to its content.  Blockquote markers need
#: no following space; list markers do (so a thematic break like ``---`` is
#: never mistaken for list framing).
#:
#: Exactly *one* container level per match, so repeated stripping also counts
#: nesting depth: ``> > ``` `` is depth 2, not depth 1.  Collapsing nesting to a
#: boolean let a delimiter in a deeper blockquote close an outer fence (QA
#: finding 1, PR #5750), which made the real closer open a fresh fence and
#: swallow a genuine marker printed outside every container.
_CONTAINER_PREFIX_RE = re.compile(
    r"\A {0,3}(?:>[ \t]*|(?:[-*+]|\d+[.)])(?:[ \t]+|\Z))"
)
#: Fenced code block delimiter: matches a line starting with 3+ identical backticks or tildes,
#: optionally followed by info string or trailing whitespace only.
#: Captures the delimiter type (char), count, and any trailing content.
_FENCE_DELIM_RE = re.compile(r"\A(`{3,}|~{3,})(?:[ \t]*(?P<info>\S.*))?[ \t]*\Z")
#: A Markdown indented code block (tab, or four or more spaces).  Its content
#: is a quotation of a line, not the line itself.
_INDENTED_CODE_RE = re.compile(r"\A(?: {0,3}\t| {4,})")
#: Characters ``str.splitlines()`` treats as line breaks but JSON, and this
#: parser's "complete physical line" notion, do not.
_NON_NEWLINE_BREAKS_RE = re.compile("[\v\f\x1c\x1d\x1e\x85  ]")

_MISSING = object()


class _DuplicateJSONKey(ValueError):
    """Raised when a decoded JSON object repeats a key.

    Carries no key name or value: nothing from the artifact may reach a
    reason string or payload.
    """


def _reject_duplicate_keys(pairs):
    """``object_pairs_hook`` that refuses any object with a repeated key.

    ``json.loads`` otherwise keeps the *last* duplicate silently, so an
    envelope with two ``result`` keys resolves to whichever the producer wrote
    last and reversing their order flips the observation (QA finding 2, PR
    #5750).  Such an artifact is ambiguous, and ambiguous evidence must be
    ``unverifiable`` — never a match and never ``absent``.  The hook runs for
    every object, so nested objects are covered too.  It is bounded by the
    decoder itself: each object's pairs are inspected once, with a ``set`` of
    its own keys, and the first duplicate aborts the decode.
    """
    seen = set()
    for key, _value in pairs:
        if key in seen:
            raise _DuplicateJSONKey("duplicate key in JSON object")
        seen.add(key)
    return dict(pairs)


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


def _physical_lines(text: str):
    """Splits *text* on newline only.

    ``str.splitlines()`` also breaks on U+2028, U+2029, U+0085 and the
    vertical-tab/form-feed/information-separator range.  JSON does not: those
    characters are ordinary content inside a JSON string, and Node's
    ``JSON.stringify`` (which produces Claude's capture) emits U+2028/U+2029
    raw.  Splitting on them would cut a single valid envelope line in half —
    reported as ``malformed_json_candidate`` — and would also let a marker
    that is not on its own newline-delimited line read as a complete line.
    """
    for line in text.split("\n"):
        yield line[:-1] if line.endswith("\r") else line


def _split_container_prefixes(raw_line: str) -> tuple:
    """Returns ``(content, depth)`` for *raw_line*.

    *content* is *raw_line* with every leading list-item/blockquote prefix
    removed; *depth* is how many such prefixes were removed, i.e. the line's
    container nesting level (``> > x`` is depth 2).  Depth is what makes fence
    boundaries decidable: a delimiter deeper than the fence's opener is fence
    content, not a closer.
    """
    line = raw_line
    depth = 0
    path = []
    while True:
        match = _CONTAINER_PREFIX_RE.match(line)
        if not match:
            return line, depth, tuple(path)
        stripped = line[match.end():]
        path.append(match.group(0))
        if stripped == line:
            return line, depth, tuple(path)
        line = stripped
        depth += 1



def _receipt_lines(text: str):
    """Yields candidate receipt lines from result text, outside code fences.

    Fenced blocks, indented code blocks, quotations, list framing, prose and
    links are excluded by requiring a complete newline-delimited line that is
    nothing but the marker (optionally wrapped in a single matched pair of bold
    delimiters).

    Fenced code blocks must have matching delimiters: ``` cannot be closed by ~~~,
    and backtick or tilde fences cannot be closed by mismatched counts.

    Fence openers must have 0-3 leading spaces. 4+ spaces or a tab makes the line
    an indented code block, not a fence. Fence closers must not have info strings
    (only trailing whitespace is allowed after the closing delimiter).

    Inside a fence, only a valid matching closer closes it. Other delimiter lines
    are treated as literal content and never open nested fences.

    Fence delimiters that appear on lines with container markers (list items,
    blockquotes) must not appear in marker lines. When a fence opens on a container
    line, any markers inside are treated conservatively: they are hidden to prevent
    false positives from ambiguous container parsing.

    A fence opened on a container line is closed by a matching closer at the
    same container depth (``> ``` `` for a ``> ``` `` opener) or at a shallower
    one — including bare, top-level form — because the enclosing container
    having ended also ends the fence inside it.  A genuine marker printed after
    the container is therefore still observable.  A *deeper* delimiter is fence
    content, never a closer (``> > ``` `` inside a ``> ``` `` fence): closing on
    it made the real closer open a second fence that swallowed the rest of the
    artifact (QA finding 1, PR #5750).  A fence opened at top level is likewise
    not closed by any container-prefixed closer: that pairing is ambiguous, and
    ambiguity stays hidden rather than being promoted to a match.
    """
    # None, or (delimiter_char, delimiter_count, opener_container_depth,
    # opener_container_path).
    active_fence = None
    for raw_line in _physical_lines(text):
        # Check for indented code blocks BEFORE checking for fences.
        # Indented code blocks are 4+ spaces or a tab followed by anything:
        # their content is a quotation, and inside a fence it is plain content.
        if _INDENTED_CODE_RE.match(raw_line):
            continue

        line = raw_line.strip()
        # Container framing (list item / blockquote, possibly nested or mixed)
        # is stripped so a fence delimiter behind it is still seen as a fence.
        # ``depth`` is the line's nesting level, which decides fence pairing.
        in_container = bool(_CONTAINER_MARKER_RE.match(raw_line))
        if in_container:
            stripped_content, depth, path = _split_container_prefixes(raw_line)
            content = stripped_content.strip()
        else:
            content, depth, path = line, 0, ()

        fence_match = _FENCE_DELIM_RE.match(content)
        if fence_match:
            delimiter = fence_match.group(1)
            delim_char = delimiter[0]
            delim_count = len(delimiter)
            info_string = fence_match.group("info")

            if active_fence:
                # We're inside a fence.  It closes only on a matching delimiter
                # type, a long-enough run, no info string (closers carry none),
                # and a container depth no deeper than the opener's.  A deeper
                # delimiter is content inside the fence, not its closer; a
                # shallower one means the enclosing container itself ended,
                # which ends the fence with it.
                closes = (
                    active_fence[0] == delim_char
                    and delim_count >= active_fence[1]
                    and info_string is None
                    and depth <= active_fence[2]
                    and (depth < active_fence[2] or path == active_fence[3])
                )
                if closes:
                    active_fence = None
                # else: treated as literal content; the fence stays open and
                # never opens a nested fence.
            else:
                # Opens a new fence.  Remember the container depth it was
                # opened at, because that decides which closers apply.
                active_fence = (delim_char, delim_count, depth, path)
            continue

        # If we're inside a fence, skip this line
        if active_fence:
            continue

        # Skip empty lines
        if not line:
            continue

        # Skip lines with container markers (list items, blockquotes).
        # These are quotations, not bare marker lines.
        if in_container:
            continue

        # Skip lines that share a physical line with something else
        if _NON_NEWLINE_BREAKS_RE.search(raw_line):
            # Something else shares this physical line, separated only by a
            # character this parser does not treat as a line break.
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
        elif _HEX64_SHAPE_RE.match(digest):
            # A complete marker line carrying a different 64-hex digest, in
            # any hex case.  Case alone must not demote this to ``absent``.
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

    # Detect conflicts: contradictory values in the result.
    # Classify each value:
    # - "matching": matches expected_instruction (case-sensitive)
    # - "none": normalized-to-lowercase equals "none"
    # - "mismatch": everything else
    classifications = []
    for value in values:
        if value == expected_instruction:
            classifications.append("matching")
        elif value.lower() == "none":
            classifications.append("none")
        else:
            classifications.append("mismatch")

    # Detect conflicts: if we have more than one distinct classification,
    # that's a contradiction (e.g., matching + mismatch, or none + mismatch)
    unique_classes = set(classifications)
    if len(unique_classes) > 1:
        return "unverifiable"

    # No conflict: all values fall into the same category
    if classifications[0] == "matching":
        return "matching"
    if classifications[0] == "none":
        return "none"

    # All values are "mismatch". Check for distinct value versions.
    # Identical duplicates remain "mismatch"; distinct versions yield "unverifiable".
    if classifications[0] == "mismatch":
        # Collect all distinct mismatch values (case-sensitive)
        mismatch_values = set(values)
        if len(mismatch_values) > 1:
            return "unverifiable"

    return "mismatch"


def _input_byte_length(raw) -> Optional[int]:
    """Returns the artifact's byte length, or ``None`` for unsupported types."""
    if isinstance(raw, str):
        return len(raw.encode("utf-8", "surrogatepass"))
    if isinstance(raw, (bytes, bytearray)):
        return len(raw)
    if isinstance(raw, memoryview):
        return raw.nbytes
    return None


def _decode(raw) -> tuple:
    """Returns ``(text, error_reason)``; never raises and never echoes input."""
    if isinstance(raw, str):
        return raw, None
    try:
        data = bytes(raw)
    except Exception:
        # e.g. a non-contiguous or non-byte-format buffer.
        return None, "undecodable_input"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "invalid_utf8"


def _find_terminal_candidates(text: str):
    """Returns (candidates, error_reason).

    Scans complete physical lines for single-line JSON objects, using a JSON
    decoder rather than a regex.  A line that looks like the start of a JSON
    object but does not decode is a malformed candidate (this also covers
    truncated objects and unsupported multi-line JSON); ordinary non-JSON
    noise is ignored.  A decodable object that repeats a key anywhere, nested
    objects included, is ``duplicate_json_keys`` — ambiguous, hence
    ``unverifiable`` — rather than silently resolving to the last duplicate.  JSON shape is not authentication: noise on a merged
    stdout/stderr stream can forge a result-shaped line, which is exactly why
    more than one candidate is ambiguous rather than trusted.
    """
    candidates = []
    for line in _physical_lines(text):
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        if len(stripped.encode("utf-8", "surrogatepass")) > MAX_LINE_BYTES:
            return [], "line_too_large"
        try:
            obj = json.loads(stripped, object_pairs_hook=_reject_duplicate_keys)
        except _DuplicateJSONKey:
            # Ambiguous envelope: which value of the repeated key is the real
            # one is unknowable from the artifact.
            return [], "duplicate_json_keys"
        except ValueError:
            return [], "malformed_json_candidate"
        if isinstance(obj, dict) and obj.get("type") == "result":
            candidates.append(obj)
    return candidates, None


def classify_claude_receipts(
    raw: object,
    expected_task: Optional[str],
    expected_instruction: Optional[str] = None,
) -> dict:
    """Observes receipt markers in a captured Claude terminal JSON artifact.

    *raw* is the captured artifact as ``str`` or a byte buffer (``bytes``,
    ``bytearray``, ``memoryview``); any other type is ``unverifiable`` /
    ``unsupported_input_type`` rather than an exception.

    Returns a dict with ``task_classification`` (one of
    :data:`TASK_CLASSIFICATIONS`), ``reason``, ``source_shape``,
    ``instruction_observation`` (one of :data:`INSTRUCTION_OBSERVATIONS`) and
    ``parser_version``.  No artifact content is included in the result.
    """
    if raw is None:
        return _observation("unverifiable", "empty_input")
    if not isinstance(raw, _SUPPORTED_RAW_TYPES):
        return _observation("unverifiable", "unsupported_input_type")
    total_bytes = _input_byte_length(raw)
    if total_bytes is None:
        return _observation("unverifiable", "unsupported_input_type")
    if total_bytes == 0:
        return _observation("unverifiable", "empty_input")
    if total_bytes > MAX_TOTAL_BYTES:
        return _observation("unverifiable", "input_too_large")
    if not expected_task or not isinstance(expected_task, str) or not _DIGEST_RE.match(
        expected_task
    ):
        return _observation("unverifiable", "invalid_expected_digest")

    text, decode_error = _decode(raw)
    if text is None:
        return _observation("unverifiable", decode_error or "invalid_utf8")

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
