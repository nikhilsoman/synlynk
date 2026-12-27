import hashlib, json
from datetime import datetime, timezone

def _canonical(value): return json.dumps(value, sort_keys=True, separators=(",", ":"))
def append_entry(conn, *, plan_id, event, payload, actor):
    prev = conn.execute("SELECT entry_hash FROM plan_ledger WHERE plan_id=? ORDER BY seq DESC LIMIT 1", (plan_id,)).fetchone()
    prev_hash = prev[0] if prev else ""
    at = datetime.now(timezone.utc).isoformat()
    digest = hashlib.sha256((prev_hash + event + _canonical(payload) + actor + at).encode()).hexdigest()
    conn.execute("INSERT INTO plan_ledger(plan_id,event,payload_json,actor,prev_hash,entry_hash,at) VALUES(?,?,?,?,?,?,?)", (plan_id,event,_canonical(payload),actor,prev_hash,digest,at)); conn.commit()
    return {"plan_id":plan_id,"event":event,"payload_json":_canonical(payload),"actor":actor,"prev_hash":prev_hash,"entry_hash":digest,"at":at}
def verify_chain(conn, plan_id):
    previous = ""
    for row in conn.execute("SELECT event,payload_json,actor,prev_hash,entry_hash,at FROM plan_ledger WHERE plan_id=? ORDER BY seq", (plan_id,)):
        event, payload, actor, prev, digest, at = row
        if prev != previous or hashlib.sha256((prev + event + payload + actor + at).encode()).hexdigest() != digest: return False
        previous = digest
    return True
