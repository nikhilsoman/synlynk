"""S1: shared sweep_runs ledger and the cycle wrapper in synlynk.cycle_sla.

Observe-only: these tests assert that every sweep cycle leaves a run record and
that a failing cycle is never swallowed. No sweep close/edit behaviour is
exercised here.
"""

import json
import sqlite3

import pytest


def test_sweep_health_stall_and_mode_drift(conn):
    from synlynk.cycle_sla import sweep_health

    conn.execute("CREATE TABLE workspace_agents (agent_id, role, autonomy_level)")
    conn.execute("INSERT INTO workspace_agents VALUES ('tpm', 'tpm', 'L3_AUTONOMOUS')")
    rows = sweep_health(conn, {}, now=100_000, mode="supervised")
    assert rows[1]["role"] == "tpm"
    assert rows[1]["flags"] == ["STALLED", "MODE_DRIFT"]


def test_sweep_health_distinguishes_idle_and_escalates(conn):
    from synlynk.cycle_sla import sweep_health

    for index, eligible in enumerate((0, 1, 2)):
        with sweep_cycle(conn, role="pm", cycle_id=str(index), now=lambda: index) as run:
            run.add_eligible_work(eligible)
        result = sweep_health(conn, {}, now=index, mode="manual")[0]
        assert ("NO_CHANGE" in result["flags"]) == bool(eligible)
        assert ("NO_CHANGE_REPEATED" in result["flags"]) == (index == 2)


def test_doctor_reports_sweep_health(conn, monkeypatch):
    import synlynk.doctor as doctor

    monkeypatch.setattr(doctor, "_pkg", lambda name: {
        "_get_db": lambda **kwargs: conn, "load_config": lambda: {},
    }[name])
    result = doctor._hc_sweep_health()
    assert result.status == "warn"
    assert "pm: last run never" in result.message
    assert "STALLED" in result.message


def test_pm_wake_records_idle_cycle(tmp_path, monkeypatch):
    from synlynk import coordinator, db, pm_agent

    path = tmp_path / "state.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE backlog_items (id, complexity_tier, status, priority)")
    monkeypatch.setattr(db, "_get_db", lambda: sqlite3.connect(path))
    monkeypatch.setattr(coordinator, "enforce_deadlines", lambda conn: None)
    pm_agent.cmd_pm_wake()
    conn.row_factory = sqlite3.Row
    assert latest_sweep_run(conn, "pm")["eligible_count"] == 0
    conn.close()

from synlynk.cycle_sla import (
    SWEEP_OUTCOME_COMPLETED,
    SWEEP_OUTCOME_FAILED,
    SWEEP_OUTCOME_NO_CHANGE,
    ensure_sweep_runs_schema,
    latest_sweep_run,
    list_sweep_runs,
    record_sweep_run,
    sweep_cycle,
)


@pytest.fixture()
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    ensure_sweep_runs_schema(connection)
    try:
        yield connection
    finally:
        connection.close()


def test_sweep_runs_row_keys_on_role_archetype_and_sfia_code(conn):
    record_sweep_run(
        conn,
        role="maintainer",
        archetype="custodian",
        sfia_code="ASUP:3",
        cycle_id="cycle-1",
        started_at=1_000.0,
        finished_at=1_012.5,
        outcome=SWEEP_OUTCOME_COMPLETED,
        effect_count=2,
    )

    row = latest_sweep_run(conn, role="maintainer")
    assert row["role"] == "maintainer"
    assert row["archetype"] == "custodian"
    assert row["sfia_code"] == "ASUP:3"
    assert row["cycle_id"] == "cycle-1"
    assert row["outcome"] == SWEEP_OUTCOME_COMPLETED
    assert row["effect_count"] == 2
    assert row["error"] is None
    assert row["started_at"].startswith("1970-01-01T00:16:40")
    assert row["finished_at"] is not None


def test_record_sweep_run_is_idempotent_per_role_and_cycle(conn):
    for effects in (0, 3):
        record_sweep_run(
            conn,
            role="tpm",
            cycle_id="cycle-7",
            started_at=1.0,
            finished_at=2.0,
            outcome=SWEEP_OUTCOME_COMPLETED,
            effect_count=effects,
        )

    rows = list_sweep_runs(conn, role="tpm")
    assert len(rows) == 1
    assert rows[0]["effect_count"] == 3


def test_record_sweep_run_rejects_unknown_outcome(conn):
    with pytest.raises(ValueError):
        record_sweep_run(
            conn,
            role="pm",
            cycle_id="cycle-9",
            started_at=1.0,
            finished_at=2.0,
            outcome="definitely-not-an-outcome",
        )


def test_sweep_cycle_records_completed_run_with_effect_count(conn, tmp_path):
    sentinel_file = tmp_path / "sentinel.md"

    with sweep_cycle(
        conn,
        role="pm",
        cycle_id="cycle-2",
        archetype="strategist",
        sfia_code="ITSP:5",
        sentinel_path=str(sentinel_file),
    ) as run:
        run.add_effects(4)

    row = latest_sweep_run(conn, role="pm")
    assert row["outcome"] == SWEEP_OUTCOME_COMPLETED
    assert row["effect_count"] == 4
    assert row["error"] is None
    assert not sentinel_file.exists()


