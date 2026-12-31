# GitHub App Model Comparison & Role-Identity Architecture Review

**Date:** 2026-01-01  
**Scope:** Read-only architectural investigation (`gh:#6424`) comparing third-party developer-tool GitHub App architectures with synlynk's per-role GitHub App model, and evaluating single-App / hybrid alternatives.  
**Status:** Investigation complete — no feature code modified.

---

## Executive Summary

1. **Industry baseline:** Production SaaS developer tools (Atlassian, Linear, Vercel, Sentry, CircleCI, Mend Renovate) overwhelmingly ship **one canonical GitHub App per product** (sometimes allowing multiple self-hosted/enterprise installations for org/tenant isolation, never one App per workflow role). They accept a single `<product>[bot]` actor on GitHub because none of those tools rely on the same App both **authoring** and **formally approving** (`APPROVE` review) pull requests under GitHub branch protection.
2. **Current synlynk model vs. least privilege:** synlynk provisions **one private GitHub App per role** (`architect`, `dev`, `designer`, `infra-devops`, `maintainer`, `marketing`, `pm`, `qa`, `secops`, `tpm`, `synlynk-bot`). Every role provisioned via the CLI (`synlynk/team.py`) receives `contents: write`, `pull_requests: write`, `issues: write`, and `metadata: read` regardless of role boundaries; `qa` additionally receives `administration: write` and `actions: write`. Meanwhile, the Vizor Roles setup wizard (`synlynk/viz/onboarding.py`) diverges from the CLI manifest by granting `checks: write` and `statuses: write` to `qa`/`dev`/`infra` (missing `infra-devops` due to string mismatch) and omitting `administration`/`actions`. Crucially, `_mint_installation_token()` in `synlynk/github_app_auth.py` sends an **empty POST body**—performing zero runtime narrowing by `permissions` or `repositories`.
3. **Core GitHub constraint:** GitHub provides **no feature for multiple `[bot]` identities inside one GitHub App**. Narrowing an installation access token via `permissions` / `repositories` scopes authorization only—the actor remains `<app_slug>[bot]`. Because GitHub enforces **non-self-approval by actor identity** (a PR author cannot submit an `APPROVE` review on its own PR), collapsing to **one** App (Option B) breaks autonomous `qa` approvals under branch protection.
4. **Recommendation:** Adopt **Option C (Hybrid: 2 Apps + per-mint down-scoping)**—one **Worker App** (for authoring code/PRs/issues/triage across `dev`, `designer`, `marketing`, `pm`, `tpm`, `architect`, `maintainer`, `infra-devops`, `synlynk-bot`) and one **Reviewer/Gatekeeper App** (for independent non-author PR review, `APPROVE`, and merge/security veto by `qa` and `secops`, or a third `secops` App only if independent non-QA blocking approvals are required), paired with per-role/per-job `permissions` and `repositories` narrowing inside `_mint_installation_token()`. Execute **Option D's manifest tightening + runtime token narrowing** immediately as Phase 1 (small, ~1–2 days) before migrating to the 2-App hybrid (medium, ~1–2 weeks).

---

## 1. Scope Review: Industry GitHub App Models

> **Currency & citation note:** Official vendor documentation URLs and API references below were retrieved during this investigation (`2026-01-01`). Where a vendor's live web documentation page does not expose an explicit `Last updated` timestamp in search summaries, the retrieval date is noted and claims relying on older/deprecated repositories are explicitly flagged as **possibly stale (pre-2024 or deprecated)**.

### Summary Matrix

