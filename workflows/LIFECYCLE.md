# Lifecycle and evidence contract
Use one writer (orchestrator). A stage is advanced via `python3 tools/studio.py advance EPISODE STAGE`; it checks required files are nonempty, records their SHA-256, and rejects skipping. Content quality remains human/reviewer responsibility. To revise, use `reopen EPISODE STAGE` (invalidates this and later stage evidence and current approvals; retains files/history). Run status after changes. All paths below are relative to `episodes/ID/`.

| Stage | Required files | Responsible |
|---|---|---|
| research | opportunity.md | Growth |
| brief | brief.md, packaging.md | Growth + creative |
| script | script.md, continuity.json, script-approval.md | Creative + owner |
| direction | design.md, storyboard.md, styleframe-approval.md | Creative + owner |
| audio | audio-plan.md | Production |
| assets | asset-review.md, assets.json | Production |
| render | master.mp4, render-log.md | Production |
| qa | qa.json | Independent reviewer |
| package | release.json, thumbnail.png, captions.srt | Operations |

Package includes exact action-specific owner approval via `approve`; it is not inferred from previous creative locks. `preflight` verifies current fingerprint, current stage evidence, QA, channel config, and recorded action approval. No external writes are implemented by CLI. Run live identity check separately. After external action save readback in release-events.jsonl using workflow; do not mark public based on schedule. Analytics is post-publication, use templates/analytics.md.

For no spoken audio / no thumbnail applicable, adapt workflow with owner approval and code/test revision; default package intentionally requires thumbnail and captions. Use text evidence files with actual decisions, not blank templates. Stage file existence does not mean semantic review. `qa.json` must use actual distinct reviewer and producer identities and pass technical gates. `reopen` before changing locked stage files; changed evidence blocks preflight. Release approval records use exact fingerprint and explicit owner reference, not cryptographic identity authentication.

Schema 2: QA must reference the current master hash and hashed review artifacts for each criterion. A schedule requires private privacy and a future timezone-aware release time. Use `workflows/MIGRATION.md` before opening legacy manifests.
