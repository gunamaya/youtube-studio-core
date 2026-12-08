#!/usr/bin/env python3
"""Deterministic source-anchored canon/fact index. Text sources only; no AI inference."""
import argparse
import re
from pathlib import Path
import studio

def index(root, spec):
    sources={}; locks=[]; conflicts=[]; seen={}
    for item in spec['sources']:
        sid=item['id'];studio.require(studio.text(sid) and sid not in sources,'duplicate source ID')
        f=studio.safe(root,item['path']);studio.require(f.is_file(),'missing source')
        lines=f.read_text(encoding='utf-8').splitlines()
        sources[sid]={'path':item['path'],'sha256':studio.digest(f),'lines':len(lines)}
    for lock in spec['locks']:
        for k in ('entity','field','value','scope','source_id','quote'):
            studio.require(studio.text(lock.get(k)),'missing lock '+k)
        source=sources[lock['source_id']]; start,end=lock['start_line'],lock['end_line']
        studio.require(type(start) is int and type(end) is int and 1<=start<=end<=source['lines'],'invalid anchor')
        lines=studio.safe(root,source['path']).read_text(encoding='utf-8').splitlines()
        studio.require(lock['quote'] in '\n'.join(lines[start-1:end]),'source quote mismatch')
        entry=dict(lock,source_sha256=source['sha256']); locks.append(entry)
        key=tuple(lock[k].strip().casefold() for k in ('scope','entity','field'))
        if key in seen and seen[key]['value']!=lock['value']:
            conflicts.append({'key':list(key),'left':seen[key],'right':entry})
        else:seen[key]=entry
    return {'schema_version':1,'sources':sources,'locks':locks,'conflicts':conflicts}

def search(root, data, query):
    for src in data['sources'].values():
        studio.require(studio.digest(studio.safe(root,src['path']))==src['sha256'],'stale canon index; rebuild')
    tokens=set(re.findall(r'\w+',query.casefold()));studio.require(tokens,'empty query')
    scored=[]
    for lock in data['locks']:
        hay=set(re.findall(r'\w+',' '.join(str(lock[k]) for k in ('entity','field','value','scope','quote')).casefold()))
        score=len(tokens&hay)
        if score:scored.append((score,lock))
    return {'conflicts':data['conflicts'],'matches':[x[1] for x in sorted(scored,key=lambda x:-x[0])]}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['build','search']);p.add_argument('episode');p.add_argument('value');a=p.parse_args()
    try:
        root=studio.ep(a.episode);dest=studio.safe(root,'canon.index.json')
        if a.command=='build':
            result=index(root,studio.load(studio.safe(root,a.value)));studio.save(dest,result);studio.out(result)
        else:studio.out(search(root,studio.load(dest),a.value))
    except (ValueError,KeyError,TypeError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))
