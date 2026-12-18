"""Planning overlap evidence and canonical promotion (PR-6).

Detects overlapping plan drafts for a shared epic, manages overlap projection,
and supports canonical promotion via compare-and-set.
"""

import sqlite3
from typing import Dict, List, Any, Optional
from datetime import datetime


def _ensure_tables(conn: sqlite3.Connection) -> None:
    """Ensure planning tables exist."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS plan_drafts (
            draft_id TEXT PRIMARY KEY,
            epic TEXT NOT NULL,
            revision TEXT NOT NULL,
            source_role TEXT NOT NULL,
            source_session TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            superseded_by TEXT,
            promoted_at TIMESTAMP
        )
    """)
    
    conn.execute("""
        CREATE TABLE IF NOT EXISTS plan_overlap_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id_1 TEXT NOT NULL,
            draft_id_2 TEXT NOT NULL,
            epic TEXT NOT NULL,
            kind TEXT NOT NULL,
            reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(draft_id_1, draft_id_2, epic, kind)
        )
    """)
    
    conn.execute("""
        CREATE TABLE IF NOT EXISTS plan_projection_cursor (
            epic TEXT PRIMARY KEY,
            cursor_position INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS plan_canonical_heads (
            epic TEXT PRIMARY KEY,
            draft_id TEXT NOT NULL
        )
    """)
    
    conn.commit()


def record_draft(
    conn: sqlite3.Connection,
    *,
    epic: str,
    draft_id: str,
    revision: str,
    source_role: str,
    source_session: str,
) -> str:
    """Record a new plan draft for an epic.
    
    Args:
        conn: Database connection
        epic: Epic reference (e.g. "gh:#5821")
        draft_id: Unique draft ID
        revision: Source revision
        source_role: Role that created the draft
        source_session: Session ID of the creator
        
    Returns:
        draft_id
    """
    _ensure_tables(conn)
    
    conn.execute("""
        INSERT OR REPLACE INTO plan_drafts
        (draft_id, epic, revision, source_role, source_session)
        VALUES (?, ?, ?, ?, ?)
    """, (draft_id, epic, revision, source_role, source_session))
    conn.commit()
    
    return draft_id


def list_drafts_for_epic(
    conn: sqlite3.Connection,
    epic: str,
    caller_role: Optional[str] = None
) -> List[Dict[str, Any]]:
    """List all drafts for an epic."""
    _ensure_tables(conn)
    
    rows = conn.execute("""
        SELECT draft_id, epic, revision, source_role, source_session, status
        FROM plan_drafts
        WHERE epic = ?
        ORDER BY created_at DESC
    """, (epic,)).fetchall()
    drafts = [dict(row) for row in rows]
    if caller_role is None:
        return drafts
    return [draft for draft in drafts if can_read_draft(conn, draft["draft_id"], caller_role)]


def list_active_drafts(
    conn: sqlite3.Connection,
    epic: str
) -> List[Dict[str, Any]]:
    """List active (not superseded) drafts for an epic."""
    _ensure_tables(conn)
    
    rows = conn.execute("""
        SELECT draft_id, epic, revision, source_role, source_session, status
        FROM plan_drafts
        WHERE epic = ? AND status = 'active' AND superseded_by IS NULL
        ORDER BY created_at DESC
    """, (epic,)).fetchall()
    
    return [dict(row) for row in rows]


def record_overlap(
    conn: sqlite3.Connection,
    *,
    draft_id_1: str,
    draft_id_2: str,
    kind: str,
    reason: Optional[str] = None,
) -> None:
    """Record an overlap between two drafts."""
    _ensure_tables(conn)
    
    # Get epic from first draft
    epic = conn.execute(
        "SELECT epic FROM plan_drafts WHERE draft_id = ?",
        (draft_id_1,)
    ).fetchone()
    
    if not epic:
        return
    
    epic = epic[0]
    
    conn.execute("""
        INSERT OR IGNORE INTO plan_overlap_events
        (draft_id_1, draft_id_2, epic, kind, reason)
        VALUES (?, ?, ?, ?, ?)
    """, (draft_id_1, draft_id_2, epic, kind, reason))
    conn.commit()


