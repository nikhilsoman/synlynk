"""Bounded Claude receipt observations (gh:#4327, Task 1).

Spec: docs/superpowers/specs/2026-12-04-structured-receipt-evidence-design.md
Plan: docs/superpowers/plans/2026-12-04-structured-receipt-evidence.md

These tests cover the observation parser only.  The parser is observe-only:
it never yields ``first_observed``/``late_observed`` from a terminal-only
Claude capture, and it never mutates job trust.
"""

import json

import pytest

from synlynk.receipt_evidence import (
    MAX_RESULT_TEXT_BYTES,
    MAX_TOTAL_BYTES,
    PARSER_VERSION,
    TASK_CLASSIFICATIONS,
    classify_claude_receipts,
)

GOOD = "a" * 64
OTHER = "b" * 64
UPPER_OTHER = "B" * 64
MIXED_OTHER = ("aB" * 32)[:64]
MARKER = "SYNLYNK_TASK_RECEIVED:"
IMARKER = "SYNLYNK_INSTRUCTION_VERSION:"
VERSION = "0.23.0-dev"

#: U+2028 LINE SEPARATOR / U+2029 PARAGRAPH SEPARATOR.  ``str.splitlines()``
#: treats these as line breaks but JSON does not, and Node's
#: ``JSON.stringify`` emits them raw inside strings.
LS = chr(0x2028)
PS = chr(0x2029)


def envelope(result_text, raw_unicode=False, **overrides):
    """One physical line holding a Claude terminal success envelope."""
    obj = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": result_text,
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }
    obj.update(overrides)
    text = json.dumps(obj, ensure_ascii=not raw_unicode) + "\n"
    return text.encode()


def observe(raw, expected_task=GOOD, expected_instruction=None):
    return classify_claude_receipts(raw, expected_task, expected_instruction)


# --------------------------------------------------------------------------
# Marker shapes inside the designated result text
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "result_text, expected_class, expected_reason",
    [
        # exact marker line
        (f"{MARKER} {GOOD}", "final_only", "final_result_marker"),
        # marker line wrapped in one matched pair of bold delimiters
        (f"**{MARKER} {GOOD}**", "final_only", "final_result_marker"),
        (f"__{MARKER} {GOOD}__", "final_only", "final_result_marker"),
        # repeated identical markers: duplicates must not change the outcome
        (f"{MARKER} {GOOD}\nreview text\n{MARKER} {GOOD}", "final_only", "final_result_marker"),
        # marker after substantive review text (job-fc38d6de shape)
        (f"LGTM, approving.\n\n{MARKER} {GOOD}\n", "final_only", "final_result_marker"),
        # no marker at all in a complete, parsed envelope
        ("I reviewed the PR and approved it.", "absent", "no_marker_in_result"),
        # a complete marker line carrying a different 64-hex digest
        (f"{MARKER} {OTHER}", "mismatch", "wrong_digest"),
        # both a matching and a non-matching digest
        (f"{MARKER} {GOOD}\n{MARKER} {OTHER}", "unverifiable", "conflicting_markers"),
        (f"{MARKER} {OTHER}\n{MARKER} {GOOD}", "unverifiable", "conflicting_markers"),
    ],
)
def test_marker_shapes_classify(result_text, expected_class, expected_reason):
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_class
    assert obs["reason"] == expected_reason
    assert obs["parser_version"] == PARSER_VERSION
    assert obs["source_shape"] == "claude_terminal_json"


@pytest.mark.parametrize(
    "result_text",
    [
        # fenced code block
        f"Example:\n```\n{MARKER} {GOOD}\n```\n",
        f"Example:\n~~~text\n{MARKER} {GOOD}\n~~~\n",
        # quotation
        f"> {MARKER} {GOOD}",
        # partial hash
        f"{MARKER} {GOOD[:32]}",
        # digest with trailing junk on the same line
        f"{MARKER} {GOOD} (done)",
        # embedded in prose rather than a complete line
        f"I printed {MARKER} {GOOD} as required.",
        # indented-code / list framing is not a bare marker line
        f"- {MARKER} {GOOD}",
        # bold delimiters that are not a single matched pair around the line
        f"**{MARKER}** {GOOD}",
        f"*{MARKER} {GOOD}**",
        # link
        f"[{MARKER} {GOOD}](http://example.invalid)",
    ],
)
def test_non_receipt_shapes_are_not_matches(result_text):
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == "no_marker_in_result"


@pytest.mark.parametrize(
    "indent",
    [
        "    ",          # 4-space Markdown indented code block
        "        ",      # 8-space nested indented code block
        "\t",            # tab-indented code block
        "\t\t",
        "  \t",
    ],
)
def test_indented_code_block_marker_is_not_a_receipt(indent):
    """An indented Markdown code block is a quotation, not a receipt."""
    obs = observe(envelope(f"Example of the line I printed:\n\n{indent}{MARKER} {GOOD}\n"))
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == "no_marker_in_result"


@pytest.mark.parametrize("indent", ["", " ", "  ", "   "])
def test_up_to_three_spaces_is_still_a_receipt_line(indent):
    """Below the 4-space code-block threshold the line is still a bare line."""
    obs = observe(envelope(f"{indent}{MARKER} {GOOD}"))
    assert obs["task_classification"] == "final_only"


@pytest.mark.parametrize("wrong", [OTHER, UPPER_OTHER, MIXED_OTHER, GOOD.upper()])
def test_wrong_digest_in_any_hex_case_is_a_mismatch(wrong):
    """A complete marker line with a different 64-hex digest must not read as
    'no marker at all', whatever case the hex is written in."""
    obs = observe(envelope(f"{MARKER} {wrong}"))
    assert obs["task_classification"] == "mismatch"
    assert obs["reason"] == "wrong_digest"


@pytest.mark.parametrize("wrong", [UPPER_OTHER, MIXED_OTHER, GOOD.upper()])
def test_matching_plus_wrong_case_insensitive_digest_conflicts(wrong):
    obs = observe(envelope(f"{MARKER} {GOOD}\n{MARKER} {wrong}"))
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "conflicting_markers"


@pytest.mark.parametrize("sep", [LS, PS])
def test_unicode_line_separator_inside_result_does_not_break_the_envelope(sep):
    """JSON strings may carry raw U+2028/U+2029; the envelope is still one
    physical line, so a real receipt must still be observed."""
    raw = envelope(f"notes{sep}more notes\n{MARKER} {GOOD}\n", raw_unicode=True)
    assert raw.count(b"\n") == 1
    obs = observe(raw)
    assert obs["task_classification"] == "final_only"
    assert obs["reason"] == "final_result_marker"


@pytest.mark.parametrize("sep", [LS, PS])
def test_unicode_line_separator_is_not_a_line_break_for_markers(sep):
    """A marker is a receipt only on a complete newline-delimited line."""
    raw = envelope(f"I printed this:{sep}{MARKER} {GOOD}", raw_unicode=True)
    obs = observe(raw)
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == "no_marker_in_result"


def test_marker_in_other_envelope_field_is_not_a_receipt():
    raw = envelope("no marker here", summary=f"{MARKER} {GOOD}")
    assert observe(raw)["task_classification"] == "absent"


def test_marker_in_plain_log_noise_outside_envelope_is_not_a_receipt():
    """Only the designated result field is a receipt source."""
    raw = f"{MARKER} {GOOD}\n".encode() + envelope("no marker here")
    assert observe(raw)["task_classification"] == "absent"


def test_marker_in_tool_or_metadata_objects_is_not_a_receipt():
    tool_event = json.dumps(
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": f"{MARKER} {GOOD}"}]},
        }
    ).encode()
    system_event = json.dumps({"type": "system", "result": f"{MARKER} {GOOD}"}).encode()
    raw = tool_event + b"\n" + system_event + b"\n" + envelope("no marker here")
    assert observe(raw)["task_classification"] == "absent"


# --------------------------------------------------------------------------
# Noise, forgery and unsupported input
# --------------------------------------------------------------------------

def test_mixed_stream_noise_around_a_valid_envelope_still_observes_final_only():
    raw = (
        b"warning: something on stderr\n"
        b"[debug] starting\n"
        + envelope(f"{MARKER} {GOOD}")
        + b"warning: shutting down\n"
    )
    obs = observe(raw)
    assert obs["task_classification"] == "final_only"


