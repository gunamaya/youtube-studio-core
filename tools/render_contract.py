"""Versioned offline FFmpeg stills adapter. RC4 remains the default renderer."""
import fcntl
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from contextlib import ExitStack, contextmanager
from pathlib import Path

if __package__:
    from .production_render import digest, local, publish, require, sha, stamp
else:
    from production_render import digest, local, publish, require, sha, stamp

VERSION = '1.0'
ADAPTER = 'ffmpeg-stills'
RATE = 48000
MAX_SAMPLES = RATE * 14400
AUDIO_SETTINGS = {'rate': RATE, 'channels': 2, 'format': 'pcm_s16le'}
MOTIONS = ('static', 'zoom_in', 'zoom_out', 'pan_left', 'pan_right')
IMAGE_FORMATS = {'.ppm': 'ppm_pipe', '.png': 'png_pipe', '.jpg': 'jpeg_pipe', '.jpeg': 'jpeg_pipe'}
AUDIO_FORMATS = {'.wav': 'wav', '.flac': 'flac', '.mp3': 'mp3', '.ogg': 'ogg'}


def ceil_div(n, d):
    return (n + d - 1) // d


def timeline(spans, fps):
    require(type(fps) is int and 1 <= fps <= 60 and RATE % fps == 0, 'invalid fps (must divide 48000)')
    tick = RATE // fps
    result = []
    start_frame = sample = 0
    for voice, gap, hold in spans:
        require(all(type(n) is int and n >= 0 for n in (voice, gap, hold)) and voice > 0, 'invalid sample span')
        voice_end = sample + voice
        hold_start = voice_end + gap
        end = hold_start + hold
        end_frame = ceil_div(end, tick)
        require(end_frame > start_frame, 'scene has no frame on the cumulative grid')
        require(end_frame * tick <= MAX_SAMPLES, 'timeline exceeds 4h')
        active = max(1, ceil_div(hold_start, tick) - start_frame)
        result.append({'start_frame': start_frame, 'end_frame': end_frame,
                       'frames': end_frame - start_frame, 'start_pts': start_frame * tick,
                       'end_pts': end_frame * tick, 'voice_start_sample': sample,
                       'voice_end_sample': voice_end, 'gap_samples': gap, 'end_hold_samples': hold,
                       'end_hold_start_sample': hold_start, 'motion_frames': active,
                       'alignment_error_samples': start_frame * tick - sample})
        start_frame, sample = end_frame, end
    return result


def box(rect):
    require(isinstance(rect, list) and len(rect) == 4 and all(type(n) is int for n in rect),
            'safe area and caption box require four basis-point coordinates')
    x, y, right, bottom = rect
    require(0 <= x < right <= 10000 and 0 <= y < bottom <= 10000, 'invalid safe area or caption box')
    return rect


def layout_check(layout):
    fields(layout, required={'safe_area', 'caption_box'}, label='subtitles')
    sx, sy, sr, sb = box(layout['safe_area'])
    x, y, right, bottom = box(layout['caption_box'])
    require(sx <= x < right <= sr and sy <= y < bottom <= sb, 'caption box outside safe area')


def subtitle(text, row, layout):
    require(isinstance(text, str) and len(text) <= 1000, 'invalid caption text')
    if text == '':
        return None
    require(all(line.strip() for line in text.split('\n'))
            and all(c == '\n' or (c.isprintable() and c not in '<>{}') for c in text), 'invalid caption text')
    layout_check(layout)
    start = ceil_div(row['voice_start_sample'], RATE // 1000)
    end = row['voice_end_sample'] // (RATE // 1000)
    require(start < end, 'caption shorter than SRT granularity')
    return {'start_ms': start, 'end_ms': end, 'text': text.strip()}


def fields(value, required, optional=(), label='plan'):
    require(isinstance(value, dict) and required <= value.keys() <= required.union(optional), f'invalid {label} fields')


def read_spec(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), 'duplicate plan field')
        return result

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def asset(root, name, formats):
    require(isinstance(name, str) and '..' not in Path(name).parts, 'relative dependency path without traversal required')
    path = local(root, name)
    candidate = root / name
    require(not any(p.is_symlink() for p in (candidate, *candidate.parents) if p.is_relative_to(root)),
            'dependency symlinks are not accepted')
    demuxer = formats.get(path.suffix.lower())
    require(demuxer is not None, 'unsupported dependency format')
    return path, {'path': name, 'demuxer': demuxer, **fingerprint(path)}


