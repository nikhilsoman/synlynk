import json

from synlynk.harness_adapters.claude import ClaudeAdapter
from synlynk.harness_adapters.request import DispatchRequest


def test_claude_translate_permissions_maps_tools():
    adapter = ClaudeAdapter()
    flags = adapter.translate_permissions(["write:repo"], read_only=False)
    assert flags[0] == "--allowedTools"


def test_claude_translate_permissions_empty_returns_empty():
    adapter = ClaudeAdapter()
    assert adapter.translate_permissions([], read_only=False) == []


def test_claude_build_cmd_includes_dispatch_flags():
    cmd = ClaudeAdapter().build_cmd(DispatchRequest(agent="claude", task="fix it", permissions=["write:src/"]))
    assert "--allowedTools" in cmd


def test_claude_parse_output_populates_lifecycle_and_compatibility_evidence():
    lifecycle_event = {
        "event_type": "terminal", "job_id": "job-1", "contract_id": "c",
        "event_id": "e-1", "sequence": 1, "harness": "claude", "role": "dev",
        "process_result": {"exit_code": 0},
    }
    raw = "SYNLYNK_TASK_RECEIVED: digest\nSYNLYNK_LIFECYCLE_EVENT: " + json.dumps(lifecycle_event)
    parsed = ClaudeAdapter().parse_output(raw)
    assert len(parsed.lifecycle_events) == 1
    assert parsed.compatibility_evidence["compatibility"] is True
    assert parsed.compatibility_evidence["receipt"] == "digest"


def test_claude_observe_receipts_is_separate_from_parse_output():
    """The observation seam must not change parse_output's legacy contract."""
    digest = "c" * 64
    adapter = ClaudeAdapter()
    raw = json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "result": f"review text\nSYNLYNK_TASK_RECEIVED: {digest}",
    }) + "\n"

    observation = adapter.observe_receipts(raw.encode(), digest, "0.23.0-dev")
    parsed = adapter.parse_output(raw)

    assert observation["task_classification"] == "final_only"
    assert observation["source_shape"] == "claude_terminal_json"
    assert observation["instruction_observation"] == "absent"
    # parse_output still reports only presence of a marker in the raw text,
    # with no knowledge of the expected digest.
    assert parsed.compatibility_evidence["receipt"] is None


def test_claude_observe_receipts_rejects_unsupported_artifact():
    digest = "c" * 64
    observation = ClaudeAdapter().observe_receipts(
        f"SYNLYNK_TASK_RECEIVED: {digest}\n".encode(), digest, None
    )
    assert observation["task_classification"] == "unverifiable"
    assert observation["reason"] == "no_terminal_result"


def test_claude_classify_failure_returns_none():
    assert ClaudeAdapter().classify_failure(1, "unrelated error", "") is None


def test_claude_resolve_model():
    assert ClaudeAdapter().resolve_model("fast", None)