def test_forged_result_shaped_line_makes_evidence_unverifiable():
    """Mixed-stream shape is not authenticated; a second candidate is ambiguous."""
    raw = envelope(f"{MARKER} {GOOD}") + envelope("forged")
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "multiple_terminal_candidates"


def test_forged_candidate_cannot_establish_a_match_on_its_own():
    raw = envelope("real result, no marker") + envelope(f"{MARKER} {GOOD}")
    assert observe(raw)["task_classification"] == "unverifiable"


@pytest.mark.parametrize(
    "raw, expected_reason",
    [
        # truncated terminal object
        (b'{"type":"result","subtype":"success","is_error":false,"result":"x', "malformed_json_candidate"),
        # unsupported multi-line JSON
        (b'{\n  "type": "result",\n  "subtype": "success",\n  "result": "x"\n}\n', "malformed_json_candidate"),
        # no terminal object anywhere
        (b"just some text output\nand more\n", "no_terminal_result"),
        # empty capture
        (b"", "empty_input"),
    ],
)
def test_unsupported_artifacts_are_unverifiable(raw, expected_reason):
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == expected_reason
    assert obs["source_shape"] == "unknown"


@pytest.mark.parametrize(
    "overrides, expected_reason",
    [
        ({"is_error": True}, "error_terminal_result"),
        ({"subtype": "error_during_execution"}, "error_terminal_result"),
        ({"subtype": "error_max_turns", "is_error": True}, "error_terminal_result"),
        ({"result": {"text": f"{MARKER} {GOOD}"}}, "unsupported_schema"),
        ({"result": None}, "unsupported_schema"),
        ({"is_error": "false"}, "unsupported_schema"),
    ],
)
def test_bad_schema_and_error_terminals_are_unverifiable(overrides, expected_reason):
    raw = envelope(f"{MARKER} {GOOD}", **overrides)
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == expected_reason


def test_missing_required_field_is_unsupported_schema():
    obj = {"type": "result", "subtype": "success", "result": f"{MARKER} {GOOD}"}
    raw = (json.dumps(obj) + "\n").encode()
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "unsupported_schema"


def test_invalid_utf8_is_unverifiable():
    raw = b"\xff\xfe\x00bad\n" + envelope(f"{MARKER} {GOOD}")
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "invalid_utf8"


@pytest.mark.parametrize("as_text", [False, True])
def test_oversized_input_is_rejected_rather_than_truncated(as_text):
    raw = b"x" * (MAX_TOTAL_BYTES + 1)
    obs = observe(raw.decode() if as_text else raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "input_too_large"


def test_oversized_input_is_rejected_even_when_a_valid_envelope_is_present():
    raw = b"x" * MAX_TOTAL_BYTES + envelope(f"{MARKER} {GOOD}")
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "input_too_large"


def test_oversized_result_text_is_unverifiable():
    padding = "y" * (MAX_RESULT_TEXT_BYTES + 1)
    raw = envelope(f"{MARKER} {GOOD}\n{padding}")
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "result_text_too_large"


def test_line_bound_is_not_tighter_than_the_total_bound():
    """Claude's terminal JSON is a single physical line, so the whole accepted
    artifact can legitimately be one line.  A per-line bound below the total
    bound would reject valid captures; it exists only as a belt-and-braces
    guard for a pathological line, so ``line_too_large`` is unreachable while
    the two are equal.
    """
    from synlynk.receipt_evidence import MAX_LINE_BYTES

    assert MAX_LINE_BYTES >= MAX_TOTAL_BYTES

    whole_artifact_on_one_line = envelope(f"{MARKER} {GOOD}")
    assert whole_artifact_on_one_line.count(b"\n") == 1
    assert observe(whole_artifact_on_one_line)["task_classification"] == "final_only"


def test_reasons_never_leak_log_contents():
    secret = "SECRET-TOKEN-ABCDEF"
    raw = envelope(f"{secret}\n{MARKER} {GOOD}")
    obs = observe(raw)
    assert secret not in json.dumps(obs)


@pytest.mark.parametrize("expected", [None, "", "not-a-digest", GOOD[:63], GOOD + "a", "A" * 64])
def test_unusable_expected_digest_is_unverifiable(expected):
    obs = classify_claude_receipts(envelope(f"{MARKER} {GOOD}"), expected, None)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "invalid_expected_digest"


def test_accepts_str_input_as_well_as_bytes():
    raw = envelope(f"{MARKER} {GOOD}").decode()
    assert observe(raw)["task_classification"] == "final_only"


@pytest.mark.parametrize("ctor", [bytearray, memoryview])
def test_accepts_other_byte_buffers(ctor):
    raw = ctor(envelope(f"{MARKER} {GOOD}"))
    assert observe(raw)["task_classification"] == "final_only"


@pytest.mark.parametrize(
    "raw",
    [
        123,
        1.5,
        True,
        {"result": "SECRET-TOKEN-ABCDEF"},
        ["SECRET-TOKEN-ABCDEF"],
        object(),
    ],
)
def test_unsupported_raw_types_fail_safely_without_leaking(raw):
    """An unsupported capture type must not raise and must not echo content."""
    obs = classify_claude_receipts(raw, GOOD, VERSION)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "unsupported_input_type"
    assert obs["source_shape"] == "unknown"
    assert obs["instruction_observation"] == "unverifiable"
    assert "SECRET-TOKEN-ABCDEF" not in json.dumps(obs)


def test_strided_buffer_cannot_raise_or_match():
    """A strided buffer is not the captured artifact; whether the runtime can
    flatten it or not, the observation must be unverifiable, never a match,
    and must not raise."""
    base = memoryview(envelope(f"{MARKER} {GOOD}"))
    obs = classify_claude_receipts(base[::2], GOOD, None)
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] in (
        "undecodable_input",
        "invalid_utf8",
        "malformed_json_candidate",
        "no_terminal_result",
    )


# --------------------------------------------------------------------------
# Timing: a terminal-only capture can never be a first-output receipt
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "result_text",
    [
        f"{MARKER} {GOOD}",
        f"{MARKER} {GOOD}\nthen the review",
        f"{MARKER} {GOOD}\n{IMARKER} {VERSION}\nthen the review",
    ],
)
def test_final_result_never_yields_first_observed(result_text):
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["task_classification"] == "final_only"
    assert obs["task_classification"] not in ("first_observed", "late_observed")
    assert obs["capture_covers_start"] is False


def test_all_classifications_are_declared():
    assert TASK_CLASSIFICATIONS == frozenset(
        {"final_only", "absent", "mismatch", "unverifiable"}
    )


# --------------------------------------------------------------------------
# Instruction receipt is a separate dimension
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "result_text, expected_instruction, expected_observation",
    [
        (f"{IMARKER} {VERSION}", VERSION, "matching"),
        (f"**{IMARKER} {VERSION}**", VERSION, "matching"),
        (f"{IMARKER} 0.1.0", VERSION, "mismatch"),
        (f"{IMARKER} none", VERSION, "none"),
        (f"{IMARKER} NONE", VERSION, "none"),
        ("no instruction marker", VERSION, "absent"),
        # Multiple matching values (duplicates OK)
        (f"{IMARKER} {VERSION}\n{IMARKER} {VERSION}", VERSION, "matching"),
        # Contradictory values: mismatch followed by matching = unverifiable
        (f"{IMARKER} 0.1.0\n{IMARKER} {VERSION}", VERSION, "unverifiable"),
        (f"I printed {IMARKER} {VERSION} inline", VERSION, "absent"),
        (f"```\n{IMARKER} {VERSION}\n```", VERSION, "absent"),
        (f"{IMARKER} {VERSION}", None, "not_applicable"),
    ],
)
def test_instruction_observation(result_text, expected_instruction, expected_observation):
    obs = observe(envelope(result_text), expected_instruction=expected_instruction)
    assert obs["instruction_observation"] == expected_observation


def test_task_marker_does_not_confer_instruction_evidence():
    obs = observe(envelope(f"{MARKER} {GOOD}"), expected_instruction=VERSION)
    assert obs["task_classification"] == "final_only"
    assert obs["instruction_observation"] == "absent"


def test_instruction_marker_does_not_confer_task_evidence():
    obs = observe(envelope(f"{IMARKER} {VERSION}"), expected_instruction=VERSION)
    assert obs["task_classification"] == "absent"
    assert obs["instruction_observation"] == "matching"


