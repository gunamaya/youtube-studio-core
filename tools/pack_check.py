#!/usr/bin/env python3
"""Optional production-pack planning validator. No state transitions or external actions."""
import argparse
import json
import math
import re
from pathlib import Path
import studio

PACKS = ('anime-storytelling', 'science-explainer', 'documentary')


def load_pack(pack_id):
    studio.require(pack_id in PACKS, 'unknown pack')
    pack = studio.load(studio.safe(studio.ROOT, f'packs/{pack_id}/pack.json'))
    studio.require(pack['id'] == pack_id and pack['schema_version'] == 1, 'pack identity/version mismatch')
    studio.require(set(pack['criteria']) == set(studio.WEIGHTS), 'QA rubric mismatch')
    return pack


def scaffold(pack_id):
    pack = load_pack(pack_id)
    return {'schema_version': 1, 'pack': pack_id, 'promise': '', 'hook': '', 'payoff': '',
            'timing_kind': 'estimated', 'sources': [], 'beats': [dict(id='scene-001', start=0, end=1,
            narration='', visual='', source_ids=[], **dict.fromkeys(pack['fields'], ''))]}


def evidence(root, ref):
    f = studio.safe(root, ref['path'])
    studio.require(f.is_file() and f.stat().st_size > 0 and studio.digest(f) == ref['sha256'], 'missing or changed evidence')
    return ref['sha256']


def validate(root, plan, profile, render_plan=None):
    pack = load_pack(plan['pack'])
    studio.require(plan['schema_version'] == 1 and profile == pack['profile'], 'profile or schema mismatch')
    for field in ('promise', 'hook', 'payoff'):
        studio.require(studio.text(plan.get(field)), 'missing '+field)
    studio.require(plan['timing_kind'] in ('estimated', 'provider_measured'), 'invalid timing kind')
    sources = set()
    for source in plan['sources']:
        for field in ('id','anchor','rights','context'):
            studio.require(studio.text(source.get(field)), 'missing source '+field)
        studio.require(source['id'] not in sources, 'duplicate source ID')
        evidence(root, source)
        sources.add(source['id'])
    studio.require(sources, 'source/canon evidence required')
    ids = []
    previous = 0.0
    for beat in plan['beats']:
        sid = beat['id']
        studio.require(isinstance(sid,str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}',sid) and sid not in ids, 'invalid or duplicate scene ID')
        start,end = beat['start'],beat['end']
        studio.require(all(type(n) in (int,float) and math.isfinite(n) for n in (start,end)) and abs(start-previous)<=0.001 and end>start, 'non-contiguous or invalid beat timing')
        for field in ('narration','visual',*pack['fields']):
            studio.require(studio.text(beat.get(field)), 'missing '+field)
        refs = beat['source_ids']
        studio.require(isinstance(refs,list) and refs and all(isinstance(x,str) and x in sources for x in refs), 'unresolved beat source')
        # Numeric label holds are optional when no quantified labels are present.
        for label in beat.get('labels',[]):
            a,b,minimum = (label[k] for k in ('start','end','minimum_hold'))
            studio.require(all(type(n) in (int,float) and math.isfinite(n) for n in (a,b,minimum)) and start<=a<b<=end and minimum>0 and b-a+1e-9>=minimum and studio.text(label.get('text')), 'label outside beat or payoff hold too short')
        ids.append(sid); previous=end
    studio.require(ids, 'empty beat plan')
    if render_plan is not None:
        studio.require([s['id'] for s in render_plan['scenes']] == ids, 'render scene coverage/order mismatch')
    return {'status':'STRUCTURAL_PASS','pack':pack['id'],'scene_ids':ids,'planned_seconds':previous,'timing_kind':plan['timing_kind'],'source_count':len(sources),'render_order_checked':render_plan is not None,'human_review_required':True,'actual_timing_verified':False}


def review(root, plan, receipt, profile):
    result = validate(root,plan,profile)
    import action_intent
    studio.require(receipt['plan_sha256']==action_intent.canonical_hash(plan),'stale review plan')
    studio.require(receipt['accepted'] is True and studio.text(receipt.get('owner_reference')) and studio.text(receipt.get('notes')), 'owner decision record missing')
    frames=receipt['styleframes']
    studio.require(isinstance(frames,list) and frames,'styleframe evidence missing')
    hashes={evidence(root,x) for x in frames}
    studio.require(receipt['selected_styleframe_sha256'] in hashes,'selected styleframe missing')
    pilot_hash=evidence(root,receipt['pilot'])
    studio.require(pilot_hash not in hashes,'pilot cannot be styleframe')
    result.update(status='REVIEW_RECORD_MATCH',pilot_sha256=pilot_hash,owner_consent_authenticated=False)
    return result


def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('scaffold');s.add_argument('pack',choices=PACKS)
    for cmd in ('validate','review'):
        s=sub.add_parser(cmd);s.add_argument('episode');s.add_argument('plan')
        if cmd=='validate':s.add_argument('--render-plan')
        else:s.add_argument('receipt')
    a=p.parse_args()
    try:
        if a.command=='scaffold':studio.out(scaffold(a.pack));return
        root=studio.ep(a.episode);plan=studio.load(studio.safe(root,a.plan));profile=studio.cfg()['profile']
        if a.command=='validate':studio.out(validate(root,plan,profile,studio.load(studio.safe(root,a.render_plan)) if a.render_plan else None))
        else:studio.out(review(root,plan,studio.load(studio.safe(root,a.receipt)),profile))
    except (ValueError,TypeError,KeyError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))

if __name__=='__main__':main()
