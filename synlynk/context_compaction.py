"""Harness Context Compaction Protocol. See
docs/superpowers/specs/2026-10-31-harness-context-compaction-protocol-design.md.

Two distinct artifacts sharing only _gather_snapshot():
  - checkpoint(): AST-grounded resumption-ledger write (reactive, manual or
    auto_checkpoint_on_pack-triggered)
  - pack()/inject(): proactive task-boundary context-pack injection

``measure_context_window_growth()`` is a standalone telemetry helper; it is
not wired into the runtime because no cross-harness context-usage signal
exists in synlynk's own data.  Its callers must supply harness telemetry.

Ships unconditionally in v0.26.8/Dev Preview -- not registered against the
Configurability Framework, which is deferred to the "Expansion Capabilities"
goal. CONTEXT_COMPACTION_SETTINGS_SCHEMA is kept here so that framework can
register this feature retroactively once it exists.
"""

from numbers import Real


CONTEXT_COMPACTION_SETTINGS_SCHEMA = {
    "fields": {
        "auto_checkpoint_on_pack": {"type": "boolean", "required": False},
        "pack_token_budget": {"type": "integer", "required": False},
    },
}
import hashlib
from pathlib import Path
import re
import subprocess


def measure_context_window_growth(
    samples,
    window_tokens: int,
    *,
    warning_ratio: float = 0.75,
    preempt_ratio: float = 0.85,
) -> dict:
    """Measure observed context growth and return a bounded action signal.

    ``samples`` are aggregate context-token observations in chronological
    order.  The function is deliberately harness-agnostic: callers can feed
    telemetry from any harness, while the returned ratios provide one shared
    policy for warning and preemptive compaction decisions.
    """
    if window_tokens <= 0:
        raise ValueError("window_tokens must be positive")
    if not 0 < warning_ratio <= preempt_ratio <= 1:
        raise ValueError("ratios must satisfy 0 < warning_ratio <= preempt_ratio <= 1")

    values = []
    for value in samples:
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError("samples must contain numeric, non-boolean values")
        values.append(max(0, int(value)))
    current = values[-1] if values else 0
    peak = max(values, default=0)
    usage_ratio = round(min(1.0, current / window_tokens), 4)
    if not values:
        status = "unknown"
    elif usage_ratio >= preempt_ratio:
        status = "preempt"
    elif usage_ratio >= warning_ratio:
        status = "warn"
    else:
        status = "ok"

    remaining = max(0, window_tokens - current)
    target_remaining = max(0, int(window_tokens * preempt_ratio) - current)
    recommended_budget = min(remaining, target_remaining)
    return {
        "current_tokens": current,
        "peak_tokens": peak,
        "growth_tokens": max(0, peak - values[0]) if values else 0,
        "window_tokens": window_tokens,
        "usage_ratio": usage_ratio,
        "status": status,
        "remaining_tokens": remaining,
        "recommended_budget": recommended_budget,
    }


_MARKER_PREFIX = "<!-- SYNLYNK_CONTEXT_COMPACTION_RESUME"
_MARKER_PATTERN = re.compile(
    r"<!-- SYNLYNK_CONTEXT_COMPACTION_RESUME story_id=(\S+) head_sha=(\S+?)(?: dirty_hash=(\S+))? -->"
)


def build_marker(story_id: str, head_sha: str, dirty_hash) -> str:
    if dirty_hash is None:
        return f"{_MARKER_PREFIX} story_id={story_id} head_sha={head_sha} -->"
    return f"{_MARKER_PREFIX} story_id={story_id} head_sha={head_sha} dirty_hash={dirty_hash} -->"


def parse_marker(line: str):
    match = _MARKER_PATTERN.match(line.strip())
    if match is None:
        return None
    story_id, head_sha, dirty_hash = match.groups()
    result = {"story_id": story_id, "head_sha": head_sha}
    if dirty_hash is not None:
        result["dirty_hash"] = dirty_hash
    return result