| Tool | Apps per Product | Repo Permissions Requested | Org Permissions Requested | Webhooks Subscribed | PR & Review Identity |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Atlassian (`GitHub for Atlassian` / legacy `GitHub for Jira`)** | **1 canonical cloud App** (multiple self-created Apps supported for GHES / multi-Jira instance isolation) | `metadata: read`, `actions: read`, `code_scanning_alerts: read`, `deployments: read/write`, `issues: read/write`, `pull_requests: read/write` (+ `contents: read` for branch/commit links in legacy/GHES docs) | Org-owner installation required; no routine org-member write scopes documented | `repository`, `push`, `pull_request`, `workflow_run`, `deployment_status`, deployment protection rules, `code_scanning_alert` | App integration unfurls Jira keys in comments and updates Deployment/Dev-Panel state; does **not** author code PRs or submit `APPROVE` reviews |
| **Linear** | **1 App** (`Linear`) | `metadata: read`, `pull_requests: read/write`, `contents: read` (for Diffs/Code Intelligence), `checks` / `statuses: read/write`, `issues: read/write` (optional GitHub Issues sync) | `members: read` (optional user/assignee mapping); org owner/admin required for install | `push`, `pull_request`, `pull_request_review` (+ issue/comment events if issue sync enabled) | `linear[bot]` posts linkback comments and status updates on PRs; human reviews synced into Linear, does **not** submit GitHub `APPROVE` reviews |
| **Vercel** | **1 App** (`Vercel`) | `administration` (repo creation from templates), `checks: read/write`, `statuses: read/write`, `contents: read/write`, `deployments: read/write`, `pull_requests: read/write`; optional `actions: read` and `workflows: read/write` (Vercel Agent / v0) | Org-owner install / repo-selection approval | `push`, `pull_request`, `deployment_status` | `vercel[bot]` posts preview-URL comments and commit/deployment checks on PRs; does **not** submit `APPROVE` reviews |
| **Sentry** | **1 primary App** (`Sentry`; optional companion `sentry-github-actions-app` for Actions telemetry) | `metadata: read`, `administration: read`, `contents: read/write`, `issues: read/write`, `pull_requests: read/write`, `checks: read/write`, `statuses: read/write` (note: SCM doc also shows minimal profile with `statuses`/`deployments: none` where unused) | `members: read`; account `email_addresses: read` (SSO/contributor mapping) | `pull_request`, `push`/commits, `installation_repositories` (+ `workflow_run` on Actions companion) | Sentry bot (`sentry-io[bot]` / App actor) posts PR comments flagging suspect commits and unhandled issues; does **not** submit `APPROVE` reviews |
| **CircleCI** | **1 GitHub App** (coexists with legacy OAuth App for migration) | `metadata: read`, `contents: read` (or `read/write`), `pull_requests: read/write`, `checks` / `statuses: read/write` | Org admin install; outbound webhooks configured inside CircleCI | `push`, `pull_request`, `check_suite`, non-push PR state events (draft/ready-for-review) | Posts GitHub Checks / Commit Statuses and pipeline parameter actor metadata; does **not** author PRs or submit `APPROVE` reviews |
| **Mend Renovate (self-hosted & hosted)** | **1 App** (`Renovate` / `Mend Renovate`) | `metadata: read`, `administration: read`, `checks: read/write`, `statuses: read/write`, `contents: read/write`, `issues: read/write`, `pull_requests: read/write`, `merge_queues: read/write`, optional `dependabot_alerts: read`, `workflows: read/write` | `members: read` | `check_run`, `check_suite`, `issues`, `pull_request`, `push`, `repository`, `security_advisory`, `status` (disabled when run via cron CLI/Actions) | `renovate[bot]` authors dependency PRs and Dependency Dashboard issues; **never** self-approves—human or separate automation approves/merges |
| **GitHub Dependabot (reference)** | **1 built-in GitHub App** | Managed first-party integration; workflow `GITHUB_TOKEN` defaults to read-only; `dependabot_secrets: read/write` for API secret management | Account/org Dependabot settings | Internal platform events (`push`, `pull_request`, `pull_request_review`, etc.) | `dependabot[bot]` opens dependency/security PRs; separate human or repo workflow approves/merges |

### Per-Tool Evidence & Currency Details

1. **Atlassian (`GitHub for Atlassian` / legacy `GitHub for Jira`)**
   - **Architecture:** Single canonical Cloud App (`GitHub for Atlassian`) distributed via GitHub/Atlassian Marketplaces. For GitHub Enterprise Server (GHES) or strict multi-instance isolation, Atlassian allows administrators to create multiple manual GitHub Apps—each bound to one Jira site so tokens and repository scopes remain isolated across business units.
   - **Permissions:** Repository: `metadata: read`, `actions: read`, `code_scanning_alerts: read` (Security events), `deployments: read/write`, `issues: read/write`, `pull_requests: read/write` (and `contents: read` for commit/branch metadata without storing source code). Organization: no broad org-write scopes documented; GitHub Organization Owner approval is required to install and configure webhooks.
   - **Webhooks:** `workflow_run`, `code_scanning_alert`, `deployment_status`, deployment protection rule events, `repository`, `push`, `pull_request`.
   - **Identity on PRs/Reviews:** Unfurls Jira issue links in PR comments and reports deployment gating/development status; it never authors code PRs or submits `APPROVE` reviews.
   - **Sources:**
     - Atlassian Support, *Integrate with GitHub* (`https://support.atlassian.com/jira-cloud-administration/docs/integrate-with-github/`, retrieved 2026-01-01; page date not exposed in summary, actively maintained replacement for Connect-era docs with Connect deprecation milestones extending into late 2026).
     - Atlassian Support, *GitHub integration FAQ* (`https://support.atlassian.com/jira-cloud-administration/docs/github-integration-faq/`, retrieved 2026-01-01).
     - **Possibly stale (pre-2024 / deprecated):** `https://github.com/atlassian/github-for-jira` (marked `DEPRECATED` in favor of a private repository; permission/manifest snippets sourced from pre-deprecation OSS history must be verified against current Atlassian Support docs).

2. **Linear**
   - **Architecture:** Single `Linear` GitHub App installed per GitHub organization/account and linked to a Linear workspace.
   - **Permissions:** Repository: `metadata: read`, `pull_requests: read/write`, `contents: read` (required only when enabling Linear Diffs / Code Intelligence), `checks`/`statuses: read/write`, and optional `issues: read/write` (GitHub Issues bi-directional sync). Organization: `members: read` (for assignee/user mapping); GitHub Organization Owner/Admin required at install.
   - **Webhooks:** `push`, `pull_request`, `pull_request_review` (plus issue/comment events when Issue Sync is enabled).
   - **Identity on PRs/Reviews:** `linear[bot]` posts linkback comments and workflow-state updates on PRs. Although Linear renders diffs inside its own UI, it does not replace human reviewers with independent multi-bot GitHub `APPROVE` reviews.
   - **Sources:** Linear Documentation, *GitHub Integration* (`https://linear.app/docs/github`, retrieved 2026-01-01; page publication date not exposed in search summary—verify live page for recent Code Intelligence / Agent additions).

