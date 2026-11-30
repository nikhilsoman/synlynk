"""synklynk costs: token extraction, cost estimation, and budget checks."""

import json
import os
import re
import time

from dataclasses import dataclass
from typing import Optional

from synlynk._lazy import pkg as _pkg


class _TokenCounts(object):
    __slots__ = ("input_tokens", "output_tokens", "cache_read_tokens", "basis", "turns")

    def __init__(self, input_tokens, output_tokens, cache_read_tokens, basis="none", turns=None):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_tokens = cache_read_tokens
        self.basis = basis
        self.turns = list(turns or [])

    def __iter__(self):
        yield self.input_tokens
        yield self.output_tokens

    def __len__(self):
        return 2


@dataclass
class DispatchTelemetry:
    """Completion and usage facts emitted by a structured harness stream.

    ``available`` is deliberately separate from ``completed``: an invalid or
    unsupported stream must go through the legacy stdout fallback, while a
    valid terminal event is authoritative even when the human-readable output
    contains words such as "failed".
    """

    available: bool = False
    completed: Optional[bool] = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    model: Optional[str] = None
    error: Optional[str] = None
    turns: list = None


def parse_dispatch_turns(output_text: str, agent: str = "") -> list:
    """Return per-turn usage deltas from a structured harness stream.

    Codex emits ``turn.completed`` usage cumulatively.  The previous parser
    retained only the final event, which made a repeated full-context retry
    indistinguishable from an ordinary multi-turn task.  Store both the
    cumulative counters and the delta charged by each turn so the cost ledger
    can show where an inflated invocation spent its tokens.
    """
    if agent != "codex":
        return []
    turns = []
    previous = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    for line in (output_text or "").splitlines():
        try:
            event = json.loads(line.strip())
        except (TypeError, ValueError):
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        usage = event.get("usage")
        if not isinstance(usage, dict):
            continue
        try:
            cumulative = {
                "input_tokens": int(usage["input_tokens"]),
                "output_tokens": int(usage["output_tokens"]) + int(usage.get("reasoning_output_tokens", 0)),
                "cache_read_tokens": int(usage.get("cached_input_tokens", 0)),
            }
        except (KeyError, TypeError, ValueError):
            continue
        delta = {
            key: value - previous[key] if value >= previous[key] else value
            for key, value in cumulative.items()
        }
        turns.append({
            "turn": len(turns) + 1,
            **delta,
            "cumulative_input_tokens": cumulative["input_tokens"],
            "cumulative_output_tokens": cumulative["output_tokens"],
            "cumulative_cache_read_tokens": cumulative["cache_read_tokens"],
        })
        previous = cumulative
    return turns


def parse_dispatch_telemetry(output_text: str, agent: str = "") -> Optional[DispatchTelemetry]:
    """Parse Claude/Codex structured completion events.

    Claude's JSON mode emits one result object; Codex emits JSONL events.  A
    structured stream is considered available only after a recognized
    terminal event is seen, which keeps Grok/Agy and malformed output on the
    existing stdout-regex path.
    """
    if agent not in {"claude", "codex"}:
        return None
    events = []
    text = (output_text or "").strip()
    if not text:
        return None
    try:
        whole = json.loads(text)
    except (TypeError, ValueError):
        whole = None
    if isinstance(whole, dict):
        events = [whole]
    else:
        for line in text.splitlines():
            try:
                event = json.loads(line.strip())
            except (TypeError, ValueError):
                continue
            if isinstance(event, dict):
                events.append(event)

    telemetry = DispatchTelemetry()
    terminal = None
    usage = None
    for event in events:
        event_type = event.get("type")
        if agent == "codex" and event_type == "turn.completed":
            terminal = event
        elif agent == "claude" and event_type == "result":
            terminal = event
        elif event_type in {"error", "turn.failed"} or event.get("is_error") is True:
            terminal = event
    if terminal is None:
        return None

    telemetry.available = True
    failed = terminal.get("is_error") is True or terminal.get("type") in {"error", "turn.failed"}
    if agent == "claude" and terminal.get("subtype") not in (None, "success"):
        failed = True
    telemetry.completed = not failed
    if failed:
        telemetry.error = str(terminal.get("error") or terminal.get("subtype") or "structured harness error")
    usage = terminal.get("usage")
    if isinstance(usage, dict):
        try:
            telemetry.input_tokens = int(usage.get("input_tokens", 0))
            telemetry.output_tokens = int(usage.get("output_tokens", 0))
            if agent == "codex":
                telemetry.output_tokens += int(usage.get("reasoning_output_tokens", 0))
                telemetry.cache_read_tokens = int(usage.get("cached_input_tokens", 0))
            else:
                telemetry.input_tokens += int(usage.get("cache_creation_input_tokens", 0))
                telemetry.cache_read_tokens = int(usage.get("cache_read_input_tokens", 0))
        except (TypeError, ValueError):
            pass
    telemetry.model = terminal.get("model") or terminal.get("model_version")
    telemetry.turns = parse_dispatch_turns(output_text, agent=agent)
    return telemetry


