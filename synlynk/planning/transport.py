import hashlib, json
from dataclasses import dataclass
from typing import Protocol, runtime_checkable, Callable
from synlynk.planning.seal import plan_digest

@dataclass(frozen=True)
class Revision: ref:str; body:str; digest:str; edit_count:int; fetched_at:str
@dataclass(frozen=True)
class Approval: approved:bool; approver:str; revision_ref:str; digest:str; provenance:str
@dataclass(frozen=True)
class PostResult: url:str; comment_id:str
@runtime_checkable
class PlanningTransport(Protocol):
    def fetch_revision(self,ticket:str)->Revision: ...
    def post_comment(self,ticket:str,body:str)->PostResult: ...
    def record_approval(self,ticket:str,approver:str)->Approval: ...
    def write_back_ref(self,ticket:str,plan_id:str,digest:str,revision:int)->PostResult: ...

class GitHubTransport:
    def __init__(self, repo:str, run:Callable): self.repo,self.run=repo,run
    def _get(self,ticket): return json.loads(self.run(["synlynk","gh","--role","pm","--","issue","view",ticket,"--repo",self.repo,"--json","body,updatedAt,userContentEdits"]))
    def fetch_revision(self,ticket):
        data=self._get(ticket); body=data.get("body",""); digest=plan_digest(body)
        return Revision(f"gh:#{ticket}@{digest[:12]}",body,digest,len(data.get("userContentEdits",[])),data.get("updatedAt",""))
    def record_approval(self,ticket,approver):
        rev=self.fetch_revision(ticket); edits=self._get(ticket).get("userContentEdits",[])
        approved=any("Option-A" in str(e) and e.get("user",{}).get("login")==approver for e in edits)
        return Approval(approved,approver,rev.ref,rev.digest,"issue-body-checkbox")
    def post_comment(self,ticket,body):
        data=json.loads(self.run(["synlynk","gh","--role","pm","--","issue","comment",ticket,"--repo",self.repo,"--body",body])); return PostResult(data.get("url",""),str(data.get("id","")))
    def write_back_ref(self,ticket,plan_id,digest,revision): return self.post_comment(ticket,f"Plan {plan_id} sealed at revision {revision} ({digest}).")
