"""Ordered scope and target ownership on the migrated ledger."""

from contextlib import closing

import pytest

from synlynk import _get_db, coordinator


@pytest.fixture
def ledger(tmp_path):
    with closing(_get_db(str(tmp_path / "ledger.db"))) as conn:
        yield conn


def running(conn, name, purpose="build"):
    conn.execute("INSERT OR IGNORE INTO stories (story_id) VALUES (?)", (name,))
    conn.commit()
    attempt = coordinator.admit(conn, alias=name, purpose=purpose, owner_session=name,
                                request_key=f"{name}:{purpose}")
    identity = attempt["attempt_id"], attempt["token"]
    assert coordinator.record_launch_intent(conn, *identity, f"{name}:{purpose}")
    assert coordinator.start_worker(conn, *identity, f"{name}:{purpose}")
    return identity


def test_normalized_prefixes_and_expansion_order(ledger):
    first, _ = running(ledger, "story-first")
    later, _ = running(ledger, "story-later")
    original = coordinator.reserve(ledger, first, ["./src//lib/", "README.md"])
    second = coordinator.reserve(ledger, later, ["src/lib/main.py", "src/library.py"])
    assert original.keys() == {"src/lib/", "README.md"}
    assert coordinator.compare_pr_paths(ledger, first, ["src/lib/main.py", "src/library.py"]) == [
        "src/library.py"
    ]
    assert {row["precedence_attempt"] for row in coordinator.overlaps(ledger, later)} == {first}
    assert coordinator.overlaps(ledger, first) == []
    added = coordinator.reserve(ledger, first, ["README.md", "src/library.py"], mode="enforce")
    assert added["README.md"] == original["README.md"]
    assert added["src/library.py"] > second["src/library.py"]
    assert ledger.execute("SELECT status FROM attempts WHERE attempt_id=?", (later,)).fetchone()[0] == "parked"
    assert ledger.execute("SELECT parked_attempt FROM reservation_handoffs").fetchone()[0] == later


@pytest.mark.parametrize("path", ["/etc/passwd", "../escape", "src/../../escape"])
def test_reservation_rejects_paths_outside_repository(ledger, path):
    attempt, _ = running(ledger, "story-first")
    with pytest.raises(ValueError):
        coordinator.reserve(ledger, attempt, [path])


def test_completion_retains_scope_until_verified_disposition_or_yield(ledger):
    first = running(ledger, "story-first")
    later = running(ledger, "story-later")
    coordinator.reserve(ledger, first[0], ["src/"])
    coordinator.reserve(ledger, later[0], ["src/main.py"])
    assert coordinator.complete(ledger, *first)
    assert coordinator.overlaps(ledger, later[0])
    assert coordinator.release_reservations(ledger, first[0], "verified_withdrawal")
    assert not coordinator.overlaps(ledger, later[0])
    assert coordinator.yield_attempt(ledger, *later)
    assert coordinator.compare_pr_paths(ledger, later[0], ["src/main.py"]) == ["src/main.py"]


def test_target_reservation_is_exclusive(ledger):
    first, _ = running(ledger, "story-first")
    later, _ = running(ledger, "story-later")
    assert coordinator.reserve_target(ledger, first, "release:v1")
    assert not coordinator.reserve_target(ledger, later, "release:v1")


@pytest.mark.parametrize(("mode", "allowed"), [("observe", True), ("enforce", False)])
def test_path_check_reports_observe_and_blocks_enforce(ledger, mode, allowed):
    first, _ = running(ledger, "story-first")
    later, _ = running(ledger, "story-later")
    coordinator.reserve(ledger, first, ["src/"])
    verdict = coordinator.check_write_paths(ledger, later, ["src/main.py"], mode)
    assert verdict["allowed"] is allowed
    assert verdict["expansion"] == ["src/main.py"]
    assert ledger.execute("SELECT mode FROM reservation_findings").fetchone()[0] == mode


@pytest.mark.parametrize(("mode", "allowed"), [("observe", True), ("enforce", False)])
def test_pr_check_observes_or_queues_late_expansion(ledger, monkeypatch, mode, allowed):
    from synlynk import db

    first, _ = running(ledger, "story-first")
    later, token = running(ledger, "story-later")
    coordinator.reserve(ledger, first, ["src/"])
    monkeypatch.setenv("SYNLYNK_ATTEMPT_ID", later)
    monkeypatch.setenv("SYNLYNK_ATTEMPT_TOKEN", token)
    monkeypatch.setattr("synlynk.coordination_config.get", lambda key: mode)
    monkeypatch.setattr(db, "detect_remote_owner_repo", lambda: ("owner", "repo"))
    monkeypatch.setattr("synlynk.effects_journal.read_pr", lambda *args: {
        "target": "owner/repo:pr:1", "number": 1, "state": "OPEN", "revision": "abc",
        "paths": ("src/main.py",),
    })
    assert db._check_pr_reservations(ledger, 1) is allowed
    assert coordinator.compare_pr_paths(ledger, later, ["src/main.py"]) == (["src/main.py"] if allowed else [])
    assert ledger.execute("SELECT mode FROM reservation_findings").fetchone()[0] == mode


def test_daemon_publication_has_its_own_fenced_attempt(ledger):
    build = running(ledger, "story-build")
    assert coordinator.claim_publication(ledger, build[0]) is None
    coordinator.reserve(ledger, build[0], ["src/"])
    assert coordinator.complete(ledger, *build)
    publish = coordinator.claim_publication(ledger, build[0])
    assert publish[0] != build[0]
    assert coordinator.check_protected_write(ledger, *publish)
    assert not coordinator.check_protected_write(ledger, *build)
    assert coordinator.compare_pr_paths(ledger, publish[0], ["src/main.py"]) == []
    assert coordinator.claim_publication(ledger, build[0]) is None


def test_handoff_breaks_three_attempt_cycle(ledger):
    first, _ = running(ledger, "story-first")
    second, _ = running(ledger, "story-second")
    third, _ = running(ledger, "story-third")
    for attempt, path in [(first, "a"), (second, "b"), (third, "c"),
                          (first, "b"), (second, "c"), (third, "a")]:
        coordinator.reserve(ledger, attempt, [path], mode="enforce")
    assert ledger.execute("SELECT status FROM attempts WHERE attempt_id=?", (third,)).fetchone()[0] == "parked"
    assert not coordinator.overlaps(ledger, second)
