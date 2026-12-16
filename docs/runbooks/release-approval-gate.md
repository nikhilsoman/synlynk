# Release approval gate rehearsal

This rehearsal is performed by humans. It does not authorize publication or a
switch to enforce mode. Use the committed release candidate on `origin/main`;
the request command requires `VERSION` at HEAD to match the requested version.

1. In a human-authored PR, add the human GitHub login(s) to
   `.synlynk/policy.json` under `overrides.release_authority.approvers`, and set
   `approval_gate_mode` to `dry_run` in the same object. Merge through the
   normal review process. Do not use bot accounts as approvers.
2. From the candidate commit, run
   `synlynk release request-approval --version 0.41.0 --role pm` with an authorized PM or
   TPM role. Open the resulting ticket and check its version, commit, changelog
   digest, and short digest against the intended candidate.
3. From a configured approver's own GitHub account, post exactly
   `approve v0.41.0 <digest>` on that ticket, replacing `<digest>` with its
   short digest. The requester cannot approve their own request. Do not copy an
   approval from an earlier candidate; a changed commit or changelog requires a
   new request and approval.
4. Run `synlynk doctor --version` to inspect the gate mode, approver count and
   ticket state, then run `synlynk release --auto-publish --dry-run`. The
   intended rehearsal outcome is approved-but-blocked, with no publication.
   **Current limitation:** the release command's `--dry-run` path skips the
   approval verifier, so its output alone does not establish that approval was
   evaluated. Treat the rehearsal as incomplete if it does not report that
   outcome; do not interpret a successful dry-run as approval evidence.
5. Once a clean approved-but-blocked rehearsal is demonstrated, record the
   candidate SHA, ticket, digest, command output and outcome in parent issue
   #5895. Escalate failures or the limitation above to the release coordinator.
   Enabling enforce mode and publishing are separate human steps.
