"""Run a dispatch worker while filtering opted-in credentials from its output."""

import json
import os
import subprocess
import sys


def main(argv: list[str]) -> int:
    separator = argv.index("--")
    names, command = argv[:separator], argv[separator + 1:]
    secrets = set()
    for name in names:
        value = os.environ.get(name)
        if not value:
            print(f"Dispatch refused: {name} is missing from the worker environment", file=sys.stderr)
            return 1
        secrets.update(part for part in os.fsencode(value).splitlines() if part)
        secrets.add(json.dumps(value)[1:-1].encode())
    patterns = sorted(secrets, key=len, reverse=True)
    try:
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError:
        print("Dispatch worker could not start", file=sys.stderr)
        return 127
    with child.stdout as output:
        for line in output:
            for secret in patterns:
                line = line.replace(secret, b"[REDACTED]")
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
    code = child.wait()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
