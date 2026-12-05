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
MARKER = "SYNLYNK_TASK_RECEIVED:"
IMARKER = "SYNLYNK_INSTRUCTION_VERSION:"
VERSION = "0.23.0-dev"


def envelope(result_text, **overrides):
    """One physical line holding a Claude terminal success envelope."""
    obj = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": result_text,
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }
    obj.update(overrides)
    return (json.dumps(obj) + "\n").encode()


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
        (f"{IMARKER} 0.1.0\n{IMARKER} {VERSION}", VERSION, "matching"),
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

def test_task_receipt_prompt_keeps_first_output_and_adds_final_result_request():
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_task_receipt_instruction(GOOD)

    assert "very first output" in text
    assert f"SYNLYNK_TASK_RECEIVED: {GOOD}" in text
    assert "final" in text.lower()
    assert "complete line" in text.lower()


def test_instruction_receipt_prompt_keeps_legacy_lines_and_adds_final_result_request():
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_instruction_receipt_instruction("CLAUDE.md")

    assert "## Instruction Receipt (required)" in text
    assert "second output line" in text
    assert "SYNLYNK_INSTRUCTION_VERSION: <version>" in text
    assert "SYNLYNK_INSTRUCTION_VERSION: none" in text
    assert "final" in text.lower()


def test_prompt_does_not_claim_final_result_proves_first_output():
    import synlynk.dispatch as dispatch_mod

    text = dispatch_mod._render_task_receipt_instruction(GOOD)
    assert "does not replace" in text.lower()
