"""Tests for synlynk.daemon_restart_policy.should_restart."""

from synlynk.daemon_restart_policy import RestartDecision, should_restart


def _config(**overrides):
    cfg = {"daemon_self_restart": True}
    cfg.update(overrides)
    return cfg


def test_disabled_by_default_refuses_restart():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=None,
        restarts_in_window=[],
        config={},
    )
    assert decision == RestartDecision(False, decision.reason)
    assert decision.restart is False
    assert "disabled" in decision.reason


def test_disabled_explicitly_false_refuses_restart():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=None,
        restarts_in_window=[],
        config={"daemon_self_restart": False},
    )
    assert decision.restart is False
    assert "disabled" in decision.reason


def test_heartbeat_below_default_threshold_refuses_restart():
    decision = should_restart(
        heartbeat_age_s=300,
        now=10_000,
        last_restart_ts=None,
        restarts_in_window=[],
        config=_config(),
    )
    assert decision.restart is False
    assert "threshold" in decision.reason


def test_heartbeat_above_default_threshold_allows_restart():
    decision = should_restart(
        heartbeat_age_s=301,
        now=10_000,
        last_restart_ts=None,
        restarts_in_window=[],
        config=_config(),
    )
    assert decision.restart is True
    assert "within all restart limits" in decision.reason


def test_custom_threshold_is_respected():
    decision = should_restart(
        heartbeat_age_s=50,
        now=10_000,
        last_restart_ts=None,
        restarts_in_window=[],
        config=_config(daemon_restart_heartbeat_threshold_s=30),
    )
    assert decision.restart is True


def test_within_600s_of_last_restart_refuses():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=9_500,
        restarts_in_window=[9_500],
        config=_config(),
    )
    assert decision.restart is False
    assert "600" in decision.reason


def test_exactly_600s_since_last_restart_still_blocked_by_hourly_cap():
    # The 600s cooldown has elapsed, but the restart is still within the
    # 1-per-hour cap because the prior restart is in restarts_in_window.
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=9_400,
        restarts_in_window=[9_400],
        config=_config(),
    )
    assert decision.restart is False
    assert "limit is 1" in decision.reason


def test_cooldown_elapsed_and_outside_hourly_window_allows():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=9_000,
        restarts_in_window=[],
        config=_config(),
    )
    assert decision.restart is True


def test_second_restart_within_one_hour_refused():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=9_000,
        restarts_in_window=[9_000],
        config=_config(),
    )
    assert decision.restart is False
    assert "limit is 1" in decision.reason


def test_restart_allowed_after_hour_window_elapses_if_under_daily_cap():
    decision = should_restart(
        heartbeat_age_s=1000,
        now=10_000,
        last_restart_ts=6_300,
        restarts_in_window=[6_300],
        config=_config(),
    )
    assert decision.restart is True


def test_fourth_restart_within_24h_refused():
    now = 100_000
    restarts_in_window = [now - 20_000, now - 40_000, now - 60_000]
    decision = should_restart(
        heartbeat_age_s=1000,
        now=now,
        last_restart_ts=restarts_in_window[0],
        restarts_in_window=restarts_in_window,
        config=_config(),
    )
    assert decision.restart is False
    assert "limit is 3" in decision.reason


def test_third_restart_within_24h_allowed_if_spacing_ok():
    now = 100_000
    restarts_in_window = [now - 90_000, now - 50_000]
    decision = should_restart(
        heartbeat_age_s=1000,
        now=now,
        last_restart_ts=restarts_in_window[1],
        restarts_in_window=restarts_in_window,
        config=_config(),
    )
    assert decision.restart is True


def test_restarts_older_than_24h_do_not_count_toward_daily_cap():
    now = 1_000_000
    restarts_in_window = [now - 90_000, now - 95_000, now - 100_000]
    decision = should_restart(
        heartbeat_age_s=1000,
        now=now,
        last_restart_ts=None,
        restarts_in_window=restarts_in_window,
        config=_config(),
    )
    assert decision.restart is True
