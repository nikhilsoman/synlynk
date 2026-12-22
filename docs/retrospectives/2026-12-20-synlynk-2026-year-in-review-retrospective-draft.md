# Draft Milestone Retrospective: Synlynk in 2026 (`v0.1.0` → `v0.41.2`)

- **Status:** Draft — pending owner review and editing before publication
- **Date:** 2026-12-20
- **Coverage Window:** 2026-05-16 (earliest git commit `178a83ae` / `v0.1.0` commit `4cc3bba0`; `CHANGELOG.md` line 1921 records `2026-05-14`) → 2026-12-19 (`v0.41.2`, `origin/main` @ `3bda8e8b`)
- **Type:** Milestone / Year-in-Review Retrospective (per the Milestone Retrospective Blog convention; replaces retired per-PR stubs)
- **Evidence Baselines:**
  - **Tracked repository counts:** `3bda8e8b` (2026-12-19 22:57 +0530), measured via `git ls-tree`
  - **Code-Graph (`.synlynk/graphify-out/graph.json`):** `e923aca0` (`19,303` AST nodes, `45,421` links, `1,179` files, `394` in `synlynk/`, `730` communities)
  - **Doc-Graph (`.synlynk/docgraph.json`):** `308317bd` (built 2026-12-14 22:51 +0530; `1,787` nodes, `23,698` edges, `552` broken links, `343` orphaned specs)
  - **Canonical Ledger (`.synlynk/state.db`):** `90` tables
  - **Primary Sources:** [`CHANGELOG.md`](../../CHANGELOG.md), `git log` / tags, [`docs/strategy/2026-07-12-fable-deep-review-and-strategic-roadmap.md`](../strategy/2026-07-12-fable-deep-review-and-strategic-roadmap.md), [`docs/strategy/2026-10-17-dev-preview-roadmap-and-competitive-synthesis.md`](../strategy/2026-10-17-dev-preview-roadmap-and-competitive-synthesis.md), [`docs/strategy/2026-12-12-autonomy-progress-and-roadmap-reconciliation.md`](../strategy/2026-12-12-autonomy-progress-and-roadmap-reconciliation.md), [`docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md`](../strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md), and [`docs/strategy/2026-12-19-release-sequence-revision.md`](../strategy/2026-12-19-release-sequence-revision.md)

> [!NOTE]
> Post-`docgraph.json` specs (2026-12-15 through 2026-12-17) were checked directly against `graphify-out/graph.json` rather than `.synlynk/docgraph.json`. Code merged between 2026-12-17 (`39ea4248`) and 2026-12-19 (`3bda8e8b`) was verified via `git log`. Graph metrics use the pinned live snapshots (`docgraph.json` @ `308317bd` and `graph.json` @ `e923aca0`).

---

## 1. Intent & Headline Arc

Synlynk's earliest commit in git history (`178a83ae`) and `v0.1.0` commit (`4cc3bba0`) are dated **May 16, 2026** (while [`CHANGELOG.md`](../../CHANGELOG.md) line 1921 records `## [0.1.0] - 2026-05-14` for the pre-tag release; the annotated `v0.1.0` tag itself is dated May 17, 2026). Starting as a single-file context switchboard solving context amnesia across AI coding CLIs, it evolved over seven months into a **vendor-neutral, host-local control plane for multi-agent software engineering** — coordinating Claude, Codex, Agy/Gemini, Grok, Muse, and local MLX/OpenAI-compatible models under shared state, fail-closed policy, independent verification, and cost provenance.

| Metric (Counting Rule) | `v0.1.0`–`v0.2.0` (May 2026) | `v0.41.2` (`3bda8e8b`, Dec 2026) |
| :--- | ---: | ---: |
| **Collected tests** (`README.md`) | 46 (`v0.2.0`) | 7,833 (`README.md` @ `3bda8e8b`) |
| **Python files in `synlynk/`** (`git ls-tree -r` `*.py`) | 1 | 394 (`394` indexed in `graph.json` @ `e923aca0`) |
| **SQLite state tables** (`.synlynk/state.db`) | 0 (flat JSON) | 90 |
| **Design specs** (`git ls-tree` top-level `docs/superpowers/specs/*.md`) | — | 383 |
| **Implementation plans** (`git ls-tree` top-level `docs/superpowers/plans/*.md`) | — | 320 |
| **Decision records** (`git ls-tree` top-level `project-docs/decisions/*.md`) | — | 149 (+ 136 companion `.json` = 285 tracked files) |
| **Code-graph scale** (`graph.json` @ `e923aca0`) | — | 19,303 nodes · 45,421 links · 730 communities |
| **Doc-graph scale** (`docgraph.json` @ `308317bd`) | — | 1,787 nodes · 23,698 edges |
| **License** | MIT | Apache-2.0 (re-licensed in `v0.29.0`) |

