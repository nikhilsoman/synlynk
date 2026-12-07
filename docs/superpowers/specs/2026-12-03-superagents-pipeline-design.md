# SuperAgents: domain-specific local agent pipeline

Status: design baseline for `goal-11ee99c9`  
Scope: standalone research and productization track, outside the dev-preview GOVERNS tree

## Intent

SuperAgents is a governed path for turning a company's own engineering evidence into a local agent that understands its domain, repository conventions, and operating constraints. The system must preserve provenance and give the operator a measurable answer to two questions: what evidence shaped the agent, and whether the resulting agent is better than the untrained local baseline.

This is inspired by model post-training challenges such as the Gemma 4 Developer Agent Competition, but it is not a commitment to a competition submission, a particular model, or a particular training method.

## Goals

- Define a reproducible three-phase pipeline: Corpus Collection -> Post-training / Distillation -> synlynk Inference.
- Keep source, prompts, traces, and evaluation data consented, redacted, versioned, and attributable.
- Produce a local model or adapter that can be invoked through synlynk's existing harness boundary.
- Compare the trained agent with an untrained baseline using held-out tasks and cost/reliability measurements.
- Make every promotion decision reversible and auditable.

## Non-goals and boundary

- No training loop, model weights, hosted fine-tuning service, or new runtime command is part of this design baseline.
- No automatic ingestion of private repositories, credentials, chat transcripts, or customer data.
- No claim that fine-tuning is superior to retrieval, context packing, or a signed domain pack; those remain comparison baselines.
- The Post-training / Distillation phase is a **standalone project outside the dev-preview GOVERNS tree**. It must receive its own approved design, plan, budget, and data/security review before implementation.
- Synlynk inference consumes a promoted artifact; it does not silently train, upload, or mutate that artifact during normal dispatch.

## Pipeline

```text
consented evidence
        |
        v
Corpus Collection ----> versioned corpus + manifest + redaction receipt
        |
        v
Post-training / Distillation ----> candidate adapter/model + training receipt
        |
        v
synlynk Inference ----> local harness + evaluation receipt + promotion decision
```

### Phase 1: Corpus Collection

The collector assembles task-shaped examples from explicitly selected sources:

- accepted code changes and their review outcomes;
- issue/spec/plan context that explains why a change was made;
- test commands, verification receipts, and failure-to-fix traces;
- repository conventions and domain vocabulary supplied by an authorized owner.

Each record carries repository and revision identifiers, source type, consent/data classification, author or team attribution where permitted, and a provenance link. A deterministic sanitizer removes credentials, tokens, personal data, and unrelated repository content. Collection emits a manifest containing hashes, schema version, source counts, exclusions, and redaction results. The collector must fail closed when consent or redaction status is unknown.

The corpus is split by task and time, not by random line sampling: training data, validation data, and a held-out evaluation set must not share a change or its near-duplicate. Evaluation tasks remain unavailable to training and distillation jobs.

### Phase 2: Post-training / Distillation

This phase is the standalone ML project. It may compare supervised fine-tuning, preference/critique distillation, and parameter-efficient adapters, but every run must identify the base model, dataset manifest hash, hyperparameters, tool policy, random seed, hardware, and estimated/actual cost.

The run produces an immutable candidate artifact and receipt. The receipt includes training inputs, software/model versions, resource usage, failures, and validation metrics. A candidate cannot be promoted solely on loss: it must meet safety, repository-policy, held-out task, and regression thresholds against the untrained local baseline. Artifacts are signed or content-addressed and can be revoked without deleting the evidence.

### Phase 3: synlynk Inference

Synlynk treats a promoted SuperAgent as a local harness profile. The profile declares the model or adapter digest, endpoint/driver, context-pack compatibility, allowed tools, data boundary, and resource limits. Dispatch remains subject to normal authorization, worktree isolation, verification, cost accounting, and terminal-state rules.

Inference records which artifact, corpus manifest, context pack, and policy revision were used. It supports shadow evaluation before promotion, canary rollout by repository or task class, rollback to the previous artifact, and an operator stop switch. A local inference failure must degrade to the configured baseline or fail closed according to policy; it must never trigger an unapproved training run.

## Evaluation and promotion gates

The minimum evaluation matrix compares the candidate and baseline on held-out, representative tasks across correctness, review acceptance, verification pass rate, latency, token/cost use, policy violations, and unsafe tool attempts. Results must be reported by task class, not only as a blended score.

Promotion requires:

1. a valid corpus and redaction receipt;
2. reproducible training receipt and content-addressed artifact;
3. no critical safety or data-boundary regression;
4. statistically meaningful improvement, or an explicitly approved trade-off, on the target task class;
5. an inference profile, rollback target, and operator owner.

If any gate is missing, the candidate remains experimental and cannot be selected by default routing.

## Ownership and next work

The PM/Architect track owns the standalone project boundary and approval gates. The ML implementation track will later define the corpus schema, training runner, artifact registry, and evaluation harness in a separate plan. The Synlynk runtime track will only implement the adapter/profile integration after that plan supplies a stable artifact contract.

The first follow-up should be a standalone post-training design that chooses the initial base model and training method from measured local hardware and data availability. Until that document is approved, this pipeline is an architectural contract and research direction, not an implementation commitment.
