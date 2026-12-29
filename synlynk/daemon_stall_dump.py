"""Capture thread stacks when the daemon heartbeat stops advancing."""

import sys
import threading
import time
import traceback
from pathlib import Path


def maybe_dump_stall(heartbeat_path, out_dir, now, threshold_s=120, state=None):
    """Write one stack dump per stale heartbeat value, returning its path."""
    if state is None:
        state = {}
    try:
        heartbeat = float(Path(heartbeat_path).read_text().strip())
    except (OSError, ValueError):
        return None
    if now - heartbeat <= threshold_s or state.get("last_dumped_heartbeat") == heartbeat:
        return None

    names = {thread.ident: thread.name for thread in threading.enumerate()}
    stacks = []
    for ident, frame in sys._current_frames().items():
        stacks.append(f"Thread {names.get(ident, 'unknown')} ({ident}):\n")
        stacks.extend(traceback.format_stack(frame))
        stacks.append("\n")
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"daemon-stall-{int(now)}.log"
    path.write_text("".join(stacks))
    state["last_dumped_heartbeat"] = heartbeat
    return path


def start_stall_watchdog(heartbeat_path, out_dir):
    """Start a daemon thread that checks the heartbeat every 30 seconds."""
    def watch():
        state = {}
        stop = threading.Event()  # Event.wait, not time.sleep: tests patch time.sleep globally
        while not stop.wait(30):
            try:
                maybe_dump_stall(heartbeat_path, out_dir, time.time(), state=state)
            except OSError:
                continue

    thread = threading.Thread(target=watch, name="daemon-stall-watchdog", daemon=True)
    thread.start()
    return thread