def fingerprint(path):
    return {'sha256': sha(path), 'bytes': path.stat().st_size}


def plan_inputs(path):
    spec = read_spec(path)
    fields(spec, {'contract_version', 'adapter', 'width', 'height', 'fps', 'scenes'}, {'subtitles', 'music'})
    require(spec['contract_version'] == VERSION and spec['adapter'] == ADAPTER, 'unsupported renderer contract or adapter')
    w, h, fps = (spec[k] for k in ('width', 'height', 'fps'))
    require(all(type(n) is int and 16 <= n <= 3840 and n % 2 == 0 for n in (w, h)), 'invalid dimensions')
    require(isinstance(spec['scenes'], list) and 1 <= len(spec['scenes']) <= 1000, 'invalid scene count')
    if 'subtitles' in spec:
        layout_check(spec['subtitles'])
    scenes = []
    seen = set()
    spans = []
    for scene in spec['scenes']:
        fields(scene, {'id', 'image', 'audio', 'expected_voice_samples'}, {'caption', 'motion', 'gap_ms', 'end_hold_ms'}, 'scene')
        sid = scene['id']
        require(isinstance(sid, str) and 0 < len(sid.strip()) <= 120 and sid not in seen, 'duplicate or invalid scene id')
        seen.add(sid)
        count = scene['expected_voice_samples']
        require(type(count) is int and 0 < count <= 3600 * RATE, 'invalid expected narration sample count')
        gap, hold = (scene.get(k, 0) for k in ('gap_ms', 'end_hold_ms'))
        require(all(type(n) is int and 0 <= n <= 10000 for n in (gap, hold)), 'invalid declared gap or end hold')
        spans.append((count, gap * (RATE // 1000), hold * (RATE // 1000)))
        motion = scene.get('motion', 'static')
        require(motion in MOTIONS, 'invalid motion')
        image, image_dep = asset(path.parent, scene['image'], IMAGE_FORMATS)
        voice, voice_dep = asset(path.parent, scene['audio'], AUDIO_FORMATS)
        scenes.append((sid, image, image_dep, voice, voice_dep, motion))
    timing = timeline(spans, fps)
    cues = [subtitle(s.get('caption', ''), row, spec.get('subtitles')) for s, row in zip(spec['scenes'], timing)]
    music_path = music_dep = gain = None
    if 'music' in spec:
        music = spec['music']
        fields(music, {'path'}, {'gain_db'}, 'music')
        gain = music.get('gain_db', -24)
        require(type(gain) in (int, float) and -60 <= gain <= -6, 'music gain must be -60..-6 dB')
        music_path, music_dep = asset(path.parent, music['path'], AUDIO_FORMATS)
    return spec, scenes, timing, [cue for cue in cues if cue], music_path, music_dep, gain


def toolchain():
    return {'contract_version': VERSION, 'adapter': ADAPTER,
            'implementation': {name: sha(Path(__file__).with_name(name)) for name in ('render_contract.py', 'production_render.py')},
            'tools': {name: {'version': subprocess.check_output([name, '-version'], text=True),
                             'binary_sha256': sha(shutil.which(name))} for name in ('ffmpeg', 'ffprobe')}}


def ff(*args):
    subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-n',
                    '-filter_threads', '1', '-filter_complex_threads', '1', *map(str, args)], check=True)


def media_info(path):
    return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)]))['streams']


