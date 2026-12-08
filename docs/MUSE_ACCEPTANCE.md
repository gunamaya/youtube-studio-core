# RC2 acceptance kit — M7 corrective verification

Use a fresh persistent workspace or the existing isolated RC1 acceptance workspace. Do not run this on an active channel workspace. Obtain the RC2 archive and SHA-256 from the owner, or check out branch release/v1.1.0-rc.2 at commit bf0b232e73850755180c1d5df85578e4a3695a56.

## 1. Verify source and package integrity

For a clean ZIP extraction, run:

    python3 tools/release_tools.py verify .

The extracted bundle must contain exactly the manifest-listed files plus checksums.sha256. Any extra file, missing file, or symlink must fail.

For a Git checkout, run the same command from the repository root. The verifier must:
- verify every checksum listed in checksums.sha256;
- compare the manifest against git ls-files;
- ignore .git metadata and untracked local reports/cache files;
- reject any tracked file absent from the manifest;
- never include untracked files in a release ZIP.

The Git checkout and ZIP modes are intentionally different. Save actual output and Git status.

## 2. Setup and regression

Run:

    python3 tools/release_tools.py verify .
    bash setup.sh
    python3 tools/studio.py verify
    python3 tools/studio.py doctor
    python3 -m unittest discover -s tests -v

RC1 baseline was 59 tests. RC2 adds nine focused tests; expected total is 68 on an environment with Git and ffprobe. Record actual passed, failed, skipped and errored counts. Never count skipped tests as passed.

Test media probe argument handling:

    python3 tools/media_probe.py --help

Then run it against a real local audio or video file and save the JSON output.

## 3. Install Muse native skills

The installer targets the native workspace path observed in the first M7 acceptance run:

    ~/workspace/custom-skills/

First inspect the plan:

    python3 tools/muse_skill_installer.py install --dry-run

Then install:

    python3 tools/muse_skill_installer.py install
    python3 tools/muse_skill_installer.py verify

The installer creates SKILL.md with the Studio root header and original instructions, skill.yaml with name, description, category and include_in_prompt, and the source modules directory.

It supports idempotent repeat installs. If a different version already exists, installation must refuse unless the owner explicitly authorizes --replace. Replacements are backed up under .studio-skill-backups. Capture the transaction path. Roll back only with the exact transaction path printed by the installer:

    python3 tools/muse_skill_installer.py rollback TRANSACTION_PATH

Rollback is hash-guarded and must refuse to delete a skill modified after installation.

After filesystem verification, use Muse's native muse.skill_search for each of:
- studio-growth
- studio-creative
- studio-production
- studio-operations

Record the actual returned skill IDs and run one dry routing task per skill. The installer does not call Muse APIs and does not itself prove that the skill index has refreshed.

## 4. Runtime capability matrix

Record actual tested results for persistent filesystem, Python, Git, FFmpeg/ffprobe, image generation, TTS, transcription, subagents, browser, artifact/Spaces creation, secure vault, HyperFrames/GSAP, YouTube read-only identity/analytics and scheduling.

Use VERIFIED, AVAILABLE BUT UNTESTED, UNAVAILABLE, REQUIRES AUTHORIZATION, or UNKNOWN. Do not install paid or licensed dependencies without owner approval.

## 5. Channel onboarding and pilot

Do not fill config/channel.json from assumptions. Obtain owner-confirmed:
1. channel name and handle, and channel ID only if the channel exists;
2. niche, promise and target audience;
3. language;
4. production pack/profile;
5. reference style and creative identity;
6. budget;
7. owner approver identity;
8. timezone.

After confirmation, create one short pilot. Obtain styleframe and pilot creative approval before full asset generation. Perform real frame review, human listening, measured caption timing, mobile thumbnail review, provenance and pack checks. Keep external writes disabled. No upload, publish, schedule, cron activation, paid install or credential entry is part of this acceptance run.

## 6. Report

Create MUSE_ACCEPTANCE_REPORT.md outside the repository, with exact RC2 commit, version and archive hash; Git checkout and/or ZIP verification output; setup and full test counts; skill installer output, transaction path, skill_search IDs and four routing results; capability matrix; render evidence; pilot status and human review gaps; licensing, security, costs and owner decisions.

No stable promotion until this report, a human-reviewed pilot, required rollback evidence and owner review are complete.
