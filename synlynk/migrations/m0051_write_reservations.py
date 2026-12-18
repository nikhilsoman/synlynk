"""Store ordered scopes and managed GitHub effects."""

from synlynk.migrations import Migration


def _up(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS reservations (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
        kind TEXT NOT NULL CHECK (kind IN ('path', 'target')),
        scope TEXT NOT NULL,
        disposition TEXT
    )""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS reservation_target_owner ON reservations(scope)
        WHERE kind='target' AND disposition IS NULL""")
    conn.execute("""CREATE INDEX IF NOT EXISTS reservation_attempt ON reservations(attempt_id, kind)
        WHERE disposition IS NULL""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reservation_handoffs (
        seq INTEGER NOT NULL REFERENCES reservations(seq),
        parked_attempt TEXT NOT NULL REFERENCES attempts(attempt_id),
        precedence_attempt TEXT NOT NULL REFERENCES attempts(attempt_id),
        mode TEXT NOT NULL,
        PRIMARY KEY (seq, precedence_attempt)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reservation_findings (
        finding_id INTEGER PRIMARY KEY,
        attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
        mode TEXT NOT NULL,
        details TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS managed_effects (
        effect_id TEXT PRIMARY KEY,
        attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
        reservation_seq INTEGER NOT NULL REFERENCES reservations(seq),
        kind TEXT NOT NULL CHECK (kind IN ('merge', 'publish')),
        expected_revision TEXT NOT NULL,
        paths TEXT NOT NULL,
        observed_target TEXT,
        status TEXT NOT NULL CHECK (status IN ('pending', 'uncertain', 'confirmed', 'not_applied')),
        reconciled_by TEXT
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS managed_effect_observed_target
        ON managed_effects(observed_target)""")


MIGRATION = Migration(version=51, name="write_reservations", up=_up)