---

## 2. Chronological Evolution: Seven Eras of Merged Capability

### Era 1 — Context Switchboard & Watch Loop (`v0.1.0`–`v0.2.2`, May 14–20, 2026)
*(Note: `CHANGELOG.md` line 1921 dates `v0.1.0` to `2026-05-14`; git commits `178a83ae` and `4cc3bba0` are dated `2026-05-16`.)*
- **Theme:** Eliminate context amnesia across AI coding CLIs via structured markdown (`project-docs/`).
- **Seminal code merged:**
  - `synlynk init`, `synlynk exec <cmd>`, `generate_context()`, `check_flatline()` (3 consecutive failure detector), `check_budgets()`, and `synlynk upgrade` (`v0.1.0`).
  - `synlynk watch` background polling daemon, `synlynk checkpoint`, `synlynk status`, structured telemetry events, context compaction, devlog archiving, CI, and 46 pytest tests (`v0.2.0`).

### Era 2 — Multi-Agent Discovery, SQLite WAL & Async Daemon (`v0.3.0`–`v0.9.8`, Jun 3–27, 2026)
- **Theme:** Move from a single-user wrapper to a multi-CLI coordinator backed by durable relational state.
- **Seminal code merged:**
  - `AGENTS.md` and enriched instruction templates (`v0.3.0`); `AGENT_CAPABILITY_BASELINES` + `discover_agents()` CLI probing (`v0.4.0`); SHA-hashed managed instruction fences across 7+ editors (`v0.4.1`, `v0.6.1`).
  - **SQLite WAL `state.db`** replacing flat JSON + model-aware routing (`v0.5.0`); tier-2 model probing & `synlynk pr check` (`v0.6.0`).
  - Language-agnostic static scan injecting `## Source Architecture` (`v0.7.0`); foreground support-engineer agent (`v0.8.0`); scoped per-task context & package split (`v0.9.0`, `pre-modularise-init`).
  - Team onboarding/consensus (`synlynk join`, `team status`, `v0.9.2`); **`SynlynkDaemon`** with embedded HTTP server + persistent `daemon_jobs` priority/DAG queue (`v0.9.3`); **Grok as 4th first-class peer** (`v0.9.7`); `synlynk exit`/`repair` (`v0.9.8`).

### Era 3 — Onboarding, Measurement Ledger & Discoverability (`v0.10.0`–`v0.13.1`, Jul 3–Aug 13, 2026)
- **Theme:** Replace intuition with external measurement of cost, quality, and CLI surface.
- **Seminal code merged:**
  - 6-screen FTUE TUI wizard (`synlynk init --wizard`) and topology-aware `synlynk scan` (`v0.10.0`); per-task permission grants (`--grant`/`--revoke`, `v0.11.0`).
  - **Hardened `cost_entries` provenance ledger** (`cost_source`: `actual` | `estimated_token_rate` | ...) with a single sanctioned writer (`v0.12.0`).
  - **`COMMAND_TAXONOMY`** as single source of truth for 59 commands, extracted `build_parser()`, taxonomy-generated docs & FTUE picker (`v0.13.0`).
  - Synchronous `job_terminal` & `review_submitted` event contract + `synlynk events tail` (`v0.13.1`).

