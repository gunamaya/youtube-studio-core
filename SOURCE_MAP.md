# Provenance and design decisions (8 December 2026)
This is a newly authored clean-room synthesis, not a redistribution of the audits or proprietary channel IP. Source paths are inside each audit ZIP (`youtube-operations-audit/`). No old credential/config, copied third-party code, provider keys, or original media are included.

| Source inspected | Adopted principle | Deliberate change |
|---|---|---|
| Gary MASTER_CONTEXT.md; raw/skills/custom/continuity_atlas/SKILL.md | canon anchors and conflict gates | generic channel-local atlas, simple validator, no old IP |
| Gary raw/skills/custom/youtube_publish_preflight/SKILL.md | harmless read, exact approval, recovery/readback | no API write implementation; explicit per-action approval |
| Gary MASTER_CONTEXT.md | packaging bottleneck, FFmpeg, manifests | no office/crons or existing schedule |
| Nyx raw/skills/custom-skills/whatif-lab-hyperframes-render/SKILL.md; raw/design-systems/upgrade/ENGINE_TEST.md | optional HyperFrames local benchmark | runtime not bundled or assumed available |
| Nyx raw/skills/custom-skills/whatif-lab-visual-qa/SKILL.md; MASTER_CONTEXT.md | independent QA and styleframes | technical pass/fail, separate creative scores, no fixed LAB aesthetic |
| Cosmo raw/skills/guildfall-youtube/SKILL.md, sub-skills/thumbnail.md | modular routing and packaging | original compact modules; no old channel rules |
| Cosmo MASTER_CONTEXT.md; raw/scripts/ep02/render/render_film.py, build_plan.py | scene VO, split-pass render | new minimal local adapter, not exact parity |
| Cosmo raw/scripts/connectors/custom.youtube/bin/quota.py | fail-before-cost principle | old quota constants not imported; use current project console |
| Gary raw/skills/native-relevant/custom-connector-setup/SKILL.md | vault surrogate helper pattern | GET-only adapter, runtime verification mandatory |

External sources checked 2026-12-08:
- https://developers.google.com/youtube/data/determine_quota_cost?hl=en — quota buckets now differ from old audits.
- https://developers.google.com/youtube/analytics/reference/reports/query — report contract and averageViewPercentage.
- https://developers.google.com/youtube/analytics/reference — scopes and API references.
- https://github.com/heygen-com/hyperframes/blob/main/docs/developers/cli.mdx — local render CLI example.
- https://github.com/heygen-com/hyperframes — runtime and skill distribution, check license/version before installation.

Design choices not explicitly specified: four modular skills, default zero paid budget and no external writes, default creative threshold 85, generic channel profile, no cron, no automatic publishing, manual approval records. These are safe defaults, configurable by owner; no live Muse test performed here.
