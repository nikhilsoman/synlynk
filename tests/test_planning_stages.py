import pytest

from synlynk.planning.stages import STAGES, StageError, record_stage
from tests.planning_helpers import make_db


def test_stage_order_is_fixed():
    assert STAGES == ("frame", "ground", "options", "sequence", "challenge", "approve_seal")


def test_stage_requires_all_evidence_keys():
    with pytest.raises(StageError, match="success_metric"):
        record_stage(make_db(), "p1", "frame", {"intent": "x", "goal_id": "g"}, by="pm")


def test_stage_cannot_be_recorded_out_of_order():
    with pytest.raises(StageError, match="frame"):
        record_stage(make_db(), "p1", "ground", {"docs_graph_refs": ["a"], "prior_plans": []}, by="pm")
