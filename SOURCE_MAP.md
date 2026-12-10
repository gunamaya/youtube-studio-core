# Design decisions and public references (8 December 2026)

Core uses channel-neutral workflows and examples. Do not import another account's configuration, credentials, skills, or media. See `docs/contracts/` for the shared contract and `docs/DEPENDENCIES.md` for dependency and licensing checks.

| Area | Core design |
|---|---|
| Continuity | Anchor canon to local evidence and gate conflicts with a channel-local validator. |
| Publishing | Use read-only probes, exact action approval, recovery and read-back. Core does not implement API writes. |
| Packaging | Use modular workflows, FFmpeg and manifests; no schedules or crons are preconfigured. |
| Rendering | Use a minimal local adapter for scene voiceover and split-pass rendering. HyperFrames is optional and not bundled. |
| Review | Use independent QA and styleframes; keep technical pass/fail separate from creative scoring. |
| Provider access | Verify the credential helper at runtime before using the GET-only adapter. Check actual project quota before any request that could incur cost. |

External sources checked 2026-12-08:
- https://developers.google.com/youtube/data/determine_quota_cost?hl=en — current quota categories and costs.
- https://developers.google.com/youtube/analytics/reference/reports/query — report contract and averageViewPercentage.
- https://developers.google.com/youtube/analytics/reference — scopes and API references.
- https://github.com/heygen-com/hyperframes/blob/main/docs/developers/cli.mdx — local render CLI example.
- https://github.com/heygen-com/hyperframes — runtime and skill distribution, check license/version before installation.

Design choices not explicitly specified: four modular skills, default zero paid budget and no external writes, default creative threshold 85, generic channel profile, no cron, no automatic publishing, manual approval records. These are safe defaults, configurable by owner; no live Muse test performed here.
