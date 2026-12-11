#!/usr/bin/env python3
"""Local, single-writer studio state machine. No network or external writes."""
import argparse, datetime as dt, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
SCHEMA_VERSION=2
MIN_FFMPEG_VERSION = (6, 1, 1)
STAGES={'research':['opportunity.md'],'brief':['brief.md','packaging.md'],'script':['script.md','continuity.json','script-approval.md'],'direction':['design.md','storyboard.md','styleframe-approval.md'],'audio':['audio-plan.md'],'assets':['asset-review.md','assets.json'],'render':['master.mp4','render-log.md'],'qa':['qa.json'],'package':['release.json','thumbnail.png','captions.srt']}
GATES='accuracy sync captions safe_zones overlap render_integrity audio rights'.split()
WEIGHTS=dict(art_direction=20,storytelling=20,illustration=15,motion=15,presentation=10,hook_pacing=10,composition=10)
ACTIONS=['upload_private','upload_unlisted','schedule','publish_public']
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def load(p): return json.loads(p.read_text())
def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=p.parent,delete=False,encoding='utf-8') as f:
        json.dump(obj,f,indent=2,ensure_ascii=False);f.write('\n');tmp=f.name
    os.replace(tmp,p)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def safe(base,rel):
    p=base/rel
    require(not Path(rel).is_absolute() and '..' not in Path(rel).parts,'unsafe path')
    require(p.resolve().is_relative_to(base.resolve()) and not any(x.is_symlink() for x in [p,*p.parents] if x!=base.parent),'symlink or outside root')
    return p
def text(v):return isinstance(v,str) and bool(v.strip())
def cfg():
    c=load(safe(ROOT,'config/channel.json'))
    for k in ['name','niche','audience','promise','language','owner_identity','timezone']: require(text(c.get(k)),f'missing config {k}')
    ZoneInfo(c['timezone']);require(c.get('profile') in ['anime-longform','science-shorts','general-explainer'],'unknown profile')
    require(type(c.get('creative_threshold')) in (int,float) and 0<=c['creative_threshold']<=100,'invalid creative threshold')
    require(type(c.get('budget_usd')) in (int,float) and c['budget_usd']>=0,'invalid budget')
    require(c.get('channel_id') is None or text(c['channel_id']),'invalid channel ID')
    require(type(c.get('external_writes')) is bool,'external_writes must be boolean')
    return c
def ep(id):
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}',id),'invalid episode id');return safe(ROOT,'episodes/'+id)
def is_strict(m):
    require(m.get('gate_policy') in (None,'strict-m3'),'unknown gate policy')
    return m.get('gate_policy')=='strict-m3'
def evidence(p,stage,strict=False):
    result={}
    for rel in STAGES[stage]:
        f=safe(p,rel);require(f.is_file() and f.stat().st_size>0,f'missing {rel}');result[rel]=digest(f)
    if strict:
        from strict_lifecycle import check_stage
        result.update(check_stage(p,stage))
    return result
def current(p,m):
    require(m.get('schema_version')==SCHEMA_VERSION,'legacy manifest; run migration planner')
    require(list(m['completed'])==list(STAGES)[:len(m['completed'])],'invalid stage sequence')
    for s,old in m['completed'].items():require(evidence(p,s,is_strict(m))==old,f'{s} evidence changed; reopen stage')
def continuity(p):
    a=load(safe(p,'continuity.json'));seen={}
    for lock in a['locks']:
        for k in ['entity','field','value','source']:require(text(lock.get(k)),f'bad continuity {k}')
        key=(lock['entity'],lock['field'],lock.get('scope','global'));require(key not in seen or seen[key]==lock['value'],f'conflicting lock {key}');seen[key]=lock['value']
        if not lock['source'].startswith('https://'):require(safe(p,lock['source']).is_file(),'missing local source')
        require(text(lock.get('anchor')),'missing source anchor')
    require(all(x.get('status')=='resolved' and text(x.get('owner_reference')) for x in a['conflicts']),'unresolved canon/fact conflict')
    return len(seen)
def assets(p):
    a=load(safe(p,'assets.json'));require(isinstance(a,list) and a,'no registered assets')
    ids=set()
    for x in a:
        for k in ['id','path','sha256','prompt','provider','model','rights','created_at']:require(text(x.get(k)),f'asset missing {k}')
        require(x['id'] not in ids,'duplicate asset ID');ids.add(x['id']);require(isinstance(x.get('references'),list),'invalid references')
        require(digest(safe(p,x['path']))==x['sha256'],'asset hash mismatch')
    return len(a)
def qa_evidence(p,q):
    require(q.get('master_sha256')==digest(safe(p,'master.mp4')),'QA not bound to current master')
    require(text(q.get('review_run_reference')),'missing review run reference')
    for section in ('technical','creative'):
        for k,item in q[section].items():
            refs=item.get('artifacts')
            require(isinstance(refs,list) and refs,f'missing evidence artifacts: {k}')
            for ref in refs:
                f=safe(p,ref['path']);require(f.is_file() and f.stat().st_size>0 and digest(f)==ref['sha256'],f'evidence artifact mismatch: {k}')
                require(f.name not in ('qa.json','manifest.json'),'self-referential QA evidence')