def test_sweep_cycle_with_no_effects_records_no_change(conn, tmp_path):
    with sweep_cycle(
        conn,
        role="tpm",
        cycle_id="cycle-3",
        sentinel_path=str(tmp_path / "sentinel.md"),
    ):
        pass

    assert latest_sweep_run(conn, role="tpm")["outcome"] == SWEEP_OUTCOME_NO_CHANGE


def test_failing_sweep_cycle_writes_run_row_sentinel_alert_and_reraises(conn, tmp_path):
    sentinel_file = tmp_path / "sentinel.md"

    with pytest.raises(RuntimeError, match="sweep blew up"):
        with sweep_cycle(
            conn,
            role="maintainer",
            cycle_id="cycle-4",
            archetype="custodian",
            sfia_code="ASUP:3",
            sentinel_path=str(sentinel_file),
        ) as run:
            run.add_effects(1)
            raise RuntimeError("sweep blew up")

    row = latest_sweep_run(conn, role="maintainer")
    assert row["outcome"] == SWEEP_OUTCOME_FAILED
    assert row["effect_count"] == 1
    assert "RuntimeError" in row["error"]
    assert "sweep blew up" in row["error"]
    assert row["finished_at"] is not None

    alert_text = sentinel_file.read_text()
    assert "SWEEP_CYCLE_FAILED" in alert_text
    assert "maintainer" in alert_text


def test_failing_sweep_cycle_in_log_mode_still_records_and_alerts(conn, tmp_path, caplog):
    sentinel_file = tmp_path / "sentinel.md"

    with caplog.at_level("ERROR"):
        with sweep_cycle(
            conn,
            role="pm",
            cycle_id="cycle-5",
            sentinel_path=str(sentinel_file),
            on_error="log",
        ):
            raise ValueError("degraded but contained")

    row = latest_sweep_run(conn, role="pm")
    assert row["outcome"] == SWEEP_OUTCOME_FAILED
    assert "degraded but contained" in row["error"]
    assert "SWEEP_CYCLE_FAILED" in sentinel_file.read_text()
    assert any("cycle-5" in record.getMessage() for record in caplog.records)


def test_sweep_cycle_rejects_unknown_on_error_mode(conn):
    with pytest.raises(ValueError):
        with sweep_cycle(conn, role="pm", cycle_id="cycle-6", on_error="swallow"):
            pass


def test_list_sweep_runs_returns_newest_first_and_filters_by_role(conn):
    for index, role in enumerate(("pm", "tpm", "pm"), start=1):
        record_sweep_run(
            conn,
            role=role,
            cycle_id=f"cycle-{index}",
            started_at=float(index),
            finished_at=float(index) + 1,
            outcome=SWEEP_OUTCOME_NO_CHANGE,
        )

    all_rows = list_sweep_runs(conn)
    assert [row["cycle_id"] for row in all_rows] == ["cycle-3", "cycle-2", "cycle-1"]

    pm_rows = list_sweep_runs(conn, role="pm")
    assert [row["cycle_id"] for row in pm_rows] == ["cycle-3", "cycle-1"]
    assert latest_sweep_run(conn, role="qa") is None


def test_migration_creates_sweep_runs_table():
    from synlynk.migrations.m0053_sweep_runs import MIGRATION
    from synlynk.migrations.runner import MIGRATIONS

    assert MIGRATION in MIGRATIONS
    # later migrations may extend the table; m0053 must still create it
    assert MIGRATION.version <= max(item.version for item in MIGRATIONS)

    connection = sqlite3.connect(":memory:")
    try:
        MIGRATION.up(connection)
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(sweep_runs)")
        }
    finally:
        connection.close()

    assert columns == {
        "id",
        "role",
        "archetype",
        "sfia_code",
        "cycle_id",
        "started_at",
        "finished_at",
        "outcome",
        "effect_count",
        "error",
        "findings",
    }


def test_record_sweep_run_stores_findings_as_json(conn):
    record_sweep_run(
        conn,
        role="maintainer",
        cycle_id="cycle-findings",
        started_at=1_000.0,
        finished_at=1_001.0,
        outcome=SWEEP_OUTCOME_NO_CHANGE,
        findings=[{"check": "fetch", "kind": "fetch_stale", "action": "none"}],
    )

    row = latest_sweep_run(conn, role="maintainer")
    assert json.loads(row["findings"]) == [
        {"check": "fetch", "kind": "fetch_stale", "action": "none"}
    ]


def test_sweep_cycle_records_findings_without_counting_them_as_effects(conn, tmp_path):
    with sweep_cycle(
        conn,
        role="maintainer",
        cycle_id="cycle-observe",
        sentinel_path=str(tmp_path / "sentinel.md"),
    ) as recorder:
        recorder.add_findings([{"check": "main_alignment", "kind": "main_behind"}])

    row = latest_sweep_run(conn, role="maintainer")
    assert row["outcome"] == SWEEP_OUTCOME_NO_CHANGE
    assert row["effect_count"] == 0
    assert json.loads(row["findings"])[0]["kind"] == "main_behind"