### Era 4 — Governance, Policy Gates & Effect Verification (`v0.14.0`–`v0.19.0`, Aug 16–Sep 11, 2026)
- **Theme:** Never trust agent self-reports; encode failures as fail-closed gates and role-scoped identity.
- **Seminal code merged:**
  - **`synlynk/gh_verify.py`** (`gh_write_verified()`) verifying real GitHub delivery-of-effect independently of agent stdout (`v0.14.0`).
  - **Two-tier workspace policy engine** (`synlynk/policy.py`, `check_authority()`) wired fail-closed into dispatch, release, and roadmap mutations (`v0.15.0`).
  - `awaiting_approval` GOVERNS event (`v0.16.0`), `approval_tickets` auto-resume (`v0.17.0`), QA delegated merge-gate authority & completion tracker (`v0.18.0`).
  - **Per-role GitHub App identity** (`synlynk gh --role`, PATH shim blocking host `gh` without a token), dual-mode home/away harness parity, zero-risk dirty worktree guard, and ephemeral cloud runner drivers (Fly.io, K8s, local) (`v0.19.0`).

### Era 5 — Visual Control Plane, Multi-Home Relay & Sovereign Silicon (`v0.20.0`–`v0.26.8`, Sep 19–Nov 1, 2026)
- **Theme:** Multi-workspace visibility, peer coordination, local-model cost offset, and **surface compression following three deep architectural reviews**.
- **Seminal code merged:**
  - **Vizor Observatory** (Product/Logical/Infra graph views, Role Studio, SFIA charters) and adaptive worktree pruning (`v0.20.0`).
  - Cross-workspace Vizor daemon, P2P relay event bus (`synlynk/relay.py`), distributed task leases, AST sibling worktree collision detector, 3-tier identity (`whoami`), Frontier QA Testbed, and rolling model calibration (`v0.21.0`); multi-workspace hub isolation (`v0.22.0`).
  - **Sovereign Silicon preview**: oMLX local roster (`Ornith-1.0-9B-4bit`, `Qwen3.6-27B-4bit`, `Ternary-Bonsai-2-27B-mlx-2bit`), `synlynk dispatch auto`, OpenRouter gateway probe, OrbStack container (`v0.25.0`).
  - Live `harness_models` catalog auto-discovery & 24h refresh (`v0.25.1`), Muse low-privilege onboarding & `dispatch_rework_rate` (`v0.25.3`), oracle transcript cross-check (`v0.25.4`), 4-point GOVERNS attribution mandate (`v0.25.6`).
  - Surface tiering to 8 core daily verbs, safe-by-default permissions, prompt-cache loop detection, PyPI/VS Code packaging (`v0.26.x`, see [`2026-10-17-dev-preview-roadmap-and-competitive-synthesis.md`](../strategy/2026-10-17-dev-preview-roadmap-and-competitive-synthesis.md)), Graphify warm traversals (`v0.26.5`), Vizor interactive write-path (`v0.26.7`), Harness Context Compaction Protocol (`v0.26.8`).

### Era 6 — Constitutional Product OS & Tri-Graph Architecture (`v0.27.5`–`v0.40.0`, Nov 3–30, 2026)
- **Theme:** Elevate from task orchestrator to constitutional product OS with derived state, knowledge graphs, and domain packs.
- **Seminal code merged:**
  - Developer Preview (`v0.27.5`), single-source `state.db` authority blocking shadow worktree DBs (`v0.28.4`), **Greenfield Genesis Engine** (`synlynk new`, `v0.28.5`).
  - **Apache-2.0 re-license**, `synlynk/crypto.py` (Ed25519/HMAC identity), Companion v2.1, Asimov Laws 0–3 invariants (`v0.29.0`).
  - OpenRouter BYOK wizard, Agent Studio, Gemma4 profile (`v0.30.0`); 6 universal archetypes, L1→L2→L3 autonomy ladder, visual organogram (`v0.31.0`).
  - **Sub-3k graph-backed context packager** + zero-drift graph currency (`v0.32.0`); **`.synlynk/docgraph.json` sidecar knowledge graph**, smart auto-updates, TPM `L1_ADVISORY` proposals (`v0.32.1`); interactive comment commands (`/approve`, `/revise`, `/drop`) + `evaluate_asimov_invariants()` (`v0.32.2`); **`synlynk spec lint`**, fail-closed PR spec gate, `0o444` read-only locks on projected 4-docs (`v0.32.3`); 5 architectural research foundations (`v0.32.4`).
  - **4-Track Foundation (`v0.33.0`–`v0.36.0`)**: Editions gating (`synlynk/editions.py`), Constitution (`synlynk/constitution.py`), Fully-Derived Roadmap Approach C, and IBPD Engine (`synlynk/ibpd.py`).
  - Universal GOVERNS preflight gate (`v0.37.0`), Roadmap Studio drag/drop (`v0.38.1`), `synlynk/intent.py` (`v0.38.2`), **`LiveQueryRouter`** (`synlynk/routing.py`, `v0.38.3`), hardened FTUE (`v0.39.0`), **`HetznerRunnerDriver`** (`synlynk/runners/hetzner.py`, `v0.39.1`), universal eligibility + composite score (`v0.39.2`), native-session cost capture (`v0.39.3`), goal-cohesive TPM packaging (`v0.39.4`), solo-harness review-gate testbed (`v0.39.5`), **Domain Pack Framework v2.0 & Tri-Graph** (`v0.40.0`).