3. **Vercel**
   - **Architecture:** Single `Vercel` GitHub App.
   - **Permissions:** Repository: `administration` (for creating repos when cloning templates), `checks: read/write`, `statuses: read/write`, `contents: read/write`, `deployments: read/write`, `pull_requests: read/write`; newer features (Vercel Agent / v0) additionally request `actions: read` and `workflows: read/write`. Organization: installed by org owner/admin with `All` or `Only select repositories`.
   - **Webhooks:** `push`, `pull_request`, `deployment_status`.
   - **Identity on PRs/Reviews:** `vercel[bot]` posts preview deployment comment tables and check runs/commit statuses on PRs; never submits PR reviews.
   - **Sources:** Vercel Documentation, *Vercel for GitHub* (`https://vercel.com/docs/git/vercel-for-github` and `https://vercel.com/docs`, retrieved 2026-01-01; includes 2024–2026 Vercel Agent / v0 permission additions; exact page timestamp not surfaced in summary).

4. **Sentry**
   - **Architecture:** One primary `Sentry` GitHub App (plus an optional separate `sentry-github-actions-app` for GitHub Actions workflow performance telemetry).
   - **Permissions:** Repository: `metadata: read`, `administration: read` (branch protection / default branch discovery), `contents: read/write`, `issues: read/write`, `pull_requests: read/write`, and `checks: read/write` + `statuses: read/write` (with an SCM profile variant listing `commit_statuses`/`deployments` as No Access when release/CI checks are disabled). Organization & Account: `members: read`, `email_addresses: read`.
   - **Webhooks:** `pull_request`, commit/`push`, `installation_repositories` (plus `workflow_run` for the Actions extension).
   - **Identity on PRs/Reviews:** Posts contextual PR comments highlighting suspect commits and unhandled issues; never submits `APPROVE` reviews.
   - **Sources:** Sentry Documentation, *GitHub Integration* (`https://docs.sentry.io/product/integrations/source-code-mgmt/github/` and `https://docs.sentry.io/organization/integrations/source-code-mgmt/github/`, retrieved 2026-01-01; page date not surfaced in search summary).

