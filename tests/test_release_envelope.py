"""Standing release envelope: fail closed, freeze, rollback, cap, restart dedupe."""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from synlynk.release_envelope import (
    EXCLUDED_OPERATIONS,
    EnvelopeRefused,
    authorize_release,
    connect,
    create_envelope,
    engage_kill_switch,
    fail_release,
    observe_signals,
    promote_rung,
    release_rows,
    renew_envelope,
    reserve_spend,
    sign_envelope,
)


def _now(hours=0):
    return datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc) + timedelta(hours=hours)


def _fields(**overrides):
    base = dict(
        scope="rung-1-daily-release",
        rung=1,
        workspaces=("rxcc",),
        operations=("release_cut", "docs"),
        spend_cap_usd=10.0,
        expires_at=_now(hours=24).isoformat(),
        daily_release_cap=1,
    )
    base.update(overrides)
    return base


def _open(conn, secret="owner-secret", signature=None, **overrides):
    fields = _fields(**overrides)
    if signature is None and secret is not None:
        signature = sign_envelope(secret=secret, **fields)
    if signature is None:
        signature = ""
    return create_envelope(conn, owner_signature=signature, story_id="story-env", **fields)


def _auth(conn, envelope_id, secret="owner-secret", **overrides):
    payload = dict(
        envelope_id=envelope_id,
        version="v0.41.5",
        workspace="rxcc",
        operation="release_cut",
        cost_usd=1.0,
        rung=1,
        now=_now(),
        owner_secret=secret,
    )
    payload.update(overrides)
    return authorize_release(conn, **payload)


def test_unsigned_envelope_refuses(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, secret=None, signature="")
    with pytest.raises(EnvelopeRefused, match="unsigned"):
        _auth(conn, envelope_id)
    assert release_rows(conn, envelope_id) == []


def test_bad_signature_refuses(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, signature="0" * 64)
    with pytest.raises(EnvelopeRefused, match="unsigned"):
        _auth(conn, envelope_id)


def test_expired_envelope_refuses(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, expires_at=_now(hours=-1).isoformat())
    with pytest.raises(EnvelopeRefused, match="expired"):
        _auth(conn, envelope_id)


def test_out_of_scope_workspace_and_operation_refuse(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    with pytest.raises(EnvelopeRefused, match="out_of_scope"):
        _auth(conn, envelope_id, workspace="vdowrx")
    with pytest.raises(EnvelopeRefused, match="out_of_scope"):
        _auth(conn, envelope_id, operation="fleet_upgrade")
    with pytest.raises(EnvelopeRefused, match="out_of_scope"):
        _auth(conn, envelope_id, rung=2)


@pytest.mark.parametrize("operation", sorted(EXCLUDED_OPERATIONS))
def test_excluded_operations_refuse_even_when_listed(tmp_path, operation):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, operations=("release_cut", operation))
    with pytest.raises(EnvelopeRefused, match="excluded"):
        _auth(conn, envelope_id, operation=operation)


def test_over_budget_includes_reservations(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, spend_cap_usd=10)
    reserve_spend(conn, envelope_id, 8.0, owner_secret="owner-secret", now=_now())
    with pytest.raises(EnvelopeRefused, match="over_budget"):
        _auth(conn, envelope_id, cost_usd=3.0)
    assert release_rows(conn, envelope_id) == []