def qa(p,c):
    q=load(safe(p,'qa.json'));require(text(q.get('producer')) and text(q.get('reviewer')) and q['producer'].strip().casefold()!=q['reviewer'].strip().casefold(),'independent reviewer required')
    for k in GATES:
        g=q['technical'][k];require(g.get('pass') is True and text(g.get('evidence')),f'technical gate failed {k}')
    score=0
    for k,w in WEIGHTS.items():
        x=q['creative'][k];v=x.get('score');require(type(v) in (int,float) and 0<=v<=100 and text(x.get('evidence')),f'invalid creative {k}');score+=w*v/100
    qa_evidence(p,q)
    require(score>=c['creative_threshold'],f'creative score {score:.2f} below threshold');return round(score,2)
def release(p,c):
    x=load(safe(p,'release.json'));require(text(c.get('channel_id')) and x.get('channel_id')==c['channel_id'],'channel mismatch or not configured')
    for k in ['title','description','license']:require(text(x.get(k)),f'release missing {k}')
    for k in ['audience_made_for_kids','synthetic_disclosure']:require(type(x.get(k)) is bool,f'release decision missing {k}')
    require(x.get('privacy') in ['private','unlisted','public'],'invalid privacy')
    if x.get('release_at') is not None:require(dt.datetime.fromisoformat(x['release_at']).utcoffset() is not None,'release time needs offset')
    return x
def fingerprint(p,m,c):
    current(p,m);require(set(m['completed'])==set(STAGES),'package incomplete');continuity(p);assets(p);qa(p,c);release(p,c)
    return hashlib.sha256(json.dumps({'evidence':m['completed'],'config':c},sort_keys=True).encode()).hexdigest()
def out(obj):print(json.dumps(obj,indent=2,ensure_ascii=False))


def check_media_versions(executables):
    minimum = ".".join(map(str, MIN_FFMPEG_VERSION))
    for name in ("ffmpeg", "ffprobe"):
        path = executables[name]
        if path is None:
            continue
        try:
            result = subprocess.run([path, "-version"], capture_output=True, text=True,
                                    check=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"cannot check {name} version at {path}: {exc}") from exc
        version_line = result.stdout.partition("\n")[0]
        match = re.match(
            rf"{name} version n?(\d+)\.(\d+)(?:\.(\d+))?(?=[\s.-]|$)", version_line
        )
        require(match, f"unrecognized {name} version at {path}: {version_line!r}")
        version = tuple(int(part or 0) for part in match.groups())
        require(version >= MIN_FFMPEG_VERSION,
                f"{name} {'.'.join(map(str, version))} at {path} is below the tested minimum "
                f"{minimum}. Install FFmpeg and ffprobe {minimum} or newer for local rendering.")


