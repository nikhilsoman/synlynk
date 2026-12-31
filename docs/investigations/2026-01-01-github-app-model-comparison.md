# GitHub App Model Comparison & Role-Identity Architecture Review

Original investigation dated 2026-01-01. QA revision dated 2027-01-01.
Scope follows the owner addition on #6424. The recommendation is for owner
decision and does not authorize implementation.

## 1. Developer-tool integrations

External documentation below was accessed on 2027-01-01 unless a publication
date is given separately. The examples show how vendors organize integrations
around product features. They do not establish an industry-wide App count or
verify any customer's installation. Complete permission inventories, webhook
subscriptions, and formal GitHub approval behavior are unverified wherever the
evidence below does not specify them.

| Integration | Documented scope and behavior | Evidence |
| --- | --- | --- |
| GitHub for Atlassian | Jira's Cloud integration links development activity to work items. Atlassian documents issues and pull requests read/write for Smart Commits and URL unfurling, Contents write for branch creation, and deployment protection rule webhook handling for deployment decisions. Contents write is optional for customer-owned Enterprise integrations. Deployment approval is distinct from PR approval. | [Cloud setup](https://support.atlassian.com/jira-cloud-administration/docs/integrate-with-github), [permission and webhook reference](https://support.atlassian.com/jira-cloud-administration/docs/permissions-required-for-github-for-jira/) |
| Linear | The GitHub integration links issues, branches, commits and PRs and updates issue states. Linear documents review actions performed as the authenticated GitHub user. | [GitHub integration](https://linear.app/docs/github-integration), [Reviews](https://linear.app/docs/reviews) |
| Vercel | The GitHub integration supports deployments. Vercel Agent's documented code review feature posts inline findings and suggestions for human review. Those comments are evidence of code review activity. Whether the integration submits formal GitHub `APPROVE` events is unverified. | [Vercel for GitHub](https://vercel.com/docs/git/vercel-for-github), [code review announcement, published 2025-09-18](https://vercel.com/changelog/ai-code-reviews-by-vercel-agent-now-in-beta) |
| Sentry | Its GitHub integration supports commit tracking and contextual PR comments. The permission reference lists Contents read/write for operations including branch and PR creation and Code Scanning Alerts read for reviewing attached findings. | [GitHub integration and permission table](https://docs.sentry.io/integrations/source-code-mgmt/github/) |
| CircleCI | Its GitHub App supports CI triggers on repository events, with a documented path for customers using legacy OAuth organizations. Configurable pipeline triggers are evidence of supported events. Exact App webhook subscriptions are unverified. | [GitHub App in an OAuth organization](https://circleci.com/docs/using-the-circleci-github-app-in-an-oauth-organization/), [trigger options](https://circleci.com/docs/github-trigger-event-options/) |
| Mend Renovate | Renovate opens dependency PRs. Its self-hosted GitHub platform guide documents permissions such as Contents and Pull requests write for the App setup. The managed service's exact grants and subscriptions are unverified. | [GitHub platform and self-hosted App setup](https://docs.renovatebot.com/modules/platform/github/) |
| Dependabot | GitHub's first-party dependency tooling opens update PRs. The product documentation describes automation around those PRs. The underlying App permissions and event subscriptions are unverified. | [Dependabot documentation](https://docs.github.com/en/code-security/dependabot) |

The [legacy GitHub for Jira repository](https://github.com/atlassian/github-for-jira)
was marked deprecated when accessed on 2027-01-01. The date of the deprecation
is unverified. Use the current Atlassian permission reference for the Cloud
integration. Any inventory inferred from the legacy repository is historical.

## 2. Synlynk manifest defaults and live grants

At the reviewed head, the CLI generator in `synlynk/team.py` and the Vizor
generator in `synlynk/viz/onboarding.py` both default to Metadata read and
Contents, Issues and Pull requests write. The differences below are between
generated manifests.

| Generator | Additional defaults | Role coverage |
| --- | --- | --- |
| CLI | Administration and Actions write for roles in the effective `merge_authority.can_merge` list, with QA as the fallback if the list is absent. | Applies common defaults to CLI-provisioned roles. |
| Vizor onboarding | Checks and Commit statuses write for `qa`, `dev` and `infra`. No Administration or Actions defaults. | The wizard lists `infra` while the role schema uses `infra-devops`. The same conditional does not match `infra-devops`. Designer, SecOps and the fallback bot are absent from the wizard list. |

These defaults describe what the generators request at registration. Live grants,
repository selection, later permission changes and any installation approval
history remain unverified. The code comparison explains the different generated
payloads and supplies no evidence of permission-update drift in installations.

`_mint_installation_token()` in `synlynk/github_app_auth.py` sends no
request body, so it requests no per-job permission or repository narrowing.
GitHub documents that with these parameters omitted an installation token
inherits the permissions and repository access available to that installation.
[Installation authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation)

The role of QA for routine PRs and Architect for feature or architecture
reviews comes from the repository's review instructions and the owner's draft on
#6424. The CLI uses `synlynk.policy.load_policy()` to resolve merge roles.
Effective workspace policy and live GitHub branch rules were not verified.
Role needs below are proposed permission targets based on the described work,
subject to checking individual API calls and workflow entry points.

| Role or work | Permission implications |
| --- | --- |
| Dev and other authoring roles | Scope Contents write to jobs that push and Pull requests write to jobs that open or update PRs. Checks and statuses write need a concrete publishing workflow. |
| QA | Review requires Pull requests write. Merge requires Contents write. Check and workflow inspection generally calls for read access. Administration and Actions write need separate justification. |
| Architect | Independent architecture reviews need Pull requests write and a distinct actor from the author. If Architect produces specs in this model, submit them through the Worker identity. |
| SecOps | Security review needs repository read access and Pull requests write for formal review actions. Evaluate alert-reading scopes against the actual audit endpoints. |
| PM, TPM, marketing, designer, maintainer, infrastructure and fallback automation | Separate issue triage, PR authoring and operational tasks. Grant write access to the endpoints each job uses. Avoid broad authoring permissions on a shared fallback token. |

The [merge pull request API](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request)
documents Contents write. That scope also enables repository writes within the
installation's reach and applicable branch protections.

## 3. Identity, registration and distribution constraints

- **App identity.** Installation tokens identify the App's bot account.
  The token endpoint can restrict permissions and repositories. It provides
  no parameter for a role-specific actor. A user access token acts on behalf of
  the authorizing user and is bounded by both the user's and the App's access.
  A separate persona inside one App registration is unverified. The design
  assumes one GitHub actor for all installation tokens from a registration.
  [App and OAuth identity comparison](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps),
  [token endpoint](https://docs.github.com/en/rest/apps/apps#create-an-installation-access-token-for-an-app),
  [user authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-with-a-github-app-on-behalf-of-a-user)
- **Independent approval.** A shared actor cannot approve a PR it authored,
  as recorded in the project's #423 review workflow. A comment checklist is
  distinct from a formal approval. Separate actors make non-author review
  possible. Branch rules and the applicable review gates still determine
  whether the approval counts.
  [GitHub review guidance](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews)
- **Solo users and quotas.** GitHub supports registration under a personal or
  organization account. The limit is 100 registrations per account, and GitHub
  documents no account installation-count limit. Registration names have a
  34-character limit and a GitHub-wide uniqueness rule, with the documented
  exception for the owner's account name. These are registration-name rules.
  Installation repository selection is separate. The operational steps for
  moving existing Synlynk installations from a personal account to an
  organization are unverified.
  [Registering a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app),
  [installing an App](https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party)
- **Permission updates.** Existing installations keep their old permissions
  until the installing account approves newly requested access. Approval work
  depends on which registrations change and where they are installed.
  [Choosing permissions for a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app)
- **Marketplace.** Customer-owned private registrations are a bring-your-own
  deployment model. A public, centrally owned listing is a separate
  distribution decision. GitHub documents eligibility and listing requirements,
  including a minimum of 100 installations for GitHub Apps offering paid
  plans, publisher verification and purchase-event handling. Eligibility
  would need to be checked for each proposed listing.
  [Marketplace listing requirements](https://docs.github.com/en/apps/github-marketplace/creating-apps-for-github-marketplace/requirements-for-listing-an-app)

## 4. Options and recommendation

Account-capacity examples assume an otherwise empty owner account and a fresh
set of registrations per workspace. A shared centrally hosted App consumes a
registration on the publisher's account. Customer installations do not consume
customer registration slots.

| Option | Identity and reviews | Token and key exposure | Fresh registrations per workspace |
| --- | --- | --- | --- |
| A. Per-role Apps as provisioned today | Preserves per-role attribution and distinct review actors when provisioned. | Full installation scope per token. Each key has its own App's installation reach, which can still be broad. | About 11, allowing 9 complete workspaces. |
| B. One App with scoped tokens | All installation-token activity shares an actor. Autonomous non-author approval on that actor's PRs needs a separate reviewer. | A scoped token limits individual job exposure. The shared key has the union of role permissions across the App's installations. | 1, allowing up to 100 workspaces. |
| C. Worker plus independent reviewer Apps with scoped tokens | Worker authors PRs. QA and Architect have separate review actors, preserving independence from Worker and from each other. | Scoped job tokens and separate grant ceilings for Worker, QA and Architect. Worker key exposure spans the shared worker roles. QA's merge scope also permits repository writes subject to applicable protections. | 3 in the baseline, allowing 33 workspaces. A separate SecOps App also fits when its sign-off requires a distinct actor, allowing 25 workspaces. |
| D. Per-role Apps with scoped tokens | Preserves per-role attribution and distinct review actors. | Scoped tokens limit job exposure. Tightening installation grants separately reduces each App key's ceiling. | About 11, allowing 9 complete workspaces. |

Recommend **Option C**, with Option D's permission and minting work first.
Keep QA as the routine independent reviewer and merge actor. Keep Architect
on a separate App for feature and architecture reviews. Route authorship
through Worker and reserve reviewer identities for review and authorized merge
operations. SecOps can share reviewer infrastructure only where policy permits
a shared actor. Require a distinct SecOps App when its sign-off must be
independent of QA or Architect. Record roles and job provenance alongside the
shared Worker's GitHub activity since the actor alone cannot distinguish them.

Per-job narrowing limits what a stolen token can access. A compromised App
private key can mint tokens up to the granted permission and repository ceiling
of each installation of that App. A shared Worker key therefore concentrates
worker privileges compared with isolated per-role keys. QA retains Contents
write where merge needs it. The review split preserves independent approval
without preserving all of the per-role key isolation.

**Phase 1.** Reconcile the manifest generators and audit the effective grants
and repository selection. Define scopes by job and repository, and include that
scope in the token cache key. Remove broad defaults only after checking workflow
needs and updating existing registrations and installations as needed.

**Phase 2.** Introduce Worker, QA and Architect mappings and update provisioning
and readiness checks. Keep existing role registrations usable during migration.
Before switching defaults, verify Worker authorship and independent QA and
Architect approvals in a test repository with representative branch rules.
Confirm that any required SecOps sign-off has its own actor, and that review
routing and release checks use the intended identity. Evaluate public
distribution separately.