def test_signed_release_is_audited_and_links_approval_ticket(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    record = _auth(conn, envelope_id)
    assert record["status"] == "cut"
    assert record["version"] == "v0.41.5"
    rows = release_rows(conn, envelope_id)
    assert rows[0]["status"] == "cut"
    assert "release_cut" in rows[0]["audit_json"]
    ticket = conn.execute(
        "SELECT action, status FROM approval_tickets WHERE id=?",
        (record["ticket_id"],),
    ).fetchone()
    assert (ticket[0], ticket[1]) == ("release_envelope", "resolved")


def test_red_main_freezes_and_rolls_back(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    with pytest.raises(EnvelopeRefused, match="frozen:red_main"):
        observe_signals(conn, envelope_id, owner_secret="owner-secret", now=_now(hours=1), main_red=True)
    assert release_rows(conn, envelope_id)[0]["status"] == "rolled_back"
    with pytest.raises(EnvelopeRefused, match="frozen"):
        _auth(conn, envelope_id, version="v0.41.5b", now=_now(hours=1))


def test_orphan_lease_recurrence_freezes_and_rolls_back(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    with pytest.raises(EnvelopeRefused, match="frozen:orphan_lease_recurrence"):
        observe_signals(
            conn, envelope_id, owner_secret="owner-secret", now=_now(hours=1), orphan_lease_recurrence=True,
        )
    assert release_rows(conn, envelope_id)[0]["status"] == "rolled_back"


def test_stale_scorecard_freezes_and_rolls_back(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    with pytest.raises(EnvelopeRefused, match="frozen:stale_scorecard"):
        observe_signals(
            conn, envelope_id, owner_secret="owner-secret", now=_now(hours=1), scorecard_stale=True,
        )
    assert release_rows(conn, envelope_id)[0]["status"] == "rolled_back"


def test_exhausted_budget_freezes_and_rolls_back(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, spend_cap_usd=1.0)
    _auth(conn, envelope_id, cost_usd=1.0)
    with pytest.raises(EnvelopeRefused, match="frozen:exhausted_budget"):
        observe_signals(conn, envelope_id, owner_secret="owner-secret", now=_now(hours=1))
    assert release_rows(conn, envelope_id)[0]["status"] == "rolled_back"


def test_failed_release_rolls_back_automatically(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    fail_release(conn, envelope_id, "v0.41.5", now=_now(hours=1))
    row = release_rows(conn, envelope_id)[0]
    assert row["status"] == "rolled_back"
    assert "automatic_rollback" in row["audit_json"]


def test_kill_switch_rolls_back(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    engage_kill_switch(conn, envelope_id, now=_now(hours=1))
    assert release_rows(conn, envelope_id)[0]["status"] == "rolled_back"
    status = conn.execute("SELECT status FROM release_envelopes WHERE id=?", (envelope_id,)).fetchone()[0]
    assert status == "killed"
    with pytest.raises(EnvelopeRefused, match="killed"):
        _auth(conn, envelope_id, version="v0.41.6", now=_now(hours=2))


def test_per_day_release_cap(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, daily_release_cap=1)
    _auth(conn, envelope_id, version="v0.41.5")
    with pytest.raises(EnvelopeRefused, match="daily_cap"):
        _auth(conn, envelope_id, version="v0.41.6", now=_now(hours=1))
    later = _auth(conn, envelope_id, version="v0.41.6", now=_now(hours=20))
    assert later["status"] == "cut"


def test_duplicate_release_survives_restart(tmp_path):
    path = tmp_path / "state.db"
    conn = connect(path)
    envelope_id = _open(conn)
    _auth(conn, envelope_id)
    conn.close()
    reopened = sqlite3.connect(path)
    reopened.row_factory = sqlite3.Row
    with pytest.raises(EnvelopeRefused, match="duplicate"):
        _auth(reopened, envelope_id, now=_now(hours=20))
    assert len(release_rows(reopened, envelope_id)) == 1


def test_renewal_and_promotion_are_owner_only(tmp_path):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn)
    with pytest.raises(EnvelopeRefused, match="owner_only"):
        renew_envelope(conn, envelope_id, expires_at=_now(hours=48).isoformat(), owner_secret="nope", now=_now())
    with pytest.raises(EnvelopeRefused, match="owner_only"):
        promote_rung(conn, envelope_id, rung=2, owner_secret="nope", now=_now())
    renew_envelope(
        conn, envelope_id, expires_at=_now(hours=48).isoformat(), owner_secret="owner-secret", now=_now(),
    )
    promote_rung(conn, envelope_id, rung=2, owner_secret="owner-secret", now=_now())
    row = conn.execute("SELECT rung, expires_at FROM release_envelopes WHERE id=?", (envelope_id,)).fetchone()
    assert row["rung"] == 2
    assert row["expires_at"] == _now(hours=48).isoformat()
    with pytest.raises(EnvelopeRefused, match="out_of_scope"):
        _auth(conn, envelope_id, rung=1)
    cut = _auth(conn, envelope_id, rung=2)
    assert cut["status"] == "cut"


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf"), "abc", None])
def test_invalid_reservation_amounts_refuse(tmp_path, bad):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, spend_cap_usd=10)
    with pytest.raises(EnvelopeRefused, match="invalid_amount"):
        reserve_spend(conn, envelope_id, bad, owner_secret="owner-secret", now=_now())


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf"), "abc", None])
def test_invalid_release_cost_refuses_without_recording(tmp_path, bad):
    conn = connect(tmp_path / "state.db")
    envelope_id = _open(conn, spend_cap_usd=10)
    with pytest.raises(EnvelopeRefused, match="invalid_amount"):
        _auth(conn, envelope_id, cost_usd=bad)
    assert release_rows(conn, envelope_id) == []
