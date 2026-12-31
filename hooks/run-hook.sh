#!/bin/sh
set -e
case "$1" in
  session-start)
    echo "synlynk skill tree active. Read skills/synlynk/using-synlynk/SKILL.md before responding."
    ;;
  *)
    echo "unknown hook action: $1" >&2
    exit 1
    ;;
esac
