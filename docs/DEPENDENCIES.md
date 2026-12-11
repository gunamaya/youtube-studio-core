# Dependency and licensing registry

No third-party skill source, models, fonts, voices, sample footage or runtime binaries are bundled. Review redistribution terms separately for Core and the shared contracts in `docs/contracts/`. This registry does not grant redistribution rights or clear a particular output.

| Dependency | Scope | Pin/verification | License/source | Status |
|---|---|---|---|---|
| Python standard library | Required | >=3.10, record exact runtime | PSF, https://docs.python.org/3/license.html | Local tested |
| FFmpeg / ffprobe | Local stills render / media QA | 6.1.1 or newer for local rendering and media QA. 6.1.1 is the minimum checked by the runtime doctor and passed the RC4 release tests. Record the actual build and configuration. No binary shipped | LGPL/GPL depends on build, https://ffmpeg.org/legal.html | Synthetic local render tested. Muse FFmpeg / ffprobe version: UNKNOWN |
| libx264 | FFmpeg encoder | check installed build | GPL or commercial terms, https://www.videolan.org/developers/x264.html | Runtime only; licensing review for distribution |
| HyperFrames | Optional external CLI | exact package version + lockfile; smoke test | https://github.com/heygen-com/hyperframes — verify license for selected version | Actual render and licensing not verified, do not install automatically |
| GSAP / Remotion | Optional existing runtime only | exact version and dependency lock | verify applicable terms at https://gsap.com/standard-license/ and https://www.remotion.dev/license | Not bundled or required; terms need review |
| Muse credential helper / providers | Optional | verify actual environment and method signatures | platform/provider terms | Unknown until Muse check |
| GitHub Actions checkout | CI only | SHA-pinned | MIT, https://github.com/actions/checkout | [RC4 GitHub Actions run passed](https://github.com/gunamaya/youtube-studio-core/actions/runs/48022222807) |

`python3 tools/studio.py doctor` exits with an upgrade message when it finds either media tool below 6.1.1. It also rejects development builds that report an unrecognized version string, including `N-…` Git builds. FFmpeg 4.4.2 lacks the `alimiter` latency compensation used for the narration and music mix. Use builds with the required codecs and filters, including `libx264`. The 1.2.0-dev render adapter also needs the input demuxers required by the plan, including `ppm_pipe` for the synthetic PPM fixtures.

Before use, record version, origin URL, license evidence, applicable commercial restrictions, owner authorization and observed costs. UNKNOWN means blocked for redistribution or new adoption. Existing dependencies may remain in isolated account-specific pipelines if their owner has verified rights. No paid service without explicit approval. Asset-level rights are separate from dependency licenses.
