# M4 — Production Engineering (local, opt-in)

Use existing render paths in production until shadow testing passes. The M4 adapter is an alternative to `render_stills.py`, not a replacement. It does not automatically populate strict lifecycle evidence or authorize release. Run with trusted local inputs and one writer per episode/cache. No downloads, installation, cloud requests or automatic cleanup.

## FFmpeg split-pass
Copy `templates/production-render.example.json` into the episode, replace sample assets with relative local paths, then:

```sh
python3 tools/production_render.py episode/plan.json episode/master-v2.mp4 --cache episode/cache
python3 tools/media_qa.py episode/master-v2.mp4 --width 1920 --height 1080 --fps 24 --seconds 10 --captions episode/master-v2.srt
```

Replace seconds/resolution/fps with planned values. Frame-quantized scene lengths use actual audio file duration plus optional gap. Video clips and 48 kHz PCM scene audio are cached separately and concatenated; audio is AAC encoded once in final assembly. Supported motion: static, zoom_in, zoom_out, pan_left, pan_right. Hard cuts only. Optional looping music at explicit dB gain with tail fade and peak limiter; owner must listen and confirm rights. Captions are scene-duration-based SRT sidecar and optional MP4 soft subtitles (not burned-in or karaoke). Sidecar timing is not word alignment. Check caption semantics and actual playback separately.

Cache key includes source SHA-256, motion, dimensions, frames, implementation and FFmpeg version. Receipts check cached byte hashes; corrupt entries are preserved and regenerated in another directory (repair directory is not reused automatically). No media files deleted; set an owner-approved cache storage policy. Master is never overwritten; report and SRT are written first, master last. Interrupted final assembly may leave sidecars; preserve/inspect them and use a new output name. Resume by rerunning with the same cache and new output name. `*.render.json` records source hashes, frame counts, actual duration, wall time, bytes and cache hits. Wall time and memory/storage at pilot scale are not predictions of long-form production. No crossfade, clip compositing, burn-in captions, automatic loudness normalization or automatic visual QA in this adapter.

## Audio alignment
`python3 tools/audio_alignment.py narration.wav timing.json aligned.srt` validates provider timing JSON (`audio_sha256`, `timing_kind`: provider_measured/estimated, `provider`, `model`, `granularity`: word/segment, `cues`: start/end in seconds and text). Rejects stale audio hash, overlapping/out-of-bounds cues and invalid timestamp ranges. Does not generate transcription or verify timestamp accuracy. For a real measured alignment, run an authorized native provider first, preserve raw result and model, import timing, compare against actual speech with a human reviewer. Export is relative to its exact source audio; align full mixed narration or offset scene timestamps explicitly. No claim of word-level sync from scene timing.

## Media QA
`media_qa.py` reports actual stream/duration/codec/fps, full decode errors, measured integrated loudness and true peak (not normalized and no universal loudness target), structural SRT checks. Review actual frames for composition/safe zones, facts/continuity, licensed sources, semantic captions, pacing and human listening. The technical subset is not the eight mandatory lifecycle gates or creative approval.

## HyperFrames optional wrapper
Official docs: https://github.com/heygen-com/hyperframes/blob/main/docs/packages/cli.mdx (checked 2026-12-08). Use a separately licensed, preinstalled, version-pinned local npm project with package-lock.json and reviewed composition. `python3 tools/hyperframes_adapter.py ./project pilot.mp4 --version <installed-version> --reviewed-isolated-project`. The wrapper calls the local CLI `render --output`, disables optional installation and telemetry via documented environment variables, checks lock hash and output video, does not invoke cloud or `npx` installation. It is not a sandbox: project code can access filesystem/network, so isolate runtime and credentials, prohibit external resources, verify dependencies and browser yourself. Actual HyperFrames render not tested locally; missing runtime/pin/.env refusal tests only. No HyperFrames or Remotion source copied. Same runtime parity can be tested; cross-runtime pixel identity not guaranteed. Run a 5–10 s pilot and compare visual, audio, duration, output hash and wall time before adoption.
