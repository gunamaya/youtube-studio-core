#!/usr/bin/env python3
"""Validate provider-supplied word/segment timing against exact audio bytes.
Does not transcribe or independently establish timestamp accuracy.
"""
import argparse, json, math
from pathlib import Path
from production_render import duration, sha, stamp, require, publish
import tempfile


def validate(audio, record):
    actual=duration(audio)
    require(record['audio_sha256']==sha(audio),'audio hash mismatch')
    require(record['timing_kind'] in ('provider_measured','estimated'),'unknown timing kind')
    require(isinstance(record['provider'],str) and record['provider'].strip(),'provider required')
    require(isinstance(record['model'],str) and record['model'].strip(),'model required')
    require(record['granularity'] in ('word','segment'),'invalid granularity')
    previous=0.; cues=[]
    for cue in record['cues']:
        start,end=cue['start'],cue['end']; text=cue['text']
        require(type(start) in (float,int) and type(end) in (float,int) and math.isfinite(start) and math.isfinite(end) and previous<=start<end<=actual+0.001,'invalid or overlapping timing')
        require(isinstance(text,str) and text.strip() and '\n\n' not in text and '\r' not in text,'invalid cue')
        a,b=round(start*1000),round(min(end,actual)*1000);require(b>a,'sub-millisecond cue')
        cues.append(f'{len(cues)+1}\n{stamp(a)} --> {stamp(b)}\n{text.strip()}\n');previous=end
    require(cues,'empty timing')
    return {'duration_seconds':actual,'cue_count':len(cues),'timing_kind':record['timing_kind'],'granularity':record['granularity'],'independently_verified':False},'\n'.join(cues)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('audio');p.add_argument('record');p.add_argument('output');a=p.parse_args()
    stats,srt=validate(Path(a.audio),json.loads(Path(a.record).read_text()));out=Path(a.output)
    require(not out.exists() and not out.is_symlink(),'output exists')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        f=Path(tmp)/'captions.srt';f.write_text(srt);publish(f,out)
    print(json.dumps(stats,indent=2))