def _git_head_sha() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def _git_is_dirty() -> bool:
    result = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True, check=True,
    )
    return bool(result.stdout.strip())


def compute_dirty_hash() -> str:
    result = subprocess.run(
        ["git", "diff", "HEAD"], capture_output=True, text=True, check=True,
    )
    return hashlib.sha256(result.stdout.encode()).hexdigest()[:12]


def _gather_snapshot(story_id: str) -> dict:
    return {
        "story_id": story_id,
        "head_sha": _git_head_sha(),
        "is_dirty": _git_is_dirty(),
    }


def _devlog_path(username: str) -> Path:
    return Path("project-docs/devlogs") / f"{username}.md"


def checkpoint(story_id: str, username: str) -> bool:
    """Writes an idempotent resumption-ledger entry keyed by
    (story_id, head_sha) or (story_id, head_sha, dirty_hash) when dirty.
    Returns True if a new entry was written, False if the key already
    existed (no-op).
    """
    snapshot = _gather_snapshot(story_id)
    dirty_hash = compute_dirty_hash() if snapshot["is_dirty"] else None
    marker = build_marker(story_id, snapshot["head_sha"], dirty_hash)

    devlog_path = _devlog_path(username)
    devlog_path.parent.mkdir(parents=True, exist_ok=True)
    existing = devlog_path.read_text() if devlog_path.exists() else ""

    for line in existing.splitlines():
        parsed = parse_marker(line)
        if parsed is not None and parsed == parse_marker(marker):
            return False  # identical key already checkpointed; no-op

    entry = f"\n{marker}\n- story: {story_id}\n- head_sha: {snapshot['head_sha']}\n"
    devlog_path.write_text(existing + entry)
    return True


def pack(story_id: str, task_description: str, username: str = None, auto_checkpoint: bool = False) -> dict:
    """Builds the 5-part context-pack content model for task-boundary
    injection. Proactive and independently triggered from checkpoint() --
    auto_checkpoint only controls whether this call also checkpoints as a
    side effect; there is no implicit automatic firing of either.
    """
    if auto_checkpoint:
        if username is None:
            raise ValueError("username is required when auto_checkpoint=True")
        checkpoint(story_id=story_id, username=username)

    return {
        "story_summary": _read_story_summary(story_id),
        "recent_decisions": _read_recent_decisions(story_id),
        "open_threads": _read_open_threads(story_id),
        "relevant_files": _read_relevant_files(story_id),
        "task_description": task_description,
    }


def _read_story_summary(story_id: str) -> str:
    return f"Story {story_id}"


def _read_recent_decisions(story_id: str) -> list:
    return []


def _read_open_threads(story_id: str) -> list:
    return []


def _read_relevant_files(story_id: str) -> list:
    return []


def apply_token_budget(content_pack: dict, budget_chars: int) -> dict:
    result = dict(content_pack)
    total = sum(len(str(v)) for v in result.values())
    if total <= budget_chars:
        return result

    # Truncate longest fields first until under budget.
    while total > budget_chars:
        longest_key = max(result, key=lambda k: len(str(result[k])))
        current_len = len(str(result[longest_key]))
        if current_len <= 1:
            break
        overage = total - budget_chars
        cut = min(current_len - 1, overage)
        result[longest_key] = str(result[longest_key])[:current_len - cut]
        total -= cut
    return result


def inject(content_pack: dict) -> str:
    lines = ["## Context Pack", ""]
    lines.append(f"**Story summary:** {content_pack.get('story_summary', '')}")
    lines.append("")
    lines.append("**Recent decisions:**")
    for item in content_pack.get("recent_decisions", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("**Open threads:**")
    for item in content_pack.get("open_threads", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("**Relevant files:**")
    for item in content_pack.get("relevant_files", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append(f"**Task:** {content_pack.get('task_description', '')}")
    return "\n".join(lines)