### Era 7 — Governed Autonomy, Release Safety & Graph-First Grounding (`v0.41.0`–`v0.41.2` + `origin/main` `3bda8e8b`, Dec 1–19, 2026)
- **Theme:** Close the loop on unattended execution safety, multi-session concurrency, and graph-grounded domain packs.
- **Seminal code merged:**
  - `L1/L2/L3` worktree hygiene, 10× sparse-worktree optimization, circuit breaker (`v0.41.0`); **governed release approval gate** replacing unconditional `publication-hold` (`v0.41.0`–`v0.41.1`); auto-publish resumability & tag-annotation validation (`v0.41.1`–`v0.41.2`); stale weekly quota retention (`gh:#6053`), VS Code version parity (`gh:#6050`), DB-only fast CLI (`gh:#6060`).
  - **Multi-session Coordination Ledger** (`m0049_coordinator_ledger.py`, `synlynk/coordinator.py` — **88 AST nodes**: atomic admission, 60s heartbeats, fencing/launch intent/worker-start CAS, ordered write reservations & effects journal; PRs `#5999`–`#6023`).
  - **Domain Pack v4 Graph-First Grounding** (Dec 18–19: `domain_pack_schema.py`, `domain_pack_query.py`, `domain_pack_content.py`, `domain_pack_eval.py`, `domain_pack_creator.py`, `domain_pack_updater.py`, `domain_pack_composition.py`, `domain_pack_activation.py` — **329 AST nodes** across those 8 modules in `graph.json` @ `e923aca0`, **375** across all 11 `domain_pack`/`domaingraph` modules; PRs `#5975`–`#5980`, `#6015`–`#6026`).

---

## 3. Alignment with Key AI Industry Advancements (May–Dec 2026)

Mapped strictly to industry shifts and model tiers documented in this repository ([`2026-07-12-fable-deep-review-and-strategic-roadmap.md`](../strategy/2026-07-12-fable-deep-review-and-strategic-roadmap.md), `.synlynk/models.json`, [`CHANGELOG.md`](../../CHANGELOG.md)):

