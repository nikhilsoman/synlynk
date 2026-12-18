# Synlynk shipped state and commercial diligence

December 12, 2026. This records the findings and recommendations of the repository review for follow-up discussion.

## Shipped state

Synlynk has shipped a working, locally controlled tool for routing and verifying engineering work across harnesses. The strongest commercial opportunity is helping teams determine which agent acted under which authority, what changed, and who accepted it. The principal open questions are whether external teams can reproduce the workflow unaided, whether routing improves outcomes, and whether the delivery record is complete enough to rely on.

PyPI published the [0.40.0 wheel and source distribution](https://pypi.org/project/synlynk/0.40.0/) on November 30, 2026. The review installed the wheel in a fresh environment and verified the version and scan commands. Scan returned success while reporting that Git churn could not be calculated in the empty repository. Automation needs individual check results as well as process status.

The local 0.40.0 tag points to `8f8f9f62`. The tested checkout was `b7faa3a8`. The locally observed remote-tracking revision at review time, `50f0f606`, still declared 0.40.0 and differed from the tag across 367 files. All 64 focused tests passed across routing, graph provenance, job purpose, and attestation. The review scope covered a package smoke test and focused source tests. Full release qualification, paid live dispatch, and an independent customer rollout remain unverified.

- The [onboarding delivery report](../../project-docs/reports/2026-10-01-unified-onboarding-and-lifecycle-completion-report.md) traces nine internal tasks across four harnesses to jobs, commits, and tests. A subsequent [adopter incident](../rca/2026-11-20-onboarding-incident-5413-rca.md) exposed conflicts between first-run dispatch and planning prerequisites. External activation deserves its own release gate.
- Local release history records two tags on one commit, historical publication gaps, and distinct Domain Pack/Tri-Graph and Core + Personal GA arcs with similar version labels. Later publication holds and fail-closed checks improve the release path. Independent control of release and QA credentials remains an open diligence item. [Release reconciliation](../../project-docs/reports/2026-12-03-release-roadmap-reconciliation.md) and [control inventory](../../project-docs/reports/2026-12-04-release-safety-inventory.md).
- Native-session cost capture landed in `c52f4fb3` and is included in 0.40.0. Later source work in `4eb8486b` adds PM-session attribution. Complete cost per accepted change still requires joining retries, review effort, failed publication, and subscription allocation. [Capture implementation](../../synlynk/native_capture.py).
- The [product OS draft](2026-12-04-autonomous-product-os-roadmap-draft.md) sets out intent, authority, planning, execution, expertise, and accountability. Managed onboarding, data residency, metering, and team tenancy remain open or deferred. Local engineering execution has the stronger delivery record.

## Architecture and provenance

Separating the accountable role from the executing harness lets teams retain authority and approval policy while changing vendors. The staged dispatch design gives partners an integration boundary and reviewers a lifecycle to inspect. The 128-line pipeline still delegates to the roughly 7,000-line dispatch module. Its authorization path returns early for absent task types and treats a caught authority-check ValueError as an absent decision. Other paths may impose additional controls. Contract tests should establish which guarantees apply across supported entry points. [Dispatch pipeline](../../synlynk/dispatch_pipeline.py).

Local SQLite supports inspection and portability. Reports and recovery depend on selecting the canonical workspace database and identifying the snapshot used. The root-level database in the reviewed workspace was empty. [Recovery runbook](../runbooks/state-db-disaster-recovery.md).

| Read-only workspace observation | Diligence implication |
|---|---|
| 6,302 jobs, including 2,327 done, 1,258 failed, 802 unpushed branches, and 500 completed executions with a failed GitHub write | Job completion, publication, and acceptance are distinct outcomes. These historical job counts span versions and task types and cannot establish customer success rates. |
| 4,745 jobs had a resolved model and 4,220 had a role | Report completeness by release cohort and distinguish requested and observed models. |
| 5,452 capability rows, with all 296 explicitly verified rows marked baseline seed and 81 rows labeled verifier source | Source labels and explicit verification flags convey different facts. Request independently adjudicated field outcomes for ROI claims. |
| 5,972 cost entries | Instrumentation volume establishes operating history. Unit economics require a join to accepted changes. |

The router explores under-sampled eligible harnesses and scores calibrated ones. Its calibration count excludes baseline seed rows when the schema supports that distinction. Its score component query lacks that source filter and can impute missing signals. Expose the decision inputs before claiming independent field performance. Legacy attestations require identity and rationale, reject conflicts, and support identical retries. Preserve the distinct evidentiary value of retrospective assertions, observed execution, and independently verified artifacts. [Router](../../synlynk/routing.py) and [attestation implementation](../../synlynk/provenance.py).

## Buyer decisions

### Frontier AI lab DevRel

Sponsor a reference integration for harness compatibility and field evaluation. A versioned adapter and reproducible corpus can expose regressions involving CLI changes, reviewer verification, identity, and job finalization that model evaluations miss. Advance acquisition diligence when independent teams repeatedly use the integration. Apache-2.0 makes a partnership feasible today. Acquisition value depends on maintainers' operating knowledge, transferable data rights, and independent distribution. Single-vendor ownership could discourage competing vendors and customers from sharing comparative evidence.

### Developer-productivity investor

Pursue technical diligence and customer references. Lower code generation costs increase the importance of review and acceptance economics. Validate cost per accepted change by task class, including human time and rework. Look for paying, renewing teams and expansion without founder-led onboarding. [GitHub Agent HQ](https://blog.github.com/news-insights/company-news/welcome-home-agents/) already distributes vendor choice and shared governance, so the differentiation to test is customer-controlled execution and portable evidence across vendor and local harnesses. The review did not establish retention, acquisition cost, external cohort size, or permission to aggregate customer telemetry. [METR's randomized study](https://arxiv.org/abs/2507.09089) motivates measuring elapsed work directly.

### Enterprise CTO

Authorize a bounded human-reviewed pilot for an existing team using two approved harnesses. Start with a repeatable change class and retain existing branch protection and merge authority. Require independent onboarding, credential revocation, canonical ledger recovery on another machine, and reconciliation of an incomplete job to actual Git and PR state. Verify what source, prompts, logs, and credentials cross each harness boundary. Distinct app identities help establish accountability when the credentials are independently controlled.

## Go-to-market and roadmap

Sell a time-boxed paid pilot to platform engineering leaders already reconciling the performance, spend, or audit records of multiple agents. Give the customer a baseline comparison and portable evidence for each sampled change. Recruit through founder-led design partnerships and harness maintainers. Keep local operation and evidence export open. Test an annual platform fee for supported upgrades, fleet policy, reporting, and retention. Expand from one workflow to a second repository and then to a second team. Measure unaided activation, repeat usage, reviewer minutes, support hours, conversion, and renewal.

| Order | Work | Decision evidence |
|---|---|---|
| Release integrity | Complete stable and preview controls. Tie install instructions, capabilities, source revision, and artifact digest to the actual candidate. | An independent operator verifies the artifact and passes the draft's 5×2 first-run matrix. |
| Delivery evidence | Export intent, role, model, commit, review, PR disposition, and cost with observed, estimated, attested, and missing values identified. Cover retry and partial publication. | A reviewer on another machine can reconstruct a delivery and its evidence gaps. |
| Routing and access | Use native skills to reach developers in existing tools. Compare adaptive routing with customer static policy on matched task classes. | External teams show material gains in accepted outcomes or cost. Keep routing optional if customers primarily pay for audit evidence. |
| Organizational operation | Bring forward a narrow cross-repository reporting and policy slice, plus recovery, revocation, and supported upgrades. | A second team activates without founder help and an owner pays to expand. |
| Larger bets | Expand enterprise governance in response to paid demand. Evaluate managed product operation, payments, and a pack marketplace once there is evidence of demand and viable operating costs. | Each expansion has its own demand evidence, operating margin, and owner. |
