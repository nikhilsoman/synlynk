"""Read-only local projection of an unverified release candidate draft."""

from synlynk.release_candidate import snapshot_candidate


def generate_release_studio_html(port: int) -> str:
    """Render a static shell; candidate data is inserted as text, never HTML."""
    # The relative API URL preserves the workspace prefix and current port.
    return """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Release Studio</title><style>
body{font:15px system-ui;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1f2328}
form{display:flex;gap:.5rem;flex-wrap:wrap}input,button{font:inherit;padding:.5rem}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.6rem 1rem}dd{margin:0;overflow-wrap:anywhere}
.notice{padding:1rem;background:#fff4d6;border-left:4px solid #b76e00}
</style></head><body><main><h1>Release Studio</h1>
<p class="notice">Local draft only. Verification and human approval are not available. Publication is blocked.</p>
<form id="candidate"><label>Git ref <input name="ref" required></label>
<label>Version <input name="version" required></label><button>Inspect candidate</button></form>
<p id="message">Enter a ref and version to inspect a committed snapshot.</p>
<p>Uncommitted changes are not included. A GitHub release issue has not been created.</p>
<dl id="details"></dl></main><script>
document.getElementById('candidate').addEventListener('submit',async function(event){
  event.preventDefault(); const message=document.getElementById('message');
  const details=document.getElementById('details'); details.replaceChildren();
  const params=new URLSearchParams(new FormData(event.currentTarget));
  try {const response=await fetch('api/release_studio?'+params.toString(),{cache:'no-store'});
    const data=await response.json(); if(!response.ok){message.textContent=data.error||'Candidate unavailable';return;}
    message.textContent='Unverified local draft; worktree status is an observation at the time of inspection.';
    for(const [label,key] of [['Version','version'],['Track','track'],['Commit','commit'],['Tree','tree'],
      ['Candidate ID','candidate_id'],['Working tree','working_tree'],['QA verification','verification'],
      ['Human approval','human_approval'],['Publication','publication']]){
      const dt=document.createElement('dt');dt.textContent=label;
      const dd=document.createElement('dd');dd.textContent=String(data.candidate[key] ?? 'unknown');
      details.append(dt,dd);
    }
  }catch(error){message.textContent='Candidate unavailable; check the local workspace connection.';}
});
</script></body></html>"""
