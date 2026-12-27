import pytest
from synlynk.planning.publish import publish
from tests.planning_helpers import make_db

def test_publish_checks_capability_and_calls_writer_once():
    calls=[]; plan={'plan_id':'p1'}
    with pytest.raises(PermissionError): publish(make_db(), plan, role='dev', writers={'docs_pr': lambda p,r: calls.append((p,r))})
    publish(make_db(), plan, role='pm', writers={'docs_pr': lambda p,r: calls.append((p,r))})
    assert calls == [(plan, 'pm')]

def test_direct_observe_records_would_have_run():
    c=make_db(); publish(c, {'plan_id':'p1'}, role='pm', path='direct', policy={'planning': {'publish_direct_mode':'observe'}}, writers={'docs_pr': lambda p,r: None})
    assert c.execute("select event from plan_ledger").fetchone()[0] == 'direct_would_have_run'