def list_overlaps_for_epic(
    conn: sqlite3.Connection,
    epic: str
) -> List[Dict[str, Any]]:
    """List all overlaps for an epic."""
    _ensure_tables(conn)
    
    rows = conn.execute("""
        SELECT draft_id_1, draft_id_2, epic, kind, reason, created_at
        FROM plan_overlap_events
        WHERE epic = ?
        ORDER BY created_at DESC
    """, (epic,)).fetchall()
    
    return [dict(row) for row in rows]


def list_active_overlap_alerts(conn: sqlite3.Connection, epic: str) -> List[Dict[str, Any]]:
    """Overlaps whose drafts are both still active. Supersession clears the alert."""
    active = {draft["draft_id"] for draft in list_active_drafts(conn, epic)}
    return [
        row for row in list_overlaps_for_epic(conn, epic)
        if row["draft_id_1"] in active and row["draft_id_2"] in active
    ]


def supersede_draft(
    conn: sqlite3.Connection,
    *,
    draft_id: str,
    superseding_draft_id: str
) -> None:
    """Mark a draft as superseded by another."""
    _ensure_tables(conn)
    
    conn.execute("""
        UPDATE plan_drafts
        SET status = 'superseded', superseded_by = ?
        WHERE draft_id = ?
    """, (superseding_draft_id, draft_id))
    conn.commit()


