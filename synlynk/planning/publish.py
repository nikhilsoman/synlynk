"""Capability-gated plan publication with injectable writers."""
import json
from pathlib import Path
from synlynk.planning.ledger import append_entry

DEFAULT_GRANTS = {'pm','architect','tpm','wingman'}
def _grants(policy): return set(policy.get('capability_grants', {}).get('plan:publish', DEFAULT_GRANTS))

def publish(conn, plan, *, role, path='docs_pr', policy=None, writers=None):
    policy = policy or {}
    if role not in _grants(policy): raise PermissionError(f"role '{role}' lacks plan:publish")
    if path not in {'docs_pr','ledger_branch','direct'}: raise ValueError(f"unknown publish path: {path}")
    writers = writers or {}
    if path == 'direct' and policy.get('planning', {}).get('publish_direct_mode', 'off') == 'off':
        raise PermissionError('direct publishing is disabled')
    if path == 'direct' and policy.get('planning', {}).get('publish_direct_mode') == 'observe':
        append_entry(conn, plan_id=plan['plan_id'], event='direct_would_have_run', payload=plan, actor=role)
        path = 'docs_pr'
    writer = writers.get(path)
    if writer is None:
        writer = _default_writer(path)
    result = writer(plan, role)
    return result

def _default_writer(path):
    def writer(plan, role):
        slug = plan['plan_id'].replace('/', '-')
        target = Path('docs/superpowers/plans') / f"published-{slug}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(plan.get('body', ''), encoding='utf-8')
        return {'path': str(target), 'role': role, 'mode': path}
    return writer