def test_instruction_marker_outside_result_field_is_not_corroborated():
    """The legacy raw-log regex can match noise; the observation may not."""
    raw = f"{IMARKER} {VERSION}\n".encode() + envelope(f"{MARKER} {GOOD}")
    obs = observe(raw, expected_instruction=VERSION)
    assert obs["instruction_observation"] == "absent"


def test_unverifiable_artifact_does_not_report_instruction_evidence():
    raw = envelope(f"{IMARKER} {VERSION}", is_error=True)
    obs = observe(raw, expected_instruction=VERSION)
    assert obs["task_classification"] == "unverifiable"
    assert obs["instruction_observation"] == "unverifiable"


# --------------------------------------------------------------------------
# Adapter seam
# --------------------------------------------------------------------------

def test_claude_adapter_exposes_observation_seam():
    from synlynk.harness_adapters.claude import ClaudeAdapter

    obs = ClaudeAdapter().observe_receipts(
        envelope(f"{MARKER} {GOOD}\n{IMARKER} {VERSION}"), GOOD, VERSION
    )
    assert obs["task_classification"] == "final_only"
    assert obs["instruction_observation"] == "matching"
    assert obs["parser_version"] == PARSER_VERSION


def test_claude_adapter_parse_output_contract_is_unchanged():
    """parse_output must keep its legacy, presence-only compatibility evidence."""
    from synlynk.harness_adapters.claude import ClaudeAdapter

    event = ClaudeAdapter().parse_output(f"{MARKER} {GOOD}\nmore output\n")
    assert event.compatibility_evidence["receipt"] == GOOD
    assert event.compatibility_evidence["compatibility"] is True
    assert not hasattr(event, "receipt_observation")


def test_legacy_task_receipt_check_is_unchanged_by_this_work():
    from synlynk.jobs import _check_task_receipt

    raw = envelope(f"{MARKER} {GOOD}").decode()
    assert _check_task_receipt(raw, GOOD) == "absent"
    assert _check_task_receipt(f"{MARKER} {GOOD}\nx\n", GOOD) == "ok"


# --------------------------------------------------------------------------
# Prompt: request the markers in the final result as well
# --------------------------------------------------------------------------

OTHER_HARNESSES = ["codex", "agy", "grok", "local", "muse", None]


def test_task_receipt_prompt_for_claude_uses_final_response_only():
    import synlynk.dispatch as dispatch_mod

    claude_text = dispatch_mod._render_task_receipt_instruction(GOOD, harness="claude")

    assert f"SYNLYNK_TASK_RECEIVED: {GOOD}" in claude_text
    assert "final" in claude_text.lower()
    assert "complete line" in claude_text.lower()
    assert "very first output" not in claude_text
    assert "before doing anything else" not in claude_text.lower()

    default_text = dispatch_mod._render_task_receipt_instruction(GOOD, harness=None)
    assert default_text == (
        "## Task Receipt (required)\n"
        "Before doing anything else, print this exact line as your very "
        "first output:\n"
        f"SYNLYNK_TASK_RECEIVED: {GOOD}\n"
        "Then proceed with the task below.\n\n"
    )


def test_instruction_receipt_prompt_keeps_legacy_lines_and_adds_final_result_request():
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_instruction_receipt_instruction("CLAUDE.md", harness="claude")

    assert "## Instruction Receipt (required)" in text
    assert "second output line" in text
    assert "SYNLYNK_INSTRUCTION_VERSION: <version>" in text
    assert "SYNLYNK_INSTRUCTION_VERSION: none" in text
    assert "`$SYNLYNK_INSTRUCTION_RECEIPT_FILE`" in text
    assert "final" in text.lower()


@pytest.mark.parametrize("harness", OTHER_HARNESSES)
def test_task_receipt_prompt_for_other_harnesses_is_the_legacy_text(harness):
    """Only Claude has a terminal-only structured capture to compensate for;
    every other harness prompt stays byte-identical to the legacy text."""
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_task_receipt_instruction(GOOD, harness=harness)

    assert text == (
        "## Task Receipt (required)\n"
        "Before doing anything else, print this exact line as your very "
        "first output:\n"
        f"SYNLYNK_TASK_RECEIVED: {GOOD}\n"
        "Then proceed with the task below.\n\n"
    )


@pytest.mark.parametrize("harness", OTHER_HARNESSES)
def test_instruction_receipt_prompt_for_other_harnesses_is_the_legacy_text(harness):
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_instruction_receipt_instruction("CLAUDE.md", harness=harness)

    assert "final response" not in text
    assert "structured capture" not in text
    assert text.endswith(
        "SYNLYNK_INSTRUCTION_VERSION: none\n"
        "Before any `gh pr review --approve` or `gh pr merge`, write that same "
        "SYNLYNK_INSTRUCTION_VERSION line and nothing else to "
        "`$SYNLYNK_INSTRUCTION_RECEIPT_FILE` when that variable is set. "
        "Those GitHub commands are refused while the receipt is missing, `none`, "
        "or a version other than the instruction file's version.\n\n"
    )


def test_prompt_default_harness_is_unchanged_from_legacy():
    """Callers that do not know the harness (e.g. fleet live receipt checks)
    must keep the legacy prompt rather than silently opt in."""
    import synlynk.dispatch as dispatch_mod

    assert dispatch_mod._render_task_receipt_instruction(
        GOOD
    ) == dispatch_mod._render_task_receipt_instruction(GOOD, harness="codex")


@pytest.mark.parametrize("agent", ["claude", "codex", "agy"])
def test_formatted_prompt_scopes_final_result_request_to_claude(agent, tmp_path, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    monkeypatch.chdir(tmp_path)
    prompt = dispatch_mod._format_prompt_for_agent(
        agent,
        "",
        "story-1",
        "do the thing",
        "",
        "",
        cwd_hint=str(tmp_path),
        task_sha256=GOOD,
        instruction_file="CLAUDE.md",
    )

    assert f"SYNLYNK_TASK_RECEIVED: {GOOD}" in prompt
    assert ("final response" in prompt) is (agent == "claude")


# --------------------------------------------------------------------------
# QA Finding 1: Fenced Markdown markers must never match with mismatched
# fence delimiters, and closing fences must match opening type/length
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_reason",
    [
        # Backticks inside a tilde fence must not match
        (f"~~~\n{MARKER} {GOOD}\n```\n", "no_marker_in_result"),
        # Tilde fence inside backticks must not match
        (f"```\n~~~\n{MARKER} {GOOD}\n~~~\n```\n", "no_marker_in_result"),
        # Mixed fence delimiters (opening backticks, closing tildes)
        (f"```\n{MARKER} {GOOD}\n~~~\n", "no_marker_in_result"),
        # Mixed fence delimiters (opening tildes, closing backticks)
        (f"~~~\n{MARKER} {GOOD}\n```\n", "no_marker_in_result"),
        # Backtick fence that never closes (marker not consumed by mismatched closer)
        (f"```\n{MARKER} {GOOD}\nmore text\n", "no_marker_in_result"),
        # Tilde fence that never closes
        (f"~~~\n{MARKER} {GOOD}\nmore text\n", "no_marker_in_result"),
    ],
)
def test_fence_mismatch_does_not_produce_receipt(result_text, expected_reason):
    """Fences must have matching delimiters. Mismatched fences should keep the
    marker inside the fence, never matching."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == expected_reason


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Properly matched backticks around marker: marker is inside fence
        (f"```\n{MARKER} {GOOD}\n```\n", "absent"),
        # Properly matched tildes around marker: marker is inside fence
        (f"~~~\n{MARKER} {GOOD}\n~~~\n", "absent"),
        # Marker outside fence after proper close (backticks)
        (f"```\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Marker outside fence after proper close (tildes)
        (f"~~~\ncode\n~~~\n{MARKER} {GOOD}\n", "final_only"),
    ],
)
def test_matched_fence_delimiters_work_correctly(result_text, expected_classification):
    """When fence delimiters properly match, the marker is correctly identified
    as inside or outside the fence."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification


