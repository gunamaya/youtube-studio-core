# v1.1.0-rc.2 corrective release notes

Status: release candidate only. This corrective release addresses findings from the first clean Muse acceptance run. It is not a stable promotion and does not authorize production migration or external writes.

## Fixed

1. Added docs/V1.1_RELEASE_SCOPE.md to checksums.sha256. The release scope was tracked in Git but omitted from the RC1 checksum inventory.
2. Updated release verification to distinguish two supported inputs:
   - Extracted release ZIP: exact-file verification remains strict. Any extra file, missing file, or symlink blocks verification.
   - Git checkout: checks every manifest hash and compares the manifest against Git's tracked-file inventory. Git metadata and untracked local reports/cache files are excluded from the release payload. Tracked unlisted files still block verification.
3. Updated release building to validate the Git tracked-file inventory before creating a deterministic archive. Untracked workspace files are never added to the archive.
4. Added a Muse native skill installer for the four master skills. It generates skill.yaml and a workspace-root header, preserves module files, supports dry-run and idempotent verification, refuses differing existing installs unless --replace is explicit, backs up replaced skills, and supports hash-guarded rollback.
5. Replaced media_probe's positional argument handling with argparse. --help, missing/extra arguments, missing files, unavailable ffprobe, and ffprobe errors now return readable CLI errors rather than an unhandled traceback.

## Added tests

Nine focused RC2 tests cover Git checkout verification, strict bundle verification, archive exclusion of untracked files, media_probe help/error/real-media paths, four-skill installation, idempotency, replace refusal, backup/rollback, and dry-run behavior.

The focused tests passed 9/9 in an isolated local fixture harness. That harness used a small test double for the shared studio utility functions; it is not the complete repository regression suite and is not a Muse runtime acceptance test.

RC1's 59-test suite passed in the first Muse run. With the nine RC2 tests added, the expected full suite is 68 tests. Re-run the complete suite on the RC2 branch in Muse; do not infer 68/68 from the focused fixture run.

## Muse validation still required

- Confirm the new installer writes the exact native custom-skills structure and all four skills are discoverable through muse.skill_search.
- Confirm the four skills can each perform a dry routing task.
- Re-run release verification on both a clean ZIP extraction and a Git checkout.
- Run the full regression suite, setup, doctor, and studio verification.
- Keep channel onboarding and a human-reviewed production pilot deferred until owner facts and creative direction are supplied.
- Transcription, HyperFrames rendering, YouTube identity/analytics, and external writes remain unverified or disabled unless separately authorized.

## Safety boundaries

No channel config, credentials, approval receipts, episode data, schedules, cron jobs, or media are included in this release. The installer only writes under the selected workspace's custom-skills directory and backup directory. It does not call Muse APIs; filesystem verification does not prove native skill indexing. Rollback refuses to remove an installed skill if its contents changed after installation.