| Window | AI Industry Advancement / Shift | Synlynk Architectural Pivot |
| :--- | :--- | :--- |
| **May 2026** | Multi-CLI worktree orchestrators proliferate; **Microsoft Conductor** validates deterministic YAML DAG orchestration; architect→executor→reviewer trios become consensus. | Pivoted from context wrapper (`v0.1`) to multi-agent discovery, SQLite WAL state, and async daemon queues (`v0.3`–`v0.9.3`). |
| **Jun 2026** | **Claude Code Dynamic Workflows** (nested parallel subagents, grader loops) demonstrates *intra-vendor absorption* of single-CLI orchestration. | Rejected single-vendor wrapping; doubled down on **neutral cross-vendor arbitration** (Claude/Codex/Agy/Grok), independent `gh_verify.py`, and role-scoped GitHub App identity (`v0.14`–`v0.19`). |
| **Jul 2026** | **AI FinOps crunch** (73% of enterprise agentic builds over budget; 5–30× chatbot token volumes); **OpenRouter** ($113M Series B at ~$1.3B) validates neutral routing as a data moat; **WWDC26** opens Apple Foundation Models + `MLXLanguageModel`. | Built provenance-enforced `cost_entries` ledger (`v0.12`), command taxonomy (`v0.13`), and initiated local MLX driver planning. |
| **Sep–Oct 2026** | Rapid frontier tier churn & local quantization maturity (`.synlynk/models.json`): **Claude 5** (`sonnet-5`, `opus-5`, `haiku-4.5`), **OpenAI** (`gpt-5.6-luna/terra/sol`, `gpt-6.1-terra`), **Gemini** (`3.8-flash`, `4-hydrogen`), **Grok** (`4.5–4.7`), **Muse** (`muse-spark-1.3`), local 2–4bit (`Ornith-1.0-9B-4bit`, `Qwen3.6-27B-4bit`, `Ternary-Bonsai-2-27B-mlx-2bit`, `gemma-4-12B-it-qat-4bit`); transparent proxies (CliGate) emerge. | Shipped **Sovereign Silicon oMLX preview** (`v0.25.0`), **live `harness_models` catalog discovery** (`v0.25.1`), prompt-cache loop breaker, OpenRouter BYOK (`v0.30.0`), and **empirical `LiveQueryRouter`** (`v0.38.3`). |
| **Nov–Dec 2026** | Capital and product focus shift from "what agents can do" to **governed, recoverable, bounded autonomy**, context compression, and reusable skill/domain grounding. | Shipped **Sub-3k graph context packager** (`v0.32.0`), **Tri-Graph** (`docgraph.json` + `graphify-out`), **Constitution/Editions/Derived Roadmap** (`v0.33–35`), **Governed Release Gate** (`v0.41.0–41.1`), **Coordination Ledger** (`m0049`), and **Domain Pack v4** (Dec 18–19). |

---

## 4. Key Learnings & Architectural Turning Points

1. **Intra-vendor orchestration is absorbed; cross-vendor arbitration is durable.** Single-CLI wrappers lose to vendor-native subagents. Synlynk's defensible seat is neutral measurement, routing, and external verification across competing harnesses and local models.
2. **Self-reports lie; effects must be verified out-of-band.** The recurring bug class across 2026 — false-negative job verdicts, `succeeded_gh_write_failed`, default `quality=5.0` fallbacks, malformed model names, and ~2× cost estimate error — proved that every autonomous transition needs independent verification (`gh_verify.py`, oracle cross-checks, release-tag verification, provenance tags).
3. **Architecture outpaced adoption and hygiene.** By `docgraph.json` (`308317bd`), **210 of 417** spec/strategy/proposal docs resolved to zero `synlynk/` code nodes and **`343` specs** were flagged as orphaned (**`332`** under `docs/superpowers/specs/`, plus `10` in `docs/archive/worktree-hygiene-2026-10-15/` and `1` in `docs/archive/chore-sdlc-goal-design/`). The Oct 17 deep reviews and Dec 12–19 reconciliations established a healthier rule: *compress surface area, retire speculative side-quests, and earn autonomy with measured evidence before widening scope.*
4. **Operational reliability is the real bottleneck to autonomy.** In the 14-day window ending 2026-12-16 ([`2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md`](../strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md)), cost estimates were off by 92–107% MAE, quota snapshots went stale ~65h, calibration hadn't run since 2026-09-07, `capability_incidents` held 0 rows, and 296/301 failed Claude jobs lacked recorded failure reasons. Closing those measurement gaps matters more than adding new leaves.
5. **Derived state beats duplicated markdown.** Replacing static roadmap tables (Approach C), retiring per-PR blog stubs, enforcing `0o444` locks on projected 4-docs, and generating command docs from `COMMAND_TAXONOMY` eliminated whole classes of drift.

---

## 5. Doc-Graph × Code-Graph Structural Snapshot

Joining `.synlynk/docgraph.json` (`@308317bd`) against `.synlynk/graphify-out/graph.json` (`@e923aca0`):

