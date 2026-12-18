"""PR-6: Planning overlap evidence and canonical promotion."""

import sqlite3
import pytest
import synlynk.planning_overlap as planning_overlap


@pytest.fixture
def conn():
    """In-memory test database."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


class TestPlanDraftBasics:
    """Two drafts with independent IDs for one epic."""

    def test_record_and_list_drafts(self, conn):
        """Record two drafts for same epic."""
        epic_ref = "gh:#5821"
        
        d1 = planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d1", revision="r1",
            source_role="Arch", source_session="s1"
        )
        d2 = planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d2", revision="r2",
            source_role="Arch", source_session="s2"
        )
        
        drafts = planning_overlap.list_drafts_for_epic(conn, epic_ref)
        assert len(drafts) == 2
        assert {d["draft_id"] for d in drafts} == {"d1", "d2"}


class TestOverlapKinds:
    """Overlap kinds are labelled."""

    def test_overlap_kind_labeling(self, conn):
        """Record overlaps with kinds."""
        epic_ref = "gh:#5821"
        
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d1", revision="r1",
            source_role="Arch", source_session="s1"
        )
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d2", revision="r2",
            source_role="Arch", source_session="s2"
        )
        
        planning_overlap.record_overlap(
            conn, draft_id_1="d1", draft_id_2="d2",
            kind="explicit_link", reason="shared goal"
        )
        
        overlaps = planning_overlap.list_overlaps_for_epic(conn, epic_ref)
        assert len(overlaps) > 0
        assert overlaps[0]["kind"] in ("explicit_link", "path_intersection")


class TestSupersession:
    """Superseded draft leaves active view."""

    def test_supersede_hides_from_active(self, conn):
        """Superseded draft hidden."""
        epic_ref = "gh:#5821"
        
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d1", revision="r1",
            source_role="Arch", source_session="s1"
        )
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d2", revision="r2",
            source_role="Arch", source_session="s2"
        )
        
        active_before = planning_overlap.list_active_drafts(conn, epic_ref)
        assert len(active_before) == 2
        
        planning_overlap.supersede_draft(conn, draft_id="d1", superseding_draft_id="d2")
        
        active_after = planning_overlap.list_active_drafts(conn, epic_ref)
        assert len(active_after) == 1
        assert active_after[0]["draft_id"] == "d2"


class TestCanonicalPromotion:
    """promote() uses compare-and-set."""

    def test_promote_cas(self, conn):
        """Promote with CAS."""
        epic_ref = "gh:#5821"
        
        draft = planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d1", revision="r1",
            source_role="Arch", source_session="s1"
        )
        
        result = planning_overlap.promote(
            conn, draft_id=draft, expected_head=None
        )
        assert result["promoted"] is True


class TestProjectionCursor:
    """Cursor advances, replay rebuilds."""

    def test_cursor_advance(self, conn):
        """Cursor advances."""
        epic_ref = "gh:#5821"
        planning_overlap.advance_projection_cursor(conn, epic_ref)
        cursor = planning_overlap.get_projection_cursor(conn, epic_ref)
        assert cursor is not None
        
    def test_replay_view(self, conn):
        """Replay rebuilds view."""
        epic_ref = "gh:#5821"
        
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d1", revision="r1",
            source_role="Arch", source_session="s1"
        )
        planning_overlap.record_draft(
            conn, epic=epic_ref, draft_id="d2", revision="r2",
            source_role="Arch", source_session="s2"
        )
        planning_overlap.record_overlap(
            conn, draft_id_1="d1", draft_id_2="d2", kind="explicit_link"
        )
        
        view_1 = planning_overlap.list_overlaps_for_epic(conn, epic_ref)
        planning_overlap.replay(conn, epic_ref)
        view_2 = planning_overlap.list_overlaps_for_epic(conn, epic_ref)
        
        assert len(view_1) == len(view_2)