# --------------------------------------------------------------------------
# QA Finding 2: Contradictory instruction self-report values must never
# yield matching and should report unverifiable conflict
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_instruction, expected_observation",
    [
        # Matching value first, then conflicting wrong value = conflict
        (f"{IMARKER} {VERSION}\n{IMARKER} 0.1.0", VERSION, "unverifiable"),
        # Wrong value first, then matching value = conflict
        (f"{IMARKER} 0.1.0\n{IMARKER} {VERSION}", VERSION, "unverifiable"),
        # Matching value mixed with none = conflict
        (f"{IMARKER} {VERSION}\n{IMARKER} none", VERSION, "unverifiable"),
        (f"{IMARKER} none\n{IMARKER} {VERSION}", VERSION, "unverifiable"),
        # None value mixed with wrong value = conflict
        (f"{IMARKER} none\n{IMARKER} 0.1.0", VERSION, "unverifiable"),
        (f"{IMARKER} 0.1.0\n{IMARKER} none", VERSION, "unverifiable"),
        # Multiple matching values (duplicates OK) should not be unverifiable
        (f"{IMARKER} {VERSION}\n{IMARKER} {VERSION}", VERSION, "matching"),
        # Multiple none values (duplicates OK) should stay as none
        (f"{IMARKER} none\n{IMARKER} none", VERSION, "none"),
        # Multiple wrong values (same wrong) should stay as mismatch
        (f"{IMARKER} 0.1.0\n{IMARKER} 0.1.0", VERSION, "mismatch"),
    ],
)
def test_contradictory_instruction_values_are_unverifiable(
    result_text, expected_instruction, expected_observation
):
    """Contradictory instruction values (matching vs wrong, matching vs none,
    none vs wrong) must be reported as unverifiable conflict, not coerced into
    any single classification."""
    obs = observe(envelope(result_text), expected_instruction=expected_instruction)
    assert obs["instruction_observation"] == expected_observation, (
        f"Expected {expected_observation} for {result_text}, "
        f"got {obs['instruction_observation']}"
    )


# --------------------------------------------------------------------------
# QA Finding 1b: Fence indentation rules - openers with leading spaces
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Fence opener with 0 leading spaces: valid fence (marker inside)
        (f"```\n{MARKER} {GOOD}\n```\n", "absent"),
        # Fence opener with 1 leading space: valid fence (marker inside)
        (f" ```\n{MARKER} {GOOD}\n ```\n", "absent"),
        # Fence opener with 2 leading spaces: valid fence (marker inside)
        (f"  ```\n{MARKER} {GOOD}\n  ```\n", "absent"),
        # Fence opener with 3 leading spaces: valid fence (marker inside)
        (f"   ```\n{MARKER} {GOOD}\n   ```\n", "absent"),
        # Fence opener with 4 leading spaces: indented code block, NOT a fence
        # (marker should still be found as it's not really inside a code fence)
        (f"    ```\n{MARKER} {GOOD}\n    ```\n", "final_only"),
        # Fence opener with tab: indented code block, NOT a fence
        (f"\t```\n{MARKER} {GOOD}\n\t```\n", "final_only"),
    ],
)
def test_fence_indentation_rules(result_text, expected_classification):
    """Fence openers must have 0-3 leading spaces. 4+ spaces or tab makes it
    an indented code block, not a fence, so markers inside are still recognized."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for indentation case, "
        f"got {obs['task_classification']}"
    )


# --------------------------------------------------------------------------
# QA Finding 1c: Fence closers with info text should not close the fence
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Fence closer with no trailing text: closes the fence
        (f"```\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Fence closer with trailing spaces only: closes the fence (whitespace OK)
        (f"```\ncode\n```  \n{MARKER} {GOOD}\n", "final_only"),
        # Fence closer with trailing tab: closes the fence (whitespace OK)
        (f"```\ncode\n```\t\n{MARKER} {GOOD}\n", "final_only"),
        # Fence closer with info string (e.g., language identifier):
        # Does NOT close the fence, marker stays inside
        (f"```python\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Fence closer with mixed info text: does NOT close
        (f"```\ncode\n``` some text\n{MARKER} {GOOD}\n", "absent"),
    ],
)
def test_fence_closer_info_text(result_text, expected_classification):
    """Fence closers with info text after the delimiter should not close the fence.
    Only whitespace is allowed after the closing delimiter."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for fence closer with info text, "
        f"got {obs['task_classification']}"
    )


# --------------------------------------------------------------------------
# QA Finding 1d: Fence delimiter length variations
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Opener with 3 backticks, closer with 3 backticks: valid, marker inside
        (f"```\n{MARKER} {GOOD}\n```\n", "absent"),
        # Opener with 4 backticks, closer with 3 backticks: 3 >= 4? No, invalid
        # So 3 backticks opens a NEW fence, doesn't close the first
        (f"````\n{MARKER} {GOOD}\n```\n", "absent"),
        # Opener with 3 backticks, closer with 4 backticks: 4 >= 3? Yes, closes
        # So marker is inside the fence
        (f"```\n{MARKER} {GOOD}\n````\n", "absent"),
        # Opener with 3 backticks, closer with 5 backticks: 5 >= 3? Yes, closes
        (f"```\n{MARKER} {GOOD}\n`````\n", "absent"),
        # Opener with 4 backticks, closer with 4 backticks: 4 >= 4? Yes, closes
        # So marker is inside the fence
        (f"````\n{MARKER} {GOOD}\n````\n", "absent"),
        # Opener with 4 backticks, closer with 5 backticks: 5 >= 4? Yes, closes
        (f"````\n{MARKER} {GOOD}\n`````\n", "absent"),
    ],
)
def test_fence_delimiter_length_matching(result_text, expected_classification):
    """Closing fence delimiter must be >= opening delimiter in length.
    Shorter closers open a new fence instead of closing the existing one."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for fence length case, "
        f"got {obs['task_classification']}"
    )


# --------------------------------------------------------------------------
# QA Finding 1e: Real markers after closed mixed fences remain observable
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Properly closed backtick fence, marker outside: observable
        (f"```\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Properly closed tilde fence, marker outside: observable
        (f"~~~\ncode\n~~~\n{MARKER} {GOOD}\n", "final_only"),
        # Mixed fences (backtick opener, tilde closer): backtick fence never closes
        # So marker inside is not observable
        (f"```\ncode\n~~~\n{MARKER} {GOOD}\n", "absent"),
        # Multiple fences: first closed properly, marker outside
        (f"```\ncode1\n```\n~~~\ncode2\n~~~\n{MARKER} {GOOD}\n", "final_only"),
        # Multiple fences: first unopened, second closed properly, marker outside
        (f"~~~\ncode1\n~~~\n```\ncode2\n```\n{MARKER} {GOOD}\n", "final_only"),
    ],
)
def test_markers_after_closed_fences_remain_observable(
    result_text, expected_classification
):
    """Properly closed fences do not capture markers placed after them.
    Mismatched fences keep any markers inside them inside (unobservable)."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for marker-after-fence case, "
        f"got {obs['task_classification']}"
    )


# --------------------------------------------------------------------------
# QA Finding 1f: Ambiguous/edge cases fail safely
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Unclosed fence with marker: marker not observable (stays inside open fence)
        (f"```\n{MARKER} {GOOD}\n", "absent"),
        # Fence opener followed immediately by identical closer
        # (the second one closes the first per Markdown spec)
        # Result: empty closed fence, marker outside, so marker is observable
        (f"```\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Fence opener followed by fence of different type, then matching closer
        # (the first ``` is never closed because ~~~ closes ~~~ instead, leaving ``` open)
        # Result: marker inside the unclosed backtick fence, not observable
        (f"```\n~~~\ncode\n~~~\n{MARKER} {GOOD}\n", "absent"),
    ],
)
def test_ambiguous_fence_scenarios_fail_safely(result_text, expected_classification):
    """Ambiguous or malformed fence scenarios are handled safely per Markdown spec.
    Consecutive identical delimiters close each other (empty fences). Mismatched
    delimiters leave the original fence open (markers inside stay hidden)."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for ambiguous case, "
        f"got {obs['task_classification']}"
    )


# --------------------------------------------------------------------------
# QA Finding 5: Mixed-fence edge cases and instruction value edge cases
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Mixed fence: backtick opener, later a tilde closer should NOT close it
        # (tildes don't match backticks)
        (f"```\n{MARKER} {GOOD}\n~~~\n", "absent"),
        # Mixed fence: opening backticks with 4 count, closing with 3 count
        # (3 < 4, so it doesn't close, marker stays inside)
        (f"````\n{MARKER} {GOOD}\n```\n", "absent"),
        # Fence with info string followed by fence of different type
        # (info string on backtick means we don't close, tilde doesn't match anyway)
        (f"``` python\n{MARKER} {GOOD}\n~~~\n", "absent"),
        # Backtick fence, then tilde fence attempt, then backtick closer
        # (The backtick closer matches the original backtick fence)
        (f"```\n~~~\n{MARKER} {GOOD}\n```\n", "absent"),
        # Multiple fence types in sequence without proper closing
        # (backticks open, tildes are content, backticks never close, marker inside)
        (f"```\n~~~python\n{MARKER} {GOOD}\n~~~\n```text\n", "absent"),
    ],
)
def test_mixed_fence_edge_cases_should_not_open_nested_fences(
    result_text, expected_classification
):
    """When inside a fence, mismatched delimiters should NOT open nested fences.
    They are treated as literal content. Only valid matching closers close the fence."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for mixed fence case, "
        f"got {obs['task_classification']}"
    )