- **Code-Graph God Nodes (highest degree coupling):** `_get_db()` in `synlynk/__init__.py` (`deg=443`) · `_dispatch_command()` (`296`) · `dispatch_agent()` (`175`) · `_get_db()` in `synlynk/db.py` (`130`) · `main()` (`121`) · `_migrate_db()` (`105`) · `build_parser()` (`99`) · `validate_pack_dict()` (`90`, propelled into top 10 by v4 Domain Packs) · `SynlynkDaemon` (`73`).
- **Top Doc-Referenced Modules (`reverse_code_index`):** `synlynk/dispatch.py` (`194` docs) · `synlynk/cli.py` (`145`) · `synlynk/__init__.py` (`128`) · `synlynk/db.py` (`117`) · `synlynk/jobs.py` (`84`) · `synlynk/_constants.py` (`79`) · `synlynk/daemon.py` (`55`).
- **Top Doc-Graph Hub Documents:**
  1. [`2026-12-04-autonomous-product-os-roadmap-draft.md`](../strategy/2026-12-04-autonomous-product-os-roadmap-draft.md) (`in=4`, `out=14`, `107` code refs across `26` communities)
  2. [`2026-12-12-hosted-services-policy-design.md`](../superpowers/specs/2026-12-12-hosted-services-policy-design.md) (`out=17`, `0` code)
  3. [`2026-11-18-synlynk-native-skill-design.md`](../superpowers/specs/2026-11-18-synlynk-native-skill-design.md) (`in=5`, `25` refs, `0` code)
  4. [`2026-12-04-release-tracks-candidate-selection-design.md`](../superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md) (`in=5`, `10` refs, `1` code file)

### Concept-Cluster Connection Strength Matrix

*(Counting rule: case-insensitive keyword substring match on node paths; `Docs` excludes `docs/blog/` and `website/src/`; `D-Edg` counts `docgraph.json` `@308317bd` edges where either endpoint is in `Docs`; `C-Fil`/`C-Nod` count `synlynk/` files & AST nodes in `graph.json` `@e923aca0`.)*

| Concept / Theme | Docs | Doc Edges | Code Files | Code Nodes | State |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Hosted Services / `synlynk.com` / MAPs / Billing** | 77 | 2,040 | 11 | 235 | Strong doc hub; relay/auth exist, accounts/billing/MAPs unbuilt |
| **Personal Edition / Receipts / Zero-Friction FTUE** | 48 | 859 | 3 | 37 | Heavy doc gravity; Task Receipts & clean-VM preview pending |
| **CoW-Sparse Virtualized VCS Workspaces** | 64 | 829 | 6 | 124 | Sparse worktrees live; CoW virtualized backends research-only |
| **Native Skill Surface (`skills/synlynk/`)** | 29 | 339 | **0** | **0** | **Widest unbuilt concept-to-code gap** |
| **Local Sovereign Silicon (oMLX / DGX / vLLM)** | 7 | 207 | 2 | 56 | Preview driver exists; subordinate to cloud reliability |
| **Code-Graph Release Fidelity (Generations)** | 2 | 176 | 3 | 51 | Core modules merged; staleness guard hardening (`arc-26`) |
| **Task-Type Ownership Registry & Flow Control** | 9 | 150 | 3 | 88 | Coordination ledger merged Dec 18–19; registry spec pending |
| **Muse Harness Parity & Shadow Review** | 11 | 140 | 3 | 42 | Schema + partial CLI live; shadow wiring & parity incomplete |
| **Charter v3 / SFIA Archetypes / Wingman** | 6 | 131 | 2 | 19 | Schema primitives live; unification in progress (`arc-25`) |
| **Multi-Repo Autonomous Engine (`rxcc`/`vdowrx`/`hitchcock`)** | 8 | 100 | 1 | 6 | Design-heavy; minimal code (`multirepo_graph.py`) |
| **Fly Dev Boost / Hetzner Swarm Burst** | 10 | 91 | 3 | 57 | Driver scaffolding merged; burst caps unbuilt (`arc-22`) |
| **Speculative Rebase & 3-Way AST Merge** | 8 | 85 | 2 | 43 | Research + collision check; semantic merge unbuilt |
| **Continuous Eval Framework (RSI Phase 1–3)** | 11 | 71 | 1 | 8 | Draft spec (Dec 16); unbuilt |
| **Domain Pack Creator/Updater & v4 Graph** | 7 | 67 | **11** | **375** | Surged Dec 18–19 from proposal into major code cluster |
| **OS-Level Sandboxing & Credential Isolation** | 8 | 63 | 1 | 5 | Research only; thin wrapper exists |
| **SCIP Indexers & Tree-sitter Symbol Graphs** | 5 | 53 | **0** | **0** | Pure research concept |
| **Distributed `state.db` Sync & Enterprise FinOps** | 2 | 33 | **0** | **0** | Pure research concept |
| **Synaptic AI Capability Index (GTM)** | 3 | 28 | **0** | **0** | Pure concept / GTM spec |
| **DeepSeek Harness Plugin** | 1 | 12 | **0** | **0** | Parked concept |
| **SuperAgents Pipeline** | 1 | 1 | **0** | **0** | Isolated orphan concept |

