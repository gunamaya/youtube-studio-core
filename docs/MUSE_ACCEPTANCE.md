# RC1 acceptance kit — M7

Use a new persistent workspace, not an active channel. Obtain the trusted ZIP and SHA-256 from the owner. Inspect extraction paths and reject symlinks. `python3 tools/release_tools.py verify .` before setup; `bash setup.sh` runs local checks, creates only a blank config if absent. Save actual test log; if skipped, label test UNTESTED. Never imply a live capability from fixtures.

## Fresh account
1. Record version/hash, installation path, exact Python/FFmpeg versions, disk, skill mechanism. Verify all four skill routes with dry tasks; if native registration unavailable use AGENT.md routing. No paid tools, cron, automatic external writes.
2. Confirm niche, profile/pack, target audience, voice, creative identity and budget with owner. Set config only from confirmed facts. Use new credentials via secure vault, if authorized.
3. Create one strict pilot; choose opportunity and packaging before script. Record source anchors and canon, owner styleframe/pilot decision, actual narration and provenance. Use the chosen pack with M5 validator. Render a short human-reviewed pilot. Use independent QA with actual rendered frames, human listening, actual caption timing and mobile thumbnail check. Save raw and final evidence and hashes. If using M4 stills renderer, produce master.render.json, pack-plan.json, pack-review.json, production-render.json and run `python3 tools/rc_check.py PILOT_ID` after package stage. This checks local cross-module consistency, not aesthetic quality or actual owner consent. Other engines require manual documented parity and actual media checks.
4. Verify read-only identity, data and analytics only with owner authorization. If 401, stop and use authorized Studio fallback; do not retry blindly. No external write adapter is provided. Do not upload, publish or schedule as part of this acceptance test.
5. Report PASS/FAIL/UNTESTED/DEFERRED per item, observed outputs/paths/hashes, actual costs, blockers and owner decisions. No fabricated approvals, claims or simulated staff activity.

## Existing accounts — shadow only
- Preserve current code pin, schedules, credentials, active skills, masters, voice and channel design. Freeze migrations around release windows; no changes to live production.
- Record `python3 tools/migration_inventory.py OLD_ROOT --episodes EPISODE_ID` in a new local file; for non-Core legacy trees map exact paths manually. Use a separate RC workspace, manually map selected metadata with permission. Never import old approval as active authorization. Do not copy secrets or raw proprietary source to GitHub.
- Run one shadow plan/render/QC dry run. Compare old hashes with `python3 tools/migration_inventory.py OLD_ROOT --compare BASELINE.json`. Existing masters must remain unchanged. Verify rollback by selecting prior pinned directory/route (owner action); checkpoint only restores manifest prefix, not media/deployment. Do not switch production until the owner confirms regression results and rollback plan.
- Gary: packaging/analytics and identity read-only, character consistency, approval refusal. Cosmo: scene/voice coverage, split-pass render parity, human listening. Nyx: actual HyperFrames smoke render with pinned runtime, fact locks, caption timing and human creative verdict; no claim of pixel parity across different runtimes.

## Promotion criteria
Owner reviews real pilot and reports; mandatory local tests pass, native capabilities proven or explicit fallback, no critical blockers, rollback drill proven, license/rights verified or optional dependency disabled. Only then consider stable PR merge and version tag. Keep live writes out of scope until independently authenticated owner authorization and private test protocol exist.