def promote(
    conn: sqlite3.Connection,
    *,
    draft_id: str,
    expected_head: Optional[str] = None
) -> Dict[str, Any]:
    """Promote a draft to canonical via compare-and-set.
    
    Args:
        conn: Database connection
        draft_id: ID of draft to promote
        expected_head: Expected current canonical head (None if no prior head)
        
    Returns:
        {"promoted": bool, "draft_id": str, ...}
    """
    _ensure_tables(conn)
    
    conn.execute("BEGIN IMMEDIATE")
    try:
        draft = conn.execute(
            "SELECT epic FROM plan_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if draft is None:
            conn.rollback()
            return {"promoted": False, "draft_id": draft_id, "reason": "draft_not_found"}
        epic = draft[0]
        head = conn.execute(
            "SELECT draft_id FROM plan_canonical_heads WHERE epic = ?", (epic,)
        ).fetchone()
        current_head = head[0] if head else None
        if current_head != expected_head:
            conn.rollback()
            return {
                "promoted": False, "draft_id": draft_id,
                "reason": "stale_head", "current_head": current_head,
            }
        conn.execute("""
            INSERT INTO plan_canonical_heads (epic, draft_id) VALUES (?, ?)
            ON CONFLICT(epic) DO UPDATE SET draft_id = excluded.draft_id
        """, (epic, draft_id))
        conn.execute("""
            UPDATE plan_drafts SET promoted_at = CURRENT_TIMESTAMP WHERE draft_id = ?
        """, (draft_id,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    
    return {
        "promoted": True,
        "draft_id": draft_id,
    }


def get_projection_cursor(
    conn: sqlite3.Connection,
    epic: str
) -> Optional[int]:
    """Get the current projection cursor position for an epic."""
    _ensure_tables(conn)
    
    row = conn.execute("""
        SELECT cursor_position FROM plan_projection_cursor
        WHERE epic = ?
    """, (epic,)).fetchone()
    
    return row[0] if row else 0


def set_projection_cursor(
    conn: sqlite3.Connection,
    epic: str,
    position: int
) -> None:
    """Set the projection cursor position."""
    _ensure_tables(conn)
    
    conn.execute("""
        INSERT OR REPLACE INTO plan_projection_cursor
        (epic, cursor_position, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
    """, (epic, position))
    conn.commit()


def advance_projection_cursor(
    conn: sqlite3.Connection,
    epic: str
) -> None:
    """Advance the projection cursor."""
    _ensure_tables(conn)
    
    current = get_projection_cursor(conn, epic) or 0
    set_projection_cursor(conn, epic, current + 1)


def replay(
    conn: sqlite3.Connection,
    epic: str
) -> None:
    """Rebuild the overlap projection from events."""
    _ensure_tables(conn)
    
    # Reset cursor to 0 to replay from start
    set_projection_cursor(conn, epic, 0)
    
    # Rebuild by re-reading all events (idempotent)
    # In a real implementation, this would replay event log
    # For now, just advance cursor
    advance_projection_cursor(conn, epic)


def can_read_draft(
    conn: sqlite3.Connection,
    draft_id: str,
    role: str
) -> bool:
    """PM and the drafting role can read a draft. Other roles cannot."""
    _ensure_tables(conn)
    row = conn.execute(
        "SELECT source_role FROM plan_drafts WHERE draft_id = ?",
        (draft_id,),
    ).fetchone()
    if row is None:
        return False
    return role in {row[0], "pm"}


def commission_design(
    conn: sqlite3.Connection,
    *,
    epic: str,
    architect_role: str,
    commission_id: str = None
) -> Dict[str, Any]:
    """Commission an Architect to create a design for an epic.
    
    A duplicate request for the same commission attaches to the existing one.
    The approved revision is recorded for TPM to link ready stories.
    
    Args:
        conn: Database connection
        epic: Epic reference (e.g. "gh:#5821")
        architect_role: Role of the Architect being commissioned
        commission_id: Optional; use existing commission if provided
        
    Returns:
        {"commission_id": str, "epic": str, "status": "pending"|"approved", ...}
    """
    _ensure_tables(conn)
    
    # Ensure commissions table exists
    conn.execute("""
        CREATE TABLE IF NOT EXISTS plan_commissions (
            commission_id TEXT PRIMARY KEY,
            epic TEXT NOT NULL,
            architect_role TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            approved_revision TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            approved_at TIMESTAMP
        )
    """)
    
    # Check for existing commission
    existing = conn.execute("""
        SELECT commission_id, status FROM plan_commissions
        WHERE epic = ? AND architect_role = ?
        LIMIT 1
    """, (epic, architect_role)).fetchone()
    
    if existing:
        # Attach to existing commission
        return {
            "commission_id": existing[0],
            "epic": epic,
            "status": existing[1],
            "attached": True
        }
    
    # Create new commission
    if not commission_id:
        import hashlib
        commission_id = "commission-" + hashlib.sha256(
            f"{epic}:{architect_role}".encode()
        ).hexdigest()[:16]
    
    conn.execute("""
        INSERT INTO plan_commissions
        (commission_id, epic, architect_role, status)
        VALUES (?, ?, ?, 'pending')
    """, (commission_id, epic, architect_role))
    conn.commit()
    
    return {
        "commission_id": commission_id,
        "epic": epic,
        "status": "pending",
        "attached": False
    }


def approve_commission(conn: sqlite3.Connection, commission_id: str, revision: str) -> Dict[str, Any]:
    """Record the approved plan revision TPM must bind readiness to."""
    _ensure_tables(conn)
    conn.execute("""
        UPDATE plan_commissions
        SET status = 'approved', approved_revision = ?, approved_at = CURRENT_TIMESTAMP
        WHERE commission_id = ?
    """, (revision, commission_id))
    conn.commit()
    row = conn.execute(
        "SELECT commission_id, epic, status, approved_revision FROM plan_commissions WHERE commission_id = ?",
        (commission_id,),
    ).fetchone()
    if row is None:
        return {"approved": False, "commission_id": commission_id}
    return {
        "approved": True,
        "commission_id": row[0],
        "epic": row[1],
        "status": row[2],
        "approved_revision": row[3],
    }