<details>
<summary>Reproducibility: exact per-row keyword lists</summary>

Doc-graph match: `any(k in p.lower() for k in kws)` over `docgraph.json` `@308317bd` node paths excluding `docs/blog/` and `website/src/`. `D-Edg` counts edges where `source in docs or target in docs`. Code-graph match: `any(k.replace("-", "_") in f.lower() or k in f.lower() for k in kws)` over `synlynk/` `source_file` paths in `graph.json` `@e923aca0`; `C-Nod` counts nodes whose `source_file` matches.

- **Hosted Services / `synlynk.com` / MAPs / Billing:** `hosted`, `synlynk-com`, `synlynk.com`, `relay`, `cloudflare`, `billing`, `account`, `map`
- **Personal Edition / Receipts / Zero-Friction FTUE:** `receipt`, `handover`, `personal`, `ftue`, `onboarding`
- **CoW-Sparse Virtualized VCS Workspaces:** `virtualized`, `cow-sparse`, `sparse`, `worktree`
- **Native Skill Surface (`skills/synlynk/`):** `native-skill`, `native_skill`, `skill`
- **Local Sovereign Silicon (oMLX / DGX / vLLM):** `omlx`, `dgx`, `sovereign`, `local-agent`, `mlx`, `gemma`, `bonsai`
- **Code-Graph Release Fidelity (Generations):** `code-graph-release`, `graph_generation`, `graph_reconcile`, `graph_status`
- **Task-Type Ownership Registry & Flow Control:** `ownership`, `flow-control`, `wip_limit`, `pm-sweep`, `pm_sweep`
- **Muse Harness Parity & Shadow Review:** `muse`, `shadow_review`, `shadow-review`
- **Charter v3 / SFIA Archetypes / Wingman:** `charter-v3`, `sfia`, `wingman`, `archetype`
- **Multi-Repo Autonomous Engine (`rxcc`/`vdowrx`/`hitchcock`):** `rxcc`, `vdowrx`, `hitchcock`, `multirepo`, `multi-repo`
- **Fly Dev Boost / Hetzner Swarm Burst:** `fly`, `hetzner`, `swarm`, `ephemeral`, `burst`
- **Speculative Rebase & 3-Way AST Merge:** `speculative`, `ast-merge`, `semantic-merge`, `rebase`
- **Continuous Eval Framework (RSI Phase 1–3):** `continuous-eval`, `eval_framework`, `benchmark`, `rsi`
- **Domain Pack Creator/Updater & v4 Graph:** `domain-pack`, `domain_pack`, `domaingraph`
- **OS-Level Sandboxing & Credential Isolation:** `sandbox`, `credential`, `seatbelt`, `bubblewrap`, `isolation`
- **SCIP Indexers & Tree-sitter Symbol Graphs:** `scip`, `tree-sitter`, `treesitter`
- **Distributed `state.db` Sync & Enterprise FinOps:** `distributed`, `crdt`, `rqlite`, `litestream`, `finops`
- **Synaptic AI Capability Index (GTM):** `capability-index`, `synaptic`
- **DeepSeek Harness Plugin:** `deepseek`
- **SuperAgents Pipeline:** `superagent`

</details>

---

## 6. Projected Roadmap Ahead (Toward `v1.0.0` GA)

Reconciled with [`docs/strategy/2026-12-19-release-sequence-revision.md`](../strategy/2026-12-19-release-sequence-revision.md): *each release makes the next cheaper, safer, and easier to verify.*

```mermaid
flowchart LR
    H1["Horizon 1: v0.41.3-v0.42.1<br/>Sweeps, Cost Truth,<br/>Muse Parity & Eval"] --> H2["Horizon 2: v0.43.0-v0.45.0<br/>Goals v2, Native Skill,<br/>Domain Pack Lanes & Multi-Repo"]
    H2 --> H3["Horizon 3: v0.46.0-v1.0.0<br/>DevEx v2 Studios, Hosted MAPs,<br/>Personal Preview & GA"]
    H2 -. "parallel / parked" .-> H4["Horizon 4: Research Frontier<br/>SCIP/Tree-sitter, 3-Way AST Merge,<br/>OS Sandboxing, Distributed state.db"]
```

