#!/usr/bin/env python3
"""Local single-writer recovery records; no scheduler, network or task execution."""
import argparse, datetime as dt, re
from pathlib import Path
import studio

TERMINAL={'succeeded','blocked','exhausted','reconcile_required'}
LOCAL={'render','media_qa','pack_check','local_test'}

def transition(root,job,kind,event,input_sha256,now=None):
    studio.require(isinstance(job,str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}',job),'invalid job id')
    studio.require(kind in LOCAL|{'external_write'},'unknown job kind')
    studio.require(isinstance(input_sha256,str) and re.fullmatch(r'[0-9a-f]{64}',input_sha256),'input hash required')
    now=now or dt.datetime.now(dt.timezone.utc)
    studio.require(now.utcoffset() is not None,'timezone required')
    path=studio.safe(Path(root),job+'.json');root=Path(root);root.mkdir(parents=True,exist_ok=True)
    r=studio.load(path) if path.exists() else {'job':job,'kind':kind,'input_sha256':input_sha256,'attempts':0,'state':'new','history':[]}
    studio.require((r['kind'],r['input_sha256'])==(kind,input_sha256),'job identity/input changed; use a new job id')
    state=r['state'];studio.require(state not in TERMINAL,'terminal job; review before new job')
    if event=='start':
        studio.require(state in ('new','retry_wait'),'job already running; reconcile interrupted attempt')
        if state=='retry_wait':studio.require(now>=dt.datetime.fromisoformat(r['retry_at']),'retry not due')
        studio.require(r['attempts']<3,'retry budget exhausted');r['attempts']+=1;r['state']='running';r.pop('retry_at',None)
    else:
        studio.require(state=='running','no running attempt')
        if event=='success':r['state']='succeeded'
        elif event=='fatal':r['state']='blocked'
        elif event in ('interrupted','transient'):
            if kind=='external_write':r['state']='reconcile_required'
            elif r['attempts']>=3:r['state']='exhausted'
            else:
                r['state']='retry_wait';r['retry_at']=(now+dt.timedelta(seconds=30*2**(r['attempts']-1))).isoformat()
        else:raise ValueError('unknown event')
    r['history'].append({'event':event,'at':now.isoformat(),'state':r['state']});r['owner_attention']=r['state'] in {'blocked','exhausted','reconcile_required'}
    studio.save(path,r);return r

def main():
    p=argparse.ArgumentParser();p.add_argument('job');p.add_argument('kind',choices=sorted(LOCAL|{'external_write'}));p.add_argument('event',choices=['start','success','fatal','interrupted','transient']);p.add_argument('input_sha256');a=p.parse_args()
    try:studio.out(transition(studio.safe(studio.ROOT,'state/jobs'),a.job,a.kind,a.event,a.input_sha256))
    except (ValueError,KeyError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))
if __name__=='__main__':main()
