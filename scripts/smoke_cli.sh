#!/bin/sh
# Smoke test for the synlynk CLI.
# Creates a temp dir, runs --version and init there, checks exit codes, cleans up.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
TMPDIR=$(mktemp -d)
cleanup() {
    rm -rf "$TMPDIR"
}
trap cleanup EXIT INT TERM

cd "$TMPDIR"
git init -q .
python3 "$ROOT/bin/synlynk.py" --version
python3 "$ROOT/bin/synlynk.py" init --dry-run --yes