@pytest.mark.parametrize(
    "result_text, expected_instruction, expected_observation",
    [
        # Instruction marker in backtick fence (marker inside fence, not observable)
        (f"```\n{IMARKER} {VERSION}\n```\n", VERSION, "absent"),
        # Instruction marker after fence closes (outside fence, observable)
        (f"```\ncode\n```\n{IMARKER} {VERSION}\n", VERSION, "matching"),
        # Mixed fence: instruction marker inside but mixed fence types (stays inside)
        (f"```\n{IMARKER} {VERSION}\n~~~\n", VERSION, "absent"),
        # Multiple instruction markers with fence boundaries, same value
        (f"```\ncode\n```\n{IMARKER} {VERSION}\n{IMARKER} {VERSION}\n", VERSION, "matching"),
        # Instruction marker visible outside fence with wrong value, plus hidden marker
        (f"```\n{IMARKER} {VERSION}\n```\n{IMARKER} 0.1.0\n", VERSION, "mismatch"),
        # Two markers outside fence with conflicting values
        (f"```\ncode\n```\n{IMARKER} 0.1.0\n{IMARKER} {VERSION}\n", VERSION, "unverifiable"),
    ],
)
def test_instruction_markers_with_fence_boundaries(
    result_text, expected_instruction, expected_observation
):
    """Instruction markers must be recognized outside fences only.
    Fences constrain which markers are observable for instruction verification too."""
    obs = observe(envelope(result_text), expected_instruction=expected_instruction)
    assert obs["instruction_observation"] == expected_observation, (
        f"Expected {expected_observation} for instruction fence case, "
        f"got {obs['instruction_observation']}"
    )


# --------------------------------------------------------------------------
# QA Finding #1: Distinguish actual instruction marker VALUES
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "result_text, expected_instruction, expected_observation",
    [
        # Same mismatch value repeated: duplicates don't change outcome to unverifiable
        (f"{IMARKER} 0.1.0\n{IMARKER} 0.1.0", VERSION, "mismatch"),
        # Different mismatch values: distinct values yield unverifiable
        (f"{IMARKER} 0.1.0\n{IMARKER} 0.2.0", VERSION, "unverifiable"),
        # Matching value repeated: duplicates don't change outcome
        (f"{IMARKER} {VERSION}\n{IMARKER} {VERSION}", VERSION, "matching"),
        # "none" case-insensitive duplicates don't change outcome
        (f"{IMARKER} none\n{IMARKER} NONE", VERSION, "none"),
        # Different case variants of "none" duplicates are still "none" (normalized)
        (f"{IMARKER} none\n{IMARKER} None\n{IMARKER} NONE", VERSION, "none"),
        # Matching + same mismatch value still conflicts
        (f"{IMARKER} {VERSION}\n{IMARKER} {VERSION}", VERSION, "matching"),
    ],
)
def test_instruction_values_distinguish_distinct_versions(
    result_text, expected_instruction, expected_observation
):
    """Instruction marker VALUE distinction: distinct incorrect versions yield
    unverifiable. Identical duplicates remain mismatch/none/matching as appropriate."""
    obs = observe(envelope(result_text), expected_instruction=expected_instruction)
    assert obs["instruction_observation"] == expected_observation


@pytest.mark.parametrize(
    "result_text, expected_observation",
    [
        # Mismatch value 0.1.0 and mismatch value 0.2.0: distinct values unverifiable
        (f"{IMARKER} 0.1.0\n{IMARKER} 0.2.0", "unverifiable"),
        # Three different mismatch values
        (f"{IMARKER} 0.1.0\n{IMARKER} 0.2.0\n{IMARKER} 0.3.0", "unverifiable"),
        # Matching, then different mismatch (not the matching)
        (f"{IMARKER} {VERSION}\n{IMARKER} 0.1.0\n{IMARKER} 0.2.0", "unverifiable"),
    ],
)
def test_distinct_instruction_values_yield_unverifiable(
    result_text, expected_observation
):
    """When instruction markers have distinct VALUE strings (regardless of order),
    the observation is unverifiable."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == expected_observation


# --------------------------------------------------------------------------
# QA Finding #2: Markers inside list-items and blockquotes not accepted
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "result_text",
    [
        # List item with dash
        f"- {MARKER} {GOOD}",
        # List item with asterisk
        f"* {MARKER} {GOOD}",
        # List item with plus
        f"+ {MARKER} {GOOD}",
        # Ordered list item
        f"1. {MARKER} {GOOD}",
        f"2. {MARKER} {GOOD}",
        # Blockquote
        f"> {MARKER} {GOOD}",
        # Blockquote with multiple levels
        f"> > {MARKER} {GOOD}",
        # Blockquote with trailing whitespace
        f">   {MARKER} {GOOD}",
        # Indented list item continuation
        f"  - {MARKER} {GOOD}",
    ],
)
def test_markers_in_list_items_and_blockquotes_not_accepted(result_text):
    """Markers inside list-item and blockquote framing are not receipts."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == "no_marker_in_result"


@pytest.mark.parametrize(
    "result_text, expected_observation",
    [
        # Instruction marker in list item
        (f"- {IMARKER} {VERSION}", "absent"),
        # Instruction marker in blockquote
        (f"> {IMARKER} {VERSION}", "absent"),
        # Instruction marker in ordered list
        (f"1. {IMARKER} {VERSION}", "absent"),
    ],
)
def test_instruction_markers_in_list_items_and_blockquotes_not_accepted(
    result_text, expected_observation
):
    """Instruction markers in list-item and blockquote framing are not observable."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == expected_observation


# --------------------------------------------------------------------------
# QA Finding #3: Fenced code blocks in containers (lists, blockquotes)
# must not incorrectly match markers inside them
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # Fenced code block inside a list item (marker at list continuation indent)
        (f"- ```\n  {MARKER} {GOOD}\n  ```\n", "absent"),
        # Fenced code block inside a blockquote (marker at blockquote continuation)
        (f"> ```\n {MARKER} {GOOD}\n> ```\n", "absent"),
        # Nested list with fenced code block
        (f"- - ```\n    {MARKER} {GOOD}\n    ```\n", "absent"),
        # Ordered list with fenced code block
        (f"1. ```\n   {MARKER} {GOOD}\n   ```\n", "absent"),
        # 2. prefix ordered list with fenced code
        (f"2. ```\n   {MARKER} {GOOD}\n   ```\n", "absent"),
        # Multiple levels of blockquote with fenced code
        (f"> > ```\n   {MARKER} {GOOD}\n   > > ```\n", "absent"),
        # Blockquote with trailing spaces then fence
        (f">   ```\n    {MARKER} {GOOD}\n    ```\n", "absent"),
        # List item with asterisk marker and fence
        (f"* ```\n  {MARKER} {GOOD}\n  ```\n", "absent"),
        # List item with plus marker and fence
        (f"+ ```\n  {MARKER} {GOOD}\n  ```\n", "absent"),
        # Fence opener on list line, real marker after fence closes
        (f"- ```\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
        # Fence opener on blockquote line, real marker after fence closes
        (f"> ```\ncode\n```\n{MARKER} {GOOD}\n", "final_only"),
    ],
)
def test_fenced_code_in_containers_does_not_produce_false_positives(
    result_text, expected_classification
):
    """Fenced code blocks that appear inside list items or blockquotes should not
    allow markers inside them to be matched. Only markers outside the container
    structure should be recognized."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for container+fence case, "
        f"got {obs['task_classification']}"
    )


