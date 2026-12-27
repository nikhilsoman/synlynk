from synlynk.planning.registry import link, links_for, reconcile
from tests.planning_helpers import make_db
import pytest

def test_links_reject_self_and_cycles():
    c = make_db(); link(c, 'p2', 'p1', 'depends_on')
    assert links_for(c, 'p2')[0]['other_plan_id'] == 'p1'
    with pytest.raises(ValueError): link(c, 'p1', 'p2', 'depends_on')
    with pytest.raises(ValueError): link(c, 'p1', 'p1', 'overlaps')

def test_reconcile_reports_shared_files(tmp_path):
    (tmp_path/'a.md').write_text('**Files:** `synlynk/db.py`\n')
    (tmp_path/'b.md').write_text('**Files:** `synlynk/db.py`\n')
    assert reconcile(make_db(), tmp_path)[0].shared_paths == ('synlynk/db.py',)
