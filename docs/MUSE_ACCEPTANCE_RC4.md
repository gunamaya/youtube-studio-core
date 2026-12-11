# RC4 corrective acceptance

The original RC4 pin addresses the two diagnosed RC3 defects, release metadata and CI gating. No claim of passing tests is made by this document. RC3's archive hash is not an RC4 hash.

Use the exact RC4 commit provided by the owner, not a moving branch. Preserve all prior reports and logs. Run all checks on an isolated checkout; do not patch source in place. Read docs/MUSE_ACCEPTANCE_RC3.md for the full regression scenarios, but substitute RC4 for the RC3 version, branch, archive name and report name. The original RC4 pin contains 72 tests. If the owner provides a pin with the RC4 follow-up, expect 74.

Before setup, run git rev-parse HEAD, git status --short, cat VERSION, sha256sum -c checksums.sha256, python3 -m compileall -q tools tests, python3 tools/release_tools.py verify ., and python3 tools/studio.py verify. Confirm exact inventory. Run the full suite with python3 -m unittest discover -s tests -v. Require the expected number of passes for the exact pin and zero skips, errors or failures. Build two archives outside the source tree, compare byte equality, record the actual SHA-256, install into a new directory using that hash and verify the extracted bundle before setup. Run bash setup.sh there and require the complete suite again. The existing source-tree exclusion and strict archive rules must remain intact.

Retest the installer in a temporary workspace (fresh, idempotent, replace, backup, rollback, interrupted recovery), verify individual titles and source version/commit labels. Active RC1 registration is intentionally unchanged: dry-run may report replace_requires_approval; do not use --replace without specific owner authorization. Check all four native skill_search IDs and routing; do not treat RC1 discovery as RC4 installation evidence. Retest media probe. Report exact command outputs and status, not inferred passes.

Write MUSE_ACCEPTANCE_REPORT_RC4.md outside the source tree. No upload, publish, spending, cron activation, credentials, channel configuration change, full production or stable promotion. Channel pilot and production migration remain separate gates.