def pcm_samples(path):
    with wave.open(str(path), 'rb') as stream:
        require((stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (RATE, 2, 2),
                'PCM must be stereo 16-bit at 48000 Hz')
        return stream.getnframes()


def make_voice(source, demuxer, output, expected):
    ff('-protocol_whitelist', 'file', '-f', demuxer, '-i', source, '-map', '0:a:0', '-vn', '-af', f'aresample={RATE}',
       '-ac', 2, '-c:a', 'pcm_s16le', output)
    require(pcm_samples(output) == expected, 'narration sample count differs from declared target (no trim or fill)')


def make_visual(source, demuxer, output, w, h, fps, motion, row):
    n = row['frames']
    active = row['motion_frames']
    progress = f'min(on/{active - 1},1)' if active > 1 else '0'
    zoom = {'static': '1', 'zoom_in': f'1+0.08*{progress}', 'zoom_out': f'1.08-0.08*{progress}'}.get(motion, '1.08')
    x = {'pan_left': f'(iw-iw/zoom)*(1-{progress})', 'pan_right': f'(iw-iw/zoom)*{progress}'}.get(motion, '(iw-iw/zoom)/2')
    vf = (f'scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},'
          f"zoompan=z='{zoom}':x='{x}':y='(ih-ih/zoom)/2':d={n}:s={w}x{h}:fps={fps},format=yuv420p")
    ff('-protocol_whitelist', 'file', '-f', demuxer, '-i', source, '-vf', vf, '-frames:v', n, '-an', '-c:v', 'libx264',
       '-preset', 'fast', '-crf', 19, '-bf', 0, '-threads', 2, '-video_track_timescale', RATE, output)
    video = media_info(output)[0]
    require(int(video.get('nb_frames', 0)) == n and video['time_base'] == f'1/{RATE}', 'visual layer frame count or time base mismatch')


@contextmanager
def lock_directories(paths):
    with ExitStack() as stack:
        for path in sorted({Path(p).resolve() for p in paths}):
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(f'render directory already in use: {path}') from exc
        yield


def json_file(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + '\n', encoding='utf-8')


def regular(path):
    return not path.is_symlink() and path.is_file()


def present(path):
    return path.exists() or path.is_symlink()


def verified_files(directory, files, names):
    return (isinstance(files, dict) and files.keys() == set(names)
            and all(regular(directory / name) and fingerprint(directory / name) == files[name] for name in names))


class Cache:
    def __init__(self, directory, runtime, assembly_only):
        self.directory = directory
        self.runtime = runtime
        self.assembly_only = assembly_only
        self.stats = {'hits': 0, 'built': 0, 'quarantined': 0}

    def obtain(self, layer, dependencies, names, build):
        manifest = {'schema_version': VERSION, 'layer': layer, 'toolchain_sha256': self.runtime,
                    'dependencies': dependencies}
        key = digest(manifest)
        target = self.directory / key
        receipt = target / 'receipt.json'
        if target.is_dir() and not target.is_symlink() and regular(receipt):
            try:
                record = json.loads(receipt.read_bytes())
                if (record['key'] == key and record['manifest'] == manifest
                        and verified_files(target, record['files'], names)):
                    self.stats['hits'] += 1
                    return key, target, record['files']
            except (ValueError, OSError, KeyError, TypeError):
                pass
        require(not self.assembly_only, f'assembly-only requires verified {layer} cache entry: {key}')
        with tempfile.TemporaryDirectory(dir=self.directory, prefix='.work-') as tmp:
            work = Path(tmp)
            build(work)
            files = {name: fingerprint(work / name) for name in names}
            json_file(work / 'receipt.json', {'key': key, 'manifest': manifest, 'files': files})
            if present(target):
                with tempfile.TemporaryDirectory(dir=self.directory, prefix='.slot-') as slot:
                    target.rename(self.directory / f'.quarantine-{key}-{Path(slot).name}')
                self.stats['quarantined'] += 1
            work.rename(target)
        self.stats['built'] += 1
        return key, target, files


def assert_asset(path, dependency):
    require(fingerprint(path) == {k: dependency[k] for k in ('sha256', 'bytes')}, 'input changed during render')


def render_layers(cache, scenes, timing, w, h, fps):
    lineage, visuals, voices = [], [], []
    for scene, row in zip(scenes, timing):
        sid, image, image_dep, voice, voice_dep, motion = scene
        count = row['voice_end_sample'] - row['voice_start_sample']

        def build_voice(work):
            make_voice(voice, voice_dep['demuxer'], work / 'voice.wav', count)
            assert_asset(voice, voice_dep)

        def build_visual(work):
            make_visual(image, image_dep['demuxer'], work / 'video.mp4', w, h, fps, motion, row)
            assert_asset(image, image_dep)

        vk, vd, vf = cache.obtain('narration', {'audio': voice_dep['sha256'], 'demuxer': voice_dep['demuxer'],
                                               'samples': count, **AUDIO_SETTINGS},
                                  ['voice.wav'], build_voice)
        ik, iv, vf_visual = cache.obtain('visual', {'image': image_dep['sha256'], 'demuxer': image_dep['demuxer'],
                                                     'width': w, 'height': h, 'fps': fps,
                                                     'motion': motion, 'frames': row['frames'], 'motion_frames': row['motion_frames']},
                                         ['video.mp4'], build_visual)
        scene_deps = {'visual_key': ik, 'narration_key': vk, 'visual_artifact': vf_visual['video.mp4'],
                      'narration_artifact': vf['voice.wav'], 'gap_samples': row['gap_samples'],
                      'end_hold_samples': row['end_hold_samples']}
        sk, _, _ = cache.obtain('scene', scene_deps, [], lambda _: None)
        lineage.append({'id': sid, 'scene_key': sk, **scene_deps, 'inputs': {'image': image_dep, 'narration': voice_dep}})
        visuals.append(iv / 'video.mp4')
        voices.append(vd / 'voice.wav')
    return lineage, visuals, voices


def srt_text(cues):
    return '\n'.join(f'{i}\n{stamp(cue["start_ms"])} --> {stamp(cue["end_ms"])}\n{cue["text"]}\n'
                     for i, cue in enumerate(cues, 1))


def narration_mix(output, voices, timing):
    raw_end = timing[-1]['voice_end_sample'] + timing[-1]['gap_samples'] + timing[-1]['end_hold_samples']
    tail = timing[-1]['end_pts'] - raw_end
    with wave.open(str(output), 'wb') as dest:
        dest.setparams((2, 2, RATE, 0, 'NONE', 'not compressed'))
        for path, row in zip(voices, timing):
            with wave.open(str(path), 'rb') as source:
                for chunk in iter(lambda: source.readframes(RATE), b''):
                    dest.writeframesraw(chunk)
            dest.writeframesraw(bytes(4 * (row['gap_samples'] + row['end_hold_samples'])))
        dest.writeframesraw(bytes(4 * tail))
    require(pcm_samples(output) == timing[-1]['end_pts'], 'unexpected assembled narration length')
    return tail


def normalize(work, music, music_dep, gain, total):
    loudnorm = f'loudnorm=I=-16:TP=-1.5:LRA=11,aresample={RATE}'
    if music is None:
        ff('-i', work / 'joined.wav', '-map', '0:a:0', '-af', loudnorm, '-ac', 2, '-c:a', 'pcm_s16le', work / 'normalized.wav')
    else:
        secs = total / RATE
        fade = min(1, secs / 2)
        graph = (f'[1:a]aresample={RATE},volume={gain}dB,atrim=end_sample={total},afade=t=out:st={secs-fade:.9f}:d={fade:.9f}[bg];'
                 f'[0:a][bg]amix=inputs=2:duration=first:normalize=0,{loudnorm}[mix]')
        ff('-i', work / 'joined.wav', '-protocol_whitelist', 'file', '-f', music_dep['demuxer'], '-stream_loop', '-1', '-i', music,
           '-filter_complex', graph, '-map', '[mix]', '-ac', 2, '-c:a', 'pcm_s16le', work / 'normalized.wav')
    post_samples = pcm_samples(work / 'normalized.wav')
    require(post_samples == total, 'loudnorm changed timeline length; refusing trim or fill')
    return post_samples


def mux(work, visuals, cues, tick):
    concat = work / 'video.txt'
    with concat.open('w', encoding='ascii') as listing:
        for i, source in enumerate(visuals):
            name = f'clip{i:05d}.mp4'
            try:
                os.link(source, work / name)
            except OSError:
                shutil.copyfile(source, work / name)
            listing.write(f"file '{name}'\n")
    args = ['-f', 'concat', '-safe', 1, '-i', concat, '-i', work / 'normalized.wav']
    if cues:
        args += ['-i', work / 'captions.srt']
    args += ['-map', '0:v:0', '-map', '1:a:0']
    if cues:
        args += ['-map', '2:s:0', '-c:s', 'mov_text']
    # Concat's microsecond offsets can drift at scene joins. With no B-frames packet order is presentation order.
    ff(*args, '-c:v', 'copy', '-bsf:v', f'setts=pts=N*{tick}:dts=N*{tick}:duration={tick}', '-c:a', 'aac',
       '-video_track_timescale', RATE, '-movie_timescale', RATE, '-movflags', '+faststart', work / 'master.mp4')


def video_pts(master, tick, frames):
    command = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts',
               '-of', 'csv=p=0', str(master)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as proc:
        count = 0
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                require(line.strip() == str(count * tick), f'video packet PTS mismatch at frame {count}')
                count += 1
        except ValueError:
            proc.kill()
            raise
        require(proc.wait() == 0 and count == frames, 'video packet count mismatch')
    return (count - 1) * tick


def aac_priming(master):
    data = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'a:0', '-read_intervals', '%+#1',
        '-show_packets', '-of', 'json', str(master),
    ]))
    packet, = data['packets']
    pts = int(packet['pts'])
    skip = [int(item['skip_samples']) for item in packet.get('side_data_list', [])
            if item.get('side_data_type') == 'Skip Samples']
    require(pts <= 0 and (pts == 0 and not skip or skip == [-pts]),
            'AAC priming metadata disagrees with first packet PTS')
    return pts, skip[0] if skip else 0


