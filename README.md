# YouTube Studio Core 1.2.0-dev.m1 — offline development

This local candidate adds contract validation and capability eligibility only. It is not a release or a replacement for RC4. See [contract v1](docs/contracts/v1.md) and [M1 offline usage](docs/M1_OFFLINE.md). The RC4 history and operating instructions below remain reference material.
A clean-room, channel-agnostic operating system for a new Muse account. Start with **SETUP_PROMPT.md**. No old account identifiers, credentials, channel IP, or third-party skill copies are required. Owner chooses channel and budget. Default: zero paid spending, no external writes, no cron.

## Development status
Release candidate 4, not a stable release. RC3 did not pass acceptance. Read the RC4 section below. See docs/RC3_RELEASE_NOTES.md and docs/MUSE_ACCEPTANCE_RC3.md. The RC2 Muse acceptance run found two release blockers: stale SHA-256 entries and a non-Git archive-builder regression. RC3 addresses both and clarifies safe skill replacement. Fresh installs use manifest schema 2; v1.0 episodes require an explicit migration plan. A production pilot remains deferred.

## Quick start
1. Upload this ZIP to the new Muse account. Paste SETUP_PROMPT.md into its chat.
2. Extract into a fresh workspace directory (e.g. `~/workspace/youtube-studio-core`); run `python3 tools/release_tools.py verify .` first, then `python3 tools/studio.py doctor`, `python3 -m unittest discover -s tests -v`, and `python3 tools/studio.py verify`. The release verifier supports both exact ZIP bundles and Git checkouts.
3. Copy `config/channel.example.json` to `config/channel.json`, fill it with owner-confirmed facts, and run `python3 tools/studio.py check-config`. Do not invent niche or channel ID.
4. Run `python3 tools/muse_skill_installer.py install --dry-run` against the active target. If the target is empty, install and verify the four skills. If an existing skill differs, stop at the `replace_requires_approval` preview; do not use `--replace` on an active workspace without explicit owner approval. Exercise replacement and rollback in a separate temporary workspace. Use Muse's `muse.skill_search` to verify native discoverability; filesystem verification alone is not sufficient.
5. Run `python3 tools/studio.py new pilot-001` then `python3 tools/studio.py status pilot-001`. Follow `workflows/LIFECYCLE.md`. Approve styleframes and a small pilot before full production. Connect YouTube read-only only with owner authorization.

## What works locally
Python 3.10+ stdlib: package checksum verification, runtime doctor, config validation, episode scaffolding, staged evidence, asset registration, continuity checking, technical/creative gate validation, immutable package fingerprint, approval ledger, publishing preflight and read-only dashboard. Optional FFmpeg/ffprobe: deterministic still+VO render and media probe. Optional Muse connector helper: read-only identity/video/analytics after proper setup; never prints credentials. HyperFrames integration is an optional pinned wrapper, not a bundled or live-tested runtime. No tool installs itself, publishes, schedules, deletes or uploads anything. Native skill indexing must be confirmed with Muse skill_search; external providers and YouTube access are not verified by local tests. Human approval is recorded by the operator; a CLI record is not independent proof of owner consent. See SECURITY.md.

## Layout
- `AGENT.md`: canonical operating rules and router
- `skills/`: 4 modular Muse-style entrypoints, subskills and references
- `profiles/`: anime long-form, science Shorts, general explainer
- `workflows/`: lifecycle, integrations, automation, renderer, validation
- `tools/`: executable stdlib tools, optional FFmpeg adapter
- `templates/`, `schemas/`: contracts and evidence records
- `dashboard/`: local HTML viewer (select a status JSON file, no remote traffic)
- `tests/`: offline regression tests
- `SOURCE_MAP.md`: design decisions and public references

No promise of viral growth or premium aesthetics. Technical pass does not mean creative approval. This release is a tested local starter kit, not a verified installation in a new Muse environment.

Optional convenience bootstrap: `bash setup.sh` from the extracted root performs verification, doctor and tests and copies a blank channel config only if absent. It does not install dependencies or register skills. For actual releases, inspect fingerprint with `python3 tools/studio.py fingerprint pilot-001`; once the owner explicitly authorizes an exact version and action and enables external writes in config, record via `approve ... --action upload_private --fingerprint HASH --owner-reference OWNER_MESSAGE_REFERENCE --expires-at ISO_8601_WITH_OFFSET`. Then run matching `preflight`; it cannot publish. See TEST_REPORT.md for offline verification.

## Milestone 2 additions
See [workflows/MILESTONE2.md](workflows/MILESTONE2.md) for the optional read-only gateway, provenance v2, canon index and action-intent helpers. These are additive shadow-test modules, not wired-in release gates. No write adapter or trusted owner authentication is included. The original v1.1-dev lifecycle remains compatible.

## Milestone 3 (development)
New episodes use the strict narrated-stills lifecycle by default. See `workflows/MILESTONE3.md` for mandatory canon, scene provenance and human listening gates, exact-action receipts and manifest checkpoint/rollback. Legacy episodes remain unchanged. No live Muse or external write verification.

## Milestone 4 (opt-in production adapters)
See `workflows/MILESTONE4.md` for resumable FFmpeg split-pass rendering, scene-based captions, optional music mixing, objective media QA, provider timing import and a guarded local HyperFrames CLI wrapper. Existing renderer remains supported. HyperFrames live rendering and transcription provider integrations are not tested or bundled. Strict lifecycle and human approval still apply.

## M5 production packs (opt-in)
Read `workflows/MILESTONE5.md` for selecting an original Anime Storytelling, Science Explainer or Documentary pack, filling a creative brief, validating a beat plan, mapping scene order to M4 and recording pilot/styleframe review. `tools/pack_check.py` is a planning helper, not a new skill, renderer or publishing gate. Existing profile IDs remain unchanged. Documentary is optional within general-explainer. See `packs/` for workflow, prompt patterns, brief and QA rubric. Actual media, source truth, rights, human consent and creative quality still require review.

## M6 release candidate
Start with `docs/MUSE_ACCEPTANCE.md` and `workflows/MILESTONE6.md`. Verify the trusted ZIP SHA-256 before extracting into a new workspace. The RC adds safe reproducible packaging, a cross-module FFmpeg acceptance check, local recovery records, selected-file migration inventory, dependency registry and opt-in CI. Local checks do not authenticate owner consent; no live write adapter. Do not install over a production workspace or deploy a development branch.

## v1.1.0-rc.3 corrective release
Read `docs/RC3_RELEASE_NOTES.md` and `docs/MUSE_ACCEPTANCE_RC3.md`. RC3 corrects the stale RC2 checksums, allows only explicitly ignored workspace artefacts during source-tree builds while keeping extracted ZIP verification strict, and improves Muse skill metadata and replacement previews. The four new RC3 regression tests bring the expected full suite to 72 when Git and ffprobe are present. Re-run the complete M7 acceptance in Muse; do not promote to stable based on local tests alone.

## v1.1.0-rc.4 corrective release
RC4 removes the stray closing brace in `tools/release_tools.py` and fixes per-skill title/header test expectations. No production features are added. The expected suite is still 72 tests. Before sending a pin to Muse, require compilation, all 72 tests, manifest verification, archive build/install and clean setup on that exact commit. Existing RC1 native skill registrations require explicit owner approval for replacement. The standard public-repository CI runner is free; private CI stays opt-in. See `docs/MUSE_ACCEPTANCE_RC4.md`.
