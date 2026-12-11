# v1.1.0-rc.4 test report

The RC4 checkout at `de2a8cc` contains 72 tests. The release recheck passed all 72 on Python 3.10 with FFmpeg 7.0.2, 8.0.1-dev (`n8.0.1-48-g0592be14ff`), and 9.0.2. On FFmpeg 4.4.2, 70 passed and 2 errored: `test_real_render_mix_captions_and_qa` and `test_recovery_and_cache_invalidation`. That build lacks the `alimiter` latency option. See [Dependencies](docs/DEPENDENCIES.md) for the supported minimum.

The RC4 manifest verified all 115 checksummed files, and two release builds produced byte-identical archives. The [RC4 GitHub Actions run](https://github.com/gunamaya/youtube-studio-core/actions/runs/48022222807) installed FFmpeg 6.1.1 (`7:6.1.1-3ubuntu5`) and passed all 72 tests in both the checkout and the clean install.

## Unreleased RC4 follow-up

The follow-up adds two regression tests for the runtime version check and manifest regeneration. Expect 74 tests in the checkout and the clean install. Local checkout runs on Python 3.10.21 passed all 74 with FFmpeg 6.1.1, 7.0.2, and 9.0.2. With FFmpeg 4.4.2, 72 passed and the same two limiter tests errored.

These checks used synthetic inputs. Fresh-Muse acceptance and the Muse FFmpeg version are UNKNOWN. Native skill discovery and live integrations still require [the RC4 Muse acceptance run](docs/MUSE_ACCEPTANCE_RC4.md). The candidate also has no verified live YouTube OAuth or write, HyperFrames render, provider TTS or transcription, or human-reviewed creative pilot.

The tests establish local behavior on synthetic media and approval records. Human consent, creative quality and asset rights still require separate review. The YouTube gateway remains read-only and the release remains a candidate.