def decoded_aac_samples(master, duration):
    command = ['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'frame=pts,nb_samples',
               '-of', 'csv=p=0', str(master)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as proc:
        count = 0
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                pts, samples = line.strip().split(',')
                samples = int(samples)
                # A decoder may expose the rest of the final AAC-LC frame past the MP4 duration.
                require(pts == str(count) and count < duration and 0 < samples <= 1024,
                        'unexpected decoded AAC frame PTS or sample count')
                count += samples
        except ValueError:
            proc.kill()
            raise
        require(proc.wait() == 0 and count >= duration, 'decoded AAC does not cover the audio timeline')
    return count


def measure(master):
    result = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-xerror', '-i', str(master), '-map', '0:a:0',
                             '-af', 'loudnorm=print_format=json', '-f', 'null', '-'], check=True, capture_output=True, text=True)
    values = re.findall(r'\{\s*"input_i".*?\}', result.stderr, re.S)
    require(bool(values), 'missing loudness measurement')
    data = json.loads(values[-1])
    lufs, peak = float(data['input_i']), float(data['input_tp'])
    return {'integrated_lufs': lufs if math.isfinite(lufs) else None,
            'true_peak_dbtp': peak if math.isfinite(peak) else None}


def inspect(work, w, h, fps, timing, cues, post_samples, final_silence, layout):
    master = work / 'master.mp4'
    streams = media_info(master)
    require([s['codec_type'] for s in streams] == ['video', 'audio'] + (['subtitle'] if cues else []), 'unexpected mux streams')
    v, a = streams[:2]
    frames, total = timing[-1]['end_frame'], timing[-1]['end_pts']
    require((v['width'], v['height'], v['codec_name'], v['pix_fmt']) == (w, h, 'h264', 'yuv420p'), 'unexpected video format')
    require(v['time_base'] == f'1/{RATE}' and int(v['duration_ts']) == total and int(v['nb_frames']) == frames,
            'video timeline mismatch')
    audio_duration = int(a['duration_ts'])
    require(a['codec_name'] == 'aac' and a['profile'] == 'LC' and a['sample_rate'] == str(RATE) and a['channels'] == 2
            and a['time_base'] == f'1/{RATE}' and int(a['start_pts']) == 0 and audio_duration == total,
            'audio timeline or format mismatch')
    last_pts = video_pts(master, RATE // fps, frames)
    ff('-i', master, '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-')
    audio_decoded = decoded_aac_samples(master, audio_duration)
    audio_packet_start, audio_skip = aac_priming(master)
    if cues:
        extracted = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(master),
                                             '-map', '0:s:0', '-f', 'srt', '-'], text=True)
        require(streams[2]['codec_name'] == 'mov_text' and extracted.strip() == srt_text(cues).strip(), 'muxed subtitle timing or text mismatch')
    return {'timeline_time_base': f'1/{RATE}', 'timeline': timing, 'fps': fps, 'width': w, 'height': h,
            'video_frames': frames, 'last_video_pts': last_pts, 'duration_samples': total, 'av_decode_pass': True,
            'post_loudnorm_sample_rate': RATE, 'post_loudnorm_samples': post_samples, 'master_audio_sample_rate': RATE,
            'master_audio_stream_duration_samples': audio_duration, 'master_audio_decoded_samples': audio_decoded,
            'master_audio_first_packet_pts': audio_packet_start, 'master_audio_signaled_skip_samples': audio_skip,
            'master_audio_decoded_tail_samples': audio_decoded - audio_duration,
            'loudness_targets': {'integrated_lufs': -16, 'true_peak_dbtp': -1.5, 'lra_lu': 11},
            'loudness_measured': measure(master), 'final_quantization_silence_samples': final_silence,
            'subtitle_cues': len(cues), 'subtitle_timing': 'narration_span_not_word_aligned',
            'subtitle_placement': 'player_controlled' if cues else 'not_applicable', 'declared_subtitle_layout': layout}


