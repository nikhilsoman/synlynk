from synlynk.planning.registry import consolidate, links_for, versions
from synlynk.planning.seal import plan_digest, seal_plan
from synlynk.planning.stages import REQUIRED_EVIDENCE, STAGES, record_stage
from synlynk.planning.transport import Approval
from tests.planning_helpers import make_db
import pytest


def test_consolidation_preserves_source_history_and_exposes_supersession():
    conn = make_db()
    body = "Approved plan"
    approval = Approval(True, "owner", "ref", plan_digest(body), "test")
    for plan_id in ("p1", "p2", "p9"):
        for stage in STAGES[:-1]:
            record_stage(conn, plan_id, stage, dict.fromkeys(REQUIRED_EVIDENCE[stage], "evidence"), "pm")
        if plan_id != "p9":
            seal_plan(conn, plan_id, body=body, source_ref="ref", approval=approval, actor="pm")
    query = "SELECT * FROM plan_ledger WHERE plan_id IN ('p1', 'p2')"
    before = conn.execute(query).fetchall()
    kwargs = dict(into="p9", sources=["p1", "p2"], body=body, approval=approval, actor="pm")
    sealed = consolidate(conn, **kwargs)
    assert sealed["digest"] == approval.digest
    assert sealed["supersedes_plan_id"] == "p1,p2"
    assert {(row["kind"], row["other_plan_id"]) for row in links_for(conn, "p9")} == {
        (kind, source) for kind in ("supersedes", "consolidates") for source in ("p1", "p2")
    }
    assert versions(conn, "p1")[0]["superseded_by"] == "p9"
    assert conn.execute(query).fetchall() == before
    with pytest.raises(ValueError, match="already superseded"):
        consolidate(conn, **kwargs)
