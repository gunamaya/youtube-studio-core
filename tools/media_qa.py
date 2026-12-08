#!/usr/bin/env python3
"""Objective media diagnostics. No creative, fact, or listening approval implied."""
import argparse,json,math,re,subprocess
from pathlib import Path
from production_render import probe,sha,require


def srt_check(path, max_seconds):
    raw=Path(path).read_text(encoding='utf-8-sig').strip(); last=0; count=0
    if not raw: return {'cues':0,'valid':False}
    def ms(t):
        h,m,s,x=map(int,re.split('[:,]',t));require(m<60 and s<60,'invalid time');return ((h*60+m)*60+s)*1000+x
    try:
        for block in re.split(r'\n\s*\n',raw):
            lines=block.splitlines();require(len(lines)>=3 and lines[0]==str(count+1),'invalid cue index')
            match=re.fullmatch(r'(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})',lines[1]);require(match,'invalid cue syntax')
            a,b=map(ms,match.groups());require(last<=a<b<=max_seconds*1000+1,'cue outside timeline or overlaps');require(any(x.strip() for x in lines[2:]),'empty cue');last=b;count+=1
        return {'cues':count,'valid':True,'last_end_ms':last}
    except ValueError as e:return {'cues':count,'valid':False,'reason':str(e)}


def inspect(path, width, height, fps, seconds, captions=None, tolerance=.15):
    data=probe(path); streams=data['streams'];v=next((s for s in streams if s['codec_type']=='video'),{});a=next((s for s in streams if s['codec_type']=='audio'),{});d=float(data['format']['duration']);num,den=map(int,v.get('avg_frame_rate','0/1').split('/'))
    checks={'resolution':(v.get('width'),v.get('height'))==(width,height),'fps':den>0 and abs(num/den-fps)<.01,'h264':v.get('codec_name')=='h264','aac':a.get('codec_name')=='aac','duration':abs(d-seconds)<=tolerance,'audio_48khz':a.get('sample_rate')=='48000'}
    # Full decode, including audio; not just metadata.
    r=subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(path),'-map','0:v:0','-map','0:a:0','-f','null','-'],capture_output=True,text=True);checks['decode']=r.returncode==0
    r=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-i',str(path),'-map','0:a:0','-af','loudnorm=print_format=json','-f','null','-'],capture_output=True,text=True)
    matches=re.findall(r'\{\s*"input_i".*?\}',r.stderr,re.S);loud=json.loads(matches[-1]) if r.returncode==0 and matches else {};checks['loudness_measured']=bool(loud) and math.isfinite(float(loud['input_i'])) and math.isfinite(float(loud['input_tp']))
    srt=srt_check(captions,d) if captions else None
    if srt is not None:checks['srt_structure']=srt['valid']
    return {'master_sha256':sha(path),'duration_seconds':d,'checks':checks,'technical_subset_pass':all(checks.values()),'loudness':loud,'captions':srt,'not_evaluated':['creative quality','caption semantic accuracy','word sync','human listening','visual safe zones','fact accuracy','rights']}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('master');p.add_argument('--width',type=int,required=True);p.add_argument('--height',type=int,required=True);p.add_argument('--fps',type=int,required=True);p.add_argument('--seconds',type=float,required=True);p.add_argument('--captions');a=p.parse_args();r=inspect(a.master,a.width,a.height,a.fps,a.seconds,a.captions);print(json.dumps(r,indent=2));raise SystemExit(0 if r['technical_subset_pass'] else 1)