def finish(stage, identity, mapping):
    require(stage.is_dir() and not stage.is_symlink() and regular(stage / 'ready.json'), 'invalid pending render directory')
    try:
        ready = json.loads((stage / 'ready.json').read_bytes())
        require(ready['identity'] == identity and verified_files(stage, ready['files'], mapping),
                'pending render identity or checksums differ; inspect without overwriting')
    except (KeyError, TypeError, OSError) as exc:
        raise ValueError('invalid pending render receipt') from exc
    for name, dst in mapping.items():
        if present(dst):
            require(name != 'master.mp4' and regular(dst) and fingerprint(dst) == ready['files'][name],
                    f'unrelated artifact exists: {dst.name}')
    for name, dst in mapping.items():
        if not present(dst):
            publish(stage / name, dst)
    data = json.loads((stage / 'report.json').read_bytes())
    shutil.rmtree(stage)
    return data


def render(plan_file, output, cache_dir, *, assembly_only=False):
    plan = Path(plan_file).resolve()
    out = Path(output).absolute()
    require(out.suffix.lower() == '.mp4' and out.parent.is_dir() and not present(out), 'new MP4 output required')
    out = out.parent.resolve() / out.name
    cache_root = Path(cache_dir).resolve()
    cache_root.mkdir(parents=True, exist_ok=True)
    mapping = {'captions.srt': out.with_suffix('.srt'), 'report.json': out.with_suffix('.render.json'),
               'creative.json': out.with_suffix('.creative.json'), 'master.mp4': out}
    stage = out.parent / f'.render-pending-{digest(out.name.casefold())}'
    with lock_directories([out.parent, cache_root]):
        require(not present(out), 'new MP4 output required')
        before = sha(plan)
        spec, scenes, timing, cues, music, music_dep, gain = plan_inputs(plan)
        require(sha(plan) == before, 'plan changed during preflight')
        runtime = toolchain()
        runtime_key = digest(runtime)
        identity = {'target': out.name, 'plan_sha256': before, 'toolchain_sha256': runtime_key,
                    'scene_inputs': [[image_dep, voice_dep] for _, _, image_dep, _, voice_dep, _ in scenes],
                    'music': music_dep}
        if present(stage):
            return finish(stage, identity, mapping)
        require(not any(present(p) for p in mapping.values()), 'unrelated sidecar exists without a pending render')
        cache = cache_root / 'render-v1'
        cache.mkdir(exist_ok=True)
        require(not cache.is_symlink() and cache.is_dir(), 'invalid cache directory')
        for directory in (out.parent, cache):
            require(shutil.disk_usage(directory).free > 100 * 1024**2, 'insufficient render disk space')
        cache_obj = Cache(cache, runtime_key, assembly_only)
        w, h, fps = (spec[k] for k in ('width', 'height', 'fps'))
        scene_lineage, visuals, voices = render_layers(cache_obj, scenes, timing, w, h, fps)
        with tempfile.TemporaryDirectory(dir=out.parent, prefix='.render-work-') as tmp:
            work = Path(tmp)
            silence = narration_mix(work / 'joined.wav', voices, timing)
            post_samples = normalize(work, music, music_dep, gain, timing[-1]['end_pts'])
            (work / 'captions.srt').write_text(srt_text(cues), encoding='utf-8')
            mux(work, visuals, cues, RATE // fps)
            technical = inspect(work, w, h, fps, timing, cues, post_samples, silence, spec.get('subtitles'))
            for _, image, image_dep, voice, voice_dep, _ in scenes:
                assert_asset(image, image_dep)
                assert_asset(voice, voice_dep)
            if music is not None:
                assert_asset(music, music_dep)
            require(sha(plan) == before, 'plan changed during render')
            lineage = {'plan_sha256': before, 'toolchain_sha256': runtime_key, 'scenes': scene_lineage,
                       'music': music_dep, 'music_gain_db': gain,
                       'artifacts': {'master': fingerprint(work / 'master.mp4'), 'captions': fingerprint(work / 'captions.srt'),
                                     'post_loudnorm_pcm': fingerprint(work / 'normalized.wav')}}
            creative = {'schema_version': VERSION, 'master_sha256': lineage['artifacts']['master']['sha256'],
                        'status': 'not_reviewed', 'requires_review': ['A/V semantic sync', 'listening', 'pacing',
                                                                      'subtitle accuracy and readability', 'actual safe areas']}
            json_file(work / 'creative.json', creative)
            report = {'contract_version': VERSION, 'adapter': ADAPTER, 'toolchain': runtime, 'lineage': lineage,
                      'technical': technical, 'cache': cache_obj.stats, 'creative_evidence': fingerprint(work / 'creative.json')}
            json_file(work / 'report.json', report)
            ready = work / 'ready'
            ready.mkdir()
            for name in mapping:
                (work / name).rename(ready / name)
            json_file(ready / 'ready.json', {'identity': identity, 'files': {name: fingerprint(ready / name) for name in mapping}})
            ready.rename(stage)
        return finish(stage, identity, mapping)
