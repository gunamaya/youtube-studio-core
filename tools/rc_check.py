#!/usr/bin/env python3
"""Read-only local release-candidate check joining M3/M4/M5 evidence.
Requires FFmpeg renderer output; other engines need their own verified adapter.
Does not publish, authenticate owner, certify facts or advance state.
"""
import argparse, math, subprocess
import studio, pack_check, media_qa


def check(p,c,plan_name='pack-plan.json',review_name='pack-review.json',render_name='production-render.json',report_name='master.render.json'):
    p=studio.Path(p);m=studio.load(studio.safe(p,'manifest.json'))
    studio.require(studio.is_strict(m),'strict lifecycle required, legacy shadow is not a release candidate')
    fp=studio.fingerprint(p,m,c)
    plan=studio.load(studio.safe(p,plan_name));receipt=studio.load(studio.safe(p,review_name));rp=studio.safe(p,render_name)
    render=studio.load(rp);report=studio.load(studio.safe(p,report_name))
    pack=pack_check.validate(p,plan,c['profile'],render);pack_check.review(p,plan,receipt,c['profile'])
    scene_plan=studio.load(studio.safe(p,'scene-plan.json'));ids=pack['scene_ids']
    studio.require(scene_plan['scenes']==ids==[s['id'] for s in report['scenes']],'scene coverage mismatch')
    master=studio.safe(p,'master.mp4');captions=studio.safe(p,'captions.srt')
    studio.require(report['plan_sha256']==studio.digest(rp) and report['master_sha256']==studio.digest(master),'render report stale')
    ledger=studio.load(studio.safe(p,'provenance.v2.json'));selected={tuple(v) for v in scene_plan['selected']}
    assets=[r for r in ledger if (r['id'],r['revision']) in selected]
    fps=render['fps'];studio.require(type(fps) is int and 1<=fps<=60,'invalid fps')
    studio.require(all(report[k]==render[k]==c['render'][k] for k in ('width','height','fps')),'render settings mismatch')
    frames=0
    for scene,row,beat in zip(render['scenes'],report['scenes'],plan['beats']):
        studio.require(row['start_frame']==frames and type(row['frames']) is int and row['frames']>0,'invalid render frame sequence')
        for key,kind in [('image','image'),('audio','voice')]:
            path=(rp.parent/scene[key]).relative_to(p).as_posix();actual=studio.digest(studio.safe(p,path))
            studio.require(actual==row[key+'_sha256'],'render input changed')
            studio.require(any(r['path']==path and r['sha256']==actual and r['kind']==kind and scene['id'] in r['scenes'] for r in assets),'render input not in selected provenance')
        studio.require(abs(beat['start']-frames/fps)<=1/fps+.001,'beat start differs from actual frame plan')
        frames+=row['frames'];studio.require(abs(beat['end']-frames/fps)<=1/fps+.001,'beat end differs from actual frame plan')
    if render.get('music'):
        path=(rp.parent/render['music']['path']).relative_to(p).as_posix();actual=studio.digest(studio.safe(p,path))
        studio.require(actual==report['music_sha256'] and any(r['kind']=='music' and r['path']==path and r['sha256']==actual for r in assets),'music provenance missing or changed')
    else:studio.require(report.get('music_sha256') is None,'unexpected music')
    studio.require(math.isclose(report['planned_seconds'],frames/fps,abs_tol=.001),'report duration mismatch')
    media=media_qa.inspect(master,render['width'],render['height'],fps,frames/fps,captions,tolerance=max(.15,2/fps));studio.require(media['technical_subset_pass'],'actual media diagnostics failed')
    # Bind local report to the exact inputs tested. A later write still needs an independent owner action.
    tested={name:studio.digest(studio.safe(p,name)) for name in (plan_name,review_name,render_name,report_name)}
    studio.require(studio.fingerprint(p,m,c)==fp,'episode changed during check')
    return {'local_rc_check':'PASS','fingerprint':fp,'tested_inputs':tested,'scene_count':len(ids),'media':media,'owner_consent_authenticated':False,'external_write_authorized':False,'live_muse_validated':False}


def main():
    ap=argparse.ArgumentParser();ap.add_argument('episode');ap.add_argument('--plan',default='pack-plan.json');ap.add_argument('--review',default='pack-review.json');ap.add_argument('--render-plan',default='production-render.json');ap.add_argument('--render-report',default='master.render.json');a=ap.parse_args()
    try:studio.out(check(studio.ep(a.episode),studio.cfg(),a.plan,a.review,a.render_plan,a.render_report))
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:raise SystemExit('BLOCKED: '+str(e))
if __name__=='__main__':main()
