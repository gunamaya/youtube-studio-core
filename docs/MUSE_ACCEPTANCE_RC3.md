# RC3 acceptance kit — M7 corrective verification

Target branch: release/v1.1.0-rc.3
Repository: https://github.com/gunamaya/youtube-studio-core

Use an isolated persistent workspace. Preserve the RC1 and RC2 reports/logs. Do not run replacement or production migration against an active workspace.

## 1. Pin and inspect source

    git fetch origin
    git checkout --detach origin/release/v1.1.0-rc.3
    git rev-parse HEAD
    git status --short
    cat VERSION

Record the exact commit. Tracked source files must be clean. Untracked local reports and caches are excluded from the source revision pin and release payload.

## 2. Verify release integrity and build

    python3 tools/release_tools.py verify .
    python3 tools/release_tools.py build /tmp/YouTube-Studio-Core-v1.1.0-rc.3.zip
    sha256sum /tmp/YouTube-Studio-Core-v1.1.0-rc.3.zip

Verify a Git checkout and a clean extracted ZIP separately. Git mode must verify every manifest hash and exact tracked-file parity while excluding untracked workspace artefacts. Source-tree build mode may exclude only explicitly documented runtime artefacts (state, episodes, logs, local config, caches and generated media); arbitrary extra files and symlinks must fail. Extracted ZIP verification must remain exact and reject every extra file.

Install the produced archive into a new empty directory using its actual SHA-256:

    python3 tools/release_tools.py install /tmp/YouTube-Studio-Core-v1.1.0-rc.3.zip /tmp/rc3-clean-install --sha256 ACTUAL_SHA256
    python3 tools/release_tools.py verify /tmp/rc3-clean-install

Do not use an archive hash from a different checkout or a locally edited copy.

## 3. Setup and full regression

    bash setup.sh
    python3 tools/studio.py verify
    python3 tools/studio.py doctor
    python3 -m unittest discover -s tests -v

Expected baseline: 72 tests on an environment with Git and ffprobe. Record passed, failed, skipped and errors separately. No skipped test counts as passed. The full suite must run on both the source checkout and the clean install if practical.

## 4. Muse skill installer — preserve the active RC1 registration

First run against the active target, read-only:

    python3 tools/muse_skill_installer.py install --dry-run

If the four RC1 registrations differ, the expected result is replace_requires_approval for the affected skills. This is a preview only and must perform no writes. Do not run --replace on the active ~/workspace/custom-skills installation without explicit owner approval.

Exercise fresh install, verify, idempotency, explicit replace, backup and rollback in a separate temporary workspace. Confirm generated skill.yaml includes title and that SKILL.md records workspace root, source version and source commit/archive status.

Use Muse's native muse.skill_search for studio-growth, studio-creative, studio-production and studio-operations. Record the returned IDs. Perform one read-only dry routing task per skill. Filesystem verification is not proof of native indexing.

## 5. Media probe

    python3 tools/media_probe.py --help
    python3 tools/media_probe.py /path/to/real-audio-or-video

Also test missing arguments, extra arguments and a nonexistent file. Record clean exit codes and valid ffprobe JSON for real media.

## 6. Capability matrix and safety

Record actual statuses for filesystem, Python, Git, FFmpeg/ffprobe, image generation, TTS, transcription, subagents, browser, artifacts/Spaces, secure vault, HyperFrames, YouTube read-only connector and scheduling. Use VERIFIED, AVAILABLE BUT UNTESTED, UNAVAILABLE, REQUIRES AUTHORIZATION or UNKNOWN.

No channel configuration changes, credentials, owner approvals, uploads, publishes, schedules, cron activation, paid installs or production migration. Do not create a pilot until channel facts and creative direction are explicitly supplied and approved.

## 7. Report

Create MUSE_ACCEPTANCE_REPORT_RC3.md outside the repository. Include exact commit/version/archive hash; source and ZIP verification outputs; setup and test counts; skill dry-run and temp-workspace transaction evidence; four native skill_search IDs and routing results; media probe outputs; capability matrix; licensing/security notes; deferred work; and a recommendation. Do not promote to stable.
