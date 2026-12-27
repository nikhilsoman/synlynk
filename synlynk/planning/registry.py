"""Version and relationship operations for sealed plans."""
from dataclasses import dataclass
from pathlib import Path
import re
from synlynk.planning.seal import seal_plan

@dataclass(frozen=True)
class Overlap:
    plan_a: str
    plan_b: str
    shared_paths: tuple[str, ...]

def versions(conn, plan_id):
    rows = conn.execute("SELECT * FROM plan_seals WHERE plan_id=? ORDER BY revision", (plan_id,)).fetchall()
    columns = [column[0] for column in conn.execute("SELECT * FROM plan_seals LIMIT 0").description]
    successor = conn.execute(
        "SELECT plan_id FROM plan_links WHERE other_plan_id=? AND kind='supersedes' ORDER BY at, plan_id",
        (plan_id,),
    ).fetchone()
    return [dict(zip(columns, row), superseded_by=successor[0] if successor else None) for row in rows]

def _reachable(conn, start, target, seen=None):
    seen = seen or set()
    if start == target: return True
    if start in seen: return False
    seen.add(start)
    return any(_reachable(conn, row[0], target, seen) for row in conn.execute("SELECT other_plan_id FROM plan_links WHERE plan_id=? AND kind='depends_on'", (start,)))

def link(conn, plan_id, other_plan_id, kind, note=''):
    if plan_id == other_plan_id: raise ValueError("a plan cannot link to itself")
    if kind not in {'depends_on','overlaps','supersedes','consolidates'}: raise ValueError("unknown link kind")
    if kind == 'depends_on' and _reachable(conn, other_plan_id, plan_id): raise ValueError("depends_on cycle")
    conn.execute("INSERT OR IGNORE INTO plan_links VALUES(?,?,?,?,datetime('now'))", (plan_id, other_plan_id, kind, note)); conn.commit()

def links_for(conn, plan_id):
    rows = conn.execute("SELECT * FROM plan_links WHERE plan_id=? ORDER BY at", (plan_id,)).fetchall()
    return [dict(zip([d[0] for d in conn.execute('SELECT * FROM plan_links LIMIT 0').description], row)) for row in rows]

def _files(text):
    found = set(re.findall(r'(?m)^\s*(?:-\s*)?(`?[^`\s]+\.(?:py|md|json|toml|yml|yaml))`?\s*$', text))
    for block in re.findall(r'(?ms)\*\*Files:\*\*\s*(.*?)(?=\n##|\Z)', text):
        found.update(re.findall(r'(?<![\w/])(?:synlynk|tests|docs|\.synlynk|bin)/[\w./-]+', block))
    return found

def reconcile(conn, plans_dir):
    docs = sorted(Path(plans_dir).glob('*.md'))
    parsed = [(p.name, p.read_text(encoding='utf-8'), _files(p.read_text(encoding='utf-8'))) for p in docs]
    result = []
    for i, (a, body, files) in enumerate(parsed):
        goal = re.search(r'^>?(?:\s*)\*\*Goal:\*\*\s*(.+)$', body, re.M)
        for b, other, other_files in parsed[i+1:]:
            shared = tuple(sorted(files & other_files))
            other_goal = re.search(r'^>?(?:\s*)\*\*Goal:\*\*\s*(.+)$', other, re.M)
            if shared or (goal and other_goal and goal.group(1).strip() == other_goal.group(1).strip()):
                result.append(Overlap(a, b, shared))
    return result

def consolidate(conn, *, into, sources, body, approval, actor, source_ref='consolidation'):
    sources = tuple(dict.fromkeys(sources))
    if not sources or into in sources:
        raise ValueError("consolidation needs at least one distinct source")
    for source in sources:
        if conn.execute("SELECT 1 FROM plan_links WHERE other_plan_id=? AND kind='supersedes'", (source,)).fetchone():
            raise ValueError(f"plan already superseded: {source}")
    sealed = seal_plan(conn, into, body=body, source_ref=source_ref, approval=approval, actor=actor)
    for source in sources:
        link(conn, into, source, 'consolidates')
        link(conn, into, source, 'supersedes')
    conn.execute("UPDATE plan_seals SET supersedes_plan_id=? WHERE plan_id=? AND revision=?", (','.join(sources), into, sealed['revision']))
    conn.commit()
    return dict(sealed, supersedes_plan_id=",".join(sources))
