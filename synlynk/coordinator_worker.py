"""Consume a durable launch before starting the dispatched command."""

import os
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def _record_exit(code):
    destination = os.environ.get("SYNLYNK_COORDINATION_EXIT_FILE")
    if destination:
        temporary = Path(f"{destination}.{os.getpid()}.tmp")
        temporary.write_text(f"{code}\n", encoding="utf-8")
        temporary.replace(destination)
    return code


def main(argv, child_env):
    from synlynk import coordination_config, coordinator
    from synlynk.jobs import complete_coordinated_worker

    attempt = os.environ["SYNLYNK_ATTEMPT_ID"]
    token = os.environ["SYNLYNK_ATTEMPT_TOKEN"]
    request = os.environ["SYNLYNK_ATTEMPT_REQUEST"]
    database = Path(os.environ["SYNLYNK_COORDINATION_DB"]).as_uri() + "?mode=rw"
    try:
        with closing(sqlite3.connect(database, uri=True, timeout=30)) as conn:
            if not coordinator.start_worker(conn, attempt, token, request):
                print("Coordination worker start refused", file=sys.stderr)
                return 1
        interval = coordination_config.get("heartbeat_seconds")
        with subprocess.Popen(argv, env=child_env) as worker:
            while True:
                try:
                    result = worker.wait(timeout=interval)
                    break
                except subprocess.TimeoutExpired:
                    try:
                        # Restore may replace the database file under this pathname.
                        with closing(sqlite3.connect(database, uri=True, timeout=30)) as conn:
                            if coordinator.renew(conn, attempt, token):
                                continue
                    except sqlite3.Error:
                        pass
                    print("Coordination lease lost", file=sys.stderr, flush=True)
                    _record_exit(1)
                    if os.getpgrp() == os.getpid():
                        os.killpg(os.getpgrp(), signal.SIGTERM)
                    else:
                        worker.kill()
                    return 1
        with closing(sqlite3.connect(database, uri=True, timeout=30)) as conn:
            if not complete_coordinated_worker(conn, attempt, token):
                print("Coordination worker completion refused", file=sys.stderr)
                return _record_exit(1)
        return _record_exit(result if result >= 0 else 128 - result)
    except (OSError, sqlite3.Error) as exc:
        print(f"Coordination worker failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # Use the dispatcher's package even when cwd is the target worktree.
    child_env = dict(os.environ)
    # This launcher gets its ledger from the launch intent. Avoid resolving a
    # new default ledger from the target checkout during package import.
    os.environ["SYNLYNK_STATE_DB_PATH"] = child_env["SYNLYNK_COORDINATION_DB"]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    raise SystemExit(main(sys.argv[1:], child_env))
