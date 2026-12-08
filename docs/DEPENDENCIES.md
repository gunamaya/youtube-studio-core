# Dependency and licensing registry — RC1

No third-party skill source, models, fonts, voices, sample footage or runtime binaries are bundled. Code/templates here were authored for this project; owner retains control of repository access and should decide redistribution terms separately. Registry is informational, not legal clearance for a particular output.

| Dependency | Scope | Pin/verification | License/source | Status |
|---|---|---|---|---|
| Python standard library | Required | >=3.10, record exact runtime | PSF, https://docs.python.org/3/license.html | Local tested |
| FFmpeg / ffprobe | Local stills render / media QA | record actual build and configuration; no binary shipped | LGPL/GPL depends on build, https://ffmpeg.org/legal.html | Synthetic local render tested; verify target build |
| libx264 | FFmpeg encoder | check installed build | GPL or commercial terms, https://www.videolan.org/developers/x264.html | Runtime only; licensing review for distribution |
| HyperFrames | Optional external CLI | exact package version + lockfile; smoke test | https://github.com/heygen-com/hyperframes — verify license for selected version | Actual render and licensing not verified, do not install automatically |
| GSAP / Remotion | Optional existing runtime only | exact version and dependency lock | verify applicable terms at https://gsap.com/standard-license/ and https://www.remotion.dev/license | Not bundled or required; terms need review |
| Muse credential helper / providers | Optional | verify actual environment and method signatures | platform/provider terms | Unknown until Muse check |
| GitHub Actions checkout | CI only | SHA-pinned | MIT, https://github.com/actions/checkout | Workflow prepared; not run here |

Before use, record version, origin URL, license evidence, applicable commercial restrictions, owner authorization and observed costs. UNKNOWN means blocked for redistribution or new adoption. Existing dependencies may remain in isolated account-specific pipelines if their owner has verified rights. No Lemo/opuscar materials are redistributed. No paid service without explicit approval. Asset-level rights are separate from dependency licenses.
