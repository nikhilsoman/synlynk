import json
from datetime import datetime, timezone
from synlynk.planning.ledger import append_entry
STAGES=("frame","ground","options","sequence","challenge","approve_seal")
REQUIRED_EVIDENCE={"frame":{"intent","goal_id","success_metric"},"ground":{"docs_graph_refs","prior_plans"},"options":{"options","recommendation","rejected_reasons"},"sequence":{"ordered_steps","dependencies","cost_estimate_usd"},"challenge":{"decision_record","falsifiers"},"approve_seal":{"revision_digest","approver"}}
class StageError(ValueError): pass
def completed_stages(conn, plan_id): return tuple(r[0] for r in conn.execute("SELECT stage FROM plan_stage_evidence WHERE plan_id=? ORDER BY rowid",(plan_id,)))
def record_stage(conn, plan_id, stage, evidence, by):
    if stage not in STAGES: raise StageError(f"unknown stage: {stage}")
    done=completed_stages(conn,plan_id); expected=STAGES[len(done)]
    if stage != expected: raise StageError(f"stage {stage} requires {expected}")
    missing=[k for k in REQUIRED_EVIDENCE[stage] if k not in evidence or evidence[k] in (None,"",[]) ]
    if stage=="ground" and evidence.get("prior_plans")==[] and not evidence.get("none_found_reason"): missing.append("none_found_reason")
    if missing: raise StageError(", ".join(sorted(missing)))
    at=datetime.now(timezone.utc).isoformat(); conn.execute("INSERT INTO plan_stage_evidence VALUES(?,?,?,?,?)",(plan_id,stage,json.dumps(evidence,sort_keys=True),by,at)); conn.commit(); append_entry(conn,plan_id=plan_id,event="stage_completed",payload={"stage":stage},actor=by)
