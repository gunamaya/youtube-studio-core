#!/usr/bin/env python3
"""Additive, episode-local provenance records. Never rewrites legacy assets.json."""
import argparse
import math
import re
from pathlib import Path
import studio

KINDS = {'image','voice','music','sfx','font','video','other'}
FIELDS = ('id','path','kind','provider','model','model_version','prompt','rights','rights_status','created_at','revision')

def validate(root, record):
    for key in FIELDS:
        studio.require(studio.text(record.get(key)), 'missing provenance '+key)
    studio.require(record['kind'] in KINDS, 'invalid asset kind')
    studio.require(record['rights_status'] in ('cleared','unknown','restricted'), 'invalid rights status')
    studio.require(record['rights_status'] != 'cleared' or record['rights'] != 'UNKNOWN', 'missing rights evidence')
    studio.require(record['id'] != 'UNKNOWN' and record['revision'] != 'UNKNOWN', 'asset identity must be known')
    for key in ('scenes','references'):
        value = record.get(key)
        studio.require(isinstance(value,list) and all(studio.text(v) for v in value) and len(value)==len(set(value)), 'invalid '+key)
    if record['kind'] in ('voice','image','video'):
        studio.require(record['scenes'], 'scene mapping required')
    if record['kind'] == 'voice':
        for key in ('voice_id','script_sha256','timing_source'):
            studio.require(studio.text(record.get(key)), 'missing voice '+key)
        studio.require(re.fullmatch(r'[a-f0-9]{64}',record['script_sha256']) is not None or record['script_sha256']=='UNKNOWN','invalid script hash')
        studio.require(record['timing_source'] in ('measured','estimated','UNKNOWN'),'invalid timing source')
        duration = record.get('duration_seconds')
        studio.require(type(duration) in (int,float) and math.isfinite(duration) and duration>0,'invalid audio duration')
    f = studio.safe(root,record['path'])
    studio.require(f.is_file() and f.stat().st_size>0,'missing asset')
    studio.require(record.get('sha256')==studio.digest(f),'asset hash mismatch')
    return record

def register(root, metadata):
    record = dict(metadata)
    record['sha256'] = studio.digest(studio.safe(root,record['path']))
    record.setdefault('created_at',studio.now())
    validate(root,record)
    ledger = studio.safe(root,'provenance.v2.json')
    data = studio.load(ledger) if ledger.exists() else []
    for old in data:
        validate(root,old)
        studio.require((old['id'],old['revision']) != (record['id'],record['revision']),'duplicate revision')
    # Revision files must be immutable; preserve old bytes and use a new path.
    studio.require(not any(x['path']==record['path'] and x['sha256']!=record['sha256'] for x in data),'revision path reused')
    data.append(record)
    studio.save(ledger,data)
    return record

def coverage(root, scene_plan):
    """Report missing coverage, unknown provenance, rights blockers; no fictional success."""
    data=studio.load(studio.safe(root,'provenance.v2.json'))
    expected=scene_plan['scenes']
    studio.require(isinstance(expected,list) and expected and all(studio.text(s) for s in expected) and len(expected)==len(set(expected)),'invalid scene plan')
    ids=set(); mapped={s:set() for s in expected};unknown=[];rights=[]
    # Plan explicitly pins the asset revisions intended for release.
    selected=scene_plan['selected']
    studio.require(isinstance(selected,list) and selected and all(isinstance(k,list) and len(k)==2 and all(studio.text(v) for v in k) for k in selected),'invalid selected revisions')
    picks={tuple(k) for k in selected}
    studio.require(len(picks)==len(selected),'duplicate selected revision')
    for r in data:
        validate(root,r);key=(r['id'],r['revision'])
        studio.require(key not in ids,'duplicate revision');ids.add(key)
        if key not in picks:continue
        for s in r['scenes']:
            studio.require(s in mapped,'unknown scene '+s);mapped[s].add(r['kind'])
        if r['rights_status']!='cleared':rights.append(list(key))
        for field in FIELDS+('voice_id','script_sha256','timing_source'):
            if r.get(field)=='UNKNOWN':unknown.append([*key,field])
        if r['kind']=='voice' and r['timing_source']=='estimated':unknown.append([*key,'timing_estimated'])
    studio.require(picks<=ids,'selected revision missing')
    missing={s:sorted({'image','voice'}-kinds) for s,kinds in mapped.items() if {'image','voice'}-kinds}
    return {'status':'BLOCKED' if missing or rights else 'REVIEW_UNKNOWN' if unknown else 'PASS','missing':missing,'rights_blockers':rights,'unknown':unknown}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['register','coverage']);p.add_argument('episode');p.add_argument('record');a=p.parse_args()
    try:
        root=studio.ep(a.episode);data=studio.load(studio.safe(root,a.record));studio.out(register(root,data) if a.command=='register' else coverage(root,data))
    except (ValueError,KeyError,TypeError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))
