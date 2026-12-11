#!/usr/bin/env python3
"""Offline single-writer stills renderer; immutable outputs, per-scene verified cache.
Use trusted local media. No downloads, external writes or implicit installs.
"""
import argparse, hashlib, json, math, os, shutil, subprocess, tempfile, time
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def local(root, name):
    require(isinstance(name, str) and not Path(name).is_absolute(), 'relative input path required')
    p = (root / name).resolve()
    require(p.is_relative_to(root) and p.is_file(), 'invalid input path')
    return p


def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)], text=True))


def duration(path):
    p = probe(path)
    require(any(s['codec_type']=='audio' for s in p['streams']), 'missing audio stream')
    d = float(p['format']['duration'])
    require(math.isfinite(d) and 0 < d <= 3600, 'invalid audio duration')
    return d


def ff(*args):
    subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n','-filter_threads','1','-filter_complex_threads','1',*map(str,args)], check=True)


def publish(src, dst):
    # Atomic exclusive creation on the same filesystem; never replace a master.
    os.link(src, dst)


def stamp(ms):
    s, ms = divmod(ms, 1000); m, s = divmod(s,60); h,m = divmod(m,60)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'


def render(plan_file, output, cache_dir):
    started = time.monotonic(); plan_file = Path(plan_file).resolve(); root = plan_file.parent
    out = Path(output).absolute(); cache = Path(cache_dir).resolve()
    require(out.suffix.lower()=='.mp4' and out.parent.is_dir() and not out.exists() and not out.is_symlink(), 'new MP4 output required')
    report = out.with_suffix('.render.json'); captions = out.with_suffix('.srt')
    require(not report.exists() and not captions.exists() and not report.is_symlink() and not captions.is_symlink(), 'sidecar exists')
    plan_hash=sha(plan_file); p = json.loads(plan_file.read_text()); w,h,fps = (p[k] for k in ('width','height','fps'))
    require(all(type(x)==int for x in (w,h,fps)) and 16<=w<=3840 and 16<=h<=3840 and w%2==h%2==0 and 1<=fps<=60 and 48000%fps==0,'invalid dimensions or fps (must divide 48000)')
    require(isinstance(p['scenes'],list) and 0<len(p['scenes'])<=1000, 'invalid scene count')
    require(shutil.disk_usage(out.parent).free>100*1024**2,'insufficient output disk')
    cache.mkdir(parents=True,exist_ok=True); require(shutil.disk_usage(cache).free>100*1024**2,'insufficient cache disk')
    runtime = subprocess.check_output(['ffmpeg','-version'],text=True)
    # Include implementation hash so a filter/code change invalidates the cache.
    version = digest([runtime,sha(__file__)])
    rows=[]; ids=set(); frame=0; used=0; srt=[]
    music = p.get('music'); music_path=None; music_hash=None
    if music is not None:
        music_path=local(root,music['path']); duration(music_path); music_hash=sha(music_path)
        gain=float(music.get('gain_db',-24)); require(math.isfinite(gain) and -60<=gain<=-6,'music gain must be -60..-6 dB')
    for i,s in enumerate(p['scenes']):
        sid=s['id']; require(isinstance(sid,str) and sid.strip() and sid not in ids,'duplicate/invalid scene id'); ids.add(sid)
        img,aud=local(root,s['image']),local(root,s['audio']); d=duration(aud); gap=float(s.get('gap',0))
        require(math.isfinite(gap) and 0<=gap<=10,'invalid gap')
        n=math.ceil((d+gap)*fps); require(n>0 and frame+n<=fps*14400,'duration exceeds 4h')
        motion=s.get('motion','static'); require(motion in ('static','zoom_in','zoom_out','pan_left','pan_right'),'invalid motion')
        text=s.get('caption',''); require(isinstance(text,str) and '\n\n' not in text and '\r' not in text and len(text)<=1000,'invalid scene caption')
        spec={'runtime':version,'image':sha(img),'audio':sha(aud),'frames':n,'width':w,'height':h,'fps':fps,'motion':motion}
        key=digest(spec); target=cache/key; target.mkdir(exist_ok=True)
        require(not target.is_symlink() and target.is_dir(),'invalid cache entry')
        v,a,m=(target/x for x in ('video.mp4','voice.wav','receipt.json'))
        hit=False
        try:
            rec=json.loads(m.read_text()); hit=(rec=={'key':key,'video':sha(v),'audio':sha(a)} and not any(x.is_symlink() for x in (v,a,m)))
        except (OSError,ValueError): pass
        if not hit:
            # Never delete a corrupt cache; preserve it in a new namespace.
            if any(x.exists() or x.is_symlink() for x in (v,a,m)):
                target=Path(tempfile.mkdtemp(prefix=key+'-repair-',dir=cache));v,a,m=(target/x for x in ('video.mp4','voice.wav','receipt.json'))
            with tempfile.TemporaryDirectory(dir=target,prefix='.work-') as tmp:
                t=Path(tmp); progress=f'on/{max(1,n-1)}'; z={'static':'1','zoom_in':f'1+0.08*{progress}','zoom_out':f'1.08-0.08*{progress}'}.get(motion,'1.08')
                x={'pan_left':f'(iw-iw/zoom)*(1-{progress})','pan_right':f'(iw-iw/zoom)*{progress}'}.get(motion,'(iw-iw/zoom)/2')
                vf=f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='{z}':x='{x}':y='(ih-ih/zoom)/2':d={n}:s={w}x{h}:fps={fps},format=yuv420p"
                ff('-i',img,'-vf',vf,'-frames:v',n,'-an','-c:v','libx264','-preset','fast','-crf',19,'-threads',2,t/'video.mp4')
                ff('-i',aud,'-map','0:a:0','-af',f'aresample=48000,apad,atrim=end_sample={n*(48000//fps)}','-ac',2,'-ar',48000,'-c:a','pcm_s16le',t/'voice.wav')
                require(sha(img)==spec['image'] and sha(aud)==spec['audio'],'input changed during render')
                (t/'receipt.json').write_text(json.dumps({'key':key,'video':sha(t/'video.mp4'),'audio':sha(t/'voice.wav')}))
                for f in (v,a,m): publish(t/f.name,f)
        else: used+=1
        require(sha(img)==spec['image'] and sha(aud)==spec['audio'],'input changed during render')
        rows.append({'id':sid,'start_frame':frame,'frames':n,'audio_duration_seconds':d,'key':key,'cache_hit':hit,'image_sha256':spec['image'],'audio_sha256':spec['audio'],'video':v,'audio':a})
        if text.strip():
            start=round(frame/fps*1000); end=round((frame/fps+d)*1000)
            require(end>start,'caption too short'); srt.append(f'{len(srt)+1}\n{stamp(start)} --> {stamp(end)}\n{text.strip()}\n')
        frame+=n
    secs=frame/fps
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.studio-master-') as tmp:
        t=Path(tmp)
        # Hardlink to controlled filenames; fallback copies across devices.
        for i,row in enumerate(rows):
            for k,ext in [('video','mp4'),('audio','wav')]:
                dst=t/f'{k}{i:05d}.{ext}'
                try: os.link(row[k],dst)
                except OSError: shutil.copyfile(row[k],dst)
        for k,ext in [('video','mp4'),('audio','wav')]:
            (t/f'{k}.txt').write_text(''.join(f"file '{k}{i:05d}.{ext}'\n" for i in range(len(rows))))
        ff('-f','concat','-safe',1,'-i',t/'video.txt','-c','copy',t/'visual.mp4')
        ff('-f','concat','-safe',1,'-i',t/'audio.txt','-c','copy',t/'voice.wav')
        (t/'captions.srt').write_text('\n'.join(srt),encoding='utf-8')
        args=['-i',t/'visual.mp4','-i',t/'voice.wav']; ai=2
        if music_path:
            args+=['-stream_loop','-1','-i',music_path];ai+=1
            fade=min(1.0,secs/2); args+=['-filter_complex',f'[2:a]volume={gain}dB,atrim=duration={secs},afade=t=out:st={secs-fade}:d={fade}[music];[1:a][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1[mix]','-map','0:v:0','-map','[mix]']
        else: args+=['-map','0:v:0','-map','1:a:0']
        # Input options must precede filters; put subtitle input at the front of output options.
        if srt:
            idx=args.index('-filter_complex') if music_path else args.index('-map')
            args[idx:idx]=['-i',t/'captions.srt'];args+=['-map',f'{ai}:s:0','-c:s','mov_text']
        ff(*args,'-c:v','copy','-c:a','aac','-ar',48000,'-ac',2,'-t',f'{secs:.9f}','-movflags','+faststart',t/'master.mp4')
        info=probe(t/'master.mp4'); actual=float(info['format']['duration']); require(abs(actual-secs)<=max(.1,2/fps),'master duration mismatch')
        require(not music_path or sha(music_path)==music_hash,'music changed during render')
        for row in rows:
            row.pop('video');row.pop('audio')
        require(sha(plan_file)==plan_hash,'plan changed during render')
        data={'plan_sha256':plan_hash,'runtime':runtime.splitlines()[0],'master_sha256':sha(t/'master.mp4'),'duration_seconds':actual,'planned_seconds':secs,'fps':fps,'width':w,'height':h,'scenes':rows,'cache_hits':used,'wall_seconds':round(time.monotonic()-started,3),'cache_bytes':sum(f.stat().st_size for f in cache.rglob('*') if f.is_file() and not f.is_symlink()),'output_bytes':(t/'master.mp4').stat().st_size,'music_sha256':music_hash,'caption_timing':'scene_audio_duration_not_word_alignment'}
        (t/'report.json').write_text(json.dumps(data,indent=2)+'\n')
        # Single-writer contract: sidecars published first, master last as completion marker.
        publish(t/'report.json',report);publish(t/'captions.srt',captions);publish(t/'master.mp4',out)
    return data


if __name__=='__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('plan')
    ap.add_argument('output')
    ap.add_argument('--cache', required=True)
    ap.add_argument('--render-contract', choices=['1.0'], help='opt in to the offline versioned renderer')
    ap.add_argument('--assembly-only', action='store_true', help='reuse verified layers; never rebuild them')
    a = ap.parse_args()
    if a.render_contract:
        from render_contract import render as render_versioned

        result = render_versioned(a.plan, a.output, a.cache, assembly_only=a.assembly_only)
    else:
        if a.assembly_only:
            ap.error('--assembly-only requires --render-contract 1.0')
        result = render(a.plan, a.output, a.cache)
    print(json.dumps(result, indent=2))