def main():
    a=argparse.ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
    for k in ['doctor','verify','check-config']:sub.add_parser(k)
    for k in ['new','status','advance','reopen','continuity','asset','approve','preflight','checkpoint','rollback']:
        s=sub.add_parser(k);s.add_argument('episode')
        if k=='new':s.add_argument('--legacy-shadow',action='store_true')
        if k=='rollback':s.add_argument('checkpoint_sha256');s.add_argument('--apply',action='store_true')
        if k in ['advance','reopen']:s.add_argument('stage',choices=list(STAGES))
        if k=='asset':s.add_argument('record',help='JSON metadata relative to episode; hash added automatically')
        if k in ['approve','preflight']:
            s.add_argument('--action',required=True,choices=ACTIONS)
            s.add_argument('--video-id')
        if k=='approve':s.add_argument('--owner-reference',required=True);s.add_argument('--fingerprint',required=True);s.add_argument('--expires-at')
    s=sub.add_parser('fingerprint');s.add_argument('episode')
    x=a.parse_args()
    if x.cmd=='doctor':
        executables = {name: shutil.which(name) for name in
                       ('ffmpeg', 'ffprobe', 'node', 'npm', 'chromium', 'google-chrome', 'git')}
        check_media_versions(executables)
        out({'python':sys.version.split()[0],'free_bytes':shutil.disk_usage(ROOT).free,'executables':executables,'muse_vault_helper':Path('/opt/muse/skills/custom-connector-setup/bin/dynamic_credentials.py').is_file(),'provider_capabilities':'UNKNOWN until tested'})
        return
    if x.cmd=='verify':
        n=0
        for line in (ROOT/'checksums.sha256').read_text().splitlines():
            h,f=line.split('  ',1);require(digest(safe(ROOT,f))==h,f'checksum mismatch {f}');n+=1
        out({'verified_files':n});return
    c=cfg()
    if x.cmd=='check-config':out({'valid':True,'profile':c['profile']});return
    p=ep(x.episode);mp=safe(p,'manifest.json')
    if x.cmd=='new':
        p.mkdir(parents=True,exist_ok=False);save(mp,{'id':x.episode,'schema_version':SCHEMA_VERSION,**({} if x.legacy_shadow else {'gate_policy':'strict-m3'}),'completed':{},'history':[{'event':'created','at':now()}]});save(p/'assets.json',[]);save(p/'continuity.json',{'locks':[],'conflicts':[]});out({'created':str(p)});return
    m=load(mp)
    require(m.get('schema_version')==SCHEMA_VERSION,'legacy manifest; run migration planner')
    strict=is_strict(m)
    if x.cmd in ('checkpoint','rollback'):
        import strict_lifecycle as gates
        out(gates.checkpoint(p,m) if x.cmd=='checkpoint' else gates.rollback(p,m,x.checkpoint_sha256,x.apply));return
    if x.cmd=='status':
        stale=[]
        for s in m['completed']:
            try:require(evidence(p,s,strict)==m['completed'][s],'changed')
            except (ValueError,KeyError,TypeError,OSError):stale.append(s)
        out({'episode':m['id'],'channel':c['name'],'completed':list(m['completed']),'next':next((s for s in STAGES if s not in m['completed']),None),'stale':stale,'gate_policy':m.get('gate_policy','legacy'),'recovery_stage':stale[0] if stale else None,'history':m['history']});return
    if x.cmd=='continuity':out({'locks':continuity(p)});return
    if x.cmd=='asset':
        require('assets' not in m['completed'],'reopen assets first');a=load(safe(p,'assets.json'));v=load(safe(p,x.record));v['sha256']=digest(safe(p,v['path']));v.setdefault('created_at',now())
        for k in ['id','path','prompt','provider','model','rights']:require(text(v.get(k)),f'asset missing {k}')
        require(isinstance(v.get('references'),list),'references list required');require(not any(i['id']==v['id'] for i in a),'duplicate ID');a.append(v);save(p/'assets.json',a);out(v);return
    if x.cmd=='reopen':
        require(x.stage in m['completed'],'stage not complete');i=list(STAGES).index(x.stage);m['completed']={s:v for s,v in m['completed'].items() if list(STAGES).index(s)<i};m['history'].append({'event':'reopened','stage':x.stage,'at':now()});save(mp,m);out(m);return
    if x.cmd=='advance':
        current(p,m);require(x.stage==next((s for s in STAGES if s not in m['completed']),None),'stage out of order')
        ev=evidence(p,x.stage,strict)
        if x.stage=='script':continuity(p)
        if x.stage=='assets':assets(p)
        if x.stage=='qa':qa(p,c)
        if x.stage=='package':release(p,c)
        m['completed'][x.stage]=ev;m['history'].append({'event':'advanced','stage':x.stage,'at':now()});save(mp,m);out(m);return
    fp=fingerprint(p,m,c)
    if x.cmd=='fingerprint':out({'fingerprint':fp});return
    require(c['external_writes'],'external writes disabled in channel config')
    if x.action=='schedule':
        r=release(p,c);require(r['privacy']=='private' and r.get('release_at'),'schedule requires private video and exact release time');require(dt.datetime.fromisoformat(r['release_at'])>dt.datetime.now(dt.timezone.utc),'schedule must be in future')
    if x.action=='upload_private':require(release(p,c)['privacy']=='private','release privacy mismatch')
    if x.action=='upload_unlisted':require(release(p,c)['privacy']=='unlisted','release privacy mismatch')
    if x.action=='publish_public':require(release(p,c)['privacy']=='public','release privacy mismatch')
    if x.cmd=='approve':
        require(x.fingerprint==fp and text(x.owner_reference),'wrong fingerprint or missing owner consent reference')
        rec={'event':'approval_recorded','action':x.action,'fingerprint':fp,'owner':c['owner_identity'],'owner_reference':x.owner_reference,'at':now()}
        if strict:
            from strict_lifecycle import record_receipt
            rec.update(record_receipt(p,c,fp,x.action,x.video_id,x.owner_reference,x.expires_at))
        m['history'].append(rec);save(mp,m);out(rec);return
    if x.cmd=='preflight':
        history=m['history'];last=max((i for i,v in enumerate(history) if v['event']=='reopened'),default=-1)
        require(any(v.get('event')=='approval_recorded' and v.get('action')==x.action and v.get('fingerprint')==fp and v.get('owner')==c['owner_identity'] for v in history[last+1:]),'no current action approval record')
        if strict:
            from strict_lifecycle import validate_receipt
            validate_receipt(p,c,fp,x.action,x.video_id,history[last+1:])
        out({'local_preflight':'PASS','gate_policy':m.get('gate_policy','legacy'),'external_write_authorized':False,'fingerprint':fp,'action':x.action,'external_write_performed':False,'required_next':'independently verify owner consent and live channel identity; manual or authorized route only'})
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as e:print('BLOCKED: '+str(e),file=sys.stderr);sys.exit(2)