def _extract_codex_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parses codex exec --json's newline-delimited event stream.

    Returns the cumulative turn_completed usage object, or None on any failure.
    """
    usage = None
    for line in output_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            candidate = event.get("usage")
            if isinstance(candidate, dict):
                usage = candidate
    if usage is None:
        return None
    try:
        in_tokens = int(usage["input_tokens"])
        out_tokens = int(usage["output_tokens"]) + int(usage.get("reasoning_output_tokens", 0))
        cache_read_tokens = int(usage.get("cached_input_tokens", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(
        in_tokens, out_tokens, cache_read_tokens, "structured_output",
        turns=parse_dispatch_turns(output_text, agent="codex"),
    )


def _extract_claude_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parses claude -p --output-format stream-json --verbose's event stream.

    Returns the cumulative result-event usage object, or None on any failure.
    cache_creation_input_tokens is folded into input_tokens (both are
    non-cache-read, billable token pools in the CLI's own accounting; the
    rate table has no separate cache-write tier).
    """
    usage = None
    for line in output_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            candidate = event.get("usage")
            if isinstance(candidate, dict):
                usage = candidate
    if usage is None:
        return None
    try:
        in_tokens = int(usage["input_tokens"]) + int(usage.get("cache_creation_input_tokens", 0))
        out_tokens = int(usage["output_tokens"])
        cache_read_tokens = int(usage.get("cache_read_input_tokens", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(in_tokens, out_tokens, cache_read_tokens, "structured_output")


def _extract_agy_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parses agy -p --output-format json's single JSON object response.

    Unlike Codex/Claude, agy emits exactly one JSON object per invocation,
    not a newline-delimited event stream, so only the last non-empty line
    needs parsing. thinking_tokens is folded into output_tokens (billable
    output, mirrors Codex's reasoning_output_tokens treatment). No
    cache-read concept exists in agy's usage shape, so cache_read_tokens
    is always 0. A non-"SUCCESS" status is treated as extraction failure
    (falls back to the regex chain) since no failure-mode schema has been
    observed live.
    """
    lines = [line.strip() for line in output_text.splitlines() if line.strip()]
    if not lines:
        return None
    try:
        event = json.loads(lines[-1])
    except (ValueError, TypeError):
        return None
    if not isinstance(event, dict) or event.get("status") != "SUCCESS":
        return None
    usage = event.get("usage")
    if not isinstance(usage, dict):
        return None
    try:
        in_tokens = int(usage["input_tokens"])
        out_tokens = int(usage["output_tokens"]) + int(usage.get("thinking_tokens", 0))
        cache_read_tokens = int(usage.get("cache_read_tokens", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(in_tokens, out_tokens, cache_read_tokens, "structured_output")


def _extract_muse_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parse Muse ``exec --json`` JSONL output (single JSON or event stream).

    Muse wraps model events in an envelope whose usage object lives below
    ``payload`` (for example, ``payload_type == "model.completed"``).  Keep
    walking each decoded event so this parser follows the raw CLI stream
    rather than synlynk's internal session-event wrapper.  The direct usage
    and legacy event shapes remain supported for older Muse builds.
    """
    usage = None

    def _usage_candidates(value):
        if isinstance(value, dict):
            candidate = value.get("usage")
            if isinstance(candidate, dict):
                yield candidate
            # Some Muse terminal records call this field completed_usage.
            candidate = value.get("completed_usage")
            if isinstance(candidate, dict):
                yield candidate
            for child in value.values():
                yield from _usage_candidates(child)
        elif isinstance(value, list):
            for child in value:
                yield from _usage_candidates(child)

    usage_keys = {
        "input_tokens", "output_tokens", "prompt_tokens", "completion_tokens",
        "cached_tokens", "cache_read_tokens", "cached_input_tokens",
    }
    for line in output_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict):
            for candidate in _usage_candidates(event):
                if usage_keys.intersection(candidate):
                    usage = candidate
    if usage is None:
        return None
    try:
        in_tokens = int(usage.get("input_tokens", usage.get("prompt_tokens", 0)))
        out_tokens = int(usage.get("output_tokens", usage.get("completion_tokens", 0)))
        cache_read_tokens = int(usage.get("cached_tokens", usage.get("cache_read_tokens", 0)))
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(in_tokens, out_tokens, cache_read_tokens, "structured_output")



def _event_shows_real_activity(event) -> bool:
    """True if a parsed log event is direct evidence the job did real work."""
    if not isinstance(event, dict):
        return False
    if event.get("status") == "SUCCESS" and event.get("response", None) not in (None, ""):
        return True
    if event.get("type") == "assistant":
        message = event.get("message")
        content = message.get("content", []) if isinstance(message, dict) else []
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and (
                    block.get("type") == "tool_use"
                    or (block.get("type") == "text" and (block.get("text") or "").strip())
                ):
                    return True
    # Codex item events (item.completed, item.started)
    if event.get("type") in ("item.completed", "item.started"):
        item = event.get("item") or {}
        if isinstance(item, dict):
            item_type = item.get("type")
            if item_type == "command_execution":
                return True
            if item_type == "agent_message" and (item.get("text") or "").strip():
                return True
    # Codex / general turn usage
    if event.get("type") == "turn.completed":
        usage = event.get("usage") or {}
        if isinstance(usage, dict) and (usage.get("output_tokens", 0) or 0) > 0:
            return True
    # Grok structured / multi-turn output
    if (event.get("num_turns", 0) or 0) > 1:
        return True
    if (event.get("text") or "").strip():
        return True
    return False


def _log_has_prior_activity_evidence(lines) -> bool:
    """True if any line in `lines`, parsed as JSON, shows real activity."""
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except (ValueError, TypeError):
            continue
        if _event_shows_real_activity(event):
            return True
    return False


def _log_has_permission_denied_signature(output_text: str) -> bool:
    """Detect the headless permission auto-denial signature in harness output."""
    text = output_text or ""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return False

    signature_phrases = (
        "no output produced",
        "permission that headless mode cannot prompt for",
        "auto-denied",
        # Grok's shell-denied path can still return exit 0 from the wrapper.
        "execution denied in headless sandbox",
        "shell execution denied",
        "sandbox denies shell execution",
    )
    signature_window = lines[-80:]
    lowered_window = "\n".join(
        line.lower() for line in signature_window if line == line.lstrip()
    )
    if lowered_window and any(phrase in lowered_window for phrase in signature_phrases):
        if not _log_has_prior_activity_evidence(lines):
            return True

    # Some logs append a short trailer after the structured result. Scan the
    # tail backwards so the signal stays deterministic when the JSON line is
    # not literally the final non-empty line.
    offset = len(lines) - len(signature_window)
    for window_index in range(len(signature_window) - 1, -1, -1):
        line = signature_window[window_index]
        try:
            event = json.loads(line.strip())
        except (ValueError, TypeError):
            continue

        if not isinstance(event, dict) or event.get("status") != "SUCCESS":
            continue
        if event.get("response", None) != "":
            continue
        try:
            num_turns = int(event.get("num_turns", 0))
        except (TypeError, ValueError):
            continue
        if num_turns <= 1:
            absolute_index = offset + window_index
            if _log_has_prior_activity_evidence(lines[:absolute_index]):
                return False
            return True

    return False


def _extract_grok_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parses grok -p --output-format json's single, pretty-printed JSON object.

    Unlike Codex/Claude (newline-delimited event streams) or Agy (single-line
    JSON), grok emits one multi-line pretty-printed JSON object per invocation,
    so the entire captured text is parsed as one document rather than scanned
    line by line. reasoning_tokens is folded into output_tokens (mirrors
    Codex's reasoning_output_tokens and Agy's thinking_tokens treatment).
    cache_read_input_tokens is kept as its own tier rather than folded into
    input_tokens: live testing confirmed total_tokens == input_tokens +
    cache_read_input_tokens + output_tokens across three separate runs, so
    it is a genuine additive pool (like Claude's cache_read_input_tokens),
    not a subset of input_tokens (unlike Codex's cached_input_tokens). A
    failure response (`{"type": "error", ...}`) has no "usage" key, so a
    missing or malformed usage object is the extraction-failure signal —
    there is no explicit status field to check on success.
    """
    try:
        event = json.loads(output_text.strip())
    except (ValueError, TypeError):
        return None
    if not isinstance(event, dict):
        return None
    usage = event.get("usage")
    if not isinstance(usage, dict):
        return None
    try:
        in_tokens = int(usage["input_tokens"])
        out_tokens = int(usage["output_tokens"]) + int(usage.get("reasoning_tokens", 0))
        cache_read_tokens = int(usage.get("cache_read_input_tokens", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(in_tokens, out_tokens, cache_read_tokens, "structured_output")


def _extract_openrouter_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parse an OpenRouter/OpenAI-compatible chat-completion response.

    ``synlynk gateway dispatch`` prints the response as one JSON object with
    token usage in the standard ``usage`` mapping.
    """
    try:
        event = json.loads(output_text.strip())
    except (ValueError, TypeError):
        return None
    if not isinstance(event, dict):
        return None
    usage = event.get("usage")
    if not isinstance(usage, dict):
        return None
    try:
        in_tokens = int(usage["prompt_tokens"])
        out_tokens = int(usage["completion_tokens"])
    except (KeyError, TypeError, ValueError):
        return None
    return _TokenCounts(in_tokens, out_tokens, 0, "structured_output")


# Aider abbreviates with a 1000-based suffix: "2.3k" is 2300, "1.2m" is 1_200_000.
_LOCAL_SUFFIX_SCALE = {"k": 1_000, "m": 1_000_000}
_LOCAL_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)([kKmM])?"
# One line per message. Cache clauses are optional and always sit between
# sent and received (aider/coders/base_coder.py calculate_and_show_tokens_and_cost).
_LOCAL_TOKENS_RE = re.compile(
    rf"Tokens:\s*{_LOCAL_AMOUNT}\s*sent"
    rf"(?:,\s*{_LOCAL_AMOUNT}\s*cache write)?"
    rf"(?:,\s*{_LOCAL_AMOUNT}\s*cache hit)?"
    rf",\s*{_LOCAL_AMOUNT}\s*received"
)


def _parse_local_amount(number: str, suffix: Optional[str]) -> int:
    """Parse an aider token amount, including thousands separators and k/m suffixes."""
    value = float(number.replace(",", ""))
    if suffix:
        value *= _LOCAL_SUFFIX_SCALE[suffix.lower()]
    # 2.3 * 1000 is not exact in binary floats (2299.999...), so round.
    return int(round(value))


def _extract_local_structured(output_text: str) -> Optional[_TokenCounts]:
    """Parse aider's ``Tokens: X sent, Y received`` lines.

    Aider (the ``local`` harness) prints one line per message and then resets
    ``message_tokens_sent`` / ``message_tokens_received``, so a multi-message
    job is the sum of those lines. Counts may be plain integers (``184``,
    ``7,376``) or abbreviated (``2.3k``, ``1.2m``). ``cache write`` and
    ``cache hit`` clauses may appear between sent and received; they are not
    folded into the sent/received totals aider already printed.
    """
    if not output_text:
        return None
    in_tokens = 0
    out_tokens = 0
    found = False
    for match in _LOCAL_TOKENS_RE.finditer(output_text):
        try:
            in_tokens += _parse_local_amount(match.group(1), match.group(2))
            out_tokens += _parse_local_amount(match.group(7), match.group(8))
        except (TypeError, ValueError, KeyError):
            continue
        found = True
    if not found:
        return None
    return _TokenCounts(in_tokens, out_tokens, 0, "structured_output")


def extract_tokens(output_text: str, agent: str = None) -> tuple:
    """Regex-scrapes token counts from AI CLI stdout, or delegates to a
    per-agent structured-output adapter when one exists.

    Returns a pair-compatible object with .cache_read_tokens for cache-aware output.
    """
    if agent == "codex":
        structured = _extract_codex_structured(output_text)
        if structured is not None:
            return structured
    if agent == "claude":
        structured = _extract_claude_structured(output_text)
        if structured is not None:
            return structured
    if agent == "agy":
        structured = _extract_agy_structured(output_text)
        if structured is not None:
            return structured
    if agent == "grok":
        structured = _extract_grok_structured(output_text)
        if structured is not None:
            return structured
    if agent == "openrouter":
        structured = _extract_openrouter_structured(output_text)
        if structured is not None:
            return structured
    if agent == "muse":
        structured = _extract_muse_structured(output_text)
        if structured is not None:
            return structured
    if agent == "local":
        structured = _extract_local_structured(output_text)
        if structured is not None:
            return structured

    def _parse_count(value: str) -> int:
        return int(value.replace(",", ""))

    patterns = [
        (r'Input tokens:\s*([\d,]+).*?Output tokens:\s*([\d,]+)', re.DOTALL | re.IGNORECASE),
        (r'"usage"\s*:\s*\{[^}]*"input_tokens"\s*:\s*([\d,]+)[^}]*"output_tokens"\s*:\s*([\d,]+)', re.DOTALL | re.IGNORECASE),
        (r'"input_tokens":\s*([\d,]+).*?"output_tokens":\s*([\d,]+)', re.DOTALL | re.IGNORECASE),
        (r'Tokens used:\s*([\d,]+)\s+input,\s*([\d,]+)\s+output', re.IGNORECASE),
        (r'prompt_tokens:\s*([\d,]+).*?completion_tokens:\s*([\d,]+)', re.DOTALL | re.IGNORECASE),
    ]
    in_tokens = 0
    out_tokens = 0
    basis = "none"
    for pat, flags in patterns:
        m = re.search(pat, output_text, flags)
        if m:
            in_tokens = _parse_count(m.group(1))
            out_tokens = _parse_count(m.group(2))
            basis = "regex_pair"
            break
    if not in_tokens and not out_tokens:
        m = re.search(r'(?:Tokens used|Total tokens)\s*[:\n]\s*([\d,]+)', output_text, re.IGNORECASE)
        if m:
            total = _parse_count(m.group(1))
            in_tokens = int(total * 0.8)
            out_tokens = total - in_tokens
            basis = "total_split"

    cache_read_tokens = 0
    cache_patterns = [
        r'"(?:cached_tokens|cache_read_tokens)"\s*:\s*([\d,]+)',
        r'Cache read tokens:\s*([\d,]+)',
        r'Cached tokens:\s*([\d,]+)',
    ]
    for pat in cache_patterns:
        m = re.search(pat, output_text, re.IGNORECASE)
        if m:
            cache_read_tokens = _parse_count(m.group(1))
            break

    return _TokenCounts(in_tokens, out_tokens, cache_read_tokens, basis)


def extract_model_version(output_text: str, agent: str = None) -> str:
    """
    Tier 1: Parse model_version from # synlynk-meta block in harness output.
    Tier 2: read model from the harness profile.
    Tier 3 fallback: read default_model from .synlynk/config.json for the harness.
    Returns 'unknown' if neither source provides a value.
    """
    # Tier 1: structured header
    m = re.search(r"#\s*synlynk-meta.*?model_version\s*=\s*(\S+)", output_text,
                  re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()

    # Tier 2: agent profile override
    if agent:
        profile = _pkg("_load_agent_profile")(agent)
        model = profile.get("model")
        if model and model != "unknown":
            return model

    # Tier 3: config default
    if agent:
        config = _pkg("load_config")()
        agents_cfg = config.get("agents", {})
        default = agents_cfg.get(agent, {}).get("default_model")
        if default:
            return default

    return "unknown"


def extract_verifier_meta(output_text: str) -> Optional[dict]:
    """Parses the # synlynk-meta block from a verifier harness's output.

    Returns dict with quality, correct, rework_needed, verifier_model — or None if absent.
    """
    if not output_text:
        return None
    text = output_text
    if text.strip().startswith("{") and text.strip().endswith("}"):
        try:
            parsed = json.loads(text.strip())
            if isinstance(parsed, dict) and "result" in parsed and isinstance(parsed["result"], str):
                text = parsed["result"]
        except Exception:
            pass

    m = re.search(r"#\s*synlynk-meta\s*\n((?:[^\n]+\n?)+)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"#\s*synlynk-meta(?:\n|\\n)((?:[^\n\\]+(?:\n|\\n)?)+)", text, re.IGNORECASE)
    if not m:
        return None
    block = m.group(1).replace("\\n", "\n")
    meta = {}
    for line in block.splitlines():
        delim = "=" if "=" in line else (":" if ":" in line else None)
        if delim:
            k, _, v = line.partition(delim)
            k = k.strip(" -*#`").lower()
            v = v.strip(" -*#`")
            if k == "quality":
                try:
                    meta["quality"] = float(v)
                except ValueError:
                    pass
            elif k == "correct":
                meta["correct"] = v.lower() in ("true", "yes", "1")
            elif k == "rework_needed":
                meta["rework_needed"] = v.lower() in ("true", "yes", "1")
            elif k == "verifier_model":
                meta["verifier_model"] = v
    return meta if "quality" in meta else None


_DEFAULT_MODEL_RATE = {"input": 0.003, "output": 0.015, "cache_read": 0.0000003}
_EXPECTED_RATE_UNIT = "usd_per_1k_tokens"
_HARDCODED_FALLBACK_RATES = {
    "rates_updated_at": None,
    "unit": _EXPECTED_RATE_UNIT,
    "models": {
        "claude-opus-4-8": {"input": 0.015, "output": 0.075, "cache_read": 0.0000015},
        "claude-sonnet-4-6": {"input": 0.003, "output": 0.015, "cache_read": 0.0000003},
        "gpt-5.6-terra": {"input": 0.00125, "output": 0.01, "cache_read": 0.000000125},
        "gpt-5-codex": {"input": 0.00125, "output": 0.01, "cache_read": 0.000000125},
        "gpt-5.4-mini": {"input": 0.00075, "output": 0.0045, "cache_read": 0.000000075},
        "gemini-2.5-pro": {"input": 0.00125, "output": 0.01, "cache_read": 0.000125},
        "grok-build": {"input": 0.001, "output": 0.002, "cache_read": 0.0000001},
        "grok-composer-2.5-fast": {"input": 0.002, "output": 0.01, "cache_read": 0.0000002},
        "muse-spark-1.3": {"input": 0.00125, "output": 0.00425, "cache_read": 0.00015},
    },
    "default": _DEFAULT_MODEL_RATE,
    "billing_mode": {"default": "subscription", "local": "actual"},
}
_RATES_PATH = ".synlynk/model_rates.json"


def _load_model_rates() -> dict:
    """Loads .synlynk/model_rates.json and falls back to hardcoded rates when needed."""
    if not os.path.exists(_RATES_PATH):
        return _HARDCODED_FALLBACK_RATES
    try:
        with open(_RATES_PATH) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        print(f"WARNING: {_RATES_PATH} is unreadable; falling back to hardcoded default rates")
        return _HARDCODED_FALLBACK_RATES
    if data.get("unit") != _EXPECTED_RATE_UNIT:
        print(
            f"WARNING: {_RATES_PATH} has missing or unexpected 'unit' "
            f"(expected {_EXPECTED_RATE_UNIT!r}, got {data.get('unit')!r}); "
            "falling back to hardcoded default rates to avoid a pricing unit mismatch"
        )
        return _HARDCODED_FALLBACK_RATES
    data.setdefault("default", _DEFAULT_MODEL_RATE)
    data.setdefault("models", {})
    data.setdefault("billing_mode", {"default": "subscription", "local": "actual"})
    return data


def _resolve_billing_mode(agent: str) -> str:
    """Resolves billing mode for a harness; local is always actual."""
    normalized_agent = os.path.basename(agent or "")
    if normalized_agent == "local":
        return "actual"
    rates = _load_model_rates()
    billing_mode = rates.get("billing_mode", {})
    return billing_mode.get(normalized_agent, billing_mode.get("default", "subscription"))


def _model_rate_for_version(model_version, agent=None):
    normalized_agent = os.path.basename(agent or "")
    if normalized_agent == "local":
        return {"input": 0.0, "output": 0.0, "cache_read": 0.0}
    rates = _load_model_rates()
    return rates["models"].get(model_version, rates["default"])


@dataclass
class PaymentValue:
    api_equivalent_usd: float
    actual_usd: float
    mode: str
    quota_pct_used: Optional[float] = None
    credit_remaining_usd: Optional[float] = None


def _payment_model_config_for_agent(agent: str) -> dict:
    """Return the configured payment model block for a harness."""
    config = _pkg("load_config")() or {}
    harness_billing = config.get("harness_billing", {})
    if isinstance(harness_billing, dict) and isinstance(harness_billing.get(agent), dict):
        billing = dict(harness_billing[agent])
        billing["mode"] = billing.get("payment_mode", billing.get("mode", "pay_as_you_go"))
        return billing
    payment_models = config.get("payment_models", {})
    if not isinstance(payment_models, dict):
        return {"mode": "pay_as_you_go"}
    agent_cfg = payment_models.get(agent, {})
    return agent_cfg if isinstance(agent_cfg, dict) else {"mode": "pay_as_you_go"}


def _subscription_actual_usd(
    agent: str,
    tokens_in: int,
    tokens_out: int,
    pm_config: dict,
    model: Optional[str] = None,
    track: Optional[str] = None,
) -> tuple:
    """Return (actual_usd, quota_pct_used) for subscription mode."""
    from synlynk.quota import _upsert_agent_quota, resolve_harness_track

    track = track or resolve_harness_track(agent, model)
    get_db = _pkg("_get_db")
    conn = get_db()
    row_in = None
    row_out = None
    try:
        res = conn.execute("PRAGMA table_info(harness_quotas)")
        cols = {row[1] for row in res} if hasattr(res, "__iter__") and not isinstance(res, (str, bytes)) else set()
        has_track = "track" in cols
        if has_track:
            cur_in = conn.execute(
                "SELECT used_tokens FROM harness_quotas WHERE harness=? AND track=? "
                "AND quota_type='monthly' AND unit='tokens' AND model='unknown'",
                (agent, track),
            )
            row_in = cur_in.fetchone() if hasattr(cur_in, "fetchone") else None
            cur_out = conn.execute(
                "SELECT used_tokens FROM harness_quotas WHERE harness=? AND track=? "
                "AND quota_type='monthly' AND unit='tokens' AND model='out'",
                (agent, track),
            )
            row_out = cur_out.fetchone() if hasattr(cur_out, "fetchone") else None
        else:
            cur_in = conn.execute(
                "SELECT used_tokens FROM harness_quotas WHERE harness=? "
                "AND quota_type='monthly' AND unit='tokens' AND model='unknown'",
                (agent,),
            )
            row_in = cur_in.fetchone() if hasattr(cur_in, "fetchone") else None
            cur_out = conn.execute(
                "SELECT used_tokens FROM harness_quotas WHERE harness=? "
                "AND quota_type='monthly' AND unit='tokens' AND model='out'",
                (agent,),
            )
            row_out = cur_out.fetchone() if hasattr(cur_out, "fetchone") else None
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass

    prior_used_in = int(row_in[0]) if row_in else 0
    prior_used_out = int(row_out[0]) if row_out else 0

    projected = int(pm_config.get("projected_monthly_tokens") or 10_000_000)
    now = time.localtime()
    prior_month = now.tm_mon - 1 or 12
    prior_year = now.tm_year if now.tm_mon > 1 else now.tm_year - 1
    prior_prefix = f"{prior_year:04d}-{prior_month:02d}%"
    conn = get_db()
    prior_total = 0
    try:
        cur = conn.execute(
            "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM cost_entries_effective "
            "WHERE (harness=? OR agent=?) AND session_date LIKE ? "
            "AND cost_source != 'true_up_reconciliation'",
            (agent, agent, prior_prefix),
        )
        if hasattr(cur, "fetchone"):
            row = cur.fetchone()
            if row:
                prior_total = row[0]
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass
    projected = max(1, int(prior_total or 0) or projected)
    amortized_rate = float(pm_config.get("monthly_base_fee_usd") or 0.0) / (projected / 1000.0)
    tier_quota_in = int(pm_config.get("tier_quota_tokens_in") or projected)
    tier_quota_out = int(pm_config.get("tier_quota_tokens_out") or projected)
    rates = _model_rate_for_version(extract_model_version("", agent=agent), agent=agent)
    overage_rate_in = float(pm_config.get("overage_rate_per_1k_in") or rates["input"])
    overage_rate_out = float(pm_config.get("overage_rate_per_1k_out") or rates["output"])

    cumulative_in = prior_used_in + int(tokens_in or 0)
    cumulative_out = prior_used_out + int(tokens_out or 0)

    prior_over_in = max(0, prior_used_in - tier_quota_in)
    prior_over_out = max(0, prior_used_out - tier_quota_out)
    new_over_in = max(0, cumulative_in - tier_quota_in)
    new_over_out = max(0, cumulative_out - tier_quota_out)
    marginal_over_in = new_over_in - prior_over_in
    marginal_over_out = new_over_out - prior_over_out
    base_tokens = max(0, min(cumulative_in, tier_quota_in) - min(prior_used_in, tier_quota_in))
    base_tokens += max(0, min(cumulative_out, tier_quota_out) - min(prior_used_out, tier_quota_out))
    actual_usd = base_tokens / 1000 * amortized_rate
    has_overage_config = (
        pm_config.get("allow_extra_usage", False)
        or "tier_quota_tokens_in" in pm_config
        or "tier_quota_tokens_out" in pm_config
        or "overage_rate_per_1k_in" in pm_config
        or "overage_rate_per_1k_out" in pm_config
    )
    if has_overage_config and pm_config.get("allow_extra_usage") is not False:
        actual_usd += (marginal_over_in / 1000 * overage_rate_in) + (marginal_over_out / 1000 * overage_rate_out)
        cap = pm_config.get("extra_usage_cap_usd")
        if cap is not None:
            actual_usd = min(actual_usd, base_tokens / 1000 * amortized_rate + float(cap))

    pct_in = (cumulative_in / tier_quota_in) if tier_quota_in else 0.0
    pct_out = (cumulative_out / tier_quota_out) if tier_quota_out else 0.0
    quota_pct_used = min(max(pct_in, pct_out), 1.0)

    conn = get_db()
    try:
        _upsert_agent_quota(
            agent,
            "monthly",
            limit_tokens=tier_quota_in,
            used_tokens=cumulative_in,
            track=track,
            model="unknown",
            unit="tokens",
            conn=conn,
        )
        _upsert_agent_quota(
            agent,
            "monthly",
            limit_tokens=tier_quota_out,
            used_tokens=cumulative_out,
            track=track,
            model="out",
            unit="tokens",
            conn=conn,
        )
        conn.commit()
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass

    return actual_usd, quota_pct_used


def _credit_grant_actual_usd(agent: str, api_equivalent_usd: float) -> tuple:
    """Return (actual_usd, remaining_credit_usd) for credit-grant mode."""
    conn = _pkg("_get_db")()
    try:
        rows = conn.execute(
            "SELECT id, remaining_usd FROM credit_grants "
            "WHERE agent=? AND remaining_usd > 0 "
            "AND (expires_at IS NULL OR expires_at > datetime('now')) "
            "ORDER BY granted_at ASC, id ASC",
            (agent,),
        ).fetchall()
        if not rows:
            return api_equivalent_usd, 0.0

        remaining_cost = float(api_equivalent_usd)
        for row_id, remaining in rows:
            if remaining_cost <= 0:
                break
            remaining = float(remaining)
            consume = min(remaining_cost, remaining)
            new_remaining = remaining - consume
            conn.execute(
                "UPDATE credit_grants SET remaining_usd=? WHERE id=?",
                (new_remaining, row_id),
            )
            remaining_cost -= consume

        conn.commit()
        total_remaining = conn.execute(
            "SELECT COALESCE(SUM(remaining_usd), 0) FROM credit_grants "
            "WHERE agent=? AND remaining_usd > 0 "
            "AND (expires_at IS NULL OR expires_at > datetime('now'))",
            (agent,),
        ).fetchone()[0]
        return remaining_cost, float(total_remaining)
    finally:
        conn.close()


def split_billed_tokens(agent: str, tokens_in: int, cache_read_tokens: int = 0) -> tuple:
    """Return (fresh_input, cache_read) for pricing and limit checks.

    Codex ``cached_input_tokens`` is a subset of ``input_tokens``, and
    ``turn.completed`` reports the sum of every tool-loop request. Claude,
    Grok, and Agy report cache reads as a separate pool that is not already
    inside ``input_tokens``.
    """
    fresh = max(0, int(tokens_in or 0))
    cache = max(0, int(cache_read_tokens or 0))
    if os.path.basename(agent or "") == "codex":
        cache = min(cache, fresh)
        fresh -= cache
    return fresh, cache


def api_equivalent_usd(
    agent: str,
    tokens_in: int,
    tokens_out: int,
    cache_read_tokens: int = 0,
    model: Optional[str] = None,
) -> float:
    """Price fresh input, cache reads, and output on the model rate table."""
    model_version = model or extract_model_version("", agent=agent)
    rates = _model_rate_for_version(model_version, agent=agent)
    fresh, cache = split_billed_tokens(agent, tokens_in, cache_read_tokens)
    return (
        (fresh / 1000 * float(rates["input"]))
        + (max(0, int(tokens_out or 0)) / 1000 * float(rates["output"]))
        + (cache / 1000 * float(rates.get("cache_read") or 0.0))
    )


def resolve_payment_value(
    agent: str,
    tokens_in: int,
    tokens_out: int,
    model: Optional[str] = None,
    cache_read_tokens: int = 0,
) -> PaymentValue:
    """Resolve API-equivalent and actual payment values for a harness call."""
    pm_config = _payment_model_config_for_agent(agent)
    mode = pm_config.get("mode", "pay_as_you_go")

    fresh_in, _cache = split_billed_tokens(agent, tokens_in, cache_read_tokens)
    api_equivalent_usd_value = api_equivalent_usd(
        agent, tokens_in, tokens_out, cache_read_tokens, model=model,
    )

    if mode == "subscription":
        actual_usd, quota_pct_used = _subscription_actual_usd(
            agent, fresh_in, tokens_out, pm_config, model=model
        )
        return PaymentValue(
            api_equivalent_usd=api_equivalent_usd_value,
            actual_usd=actual_usd,
            mode=mode,
            quota_pct_used=quota_pct_used,
        )

    if mode == "credit_grant":
        actual_usd, credit_remaining_usd = _credit_grant_actual_usd(agent, api_equivalent_usd_value)
        return PaymentValue(
            api_equivalent_usd=api_equivalent_usd_value,
            actual_usd=actual_usd,
            mode=mode,
            credit_remaining_usd=credit_remaining_usd,
        )

    if mode == "zero_cost":
        return PaymentValue(api_equivalent_usd=api_equivalent_usd_value, actual_usd=0.0, mode=mode)

    return PaymentValue(
        api_equivalent_usd=api_equivalent_usd_value,
        actual_usd=api_equivalent_usd_value,
        mode="pay_as_you_go",
    )


def cmd_cost_true_up(month: str = None, harness: str = None) -> dict:
    """Reconcile subscription cash outlay for a calendar month."""
    from synlynk.db import _insert_cost_row

    month = month or time.strftime("%Y-%m")
    if not re.match(r"^\d{4}-\d{2}$", month):
        raise ValueError("month must use YYYY-MM format")
    config = _pkg("load_config")() or {}
    billing = config.get("harness_billing", {})
    billing = billing if isinstance(billing, dict) else {}
    agents = [harness] if harness else list(billing)
    agents = [a for a in agents if isinstance(billing.get(a), dict) and billing[a].get("payment_mode", billing[a].get("mode")) == "subscription"]
    conn = _pkg("_get_db")()
    try:
        where = ["session_date LIKE ?", "cost_source != 'true_up_reconciliation'"]
        params = [month + "%"]
        if harness:
            where.append("(harness=? OR agent=?)")
            params.extend([harness, harness])
        actual = float(conn.execute("SELECT COALESCE(SUM(actual_usd), 0) FROM cost_entries_effective WHERE " + " AND ".join(where), params).fetchone()[0] or 0.0)
    finally:
        conn.close()
    billed = 0.0
    conn = _pkg("_get_db")()
    try:
        for agent_name in agents:
            cfg = billing[agent_name]
            billed += float(cfg.get("monthly_base_fee_usd") or 0.0)
            if not cfg.get("allow_extra_usage", False):
                continue
            total_tokens = conn.execute(
                "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM cost_entries_effective "
                "WHERE (harness=? OR agent=?) AND session_date LIKE ? "
                "AND cost_source != 'true_up_reconciliation'",
                (agent_name, agent_name, month + "%"),
            ).fetchone()[0]
            threshold = int(cfg.get("projected_monthly_tokens") or 10_000_000)
            overage_tokens = max(0, int(total_tokens or 0) - threshold)
            rates = _model_rate_for_version(extract_model_version("", agent=agent_name), agent=agent_name)
            extra = overage_tokens / 1000.0 * ((rates["input"] + rates["output"]) / 2.0)
            cap = cfg.get("extra_usage_cap_usd")
            billed += min(extra, float(cap)) if cap is not None else extra
    finally:
        conn.close()
    variance = billed - actual
    note = f"End-of-month subscription true-up reconciliation for {month}"
    _insert_cost_row(session_date=month + "-01", agent=harness, harness=harness,
                     cost_source="true_up_reconciliation", total_cost_usd=variance,
                     api_equivalent_usd=0.0, actual_usd=variance,
                     payment_mode="subscription", notes=note)
    _pkg("_generate_costs_md")()
    _pkg("_dr_sync")("costs.md")
    print(f"True-up {month}: billed ${billed:.4f}, recorded ${actual:.4f}, variance ${variance:.4f}")
    return {"month": month, "billed_usd": billed, "recorded_usd": actual, "variance_usd": variance}


_FIXED_DEFAULT_TOKENS_IN = 5000
_FIXED_DEFAULT_TOKENS_OUT = 2000
_HISTORICAL_AVG_MIN_SAMPLES = 3
_HISTORICAL_AVG_LOOKBACK = 20
_SUSPICIOUS_TOKEN_COUNT_CEILING = 2_000_000


def _is_suspicious_token_count(in_tokens: int, out_tokens: int) -> bool:
    """Returns True when a parsed token count looks implausibly large for one exec."""
    return max(in_tokens or 0, out_tokens or 0) > _SUSPICIOUS_TOKEN_COUNT_CEILING


def _estimate_tshirt_tokens(story_id: str = None, discipline: str = None, phase: str = None) -> tuple:
    """Fallback chain for estimated_tshirt token counts.

    Returns (in_tokens, out_tokens, estimate_basis).
    Tier 1: story's estimated_tokens column, split evenly in/out.
    Tier 2: historical average from cost_entries_effective actual/estimated_token_rate rows,
            same discipline+phase, with at least 3 samples.
    Tier 3: fixed conservative default.
    """
    conn = _pkg("_get_db")()
    try:
        if story_id:
            row = conn.execute(
                "SELECT estimated_tokens FROM stories WHERE story_id=?",
                (story_id,),
            ).fetchone()
            if row and row[0]:
                total_tokens = int(row[0])
                half = total_tokens // 2
                return half, total_tokens - half, "story_estimate"

        if discipline and phase:
            rows = conn.execute(
                """SELECT cost_entries_effective.input_tokens, cost_entries_effective.output_tokens
                   FROM cost_entries_effective
                   JOIN stories ON cost_entries_effective.story_id = stories.story_id
                   WHERE stories.discipline = ?
                     AND stories.phase = ?
                     AND cost_entries_effective.cost_source IN ('actual', 'estimated_token_rate')
                   ORDER BY cost_entries_effective.id DESC
                   LIMIT ?""",
                (discipline, phase, _HISTORICAL_AVG_LOOKBACK),
            ).fetchall()
            if len(rows) >= _HISTORICAL_AVG_MIN_SAMPLES:
                avg_in = sum((row[0] or 0) for row in rows) // len(rows)
                avg_out = sum((row[1] or 0) for row in rows) // len(rows)
                return avg_in, avg_out, "historical_avg"

        return _FIXED_DEFAULT_TOKENS_IN, _FIXED_DEFAULT_TOKENS_OUT, "fixed_default"
    finally:
        conn.close()


def _resolve_cost_tier(agent: str, basis: str) -> tuple:
    """Maps an extraction basis + billing mode to (cost_source, estimate_basis).

    Returns (None, None) for basis == 'none' - caller must run the t-shirt
    fallback chain (_estimate_tshirt_tokens) instead.
    """
    if basis in ("regex_pair", "structured_output"):
        billing_mode = _resolve_billing_mode(agent)
        if billing_mode == "actual":
            return "actual", None
        return "estimated_token_rate", basis
    if basis == "total_split":
        return "estimated_tshirt", "total_split"
    return None, None


def update_costs(command: str, in_tokens: int, out_tokens: int, duration: float,
                 cache_read_tokens=None, model_version=None, story_id=None,
                 epic_id=None, phase_id=None, agent=None, basis="none",
                 job_id=None, discipline=None, phase=None,
                 dispatch_context=None, harness=None, agent_role=None,
                 turn_breakdown=None) -> None:
    """Resolves a provenance tier and writes exactly one cost_entries row via
    the _insert_cost_row chokepoint.

    Never skips a write - a zero-token or unextractable result falls through to
    the estimated_tshirt chain.
    """
    agent_name = harness or agent or (command.split()[0] if command else "")
    if not model_version:
        model_version = extract_model_version("", agent=agent_name) if agent_name else "unknown"

    cost_source, estimate_basis = _resolve_cost_tier(agent_name, basis)
    if cost_source is None:
        if in_tokens > 0 or out_tokens > 0:
            cost_source = "estimated_token_rate"
            estimate_basis = None
        else:
            in_tokens, out_tokens, estimate_basis = _estimate_tshirt_tokens(
                story_id=story_id, discipline=discipline, phase=phase
            )
            cost_source = "estimated_tshirt"

    suspicious_token_count = _is_suspicious_token_count(in_tokens, out_tokens)
    if suspicious_token_count:
        print(
            "WARNING: extracted token count "
            f"{in_tokens:,}/{out_tokens:,} exceeds the "
            f"{_SUSPICIOUS_TOKEN_COUNT_CEILING:,} ceiling; logging as [est?]"
        )
        if cost_source == "actual":
            cost_source = "estimated_token_rate"
            estimate_basis = basis if basis != "none" else "suspicious_token_ceiling"

    cache_read_tokens = 0 if cache_read_tokens is None else cache_read_tokens
    payment_value = resolve_payment_value(
        agent_name, in_tokens, out_tokens,
        model=model_version, cache_read_tokens=cache_read_tokens,
    )
    est_cost = payment_value.api_equivalent_usd
    actual_usd = payment_value.actual_usd
    short_cmd = (command[:20] + '...') if len(command) > 20 else command
    ts = time.strftime('%Y-%m-%d %H:%M')
    if suspicious_token_count:
        flag = "[est?] "
    else:
        flag = "" if cost_source == "actual" else ("[legacy] " if cost_source == "legacy_unknown" else "[est] ")
    if payment_value.mode == "subscription":
        mode_tag = "[in-quota]" if actual_usd == 0.0 else "[overage]"
    elif payment_value.mode == "credit_grant":
        mode_tag = "[credit]"
    else:
        mode_tag = ""
    actual_display = f"${actual_usd:.4f} {mode_tag}".strip()
    entry = (f"| {ts} | {agent_name} | 1 | {in_tokens}/{out_tokens} "
             f"| {flag}${est_cost:.4f} | {actual_display} | exec: {short_cmd} |\n")

    from synlynk.db import _insert_cost_row

    if _pkg("_is_migrated")():
        _insert_cost_row(
            session_date=ts, agent=agent or agent_name, model=model_version,
            input_tokens=in_tokens, output_tokens=out_tokens, cache_read_tokens=cache_read_tokens,
            cost_source=cost_source, estimate_basis=estimate_basis, total_cost_usd=est_cost,
            notes=f"exec: {short_cmd}", story_id=story_id, epic_id=epic_id, phase_id=phase_id,
            job_id=job_id,
            api_equivalent_usd=payment_value.api_equivalent_usd,
            actual_usd=actual_usd,
            payment_mode=payment_value.mode,
            dispatch_context=dispatch_context,
            harness=harness or agent_name,
            agent_role=agent_role,
            turn_breakdown=turn_breakdown,
        )
        _pkg("_generate_costs_md")()
        _pkg("_dr_sync")("costs.md")
    else:
        _pkg("_check_upstream_divergence")()
        costs_file = os.path.join(_pkg("_docs_dir")(), "costs.md")
        if not os.path.exists(costs_file):
            return
        with open(costs_file, "a") as f:
            f.write(entry)


def _compute_burn_rate() -> tuple:
    """Returns (avg_usd_per_exec, estimated_execs_remaining) from telemetry.
    Returns (0.0, None) if fewer than 3 costed events."""
    telemetry_file = ".synlynk/telemetry.json"
    if not os.path.exists(telemetry_file):
        return 0.0, None
    try:
        with open(telemetry_file) as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return 0.0, None

    costed = [
        e for e in data
        if e.get("type") == "exec" and e.get("in_tokens", 0) > 0
    ][-10:]

    if len(costed) < 3:
        return 0.0, None

    costs = [
        (e["in_tokens"] / 1000 * 0.003) + (e["out_tokens"] / 1000 * 0.015)
        for e in costed
    ]
    avg = sum(costs) / len(costs)

    total_usd, _ = _pkg("parse_costs_md")()
    config = _pkg("load_config")()
    limit_usd = config["budget"]["limit_usd"]
    remaining_usd = limit_usd - total_usd
    remaining_execs = int(remaining_usd / avg) if avg > 0 else None

    return avg, remaining_execs


def check_budgets() -> None:
    """Warns if cumulative spend from costs.md approaches config limits."""
    config = _pkg("load_config")()
    limit_usd = config["budget"]["limit_usd"]
    limit_reqs = config["budget"]["limit_requests"]
    conn = _pkg("_get_db")()
    try:
        total_usd = conn.execute(
            "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective"
        ).fetchone()[0]
    finally:
        conn.close()

    # Request count from telemetry exec events
    total_reqs = 0
    telemetry_file = ".synlynk/telemetry.json"
    if os.path.exists(telemetry_file):
        try:
            with open(telemetry_file) as f:
                data = json.load(f)
            total_reqs = sum(1 for e in data if e.get("type") == "exec")
        except (json.JSONDecodeError, IOError):
            pass

    if total_usd >= limit_usd:
        print(f"\n🛑 [Budget Alert] CRITICAL: Spent ${total_usd:.2f} / ${limit_usd:.2f}.")
    elif total_usd >= limit_usd * 0.8:
        print(f"\n⚠️  [Budget Warning] 80% of cost budget (${total_usd:.2f} / ${limit_usd:.2f}).")

    if total_reqs >= limit_reqs:
        print(f"\n🛑 [Budget Alert] CRITICAL: {total_reqs} / {limit_reqs} request limit.")
    elif total_reqs >= limit_reqs * 0.8:
        print(f"\n⚠️  [Budget Warning] 80% of request limit ({total_reqs} / {limit_reqs}).")

    conn = _pkg("_get_db")()
    try:
        failed_row = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective "
            "WHERE cost_source = 'estimated_tshirt' AND estimate_basis = 'fixed_default' "
            "AND notes LIKE '%failed job%'"
        ).fetchone()
    finally:
        conn.close()
    failed_count, failed_usd = failed_row
    if failed_count:
        print(
            f"  ℹ️  {failed_count} failed-job placeholder estimates, ${failed_usd:.2f} "
            "(not blended into the spend total above)"
        )


    conn = _pkg("_get_db")()
    try:
        payment_rows = conn.execute(
            "SELECT agent, payment_mode, actual_usd FROM cost_entries_effective "
            "WHERE payment_mode IS NOT NULL ORDER BY id"
        ).fetchall()
    finally:
        conn.close()

    if payment_rows:
        seen_agents = {}
        for agent, mode, actual in payment_rows:
            seen_agents[agent] = (mode, actual)

        print("\n  Payment Models")
        for agent, (mode, actual) in seen_agents.items():
            if mode == "subscription":
                conn = _pkg("_get_db")()
                try:
                    row = conn.execute(
                        "SELECT limit_tokens, used_tokens FROM harness_quotas "
                        "WHERE harness=? AND quota_type='monthly' AND unit='tokens' AND model='unknown'",
                        (agent,),
                    ).fetchone()
                finally:
                    conn.close()
                pct = int(100 * row[1] / row[0]) if row and row[0] else 0
                print(f"    {agent:<8}[subscription]  quota: {pct}% used this cycle (${actual:.2f} marginal)")
            elif mode == "credit_grant":
                conn = _pkg("_get_db")()
                try:
                    grant_row = conn.execute(
                        "SELECT remaining_usd, face_value_usd FROM credit_grants "
                        "WHERE agent=? ORDER BY granted_at DESC LIMIT 1",
                        (agent,),
                    ).fetchone()
                finally:
                    conn.close()
                if grant_row:
                    remaining, face_value = grant_row
                    print(f"    {agent:<8}[credit_grant]  balance: ${remaining:.2f} remaining of ${face_value:.2f} granted")
            else:
                print(f"    {agent:<8}[pay_as_you_go] ${actual:.2f} this run")


def check_context_compaction_trigger(
    job_id: str = None, threshold_tokens: int = 60_000
) -> dict:
    """Return a wrapper-owned task-boundary compaction recommendation."""
    conn = _pkg("_get_db")()
    try:
        query = "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM cost_entries"
        params = ()
        if job_id:
            query += " WHERE job_id = ?"
            params = (job_id,)
        row = conn.execute(query, params).fetchone()
    finally:
        conn.close()
    cumulative_tokens = int(row[0] or 0)
    return {
        "job_id": job_id,
        "cumulative_tokens": cumulative_tokens,
        "threshold_tokens": threshold_tokens,
        "should_compact": cumulative_tokens >= threshold_tokens,
    }


def parse_costs_md() -> tuple:
    """Returns (total_usd, total_requests) by parsing costs.md's real-dollar column."""
    costs_file = os.path.join(_pkg("_docs_dir")(), "costs.md")
    total_usd = 0.0
    total_requests = 0
    if not os.path.exists(costs_file):
        return total_usd, total_requests
    with open(costs_file) as f:
        for line in f:
            if not line.startswith("|"):
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 8:
                continue
            if len(parts) >= 9:
                cost_str = parts[6].split(" ", 1)[0]
            else:
                cost_str = parts[5]
            for prefix in ("[est] ", "[est?] ", "[legacy] ", "~"):
                if cost_str.startswith(prefix):
                    cost_str = cost_str[len(prefix):]
                    break
            cost_str = cost_str.lstrip("$")
            try:
                total_usd += float(cost_str)
                total_requests += 1
            except ValueError:
                continue
    return total_usd, total_requests

def cmd_cost_billing(args=None) -> None:
    """Show harness subscription billing and amortization configuration."""
    from synlynk import load_config
    config = load_config()
    billing = config.get("harness_billing", {})
    
    print("Harness Billing & Subscription Status")
    print("=====================================")
    
    total_fee = 0.0
    for agent, settings in billing.items():
        if not isinstance(settings, dict):
            continue
        mode = settings.get("payment_mode", "pay_as_you_go")
        if mode == "subscription":
            fee = settings.get("monthly_base_fee_usd", settings.get("subscription_fee_usd", 0.0))
            total_fee += fee
            print(f"- {agent}: {mode} (${fee:.2f}/mo)")
        else:
            print(f"- {agent}: {mode}")
            
    print(f"\nTotal Monthly Subscription Fees: ${total_fee:.2f}")


from synlynk.jobs import CostAttributionMismatch  # noqa: E402


def cmd_cost_log(*args, **kwargs):
    """CLI handler for `synlynk cost log`."""
    from synlynk.db import cmd_cost_log as _cmd_cost_log
    return _cmd_cost_log(*args, **kwargs)

