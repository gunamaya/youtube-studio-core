#!/usr/bin/env python3
"""Hash selected production files before/after an additive shadow integration.
Does not copy media, credentials, or approval records; no destructive restoration.
"""
import argparse, json
from pathlib import Path
import studio

NAMES={'manifest.json','master.mp4','assets.json','continuity.json','captions.srt','thumbnail.png','release.json','qa.json','provenance.v2.json'}

def inventory(root,episodes):
    root=Path(root);result={}
    studio.require(isinstance(episodes,list) and episodes,'select episode IDs explicitly')
    for episode in episodes:
        import re
        studio.require(isinstance(episode,str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}',episode),'invalid episode ID')
        p=studio.safe(root,'episodes/'+episode);studio.require(p.is_dir(),'episode missing')
        for name in sorted(NAMES):
            f=studio.safe(p,name)
            if f.exists():studio.require(f.is_file(),'expected file');result[f.relative_to(root).as_posix()]=studio.digest(f)
    return {'schema_version':1,'episodes':sorted(set(episodes)),'files':result}

def compare(root,baseline):
    current=inventory(root,baseline['episodes']);old=baseline['files'];new=current['files']
    changed=sorted(k for k,v in old.items() if k in new and new[k]!=v);missing=sorted(set(old)-set(new));added=sorted(set(new)-set(old))
    return {'preserved':not changed and not missing,'changed':changed,'missing':missing,'added':added,'scope':'selected episode files only; no claim of full deployment rollback'}

def main():
    p=argparse.ArgumentParser();p.add_argument('root');p.add_argument('--episodes',nargs='+');p.add_argument('--compare');a=p.parse_args()
    try:
        if a.compare:studio.out(compare(a.root,studio.load(Path(a.compare))))
        else:studio.out(inventory(a.root,a.episodes))
    except (ValueError,KeyError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))
if __name__=='__main__':main()