@pytest.mark.parametrize(
    "result_text, expected_observation",
    [
        # Instruction marker inside fenced code in list item
        (f"- ```\n  {IMARKER} {VERSION}\n  ```\n", "absent"),
        # Instruction marker inside fenced code in blockquote
        (f"> ```\n {IMARKER} {VERSION}\n> ```\n", "absent"),
        # Instruction marker after fence closes on list line, then marker outside
        (f"- ```\ncode\n```\n{IMARKER} {VERSION}\n", "matching"),
        # Instruction marker after fence closes on blockquote line
        (f"> ```\ncode\n```\n{IMARKER} {VERSION}\n", "matching"),
    ],
)
def test_instruction_markers_in_fenced_containers_not_observed(
    result_text, expected_observation
):
    """Instruction markers inside fenced code in containers are not observable."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == expected_observation


# --------------------------------------------------------------------------
# Independent QA job-e1abdf9c (commit 8489d655)
#
# Two confirmed container-fence defects, plus the disposition of reviewer
# finding A.
#
# Repro 1 — a container-prefixed fence closer (``> ``` ``) never closed the
# fence it opened, so the fence stayed open for the rest of the artifact and
# swallowed a *genuine* later marker printed outside any container.  That is a
# false negative (``absent`` for a real receipt), and it also made the
# "same container opener/closer" pairing untestable.
#
# Repro 2 — ``_CONTAINER_MARKER_RE`` only recognised ``N.`` ordered-list
# markers, not CommonMark's equally valid ``N)`` form.  A fence opened on a
# ``1) ``` `` line therefore never opened at all, exposing the quoted marker
# inside it as receipt evidence.  That is a false *positive* (the dangerous
# direction) and must never happen.
#
# Reviewer finding A disposition: NOT a defect, no behaviour change.  The spec
# excludes markers inside code fences from evidence entirely, so a fenced
# wrong-digest marker is not "conflicting evidence" that should downgrade a
# genuine outside marker to ``unverifiable``.  Excluded means excluded: fenced
# content is neither corroborating nor conflicting.  Upgrading it to a conflict
# signal would let any artifact that merely *quotes* a receipt (a transcript
# paste, a docs excerpt) destroy real evidence.  The tests below pin that
# disposition so a future change cannot silently adopt the reviewer's reading.
# Ambiguity still never yields a match — it yields ``absent``/``unverifiable``.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # REPRO 1 (task marker): blockquote fence, closed by its own
        # container-prefixed closer, then a genuine marker outside.
        (f"> ```\n> {MARKER} {OTHER}\n> ```\n{MARKER} {GOOD}\n", "final_only"),
        # Same, with the quoted interior marker being the *expected* digest:
        # still excluded inside, still matched outside.
        (f"> ```\n> {MARKER} {GOOD}\n> ```\n{MARKER} {GOOD}\n", "final_only"),
        # Nested blockquote opener closed by an identically nested closer.
        (f"> > ```\n> > {MARKER} {OTHER}\n> > ```\n{MARKER} {GOOD}\n", "final_only"),
        # Blockquote with padded marker, closed by a padded container closer.
        (f">   ```\n>   {MARKER} {OTHER}\n>   ```\n{MARKER} {GOOD}\n", "final_only"),
        # Mixed container prefixes (blockquote wrapping a list item).
        (f"> - ```\n> - {MARKER} {OTHER}\n> - ```\n{MARKER} {GOOD}\n", "final_only"),
        # Unordered list fence closed by its own container-prefixed closer.
        (f"- ```\n- {MARKER} {OTHER}\n- ```\n{MARKER} {GOOD}\n", "final_only"),
        # Tilde container fence closed by a tilde container closer.
        (f"> ~~~\n> {MARKER} {OTHER}\n> ~~~\n{MARKER} {GOOD}\n", "final_only"),
        # A longer container closer still closes a shorter container opener.
        (f"> ```\n> {MARKER} {OTHER}\n> ````\n{MARKER} {GOOD}\n", "final_only"),
    ],
)
def test_container_fence_closes_and_releases_later_outside_marker(
    result_text, expected_classification
):
    """A container-prefixed closer closes the container fence it opened.

    Regression for QA repro 1: the fence used to stay open forever, hiding a
    genuine marker that appeared after the container ended.
    """
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for closed container fence, "
        f"got {obs['task_classification']}"
    )


@pytest.mark.parametrize(
    "result_text, expected_observation",
    [
        # REPRO 1 (instruction marker): same shape, instruction dimension.
        (f"> ```\n> {IMARKER} 0.1.0\n> ```\n{IMARKER} {VERSION}\n", "matching"),
        # A wrong version quoted inside the closed container fence must not
        # conflict with the genuine one outside.
        (f"> ```\n> {IMARKER} none\n> ```\n{IMARKER} {VERSION}\n", "matching"),
        # Nested blockquote closer.
        (f"> > ```\n> > {IMARKER} 0.1.0\n> > ```\n{IMARKER} {VERSION}\n", "matching"),
        # List container closer, wrong value outside stays a plain mismatch.
        (f"- ```\n- {IMARKER} {VERSION}\n- ```\n{IMARKER} 0.1.0\n", "mismatch"),
    ],
)
def test_container_fence_closes_for_instruction_markers(
    result_text, expected_observation
):
    """Instruction markers see the same corrected container-fence boundaries."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == expected_observation, (
        f"Expected {expected_observation} for closed container fence, "
        f"got {obs['instruction_observation']}"
    )


@pytest.mark.parametrize(
    "result_text",
    [
        # REPRO 2: ``N)`` ordered-list fence, marker quoted at continuation
        # indent.  Must never be exposed as a receipt.
        f"1) ```\n   {MARKER} {GOOD}\n   ```\n",
        f"9) ```\n   {MARKER} {GOOD}\n   ```\n",
        f"10) ```\n    {MARKER} {GOOD}\n",
        # Closed by its own container-prefixed closer, nothing outside.
        f"1) ```\n1) {MARKER} {GOOD}\n1) ```\n",
        # Tilde variant.
        f"1) ~~~\n   {MARKER} {GOOD}\n   ~~~\n",
        # ``N)`` marker directly on the marker line is list framing, not a
        # receipt line.
        f"1) {MARKER} {GOOD}",
        f"12) {MARKER} {GOOD}",
        # Mixed prefix: blockquote wrapping a ``N)`` list item.
        f"> 1) ```\n> 1) {MARKER} {GOOD}\n",
    ],
)
def test_paren_ordered_list_fence_never_exposes_interior_marker(result_text):
    """``N)`` is a CommonMark ordered-list marker, exactly like ``N.``.

    Regression for QA repro 2: ``N)`` was unrecognised, so a fence opened on
    such a line never opened and leaked the quoted marker as real evidence.
    """
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent", (
        f"Interior marker leaked out of a 'N)' list fence: "
        f"{obs['task_classification']}/{obs['reason']}"
    )
    assert obs["reason"] == "no_marker_in_result"
    assert obs["task_marker_count"] == 0


@pytest.mark.parametrize(
    "result_text",
    [
        f"1) ```\n   {IMARKER} {VERSION}\n   ```\n",
        f"1) {IMARKER} {VERSION}",
        f"> 1) ```\n> 1) {IMARKER} {VERSION}\n",
    ],
)
def test_paren_ordered_list_fence_hides_instruction_marker(result_text):
    """``N)`` list framing hides instruction markers too."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == "absent"


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # A ``N)`` fence that closes still releases a genuine outside marker:
        # the repro-2 fix must not over-hide the rest of the artifact.
        (f"1) ```\n   quoted\n   ```\n{MARKER} {GOOD}\n", "final_only"),
        (f"1) ```\n1) quoted\n1) ```\n{MARKER} {GOOD}\n", "final_only"),
    ],
)
def test_paren_ordered_list_fence_still_closes(result_text, expected_classification):
    """The ``N)`` fix hides fence interiors without swallowing the document."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification


