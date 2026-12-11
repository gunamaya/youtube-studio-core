# M2 offline production hardening

`tools/render_contract.py` is an opt-in, versioned adapter layered beside the existing RC4 renderer. It does not change `tools/production_render.py` defaults or the legacy `render_stills.py` workflow.

## Contract

A plan must declare:

- `contract_version: "1.0"` and `adapter: "ffmpeg-stills"`.
- even `width`/`height`, an integer `fps` dividing 48,000, and one or more scenes.
- each scene's stable `id`, relative `image` and `audio`, and exact `expected_voice_samples`.
- optional integer `gap_ms` and `end_hold_ms`. These are explicit timeline content, not hidden padding.
- optional captions and a `subtitles` object with basis-point `safe_area` and `caption_box`; captions outside the safe area fail before rendering.
- optional music with a bounded gain.

```json
{
  "contract_version": "1.0", "adapter": "ffmpeg-stills",
  "width": 1080, "height": 1920, "fps": 24,
  "subtitles": {"safe_area": [500, 500, 9500, 8500], "caption_box": [1000, 6500, 9000, 8300]},
  "scenes": [
    {"id": "opening", "image": "frame.png", "audio": "voice.wav", "expected_voice_samples": 48000,
     "motion": "zoom_in", "gap_ms": 40, "end_hold_ms": 100, "caption": "Example narration."}
  ]
}
```

`expected_voice_samples` is the intended sample count per channel after conversion to 48 kHz, not a length the renderer should manufacture. Safe-area and caption-box coordinates are `[left, top, right, bottom]` in basis points measured from the top-left of the canvas.

Dependency paths cannot be absolute, traverse `..`, or contain symlink components. Supported source formats are PPM, PNG and JPEG for stills; WAV, FLAC, MP3 and Ogg for audio. The adapter selects the demuxer from the extension and does not accept asset playlists. The adapter rejects duplicate JSON fields and unknown contract fields. Use a new `.mp4` path in an existing output directory:

```bash
python3 -B tools/production_render.py plan.json master.mp4 --cache cache --render-contract 1.0
python3 -B tools/production_render.py plan.json rebuilt.mp4 --cache cache --render-contract 1.0 --assembly-only
```

The same adapter is available to Python callers:

```python
from tools.render_contract import render
render("plan.json", "master.mp4", "cache")
```

No network, account, upload, paid generation, or agent source is involved.

## Boundaries and evidence

Each scene has content-addressed visual, narration, and combined-scene cache manifests. Manifests include dependency hashes, exact dimensions/fps/motion/frame count, audio settings, toolchain hash, and contract version. A cache hit requires receipt and every output hash to match. A corrupt entry is quarantined, never silently deleted. `assembly_only=True` refuses a missing or corrupt layer.

The timeline uses a single 48 kHz clock. Scene boundaries round **up** from the cumulative unrounded sample sum; video may switch up to one frame late relative to narration. Scenes with no frame on this grid are rejected. The end hold freezes motion on its final frame while scene narration is silent; mixed music can continue. Declared gap and hold samples are reported separately from silence aligning the final narration to the last frame boundary. Narration is not trimmed or padded to hide a duration mismatch. Loudnorm runs before final AAC muxing, and the post-loudnorm PCM is required to remain stereo 48 kHz at the exact timeline sample count. The report records measured final loudness; it does not gate target compliance.

The technical receipt distinguishes three audio counts, all per channel at 48 kHz:

- `post_loudnorm_samples`: exact PCM length before AAC encoding.
- `master_audio_stream_duration_samples`: MP4 audio stream duration, checked from its zero start PTS and duration ticks at time base `1/48000`. It must equal the timeline and the pre-AAC PCM length.
- `master_audio_first_packet_pts` and `master_audio_signaled_skip_samples`: observed initial packet timing and signaled AAC priming. The fixture starts at −1,024 and signals skipping 1,024 samples. This start delay is separate from any decoded tail beyond the presentation timeline.
- `master_audio_decoded_samples`: sum of decoded AAC frame sample counts from `ffprobe`, with contiguous timestamps from zero and coverage through the entire stream duration. `master_audio_decoded_tail_samples` reports samples the decoder exposed past that duration, limited to the remainder of the final AAC-LC frame (fewer than 1,024 samples). This is not the planned quantization silence and does not assert that those samples are zero.

In the 24 fps synthetic regression, the PCM and MP4 audio stream duration are both 68,000 samples. The local FFmpeg build emits 68,608 samples per channel when decoding to raw PCM without trimming, leaving 608 samples beyond the MP4 audio stream duration. The check measures what the decoder returned; it does not trim the decode or claim that all decoders or players expose the same tail.

Interrupted layer commits leave no valid cache receipt until the atomic directory rename completes. Interrupted final publication leaves a pending render directory containing identity and hashes; rerunning the same command resumes only if the plan, target, toolchain, dependencies, pending artifacts and existing sidecars match. Existing masters and sidecars are never replaced. A published master is the completion marker; abandoned `.work-*` or `.render-work-*` directories are not cache hits. Use trusted, stable inputs and a local filesystem that supports POSIX directory locks, rename and hard links. These guarantees cover process interruption, not power-loss durability or tampering by an unrelated writer.

The report separates:

- `technical`: stream/decode checks, cumulative PTS, sample counts, loudness measurement, subtitle timing and declared safe-area geometry.
- `creative_evidence`: hash of the separate `.creative.json` sidecar whose initial status is `not_reviewed`; it does not claim listening, semantic sync, pacing, readability, or visual safe-area review.
- `lineage`: plan, dependencies, layer keys, music, and artifact hashes for reproducibility.

Subtitle cues describe scene narration spans, not word alignment. Player-controlled subtitle placement is reported separately from the declared safe-area geometry; actual rendered safe-zone review remains human/creative evidence.

## Verification

```bash
python3 -B -m unittest discover -s tests -p 'test_m2_offline.py' -v
```

The synthetic suite includes bounded real FFmpeg render and decode, independent raw PCM byte counting for the decoded AAC receipt, cache hits, one-byte cache corruption, layer invalidation, interrupted cache commit, interrupted final publication and resume, lock overlap, narration sample-count mismatch, cumulative frame/PTS checks, explicit holds/gaps, loudnorm sample-rate checks, subtitle timing, and safe-area rejection.

This is tested locally with the installed FFmpeg/ffprobe build. It does not prove human listening, creative quality, word-level alignment, factual correctness, rights, or actual visual safe-zone readability.