- **Horizon 1 — Trustworthy Autonomous Operations (`v0.41.3` → `v0.42.1`):**
  - Operational PM/TPM/MAINTAINER sweeps & Task-Type Ownership Registry (`gh:#5886`, [`2026-12-16-task-type-ownership-registry-design.md`](../superpowers/specs/2026-12-16-task-type-ownership-registry-design.md)), CI hygiene, graph/role identity (`arc-26`).
  - Advisory L1 operations + Continuous Eval Framework Phase 1 ([`2026-12-16-continuous-eval-framework-design.md`](../superpowers/specs/2026-12-16-continuous-eval-framework-design.md)) — eliminate `unknown_contract`, populate `capability_incidents`, re-run calibration.
  - Measured routing, quota truth, cost attribution repair & Muse shadow-review wiring ([`2026-12-15-shadow-review-wiring-design.md`](../superpowers/specs/2026-12-15-shadow-review-wiring-design.md)).
- **Horizon 2 — Multipliers & Multi-Repo Delivery (`v0.43.0` → `v0.45.0`):**
  - **Goals v2 foundation** (`v0.43.0`, `gh:#6029`/`#6030`) — standing goals, ledger, measures, IBPD Phase 3 link.
  - **Synlynk Native Skill + external-lane Domain Pack Creator/Updater** (`v0.44.0`, [`2026-11-18-synlynk-native-skill-design.md`](../superpowers/specs/2026-11-18-synlynk-native-skill-design.md), `gh:#6056`).
  - **Multi-Repo Autonomous Engine** (`v0.45.0`, `arc-24`) — `rxcc` first, then `vdowrx`, then `hitchcock` once L2 evidence holds.
- **Horizon 3 — Productization, Hosted Plane & GA (`v0.46.0` → `v1.0.0`):**
  - DevEx v2 Studios (`v0.46.0`, `gh:#6034`).
  - Hosted accounts, MAPs, sync & hosted pack creator (`v0.47.0`, gated on amending [`2026-12-12-hosted-services-policy-design.md`](../superpowers/specs/2026-12-12-hosted-services-policy-design.md)).
  - Core + Personal Public Preview (`v0.48.0`, `arc-20`) — Task Receipts, clean-VM 5×2 onboarding, support loop.
  - **General Availability (`v1.0.0`)** — 5 consecutive clean releases, 2 external repos at L1, public-preview matrix passed; folds in Fly burst execution (`arc-22`) and Capability Index GTM.
- **Horizon 4 — Parked Research Frontier & Archive Candidates:**
  - Parked high-value bets: SCIP/Tree-sitter, Distributed `state.db` sync & enterprise FinOps, 3-Way AST semantic merge / speculative rebase, OS-level sandboxing & credential isolation, CoW-sparse virtualized workspaces.
  - Candidates for explicit archive or re-scope: `SuperAgents Pipeline`, `DeepSeek Harness Plugin`, `Synaptic AI Capability Index GTM`.

---

## 7. Open Draft Items Before Publication

- [ ] Resolve the three open sequencing decisions from [`docs/strategy/2026-12-19-release-sequence-revision.md`](../strategy/2026-12-19-release-sequence-revision.md): (1) `Goals v2` placement (`v0.43.0` vs. after Native Skill), (2) splitting `Native Skill` into two minors, (3) folding CI hygiene & graph/role identity into `v0.41.3` vs. `v0.41.4`/`v0.41.5`.
- [ ] Refresh `.synlynk/docgraph.json` at `origin/main` so Dec 15–19 specs and Domain Pack v4 code links are reflected in the numbers above.
- [ ] Reconcile exact total token/cost spend from `project-docs/archive/costs-2026-H10.md`, `H11`, `H12`, and `project-docs/costs.md` if publishing an economics sidebar.
- [ ] Confirm publication venue (keep in `docs/retrospectives/` vs. promote edited version to `docs/blog/` / `website/`).
- [ ] Copy-edit narrative voice and approve for commit on a task-scoped branch (not directly on `main`).