@pytest.mark.parametrize(
    "result_text",
    [
        # Unclosed container fence: the document boundary is ambiguous, so the
        # later bare marker is NOT promoted to a match.
        f"> ```\n> quoted\n{MARKER} {GOOD}\n",
        f"1) ```\n   quoted\n{MARKER} {GOOD}\n",
        # Container closer of the wrong delimiter type does not close.
        f"> ```\n> quoted\n> ~~~\n{MARKER} {GOOD}\n",
        # Container closer that is too short does not close.
        f"> ````\n> quoted\n> ```\n{MARKER} {GOOD}\n",
        # Container closer carrying an info string is content, not a closer.
        f"> ```\n> quoted\n> ``` python\n{MARKER} {GOOD}\n",
        # A container-prefixed closer must not close a *top-level* fence: the
        # pairing is ambiguous, so stay closed over the rest of the artifact.
        f"```\nquoted\n> ```\n{MARKER} {GOOD}\n",
        f"```\nquoted\n1) ```\n{MARKER} {GOOD}\n",
    ],
)
def test_ambiguous_container_fence_boundaries_never_match(result_text):
    """Ambiguity resolves to ``absent``, never to a receipt match."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent", (
        f"Ambiguous container fence yielded a match: "
        f"{obs['task_classification']}/{obs['reason']}"
    )


@pytest.mark.parametrize(
    "result_text, expected_classification, expected_reason",
    [
        # Exact outside control: nothing but the marker.
        (f"{MARKER} {GOOD}\n", "final_only", "final_result_marker"),
        # Exact outside control: wrong digest, no containers involved.
        (f"{MARKER} {OTHER}\n", "mismatch", "wrong_digest"),
    ],
)
def test_exact_outside_controls_unaffected_by_container_fixes(
    result_text, expected_classification, expected_reason
):
    """The container-fence fixes do not change plain outside-marker behaviour."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification
    assert obs["reason"] == expected_reason


@pytest.mark.parametrize(
    "result_text",
    [
        # Genuine marker first, wrong digest quoted inside a top-level fence.
        f"{MARKER} {GOOD}\n```\n{MARKER} {OTHER}\n```\n",
        # Wrong digest quoted first, genuine marker after the fence closes.
        f"```\n{MARKER} {OTHER}\n```\n{MARKER} {GOOD}\n",
        # Wrong digest quoted inside a blockquote fence that closes properly.
        f"{MARKER} {GOOD}\n> ```\n> {MARKER} {OTHER}\n> ```\n",
        # Wrong digest quoted inside a ``N)`` list fence.
        f"{MARKER} {GOOD}\n1) ```\n   {MARKER} {OTHER}\n   ```\n",
        # Wrong digest quoted in an indented code block.
        f"{MARKER} {GOOD}\n\n    {MARKER} {OTHER}\n",
        # Uppercase-hex wrong digest quoted inside a fence.
        f"{MARKER} {GOOD}\n```\n{MARKER} {UPPER_OTHER}\n```\n",
    ],
)
def test_finding_a_fenced_wrong_digest_is_not_conflicting_evidence(result_text):
    """Reviewer finding A: fenced markers are excluded, not conflicting.

    The spec excludes code-fence (and indented-code) content from evidence.
    Excluded content must not be re-admitted as a *conflict* signal, which
    would downgrade a genuine receipt to ``unverifiable`` whenever the artifact
    merely quotes another digest.  Disposition: no behaviour change; pinned
    here so the reviewer's reading cannot be adopted silently.
    """
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "final_only", (
        f"Fenced wrong digest was treated as evidence: "
        f"{obs['task_classification']}/{obs['reason']}"
    )
    assert obs["reason"] == "final_result_marker"
    assert obs["task_marker_count"] == 1
    assert obs["duplicate_task_markers"] is False


def test_finding_a_fenced_wrong_digest_alone_is_absent_not_mismatch():
    """A wrong digest that exists *only* inside a fence is no evidence at all."""
    obs = observe(envelope(f"```\n{MARKER} {OTHER}\n```\n"))
    assert obs["task_classification"] == "absent"
    assert obs["reason"] == "no_marker_in_result"


def test_finding_a_two_genuine_markers_around_container_fence():
    """Container fence between two genuine markers: both stay observable."""
    obs = observe(
        envelope(
            f"{MARKER} {GOOD}\n> ```\n> {MARKER} {OTHER}\n> ```\n{MARKER} {GOOD}\n"
        )
    )
    assert obs["task_classification"] == "final_only"
    assert obs["task_marker_count"] == 2
    assert obs["duplicate_task_markers"] is True


def test_finding_a_real_conflict_outside_fences_still_unverifiable():
    """A genuine conflict outside any fence is still ``unverifiable``.

    Finding A's disposition narrows what counts as evidence, not what counts
    as a conflict once two complete marker lines are genuinely observable.
    """
    obs = observe(envelope(f"{MARKER} {GOOD}\n{MARKER} {OTHER}\n"))
    assert obs["task_classification"] == "unverifiable"
    assert obs["reason"] == "conflicting_markers"


def test_finding_a_disposition_preserves_observe_only_contract():
    """Observe-only invariants hold across every container-fence outcome."""
    for result_text in (
        f"> ```\n> {MARKER} {OTHER}\n> ```\n{MARKER} {GOOD}\n",
        f"1) ```\n   {MARKER} {GOOD}\n   ```\n",
        f"```\n{MARKER} {OTHER}\n```\n",
    ):
        obs = observe(envelope(result_text), expected_instruction=VERSION)
        assert obs["task_classification"] in TASK_CLASSIFICATIONS
        assert obs["task_classification"] not in {"first_observed", "late_observed"}
        assert obs["capture_covers_start"] is False
        assert obs["parser_version"] == PARSER_VERSION
        assert obs["source_shape"] == "claude_terminal_json"
        # No artifact content ever leaks into the observation.
        assert GOOD not in json.dumps(obs)
        assert OTHER not in json.dumps(obs)


# --------------------------------------------------------------------------
# Formal QA review of head 86f9fbf4 (PR #5750) — two confirmed defects.
#
# QA finding 1 — container depth was reduced to a *boolean*
# (``opened_inside_container``), so any container-prefixed fence delimiter
# closed a container fence regardless of nesting level.  A delimiter line in a
# *deeper* blockquote is fence content, not a closer; treating it as a closer
# made the real closer open a brand-new fence, which then swallowed a genuine
# marker printed outside every container (false negative, ``absent``).
# Container nesting depth is now preserved: a closer closes only at the
# opener's depth or shallower (the container itself having ended).  A deeper
# delimiter stays content, so the interior marker is never exposed either.
#
# QA finding 2 — ``json.loads`` silently keeps the *last* of duplicate object
# keys, so a terminal envelope carrying two ``result`` keys (one wrong digest,
# one expected) resolved to whichever came last.  Reversing the key order
# flipped the outcome.  That artifact is ambiguous, and the spec requires
# ambiguous evidence to be ``unverifiable``: duplicate keys anywhere in a
# candidate object are now rejected outright.
# --------------------------------------------------------------------------


def raw_object_line(pairs):
    """Builds one physical JSON-object line from literal ``(key, value)`` pairs.

    ``json.dumps`` cannot emit duplicate keys, so the line is assembled by
    hand.  Values are JSON-encoded; keys are emitted in the given order,
    duplicates included.
    """
    body = ",".join(f"{json.dumps(k)}:{json.dumps(v)}" for k, v in pairs)
    return ("{" + body + "}\n").encode()


# --- QA finding 1: nested container depth ---------------------------------


