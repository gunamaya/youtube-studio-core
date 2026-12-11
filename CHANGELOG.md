# Changelog

## v1.1-dev — milestone 1
- Preserve the four master skills and the reference renderer from v1.0.
- Add explicit manifest schema version 2 and stage sequence validation.
- Require current master SHA-256, review-run reference, and existing hashed artifacts per QA criterion. This is integrity checking, not proof of visual quality or genuine reviewer independence.
- Add read-only manifest migration planner and explicit hash-checked apply with a non-overwriting legacy backup. Old approval records do not carry into active state; QA and package stages must be revalidated.
- Block scheduling preflight for non-private videos or past release times.
- Expand local tests from 9 to 12; no live Muse/YouTube tests.

## Milestone 2 (development)
- Added optional GET-only YouTube gateway, local attempt budgets, identity checks, retry and redacted audit.
- Added additive scene/revision provenance ledger and coverage reports.
- Added source-anchored local canon index and conflict search.
- Added exact-action intent and expiring local receipt helpers; no write authorization.
- Added offline tests and shadow adoption runbook. Legacy lifecycle is unchanged; live Muse and YouTube tests remain pending.

## v1.1-dev milestone 3
- Default strict gates for new narrated-stills episodes; legacy shadow compatibility.
- Recompute canon source, provenance coverage, known voice script hash and QA evidence dependencies.
- Human listening record bound to final master; action receipts bound to exact payload, target and expiry.
- Hash-addressed manifest checkpoints and explicit verified-prefix rollback without restoring old approvals.

## v1.1-dev milestone 4
- Add opt-in split-pass FFmpeg video/PCM scene renderer with hash-checked cache, motion, music, soft subtitles, benchmark report and no overwrite.
- Add structural SRT/full-decode/loudness media diagnostics and exact-audio-hash provider timing import (no transcription).
- Add pinned preinstalled HyperFrames CLI wrapper; live runtime verification pending.
- Seven additional local tests including real render, cache reuse/corruption, input safety, alignment and optional runtime guards.

## v1.1-dev milestone 5
- Add original, opt-in Anime Storytelling, Science Explainer and Documentary workflow, brief and rubric packs mapped to existing profiles.
- Add structural beat/source/timing/label-hold/render-order checks and local hash-bound pilot/styleframe review records. No automatic lifecycle change or claim of visual quality.
- Add ten offline regression tests; actual Muse creative pilot and human approval remain pending.

## v1.1.0-rc.1 (M6)
- Fix strict CLI video ID parsing and remove unrelated action flag from checkpoint/rollback. Add symlink checks to local state reads.
- Add deterministic ZIP builder, strict extraction checks, new-workspace installer, cross-module stills RC check, local job recovery records, selected-file migration inventory.
- Add dependency registry, Muse acceptance kit and opt-in CI. No live service integrations or automated production migration.


## v1.1.0-rc.2 (M7 corrective release)
- Add docs/V1.1_RELEASE_SCOPE.md to checksums.sha256; all tracked source files are now represented.
- Make release verification distinguish exact ZIP bundles from Git checkouts. Git mode checks manifest hashes and exact tracked-file parity while excluding .git metadata and untracked workspace artefacts from release payloads.
- Validate the Git tracked-file inventory before building a deterministic release archive.
- Add a Muse native skill installer for all four master skills, including dry-run, idempotency, backup on explicit replacement, filesystem verification and hash-guarded rollback. Native muse.skill_search discoverability still requires a Muse acceptance check.
- Harden media_probe.py with argparse, readable usage/errors and a real-media test.
- Add nine focused RC2 tests. The expected full suite is 68; rerun it in Muse before promotion.
- Remain a release candidate. No channel config, credentials, external writes, cron activation or production migration.

## v1.1.0-rc.3 (M7 corrective release)
- Regenerate the RC manifest entries from the exact committed source contents, correcting the two stale RC2 hashes.
- Fix non-Git source-tree archive builds: explicitly ignored runtime artefacts (state, episodes, logs, local config, caches and generated media) are excluded, symlinks and unknown extras still block, Git checkouts still require exact tracked-file parity, and extracted ZIP verification remains exact.
- Make the Muse skill installer emit a display title plus source version and clean Git commit in the installed header; dirty checkouts are marked as such and source archives are labelled accordingly.
- Make installer dry-run preview a differing existing skill as replace_requires_approval without writing. Actual replacement still requires the explicit --replace flag; the RC1 active installation must not be overwritten without owner approval.
- Add four RC3 regression tests for safe source-tree exclusions, rejection of unapproved extras/symlinks, and non-mutating replacement preview. Expected full suite: 72 tests.
- Remain a release candidate. No channel config, credentials, external writes, cron activation or production migration.

## v1.1.0-rc.4 (M7 corrective release)
- Fix the release builder syntax error and check each installed Muse skill's title and header in regression tests.
- Add a release CI gate for checksum verification, the 72-test suite, reproducible builds and a clean install.

## Unreleased — RC4 follow-up
- Document FFmpeg and ffprobe 6.1.1 as the lowest verified passing version for local rendering and media QA. The runtime doctor rejects older versions.
- Add `python3 tools/release_tools.py regenerate-checksums` to regenerate the manifest from Git-tracked files.
- Add regression tests for both commands. The follow-up suite has 74 tests.
- Fresh-Muse acceptance and the Muse FFmpeg version remain UNKNOWN.
