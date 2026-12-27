import hashlib, re
from synlynk.planning.ledger import append_entry
from synlynk.planning.stages import STAGES, completed_stages, record_stage
class SealError(ValueError): pass
def plan_digest(body): return hashlib.sha256(re.sub(r"[ \t]+\n", "\n", body.replace("\r\n","\n")).strip().encode()).hexdigest()
def seal_plan(conn, plan_id, *, body, source_ref, approval, actor):
    missing=[s for s in STAGES[:-1] if s not in completed_stages(conn,plan_id)]
    if missing: raise SealError(missing[0])
    digest=plan_digest(body)
    if not approval or not approval.approved or not approval.approver: raise SealError("approval required")
    if approval.digest != digest: raise SealError("revision changed after approval")
    old=conn.execute("SELECT * FROM plan_seals WHERE plan_id=? AND digest=?",(plan_id,digest)).fetchone()
    if old: return dict(zip([d[0] for d in conn.execute('SELECT * FROM plan_seals LIMIT 0').description],old))
    record_stage(conn,plan_id,"approve_seal",{"revision_digest":digest,"approver":approval.approver},by=actor)
    rev=(conn.execute("SELECT COALESCE(MAX(revision),0)+1 FROM plan_seals WHERE plan_id=?",(plan_id,)).fetchone()[0]); conn.execute("INSERT INTO plan_seals VALUES(?,?,?,?,?,?,datetime('now'),NULL)",(plan_id,rev,digest,source_ref,approval.approver,approval.digest)); conn.commit(); row={"plan_id":plan_id,"revision":rev,"digest":digest,"approval_digest":approval.digest}; append_entry(conn,plan_id=plan_id,event="sealed",payload=row,actor=actor); return row