@pytest.mark.parametrize(
    "result_text, expected_classification",
    [
        # QA repro, verbatim shape: depth-1 opener, depth-2 delimiter (content),
        # depth-1 closer, then a genuine bare marker outside every container.
        (
            f"> ```\n> > ```\n> {MARKER} {GOOD}\n> ```\n{MARKER} {GOOD}\n",
            "final_only",
        ),
        # Reverse digest order inside: the quoted interior digest is excluded
        # either way, the genuine outside marker still matches.
        (
            f"> ```\n> > ```\n> {MARKER} {OTHER}\n> ```\n{MARKER} {GOOD}\n",
            "final_only",
        ),
        # Depth-2 opener, depth-3 delimiter (content), depth-2 closer.
        (
            f"> > ```\n> > > ```\n> > {MARKER} {OTHER}\n> > ```\n{MARKER} {GOOD}\n",
            "final_only",
        ),
        # Mixed nesting: blockquote wrapping a list item, deeper delimiter.
        (
            f"> - ```\n> - - ```\n> - {MARKER} {OTHER}\n> - ```\n{MARKER} {GOOD}\n",
            "final_only",
        ),
        # Shallower closer: the enclosing container has ended, so the fence
        # ends with it and the later outside marker stays observable.
        (f"> > ```\n> > quoted\n> ```\n{MARKER} {GOOD}\n", "final_only"),
        # Top-level closer for a container fence (lazy continuation) — the
        # pre-existing release path, unchanged by the depth fix.
        (f"> > ```\n> > quoted\n```\n{MARKER} {GOOD}\n", "final_only"),
        # A deeper delimiter alone does NOT close: the fence is still open at
        # the end of the artifact, so the later bare marker is NOT promoted.
        (f"> ```\n> > ```\n{MARKER} {GOOD}\n", "absent"),
        (f"> ```\n> > ```\n> > quoted\n{MARKER} {GOOD}\n", "absent"),
        # A top-level fence is still not closed by a deeper (container) closer.
        (f"```\nquoted\n> > ```\n{MARKER} {GOOD}\n", "absent"),
        # The interior marker in the nested-delimiter region is never exposed
        # when nothing closes the fence.
        (f"> ```\n> > ```\n> > {MARKER} {GOOD}\n", "absent"),
    ],
)
def test_qa_nested_container_depth_task_evidence(result_text, expected_classification):
    """QA finding 1: fence boundaries respect container nesting depth."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == expected_classification, (
        f"Expected {expected_classification} for nested container fence, "
        f"got {obs['task_classification']}/{obs['reason']}"
    )
    if expected_classification == "absent":
        assert obs["reason"] == "no_marker_in_result"
        assert obs["task_marker_count"] == 0
    # The quoted marker never surfaces in the observation payload.
    assert GOOD not in json.dumps(obs)
    assert OTHER not in json.dumps(obs)


@pytest.mark.parametrize(
    "result_text, expected_observation",
    [
        # QA repro on the instruction dimension.
        (
            f"> ```\n> > ```\n> {IMARKER} 0.1.0\n> ```\n{IMARKER} {VERSION}\n",
            "matching",
        ),
        # Nested quoted ``none`` must not conflict with the genuine value.
        (
            f"> > ```\n> > > ```\n> > {IMARKER} none\n> > ```\n{IMARKER} {VERSION}\n",
            "matching",
        ),
        # Shallower closer releases the instruction marker too.
        (f"> > ```\n> > quoted\n> ```\n{IMARKER} {VERSION}\n", "matching"),
        # Deeper delimiter does not close: the marker stays hidden.
        (f"> ```\n> > ```\n{IMARKER} {VERSION}\n", "absent"),
        # A genuine mismatching value outside a closed nested fence is still a
        # plain mismatch, not conflated with the quoted interior value.
        (
            f"> ```\n> > ```\n> {IMARKER} {VERSION}\n> ```\n{IMARKER} 0.1.0\n",
            "mismatch",
        ),
    ],
)
def test_qa_nested_container_depth_instruction_evidence(
    result_text, expected_observation
):
    """QA finding 1: instruction observations see the same depth-aware bounds."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == expected_observation, (
        f"Expected {expected_observation} for nested container fence, "
        f"got {obs['instruction_observation']}"
    )
    assert VERSION not in json.dumps(obs)


@pytest.mark.parametrize(
    "result_text",
    [
        f"> ```\n- ```\n{MARKER} {GOOD}\n",
        f"> - ```\n- ```\n{MARKER} {GOOD}\n",
        f"> > ```\n- ```\n{MARKER} {GOOD}\n",
        f"> - ```\n> > ```\n{MARKER} {GOOD}\n> - ```\n",
    ],
)
def test_different_container_prefixes_hide_task_marker(result_text):
    """A delimiter outside the opener's container ancestry leaves it open."""
    obs = observe(envelope(result_text))
    assert obs["task_classification"] == "absent"


@pytest.mark.parametrize(
    "result_text",
    [
        f"> ```\n- ```\n{IMARKER} {VERSION}\n",
        f"> - ```\n- ```\n{IMARKER} {VERSION}\n",
        f"> > ```\n- ```\n{IMARKER} {VERSION}\n",
        f"> - ```\n> > ```\n{IMARKER} {VERSION}\n> - ```\n",
    ],
)
def test_different_container_prefixes_hide_instruction_marker(result_text):
    """Instruction evidence follows the same conservative fence boundary."""
    obs = observe(envelope(result_text), expected_instruction=VERSION)
    assert obs["instruction_observation"] == "absent"


# --- QA finding 2: duplicate keys in the terminal JSON --------------------


def test_duplicate_result_keys_are_unverifiable_in_both_orders():
    """QA finding 2: two ``result`` keys are ambiguous, whichever order."""
    wrong_then_right = raw_object_line(
        [
            ("type", "result"),
            ("subtype", "success"),
            ("is_error", False),
            ("result", f"{MARKER} {OTHER}"),
            ("result", f"{MARKER} {GOOD}"),
        ]
    )
    right_then_wrong = raw_object_line(
        [
            ("type", "result"),
            ("subtype", "success"),
            ("is_error", False),
            ("result", f"{MARKER} {GOOD}"),
            ("result", f"{MARKER} {OTHER}"),
        ]
    )
    for raw in (wrong_then_right, right_then_wrong):
        obs = observe(raw)
        assert obs["task_classification"] == "unverifiable", obs
        assert obs["reason"] == "duplicate_json_keys"
        assert obs["task_marker_count"] == 0
        assert obs["duplicate_task_markers"] is False
        assert GOOD not in json.dumps(obs)
        assert OTHER not in json.dumps(obs)


@pytest.mark.parametrize(
    "pairs, nested_duplicate",
    [
        # duplicate ``type``
        (
            [
                ("type", "result"),
                ("type", "assistant"),
                ("subtype", "success"),
                ("is_error", False),
                ("result", f"{MARKER} {GOOD}"),
            ],
            False,
        ),
        # duplicate ``subtype``
        (
            [
                ("type", "result"),
                ("subtype", "error_during_execution"),
                ("subtype", "success"),
                ("is_error", False),
                ("result", f"{MARKER} {GOOD}"),
            ],
            False,
        ),
        # duplicate ``is_error``
        (
            [
                ("type", "result"),
                ("subtype", "success"),
                ("is_error", True),
                ("is_error", False),
                ("result", f"{MARKER} {GOOD}"),
            ],
            False,
        ),
        # duplicate key inside a nested object
        (
            [
                ("type", "result"),
                ("subtype", "success"),
                ("is_error", False),
                ("result", f"{MARKER} {GOOD}"),
            ],
            True,
        ),
    ],
)
def test_duplicate_envelope_fields_are_unverifiable(pairs, nested_duplicate):
    """Any duplicated key in a candidate object makes the artifact ambiguous."""
    raw = raw_object_line(pairs)
    if nested_duplicate:
        line = raw.decode().rstrip("\n")[:-1]
        raw = (line + ',"usage":{"input_tokens":1,"input_tokens":2}}\n').encode()
    obs = observe(raw)
    assert obs["task_classification"] == "unverifiable", obs
    assert obs["reason"] == "duplicate_json_keys"
    assert GOOD not in json.dumps(obs)


def test_unique_keys_still_parse_after_duplicate_rejection():
    """Control: the duplicate-key guard does not reject well-formed envelopes."""
    raw = raw_object_line(
        [
            ("type", "result"),
            ("subtype", "success"),
            ("is_error", False),
            ("result", f"{MARKER} {GOOD}"),
            ("usage", {"input_tokens": 1, "output_tokens": 2}),
        ]
    )
    obs = observe(raw)
    assert obs["task_classification"] == "final_only"
    assert obs["reason"] == "final_result_marker"
    assert obs["source_shape"] == "claude_terminal_json"


def test_duplicate_keys_reuse_the_declared_unverifiable_outcome():
    """The duplicate-key path adds no new classification value."""
    raw = raw_object_line(
        [
            ("type", "result"),
            ("subtype", "success"),
            ("is_error", False),
            ("result", f"{MARKER} {GOOD}"),
            ("result", f"{MARKER} {GOOD}"),
        ]
    )
    obs = observe(raw)
    assert obs["task_classification"] in TASK_CLASSIFICATIONS
    assert obs["task_classification"] == "unverifiable"
    assert obs["capture_covers_start"] is False
    assert obs["instruction_observation"] == "unverifiable"
