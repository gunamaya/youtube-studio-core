"""M3 strict gates and manifest-only recovery. Local records are not authentication."""
import datetime as dt
import hashlib
import studio
import provenance
import canon_index
import action_intent

POLICY = 'strict-m3'


def check_stage(p, stage):
    """Recompute dependencies, not just the files that describe them."""
    extra = []
    if stage == 'script':
        studio.continuity(p)
        spec = studio.load(studio.safe(p, 'canon-spec.json'))
        rebuilt = canon_index.index(p, spec)
        studio.require(rebuilt['sources'] and rebuilt['locks'], 'canon sources and locks required')
        studio.require(not rebuilt['conflicts'], 'unresolved indexed canon conflict')
        studio.require(rebuilt == studio.load(studio.safe(p, 'canon.index.json')), 'stale canon index; rebuild')
        indexed_paths = {v['path'] for v in rebuilt['sources'].values()}
        for lock in studio.load(studio.safe(p, 'continuity.json'))['locks']:
            if not lock['source'].startswith('https://'):
                studio.require(lock['source'] in indexed_paths, 'legacy canon source must also be indexed')
        extra = ['canon-spec.json', 'canon.index.json']
    if stage == 'assets':
        studio.assets(p)
        plan = studio.load(studio.safe(p, 'scene-plan.json'))
        report = provenance.coverage(p, plan)
        studio.require(report['status'] != 'BLOCKED', 'provenance coverage or rights blocked')
        selected = {tuple(v) for v in plan['selected']}
        ledger = studio.load(studio.safe(p, 'provenance.v2.json'))
        legacy = {(r['path'], r['sha256']) for r in studio.load(studio.safe(p, 'assets.json'))}
        studio.require(all((r['path'], r['sha256']) in legacy for r in ledger if (r['id'], r['revision']) in selected), 'selected provenance asset missing from legacy registry')
        for r in ledger:
            if (r['id'], r['revision']) in selected and r['kind'] == 'voice' and r['script_sha256'] != 'UNKNOWN':
                studio.require(r['script_sha256'] == studio.digest(studio.safe(p,'script.md')), 'voice script hash mismatch')
        extra = ['scene-plan.json', 'provenance.v2.json']
        if report['status'] == 'REVIEW_UNKNOWN':
            review = studio.load(studio.safe(p, 'provenance-review.json'))
            studio.require(review.get('report_sha256') == action_intent.canonical_hash(report) and review.get('accepted') is True and studio.text(review.get('owner_reference')), 'unknown provenance needs exact report review')
            extra.append('provenance-review.json')
    if stage == 'qa':
        q = studio.load(studio.safe(p, 'qa.json'))
        studio.qa_evidence(p, q)
        review = studio.load(studio.safe(p, 'listening-review.json'))
        studio.require(review.get('master_sha256') == studio.digest(studio.safe(p, 'master.mp4')), 'listening review is stale')
        studio.require(review.get('pass') is True and all(studio.text(review.get(k)) for k in ('reviewer','owner_reference','notes')), 'human listening review record required')
        extra = ['listening-review.json']
    return {name: studio.digest(studio.safe(p, name)) for name in extra}


def make_intent(p, c, fp, action, video_id):
    r = studio.release(p, c)
    payload = {'release': r, 'files': {k: studio.digest(studio.safe(p,k)) for k in ('master.mp4','thumbnail.png','captions.srt')}}
    return action_intent.intent(c['channel_id'], fp, action, video_id, r.get('release_at') if action == 'schedule' else None, payload)


def record_receipt(p, c, fp, action, video_id, owner_reference, expires_at):
    studio.require(studio.text(expires_at), 'strict approval needs --expires-at')
    expiry = dt.datetime.fromisoformat(expires_at)
    now = dt.datetime.now(dt.timezone.utc)
    studio.require(expiry.utcoffset() is not None and now < expiry <= now + dt.timedelta(days=7), 'expiry must be future, timezone-aware, at most seven days')
    intent = make_intent(p,c,fp,action,video_id)
    receipt = action_intent.receipt(intent,c['owner_identity'],owner_reference,expires_at)
    return {'intent':intent,'receipt':receipt}


def validate_receipt(p,c,fp,action,video_id,records):
    intent = make_intent(p,c,fp,action,video_id)
    for event in reversed(records):
        if event.get('event') != 'approval_recorded' or event.get('intent') != intent:
            continue
        # An expired most recent matching approval must not revive an older one.
        return action_intent.check(intent,event['receipt'],c['owner_identity'])
    raise ValueError('no matching strict action receipt')


def checkpoint(p,m):
    studio.current(p,m)
    raw = studio.safe(p,'manifest.json').read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    dest = studio.safe(p,'checkpoints/'+sha+'.json')
    dest.parent.mkdir(exist_ok=True)
    if dest.exists():
        studio.require(dest.read_bytes()==raw,'checkpoint content mismatch')
    else:
        with dest.open('xb') as f:
            f.write(raw)
    return {'checkpoint_sha256':sha,'completed':list(m['completed']),'scope':'manifest only; no media or credentials copied'}


def rollback(p,m,sha,apply=False):
    import re
    studio.require(re.fullmatch(r'[a-f0-9]{64}',sha),'invalid checkpoint hash')
    src = studio.safe(p,'checkpoints/'+sha+'.json')
    studio.require(studio.digest(src)==sha,'checkpoint hash mismatch')
    old = studio.load(src)
    studio.require(old['id']==m['id'] and old.get('schema_version')==m.get('schema_version') and old.get('gate_policy')==m.get('gate_policy'),'checkpoint identity/policy mismatch')
    retained = old['completed']
    studio.require(list(retained)==list(m['completed'])[:len(retained)] and all(m['completed'][k]==v for k,v in retained.items()),'checkpoint is not an unchanged prefix; cannot roll forward')
    studio.current(p,old)
    result = {'applied':False,'retained':list(retained),'invalidated':[k for k in m['completed'] if k not in retained],'approvals_invalidated':True,'media_restored':False}
    if apply:
        m['completed']=retained
        m['history'].append({'event':'reopened','at':studio.now(),'reason':'checkpoint rollback','checkpoint_sha256':sha})
        studio.save(studio.safe(p,'manifest.json'),m)
        result['applied']=True
    return result
