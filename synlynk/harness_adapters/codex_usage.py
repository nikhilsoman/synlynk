"""Run Codex with only numeric turn usage exposed to the dispatch log."""

import json
import subprocess
import sys


def main(argv: list[str]) -> int:
    try:
        child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return 127
    with child.stdout as output:
        for line in output:
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(event, dict) or event.get("type") != "turn.completed":
                continue
            usage = event.get("usage")
            if not isinstance(usage, dict):
                continue
            counters = {
                key: usage[key]
                for key in (
                    "input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens",
                )
                if type(usage.get(key)) is int and 0 <= usage[key] <= 2**63 - 1
            }
            if "input_tokens" in counters and "output_tokens" in counters:
                print(json.dumps({"type": "turn.completed", "usage": counters}), flush=True)
    code = child.wait()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
