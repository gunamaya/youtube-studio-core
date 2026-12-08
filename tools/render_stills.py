#!/usr/bin/env python3
"""Reference local render adapter, hard cuts only; no network or overwrite."""
import json,math,sys,subprocess,tempfile,shutil
from pathlib import Path

def run(*args):subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n',*map(str,args)],check=True)
def main():
    plan=Path(sys.argv[1]).resolve();out=Path(sys.argv[2]).resolve();assert not out.exists(),'output exists';assert out.parent.is_dir(),'output parent missing'
    p=json.loads(plan.read_text());w,h,fps=[p[k] for k in ('width','height','fps')];assert all(type(n)==int for n in (w,h,fps)) and 16<=w<=3840 and 16<=h<=3840 and w%2==h%2==0 and 1<=fps<=60
    assert p['scenes'] and shutil.disk_usage(out.parent).free>100*1024**2,'no scenes or low disk'
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.studio-render-') as tmp:
        t=Path(tmp);segments=[]
        for i,s in enumerate(p['scenes']):
            image,audio=[(plan.parent/s[k]).resolve() for k in ('image','audio')];assert image.is_relative_to(plan.parent) and audio.is_relative_to(plan.parent) and image.is_file() and audio.is_file(),'invalid input'
            dur=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(audio)],text=True));gap=float(s.get('gap',0));assert math.isfinite(dur) and 0<dur<=3600 and 0<=gap<=10
            frames=math.ceil((dur+gap)*fps);secs=frames/fps;motion=s.get('motion','static');assert motion in ('static','zoom')
            z='1' if motion=='static' else f'1+0.06*on/{max(frames-1,1)}'
            vf=f'scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z={z}:x=iw/2-iw/zoom/2:y=ih/2-ih/zoom/2:d={frames}:s={w}x{h}:fps={fps},format=yuv420p'
            seg=t/f'{i:05d}.mp4';run('-i',image,'-i',audio,'-vf',vf,'-af','apad','-t',f'{secs:.8f}','-c:v','libx264','-preset','fast','-crf',19,'-threads',2,'-c:a','aac','-ar',48000,'-ac',2,seg);segments.append(seg)
        (t/'concat.txt').write_text(''.join(f"file '{s.name}'\n" for s in segments));run('-f','concat','-safe','1','-i',t/'concat.txt','-c','copy','-movflags','+faststart',t/'master.mp4');shutil.copyfile(t/'master.mp4',out)
    print(out)
if __name__=='__main__':main()
