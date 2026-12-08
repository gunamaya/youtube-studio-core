# v1.1.0-rc.3 corrective release notes

Status: release candidate only. RC3 responds to the actual Muse M7 RC2 acceptance report. It is not a stable promotion and does not authorize production migration or external writes.

## RC2 acceptance findings addressed

1. **D1 — stale manifest hashes:** regenerate the manifest entries for every changed/new file from the exact contents committed on this branch. The previous RC2 manifest had incorrect hashes for tests/test_rc2.py and tools/muse_skill_installer.py.
2. **D2 — non-Git build regression:** release_tools.build now uses a source-tree validator for non-Git directories. It verifies all manifest hashes, excludes only explicitly documented workspace artefacts (state, episodes, logs, local config, caches and generated media), and rejects symlinks or any unknown extra file. Git checkouts still require exact tracked-file parity. Extracted ZIP bundles remain strict and reject every extra file.
3. **D5 — Muse skill metadata and upgrade preview:** generated registrations now include the display title in skill.yaml and a SKILL.md header with workspace root, source version and clean Git commit. A source archive is labelled as such; a checkout with tracked changes is never represented as a clean pinned commit. Untracked local acceptance reports do not invalidate a clean tracked source revision. A dry-run against an existing different skill reports replace_requires_approval without writing. Actual replacement still requires --replace.

## Regression coverage

- The previous 68-test suite is retained.
- Four RC3 tests cover safe exclusion of known workspace artefacts, rejection of arbitrary extras and symlinks, and a non-mutating replacement preview.
- Expected full suite: 72 tests when Git and ffprobe are available. Run it in Muse; do not claim acceptance from focused tests alone.

## Muse acceptance

Use docs/MUSE_ACCEPTANCE_RC3.md. Re-run release verification, deterministic ZIP build, clean install, setup, studio verify/doctor, the full suite, media probe, native skill_search and dry routing.

Existing RC1 skill registrations are intentionally not replaced by the acceptance run. The installer should preview the required replacement and report owner approval is needed. Exercise actual install/replace/rollback only in a separate temporary workspace. The existing four native skill IDs can still be checked without changing the active registration.

## Deferred / safety

Transcription remains unavailable without an approved Whisper model. HyperFrames remains untested pending a pinned version and licence review. There is no native YouTube connector in the tested environment. Channel onboarding, human-reviewed pilot, YouTube read-only checks and production migration remain deferred until the owner supplies channel facts and approvals.

No credentials, channel config, approvals, media, schedules or cron jobs are included. No uploads, publishing, paid installs or external writes are part of acceptance.