5. **CircleCI**
   - **Architecture:** One `CircleCI` GitHub App (positioned alongside CircleCI's legacy OAuth App for existing OAuth organizations).
   - **Permissions:** Repository: `metadata: read`, `contents: read` (or `read/write` for repo checkout/tags), `pull_requests: read/write`, `checks`/`statuses: read/write`. Organization: org admin installation required.
   - **Webhooks:** `push`, `pull_request`, `check_suite`, and non-push PR events (such as `ready_for_review` / draft transitions).
   - **Identity on PRs/Reviews:** Reports Check Runs and Commit Statuses on commits/PRs; never authors PRs or submits `APPROVE` reviews.
   - **Sources:** CircleCI Documentation, *Using the CircleCI GitHub App in an OAuth Organization* (`https://circleci.com/docs/using-the-circleci-github-app-in-an-oauth-organization/`) and *GitHub Trigger Event Options* (`https://circleci.com/docs/github-trigger-event-options/`, retrieved 2026-01-01; page date not surfaced in search summary).

6. **Mend Renovate (and GitHub Dependabot reference)**
   - **Architecture:** One `Renovate` / `Mend Renovate` GitHub App (self-hosted setups register one custom App per Renovate deployment).
   - **Permissions:** Repository: `metadata: read`, `administration: read`, `checks: read/write`, `statuses: read/write`, `contents: read/write`, `issues: read/write`, `pull_requests: read/write`, `merge_queues: read/write`, and optional `dependabot_alerts: read` + `workflows: read/write`. Organization: `members: read`.
   - **Webhooks:** `check_run`, `check_suite`, `issues`, `pull_request`, `push`, `repository`, `security_advisory`, `status` (optional/disabled when executed via scheduled CLI or GitHub Actions).
   - **Identity on PRs/Reviews:** `renovate[bot]` (like GitHub's built-in `dependabot[bot]`) authors dependency-update PRs and Dependency Dashboard issues. Neither bot approves its own PRs—GitHub enforces separation by requiring an independent human/app reviewer or repo rule bypass.
   - **Sources:**
     - Renovate Documentation, *GitHub Platform / Self-Hosted App Permissions* (`https://docs.renovatebot.com/modules/platform/github/`, retrieved 2026-01-01; page date not surfaced in search summary).
     - GitHub Docs, *About Dependabot* & *Automating Dependabot with GitHub Actions* (`https://docs.github.com/en/code-security/dependabot`, retrieved 2026-01-01).

---

## 2. Comparison with synlynk's Per-Role App Model

### How synlynk Currently Provisions & Mints Role Apps

1. **Token Minting (`synlynk/github_app_auth.py`):**
   - `_build_jwt_signing_input()` and `_sign_jwt()` sign an RS256 JWT (`exp = now + 540`, `iss = app_id`) by shelling out to `openssl dgst -sha256 -sign`.
   - `_mint_installation_token(app_id, installation_id, private_key_path)` calls `POST https://api.github.com/app/installations/{installation_id}/access_tokens` with **no request body** (`data` is omitted). Consequently, every minted token receives **100% of the App's installation permissions** across **100% of the repositories attached to that installation**.
   - `refresh_installation_token()` (daemon-only) caches `{token, expires_at}` to `<apps_dir>/<role>.token.json` (`0o600`) and appends the token to `.synlynk/token_redaction_cache.json`. Dispatched jobs read the cached token via `read_cached_installation_token()` (`synlynk/dispatch.py:_resolve_dispatch_gh_token`) and run `gh` in an isolated `GH_CONFIG_DIR` (`synlynk/gh_role.py`, `synlynk/gh_shim.py`).
   - If a role lacks a provisioned App JSON, `_resolve_dispatch_gh_token()` silently falls back to `synlynk-bot` (`synlynk/dispatch.py:1287`).

2. **Role Setup on the Roles Page & CLI (`synlynk/viz/roles.py`, `synlynk/viz/onboarding.py`, `synlynk/viz/server.py`, `synlynk/team.py`):**
   - **Agent Studio (`/roles.html`, `synlynk/viz/roles.py`):** Lists active roles from the agent store (excluding `synlynk-bot`), provides charter editing and role-ops panels, and offers an FTUE "Add a role" wizard whose step 4 instructs the user to run `synlynk identity init --role <role>` in a terminal. Its `<select name="role">` lists 10 roles (`dev`, `qa`, `secops`, `tpm`, `pm`, `architect`, `maintainer`, `infra-devops`, `designer`, `marketing`).
   - **Role Provisioning Wizard (`/onboarding/roles` -> redirects to `roles.html#provision` in `synlynk/viz/server.py:229`, HTML generator in `synlynk/viz/onboarding.py:generate_roles_onboarding_html`):** Generates 1-click GitHub App Manifest `<form method="POST">` buttons using `get_role_manifest_payload()`. Its hardcoded `roles_info` list contains only **8 roles** (`pm`, `tpm`, `qa`, `dev`, `architect`, `marketing`, `infra`, `maintainer`)—omitting `designer`, `secops`, `infra-devops`, and `synlynk-bot`.
   - **CLI Provisioning (`synlynk/team.py:_build_app_manifest_url` & `cmd_identity_init_role`):** Uses a *different* manifest generator from `viz/onboarding.py`, creating Apps named `synlynk-<project>-<role>` (vs. `syn-<owner>-<slug>-<role>` in `viz/onboarding.py`) and applying different `default_permissions`.

> **Manifest drift detected:** Today, the permissions an App holds depend on whether it was created via `synlynk identity init --role` (`synlynk/team.py`) or the Vizor onboarding wizard (`synlynk/viz/onboarding.py`). Note also that workspace `.synlynk/github_apps/` stores runtime credentials/identifiers and was not read directly (no keys, tokens, secrets, or IDs are inspected or printed here).

### Per-Role Permissions Held Today vs. Actual Role Needs

| Role | Permissions Today (`team.py` CLI Manifest) | Permissions Today (`viz/onboarding.py` Roles Wizard) | What the Role Actually Needs (Codebase & Charter Evidence) | Over-Broad / Gap Flags |
| :--- | :--- | :--- | :--- | :--- |
| **`architect`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Charter (`synlynk/charters.py`, `.synlynk/charters/architect.json`): drafts specs/plans, files `[Spec Review]` issues (`gh issue create`), reviews architecture PRs (`review` task type in `.synlynk/policy.json`). Needs `metadata: read`, `issues: write`, `pull_requests: write`; needs `contents: write` *only* if architect commits specs/plans directly via role token rather than local git/dev PR. | **Over-broad** if architect only reviews (`contents: write` unnecessary for read-only review); **note:** in `.synlynk/policy.json` `role_task_type_compat`, `architect` only maps to `review`. |
| **`dev`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Same + **`checks: write`, `statuses: write`** | Charter & `policy.json`: pushes feature branches (`push_gate`), opens PRs (`gh pr create`), runs local tests. Needs `metadata: read`, `contents: write`, `pull_requests: write`, `issues: read` (or `write` to comment/close linked issues). | **Over-broad in Vizor wizard:** `checks: write` and `statuses: write` let an implementation worker forge or overwrite CI check runs/commit statuses on its own PR. |
| **`designer`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | *Missing from `roles_info` wizard* | Charter (`synlynk/charters.py`, `.synlynk/charters/designer.json`): implements CSS/UI/templates, pushes branch, creates PR (`gh pr create`). Needs `metadata: read`, `contents: write`, `pull_requests: write`, `issues: read` (or `write` for comments). | **Over-broad:** `issues: write` unnecessary beyond commenting; **gap:** absent from `viz/onboarding.py` wizard. |
| **`infra-devops`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | *Missing from `roles_info`; string check looks for `"infra"`, not `"infra-devops"`* | Charter (`synlynk/agent_cli.py`): runtime/pipeline health monitoring and deploy execution. Needs `metadata: read`, `actions: read/write` (trigger/inspect workflows), `deployments: write`, `checks: read`, `contents: read` (or `write` for IaC PRs), `pull_requests: write`. | **Over-broad & under-scoped:** `issues: write` unused; **gap:** lacks `deployments: write` and `actions: read/write` in both manifest generators; `"infra"` vs `"infra-devops"` naming mismatch (`onboarding.py:21`, `charter_schema.py:17`). |
| **`maintainer`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Charter (`synlynk/charters.py`, `synlynk/maintainer.py`): local git/worktree hygiene (remote branch deletion explicitly owner-gated), sentinel triage (`[Maintainer Triage]` issues), checking PR `MERGED` status. Needs `metadata: read`, `issues: write`, `pull_requests: read`, `contents: read` (or `write` only if opening cleanup PRs). | **Over-broad:** `contents: write` and `pull_requests: write` are unnecessary for local-only cleanup + issue triage; charter explicitly forbids autonomous remote branch deletion. |
| **`marketing`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Charter (`synlynk/agent_cli.py`, `synlynk/charters.py`): authors release blogs, `README.md`, website/docs bundles via PRs. Needs `metadata: read`, `contents: write`, `pull_requests: write`, `issues: read`. | **Over-broad:** `issues: write` is unused in marketing's workflow. |
| **`pm`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Charter & `release_sop.py`: sweeps goals, files/polls brainstorm agenda issues (`gh issue create`, `gh issue view`), creates release git tags/refs (`release_sop.py:215-228` uses `pm` role on `git/tags` and `git/refs`). Needs `metadata: read`, `issues: write`, `pull_requests: read`, plus `contents: write` *only* for release tag creation (otherwise `contents: read`). | **Over-broad:** `pull_requests: write` is never needed by `pm` (`pm` does not author code or approve/merge PRs); `contents: write` is over-broad outside release tagging. |
| **`qa`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write`, **`administration: write`**, **`actions: write`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write`, **`checks: write`**, **`statuses: write`** | Charter, `policy.json`, `release_sop.py`, `release_approval_github.py`: checks out PRs read-only, runs `synlynk pr check`, posts `gh pr review --approve`, executes `gh pr merge --squash` (`merge_authority.can_merge`), creates GitHub releases (`release_sop.py:422`), reads CI check runs (`release_approval_request.py`). Needs `metadata: read`, `pull_requests: write`, `contents: write` (required by GitHub to merge PRs / create releases), `checks: read`, `statuses: read`, `actions: read`. | **Severely over-broad in `team.py`:** `administration: write` grants full repo-admin control (changing/disabling branch protection, modifying settings, adding/removing collaborators, deleting/transferring repos)—even though W1 §8 notes `qa` is meant "to merge without `--admin`". `actions: write` (ability to modify/trigger/cancel workflows) is also over-broad unless `qa` explicitly reruns failed CI jobs. In `onboarding.py`, `qa` lacks merge-only clarity while holding `checks: write`/`statuses: write` that are unused if CI posts checks. |
| **`secops`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | *Missing from `roles_info` wizard* | Charter (`synlynk/agent_cli.py`): cross-cutting security review gate / veto on PRs touching credentials, DLP, connectors. Needs `metadata: read`, `contents: read`, `pull_requests: write` (for `REQUEST_CHANGES`/`COMMENT` reviews), `issues: write` (for security findings), `code_scanning_alerts: read` / `dependabot_alerts: read` / `secret_scanning_alerts: read`. | **Over-broad & under-scoped:** `contents: write` violates read-only reviewer posture (a security auditor should not push code); **gap:** lacks read access to security alert endpoints and is absent from `viz/onboarding.py`. |
| **`tpm`** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | Charter & `synlynk/tpm_sweep.py`: reads open issues/comments (`tpm_sweep.py:443,460,873`), decomposes plans, dispatches jobs, posts release proposals. Boundaries explicitly forbid implementing code or approving/merging PRs. Needs `metadata: read`, `issues: write`, `pull_requests: read`, `contents: read`. | **Severely over-broad:** `contents: write` and `pull_requests: write` directly contradict TPM's charter boundaries (*"Never implement application logic... Never self-approve or merge pull requests"*). |
| **`bot` (`synlynk-bot`)** | `metadata: read`, `contents: write`, `issues: write`, `pull_requests: write` | *Missing from `roles_info` wizard* | Charter (`synlynk/agent_cli.py`), `approval_gate.py:26`, `launch_dag.py:62`: files `[APPROVAL]` issues, runs DAG/housekeeping commands, acts as fallback when a dispatched role has no App. Needs `metadata: read`, `issues: write`, `contents: read`, `pull_requests: read` (or narrow write only if explicitly needed). | **Over-broad:** Because `_resolve_dispatch_gh_token` falls back to `synlynk-bot` for any unprovisioned role, giving `synlynk-bot` `contents: write` and `pull_requests: write` turns the catch-all fallback into a silent write/merge bypass risk. |

*(Note: `synlynk/charter_schema.py:16-17` also defines `wingman`, which receives the same generic `team.py` manifest if initialized.)*

---

## 3. Evaluation: Is One App per Role the Right Approach?

### 1. Distinct Identities & GitHub's Non-Self-Approval Rule
- **Why per-role Apps were built:** GitHub prohibits a PR author from submitting an `APPROVE` review on their own pull request (`gh:#423`). When all agents shared the owner's personal token or a single bot, `gh pr review --approve` failed with *"Review can not approve your own pull request"*, leaving `reviewDecision` empty and forcing fallback to `COMMENT` checklists.
- **Assessment:** Separate Apps for **authoring** vs. **reviewing** solve GitHub's rule cleanly. However, creating **11 separate Apps** goes far beyond what GitHub's rule requires: `pm`, `tpm`, `maintainer`, `designer`, `marketing`, and `synlynk-bot` do not need distinct GitHub identities from `dev` to prevent self-approval—only the reviewing/vetoing gatekeeper(s) (`qa`, and optionally `secops`) must differ in identity from PR authors.

### 2. Blast Radius of a Private Key
- **Theoretical benefit:** Compromising `qa.pem` does not compromise `dev.pem`, and vice versa.
- **Reality today:**
  1. All role PEMs for a product live in the same local directory (`~/.synlynk/workspaces/<product>/github_apps/*.pem` with `0o600`), so local machine or daemon compromise exposes **all 11 PEMs simultaneously**.
  2. Because `team.py` gives **all 11 roles** `contents: write` + `pull_requests: write` (and gives `qa` `administration: write` + `actions: write`), and `_mint_installation_token()` never narrows scopes at runtime, compromising **any single role PEM or 1-hour token** (even `tpm`, `pm`, `maintainer`, or `synlynk-bot`) grants full code-push and PR-write capability across every repo in the installation.
  3. Compromising `qa.pem` currently yields `administration: write`, allowing an attacker to disable branch protection altogether.

### 3. Audit Attribution
- **What per-role Apps give:** GitHub's UI and Events API show `<project>-<role>[bot]` on PRs, comments, and reviews.
- **What they miss:**
  1. **Harness/model attribution** already lives outside GitHub App identity—in git `Co-Authored-By` trailers and `state.db` (`capability_ratings` / `jobs`), as explicitly noted in `2026-07-23-agent-github-identity-design.md`.
  2. **Human dispatcher attribution** in team mode (`W4`): if two humans dispatch `dev`, GitHub shows the same `dev[bot]` actor unless metadata is stamped into PR/comment bodies.
  3. **Structured provenance** in PR/comment headers/footers (e.g., `role`, `job_id`, `story_id`, `harness`) already provides richer auditability than an App slug alone.

### 4. Onboarding Burden & Account App Ceilings
- **Per-workspace click cost:** Provisioning 11 roles via GitHub's Manifest + Install flow requires **2 browser clicks per role = 22 manual interactions per workspace** (plus callback confirmation). For a multi-workspace developer or agency running 5 products, that is **55 GitHub Apps and 110 browser interactions**.
- **Hard GitHub account ceiling:** GitHub caps each user or organization account at **100 registered GitHub Apps** (`docs.github.com/en/apps/creating-github-apps/about-creating-github-apps`). At 11 Apps per product (and even more once specialist types like `frontend-qa` or `connector` types from W0/W8 are added), an account hits GitHub's hard 100-App limit at **~9 workspaces**—breaking product scalability entirely.

### 5. Permission-Change Approval Friction for Org Owners
- Whenever a GitHub App's manifest adds or escalates a permission, GitHub **pauses the new permission** until the organization/account owner explicitly reviews and accepts the permission update in GitHub Settings (`docs.github.com/en/apps/maintaining-github-apps/modifying-a-github-apps-permissions`). Until approved, existing installations retain old permissions.
- With 11 Apps per product across N products, shipping a single synlynk capability upgrade (e.g., granting `checks: read` or `deployments: write`) triggers **11 × N separate GitHub approval prompts** for org owners—causing partial-upgrade drift (which already occurred between `team.py` and `viz/onboarding.py`).

### 6. Solo Users Without an Organization
- As documented in `docs/decisions/2026-11-05-github-org-vs-personal-account.md`, solo users install Apps on their **personal GitHub account**:
  - Every App is scoped to explicit repositories and lives in the personal account's 100-App quota.
  - App slugs are **globally unique across all of GitHub** and capped at **34 characters** (`team.py:_truncate_app_name`, `onboarding.py`), leading to truncation/422 name-collision retries (`team.py:1256-1285`).
  - Moving a solo repo to a GitHub organization later forces **re-provisioning/re-installing all 11 Apps**—friction explicitly cited as a reason synlynk deferred org migration.

---

## 4. Single-App Angle & Architecture Options

### Technical Verification against GitHub's Platform

1. **Installation Access Token (IAT) Down-Scoping (`permissions` & `repositories`):**
   - **Verified supported:** `POST /app/installations/{installation_id}/access_tokens` accepts optional JSON body parameters (`docs.github.com/en/rest/apps/apps#create-an-installation-access-token-for-an-app`, API version `2022-11-28`, retrieved 2026-01-01):
     - `repositories` (array of up to **500** repo names) or `repository_ids` (array of repo IDs) to restrict the token to a strict subset of the installation's authorized repositories.
     - `permissions` (object, e.g., `{"issues": "write", "contents": "read"}`) to restrict the token to a strict subset of the permissions granted to the App. GitHub rejects requests exceeding the App's granted permissions.
   - **Current gap in synlynk:** `synlynk/github_app_auth.py:249-269` (`_mint_installation_token`) sends **no JSON body**, so every role receives full installation-wide permissions and all repositories.

2. **Can Identity Differ Per Installation Access Token?**
   - **Verified NO:** Every IAT (`ghs_...`) generated for a GitHub App authenticates as that App's **single bot identity** (`<app_slug>[bot]`, noreply commit identity `<bot_user_id>+<slug>[bot]@users.noreply.github.com`). Passing `permissions` or `repositories` narrows *authorization* only; it cannot alter actor identity.

3. **User-to-Server Tokens (`ghu_...`):**
   - A GitHub App can obtain a **user access token** via the OAuth web application flow or device flow (`docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app`).
   - **Why unsuitable for agent roles:** A user-to-server token acts as the **authorizing human GitHub user**, inheriting the intersection of the App's permissions and that human user's permissions. It reproduces the exact `#423` personal-identity collision (human cannot approve their own PR, and bot/role actions blur with human actions). Using separate human "machine user" accounts per role requires paid seats/email accounts and was explicitly rejected in `2026-07-23-agent-github-identity-design.md`.

4. **Any GitHub Feature for Multiple Identities in One App?**
   - **Verified NONE:** GitHub Apps have a strict **1 App : 1 `app_id` : 1 `[bot]` actor** model (`docs.github.com/en/apps/creating-github-apps/about-creating-github-apps`). Neither GitHub REST/GraphQL APIs, token parameters, nor Marketplace/Actions extensions provide multi-persona sub-bots inside a single App registration.

5. **GitHub Marketplace & Listing Implications:**
   - GitHub Marketplace listing (`docs.github.com/en/apps/github-marketplace/requirements-for-listing-an-app`, retrieved 2026-01-01) requires:
     - **≥ 100 installations** for GitHub Apps;
     - **Organization ownership + publisher verification** (and financial onboarding) for paid plans (GitHub App managers cannot submit—only org owners);
     - **Marketplace webhook handling** for purchase, upgrade, downgrade, cancellation, and free-trial events;
     - Public availability (not private/invite-only), privacy policy URL, support URL/email, and branding assets.
   - **Implication:** synlynk's current model—private per-user/per-role Apps generated via the Manifest flow (`public: False`, `synlynk-<project>-<role>`)—**cannot be listed on GitHub Marketplace at all**. Marketplace distribution requires **1 (or at most 2) centrally owned, public GitHub App(s)** installed by customers onto their accounts/orgs (with synlynk's control plane/daemon minting down-scoped IATs or acting as a broker), rather than customers creating 11 private Apps per workspace.

---

### Evaluation of Options A, B, C, and D

| Dimension | **Option A: Keep Per-Role Apps (As-Is)** | **Option B: One App + Down-Scoped Tokens** | **Option C: Hybrid (Worker App + Reviewer App[s]) + Down-Scoping** | **Option D: Per-Role Apps + Narrowing at Every Token Mint** |
| :--- | :--- | :--- | :--- | :--- |
| **GitHub self-approval rule (`#423`)** | **Pass** (11 distinct `[bot]` actors) | **Fail** (`APPROVE` blocked on own PRs; forced to `COMMENT` or human approval) | **Pass** (`worker[bot]` authors PRs; `qa[bot]` / reviewer approves & merges) | **Pass** (11 distinct `[bot]` actors) |
| **Runtime least privilege** | **Fail** (all tokens carry full manifest permissions + all repos) | **Strong** (token narrowed per role + single target repo at mint time) | **Strong** (App split separates write vs merge/admin ceiling + token narrowed per role + target repo) | **Strong** (token narrowed per role + target repo, though `team.py` manifest still over-broad until fixed) |
| **Key blast radius** | **Medium-High** (isolated per role PEM on disk, but all 11 sit together & hold broad write) | **Medium** (1 PEM, though leaked `ghs_` token is narrowed; PEM compromise exposes all scopes) | **Low-Medium** (author PEM cannot approve/merge; reviewer PEM cannot push feature code if narrowed; leaked `ghs_` is role-scoped) | **Low-Medium** (11 PEMs, each narrowed at mint; still all stored locally in W1-A) |
| **Audit attribution on GitHub** | **Native per-role `[bot]`** (11 actors) | **Single `[bot]`** (role only in PR/comment metadata + git trailers) | **2–3 clear `[bot]` actors** (Builder vs QA/Reviewer + role metadata in trailers/footers) | **Native per-role `[bot]`** (11 actors) |
| **Onboarding burden** | **Severe** (11 Apps × 2 clicks = 22 actions/workspace) | **Minimal** (1 App total; 1 install click/org) | **Low** (2 Apps = 4 clicks/workspace locally, or 2 installs centrally) | **Severe** (11 Apps × 2 clicks = 22 actions/workspace) |
| **100-App account limit** | **Hits ceiling at ~9 workspaces** | **Never hits ceiling** (1 App total if hosted, 1/workspace if BYO-App) | **~50 workspaces** if BYO-App; **never** if centrally hosted | **Hits ceiling at ~9 workspaces** |
| **Org-owner permission-update friction** | **11× friction** per permission change | **1× friction** | **2× friction** (mostly Worker App; Reviewer App rarely changes) | **11× friction** per permission change |
| **GitHub Marketplace compatibility** | **Incompatible** | **Fully compatible** (1 public Marketplace App) | **Compatible** (1 primary Marketplace Worker App + optional companion QA/Reviewer App—compare Sentry's primary + companion App) | **Incompatible** |

---

### Recommendation & Rough Sizing

**Recommendation: Adopt Option C (2-App Hybrid + Per-Mint Down-Scoping) as the target architecture, sequenced behind Option D's manifest & minting fixes as immediate Phase 1.**

#### Why Option C Wins
1. **Option B fails GitHub's core governance invariant:** Autonomous PR review with real `APPROVE` reviews and branch-protection enforcement is a non-negotiable synlynk requirement (`policy.json: merge_authority.require_non_authoring_review`). With one App, GitHub blocks self-approval on every autonomous PR.
2. **Option A and Option D fail scaling, UX, and Marketplace distribution:** Maintaining 11 private Manifest Apps per product burns GitHub's 100-App limit in ~9 workspaces, multiplies org-owner approval prompts by 11, leaves solo users facing 22-click onboarding and personal-to-org migration pain, and blocks GitHub Marketplace listing.
3. **Option C gives 100% of the security and governance benefits at ~18% of the App footprint:**
   - **App 1 — `synlynk-worker` (or `synlynk-dev`):** Used by `dev`, `designer`, `marketing`, `pm`, `tpm`, `architect`, `maintainer`, `infra-devops`, and `synlynk-bot`. Installed with the superset of authoring/triage/ops permissions needed by workers, **but every minted token is narrowed at `_mint_installation_token()` time** to the invoking role's minimal `permissions` and the job's target `repositories`. For example, a `tpm` token mints with `{"issues": "write", "pull_requests": "read", "metadata": "read"}` (zero `contents: write`); a `dev` token mints with `{"contents": "write", "pull_requests": "write", "metadata": "read"}` scoped to `[current_repo]`.
   - **App 2 — `synlynk-qa` (Reviewer / Gatekeeper):** Used by `qa` (and `secops` with read-only + `pull_requests: write` down-scoped tokens, or add a dedicated 3rd `synlynk-secops` App only if enterprise customers require a separate GitHub actor for security veto sign-offs). Never holds `administration: write` unless explicitly opted in; never used to author feature PRs. Because its `[bot]` identity is distinct from `synlynk-worker[bot]`, GitHub enforces two-party separation between author and approver/merger natively.
   - **Role & harness attribution:** Preserve `<role>` in git commit trailers/metadata and structured PR/comment headers/footers alongside `Co-Authored-By` harness/model trailers, while `state.db` remains authoritative for role/harness scoring.
   - **Path to Hosted / Marketplace (W4/W9):** When synlynk moves from self-created Manifest Apps (W1-A) to hosted/Marketplace distribution (W4/W9), hosting **2 canonical public Apps** (`Synlynk` + `Synlynk Reviewer`) avoids the 100-App limit entirely and fits GitHub Marketplace listing rules (with `Synlynk` as the primary billed Marketplace App).

#### Phased Implementation & Rough Size

- **Phase 1 — Immediate Hardening (Option D subset, ~S: 1–2 days, low risk, backwards-compatible):**
  1. **Add `permissions` and `repositories` narrowing to `synlynk/github_app_auth.py`:** Extend `_mint_installation_token()` and `refresh_installation_token()` to accept `permissions: Optional[dict]` and `repositories: Optional[list[str]]`, encode them in the POST JSON body, and cache tokens keyed by `(role, repo_slug)` (or scope hash) so multi-repo workspaces don't leak broad tokens across repos.
  2. **Define a single source of truth for per-role GitHub permissions** (e.g., `ROLE_GITHUB_PERMISSIONS` in one shared module used by both `synlynk/team.py:_build_app_manifest_url` and `synlynk/viz/onboarding.py:get_role_manifest_payload`), removing `administration: write` and `actions: write` from `qa` by default, removing `checks: write`/`statuses: write` from `dev`, restricting `tpm`/`maintainer`/`secops`/`synlynk-bot` away from `contents: write`, and aligning the role list across `charter_schema.py`, `viz/roles.py`, and `viz/onboarding.py` (`infra-devops`, `designer`, `secops`).
  3. **Files touched:** `synlynk/github_app_auth.py`, `synlynk/team.py`, `synlynk/viz/onboarding.py`, `synlynk/daemon.py`, `synlynk/dispatch.py`, plus unit tests in `tests/test_daemon_token_refresh.py` and `tests/test_dispatch.py`.

- **Phase 2 — 2-App Hybrid Migration (Option C, ~M: 1–2 weeks, medium scope):**
  1. **Role-to-App mapping table** in `synlynk/product_store.py` / `synlynk/dispatch.py` mapping authoring/triage roles → `worker` App and review/merge roles → `qa` App (with backward-compatible fallback: if legacy per-role `<role>.json` exists, use it; new installs only provision 2 Apps).
  2. **Onboarding & CLI updates:** Update `synlynk identity init` (`synlynk/team.py`), `synlynk/viz/onboarding.py`, and `synlynk/doctor.py` / `synlynk/readiness.py` to check and provision the 2-App pair by default (reducing FTUE setup from 11×2 clicks to 2×2 clicks).
  3. **Verification & audit updates:** Update `synlynk/gh_verify.py`, `synlynk/maintainer.py`, and `synlynk/release_approval_github.py` where checks inspect bot login patterns, and embed `[synlynk-role: <role>]` metadata on PRs/comments so role attribution remains lossless when multiple authoring roles share the `worker` App.
  4. **Rough total effort:** ~8–12 files modified across auth, dispatch, onboarding, doctor, and tests; zero database schema migration required if role attribution in `state.db` (`stories.role`, `jobs`) stays unchanged.
