import pytest

from synlynk.planning.seal import SealError, plan_digest, seal_plan
from tests.planning_helpers import make_db


def test_digest_ignores_trailing_whitespace_and_line_endings():
    assert plan_digest("# Plan\r\nstep 1  \r\n") == plan_digest("# Plan\nstep 1\n")


def test_seal_requires_every_stage_before_approve_seal():
    with pytest.raises(SealError):
        seal_plan(make_db(), "p1", body="x", source_ref="gh:#1@abc", approval=None, actor="pm")
