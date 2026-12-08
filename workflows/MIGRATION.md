# Manifest migration (v1.0 to schema 2)

This is a limited manifest conversion, not a complete deployment migration. Do not run on a scheduled/active episode. Pause all writers; use a separate workspace copy, back up the whole episode and config outside the workspace, and keep the original v1.0 installation. No automatic copying of OAuth or approval records.

1. In the v1.1-dev workspace run `python3 tools/migrate_manifest.py EPISODE`. It is read-only and returns the proposed manifest and legacy hash. Inspect retained/invalidated stages and check channel config independently.
2. After explicit operator approval and while no other writers are active, run `python3 tools/migrate_manifest.py EPISODE --apply --expected-sha256 HASH`. A backup named `manifest.v1.backup.json` is created exclusively; existing backup blocks apply. The old manifest is replaced atomically. No assets are changed.
3. Run `python3 tools/studio.py status EPISODE`. Reopen earlier stages if their contents are semantically invalid. QA and packaging must be repeated; no prior publishing approval is valid.
4. Rollback: stop all writers; preserve the new manifest as evidence; restore the original episode/config from the external backup into the original v1.0 installation. Do not restore old approval as authorization for a new external action. The manifest backup alone cannot restore other edited assets.

No remote changes, publishing, cron modifications or legacy skill migration are performed by this tool. Multi-writer/concurrent migration is unsupported.
