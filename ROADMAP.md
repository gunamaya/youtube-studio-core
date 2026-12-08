# v1.1 development roadmap

Status: RC1 locally validated; M7 live Muse validation pending. Do not deploy as a final release.

1. Implemented locally: manifest versioning, migration planner, evidence-bound QA, schedule preflight, regression tests.
2. Pending: action-bound authorization backed by verified owner consent, durable audit/reconciliation records, stronger media semantic validation.
3. Pending: modular YouTube gateway (read-only first, explicit authorization for any write), configurable quota rules and mocked transport tests; live OAuth and channel identity checks in Muse.
4. Pending: expanded asset/voice provenance, indexed canon retrieval and migration from legacy assets.
5. Pending: production packs, renderer enhancements and optional HyperFrames/audio alignment adapters, measured actual render tests.
6. Pending: job checkpoints, failure alerts and retry policies, migration inventory/rollback across full deployments, dependency licensing review.
7. Pending: fresh Muse installation and isolated integration tests by owner-authorized agents, human-approved pilot, release review.

Do not import raw agent dumps, credentials, account IDs, channel IP or old approvals into the shared repository. Use a feature branch and PR; no force push. Keep stable release separate from development. Each implementation needs tests and explicit status: tested locally, tested live, untested, or deferred.

Milestone 3: strict local lifecycle integration and manifest-only checkpoint/rollback implemented; actual media semantics, trusted owner authentication, write adapter, full deployment rollback, retries and notification delivery remain pending.

Milestone 4: opt-in FFmpeg split-pass render, cache recovery, music and soft captions, media diagnostics, provider timestamp import, guarded HyperFrames wrapper implemented locally. Actual HyperFrames render, provider alignment accuracy, crossfade/burn-in, long-form benchmark and integration with strict lifecycle remain pending. M5 production packs and M6 release hardening next.

Milestone 5: original production packs, planning templates, per-profile QA guidance and structural/hash-bound plan/review checks implemented locally. No new engine or mandatory pack gate. M6 release hardening, integration and actual pilot review remain pending.

Milestone 6: local release tooling, strict CLI fix, FFmpeg cross-module RC check, retry ledger, migration inventory, dependency review register and opt-in CI. M7: fresh Muse acceptance and shadow validation, owner verdict and stable promotion. Optional write adapter and trusted owner authentication are deferred/disabled; no automatic public release. HyperFrames live render, provider alignment, full deployment rollback and real creative pilot remain unverified.
