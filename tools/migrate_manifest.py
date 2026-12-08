#!/usr/bin/env python3
"""Plan a v1 manifest migration. Explicit apply, backup, never imports old approvals."""
import argparse, copy, json, os, sys
from pathlib import Path
import studio


def plan(p):
    m=studio.load(studio.safe(p,'manifest.json'))
    studio.require(m.get('schema_version',1)==1,'only legacy v1 manifests supported')
    studio.require(m.get('id')==p.name,'episode ID mismatch')
    completed=m['completed'];studio.require(isinstance(completed,dict) and list(completed)==list(studio.STAGES)[:len(completed)],'invalid legacy stage sequence')
    retained={};reason='QA and packaging must be revalidated under v2'
    for stage, hashes in completed.items():
        if stage in ('qa','package'):break
        try:
            studio.require(studio.evidence(p,stage)==hashes,'evidence changed')
        except (ValueError,OSError) as e:
            reason=f'{stage}: {e}';break
        retained[stage]=hashes
    result=copy.deepcopy(m);result.update(schema_version=2,completed=retained)
    result['history']=[{'event':'migrated','at':studio.now(),'legacy_manifest_sha256':studio.digest(p/'manifest.json'),'retained':list(retained),'invalidated':[s for s in completed if s not in retained]}]
    return result,reason


def apply(p,expected):
    m,reason=plan(p);src=studio.safe(p,'manifest.json');original=src.read_bytes()
    import hashlib
    studio.require(hashlib.sha256(original).hexdigest()==expected==m['history'][0]['legacy_manifest_sha256'],'manifest changed; re-plan')
    backup=studio.safe(p,'manifest.v1.backup.json')
    with backup.open('xb') as f:
        f.write(original);f.flush();os.fsync(f.fileno())
    studio.save(src,m)
    return {'applied':True,'backup':str(backup),'reason':reason,'manifest':m}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('episode');parser.add_argument('--apply',action='store_true');parser.add_argument('--expected-sha256');a=parser.parse_args()
    p=studio.ep(a.episode)
    if a.apply:
        studio.require(a.expected_sha256,'--expected-sha256 required');studio.out(apply(p,a.expected_sha256))
    else:
        m,reason=plan(p);studio.out({'applied':False,'reason':reason,'proposed_manifest':m})

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as e:print('BLOCKED: '+str(e),file=sys.stderr);sys.exit(2)
