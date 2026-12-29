"""Pure decision logic for whether a stalled daemon should self-restart.

Design-as-code only: no wiring into the daemon, no actual restarts.
"""

from dataclasses import dataclass

DEFAULT_HEARTBEAT_THRESHOLD_S = 300
MIN_RESTART_INTERVAL_S = 600
MAX_RESTARTS_PER_HOUR = 1
MAX_RESTARTS_PER_DAY = 3
ONE_HOUR_S = 3600
ONE_DAY_S = 86400


@dataclass
class RestartDecision:
    restart: bool
    reason: str


def should_restart(heartbeat_age_s, now, last_restart_ts, restarts_in_window, config):
    """Decide whether a self-restart is permitted right now.

    heartbeat_age_s: seconds since the daemon's heartbeat last advanced.
    now: current unix timestamp.
    last_restart_ts: unix timestamp of the previous restart, or None.
    restarts_in_window: list of unix timestamps of past restarts.
    config: dict-like with optional "daemon_self_restart" and
        "daemon_restart_heartbeat_threshold_s" keys.
    """
    if not config.get("daemon_self_restart", False):
        return RestartDecision(False, "disabled: daemon_self_restart is not enabled in config")

    threshold = config.get("daemon_restart_heartbeat_threshold_s", DEFAULT_HEARTBEAT_THRESHOLD_S)
    if heartbeat_age_s <= threshold:
        return RestartDecision(
            False,
            f"heartbeat age {heartbeat_age_s}s does not exceed threshold {threshold}s",
        )

    if last_restart_ts is not None and (now - last_restart_ts) < MIN_RESTART_INTERVAL_S:
        return RestartDecision(
            False,
            f"last restart was {now - last_restart_ts}s ago, "
            f"must wait {MIN_RESTART_INTERVAL_S}s between restarts",
        )

    restarts_last_hour = sum(1 for ts in restarts_in_window if now - ts < ONE_HOUR_S)
    if restarts_last_hour >= MAX_RESTARTS_PER_HOUR:
        return RestartDecision(
            False,
            f"{restarts_last_hour} restart(s) already in the last {ONE_HOUR_S}s, "
            f"limit is {MAX_RESTARTS_PER_HOUR}",
        )

    restarts_last_day = sum(1 for ts in restarts_in_window if now - ts < ONE_DAY_S)
    if restarts_last_day >= MAX_RESTARTS_PER_DAY:
        return RestartDecision(
            False,
            f"{restarts_last_day} restart(s) already in the last {ONE_DAY_S}s, "
            f"limit is {MAX_RESTARTS_PER_DAY}",
        )

    return RestartDecision(True, f"heartbeat stale for {heartbeat_age_s}s, within all restart limits")
