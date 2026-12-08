import datetime as dt
import hashlib, json, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import studio, release_tools as rel, job_recovery as jobs, migration_inventory as inv, rc_check, pack_check, action_intent, provenance, production_render

# Import modules rather than test classes into discovery namespace.
import test_milestone3 as m3
import test_milestone4 as m4

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name);self.root=self.p/'root';self.root.mkdir();(self.root/'tools').mkdir()
        for name in ('VERSION','setup.sh','AGENT.md','tools/studio.py','tools/release_tools.py'):(self.root/name).write_text('fixture\n')
        (self.root/'checksums.sha256').write_text(''.join(f'{studio.digest(f)}  {f.relative_to(self.root).as_posix()}\n' for f in sorted(self.root.rglob('*')) if f.is_file()))
    def test_reproducible_and_fresh(self):
        a=self.p/'a.zip';b=self.p/'b.zip';rel.build(self.root,a);rel.build(self.root,b);self.assertEqual(a.read_bytes(),b.read_bytes());dest=self.p/'fresh';result=rel.extract(a,dest,studio.digest(a));self.assertEqual(result['files'],6);self.assertFalse(result['external_actions']);self.assertEqual(rel.verify_directory(dest)['files'],6)
        with self.assertRaises(ValueError):rel.extract(a,dest)
    def test_hash_refusal(self):
        a=self.p/'a.zip';rel.build(self.root,a)
        with self.assertRaisesRegex(ValueError,'digest mismatch'):rel.extract(a,self.p/'fresh','0'*64)
        (self.root/'AGENT.md').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):rel.build(self.root,self.p/'bad.zip')
    def test_traversal_and_duplicate(self):
        for name in ('../escape','/escape','config/channel.json','tools/evil.key','tools/../escape'):
            z=self.p/'bad.zip'
            with zipfile.ZipFile(z,'w') as f:f.writestr(name,'bad')
            with self.assertRaises(ValueError):rel.extract(z,self.p/'fresh')
            self.assertFalse((self.p/'fresh').exists())
    def test_extra_and_symlink(self):
        (self.root/'extra').write_text('x')
        with self.assertRaisesRegex(ValueError,'unexpected'):rel.verify_directory(self.root)
        (self.root/'extra').unlink();(self.root/'linked').symlink_to(self.root/'AGENT.md')
        with self.assertRaisesRegex(ValueError,'symlink'):rel.verify_directory(self.root)
    def test_archive_live_state_excluded(self):
        (self.root/'state').mkdir();(self.root/'state/secret').write_text('synthetic secret fixture')
        a=self.p/'a.zip';rel.build(self.root,a)
        with zipfile.ZipFile(a) as z:self.assertNotIn('state/secret',z.namelist())

    def test_build_rejects_unapproved_extra_file(self):
        (self.root/'tools/unexpected.py').write_text('not in release manifest')
        with self.assertRaisesRegex(ValueError,'unexpected source file'):
            rel.build(self.root,self.p/'bad.zip')

    def test_build_rejects_symlink_in_ignored_workspace_state(self):
        state=self.root/'state';state.mkdir()
        (state/'secret').symlink_to(self.root/'AGENT.md')
        with self.assertRaisesRegex(ValueError,'symlink in build source'):
            rel.build(self.root,self.p/'bad.zip')

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=Path(self.t.name);self.now=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
    def run_event(self,event,kind='render',seconds=0,hash='a'*64):return jobs.transition(self.p,'job',kind,event,hash,self.now+dt.timedelta(seconds=seconds))
    def test_retry_budget(self):
        self.run_event('start');r=self.run_event('transient');self.assertEqual(r['state'],'retry_wait')
        with self.assertRaisesRegex(ValueError,'not due'):self.run_event('start',seconds=29)
        self.run_event('start',seconds=30);self.run_event('interrupted',seconds=30);self.run_event('start',seconds=90);r=self.run_event('transient',seconds=90);self.assertEqual(r['state'],'exhausted');self.assertTrue(r['owner_attention'])
        with self.assertRaises(ValueError):self.run_event('start',seconds=200)
    def test_external_never_retried(self):
        self.run_event('start','external_write');r=self.run_event('interrupted','external_write');self.assertEqual(r['state'],'reconcile_required')
        with self.assertRaises(ValueError):self.run_event('start','external_write',999)
    def test_input_pin(self):
        self.run_event('start')
        with self.assertRaisesRegex(ValueError,'identity/input'):self.run_event('success',hash='b'*64)
        self.assertEqual(self.run_event('success')['state'],'succeeded')
    def test_shadow_inventory(self):
        p=self.p/'episodes/ep';p.mkdir(parents=True);(p/'master.mp4').write_bytes(b'fixture');(p/'manifest.json').write_text('{}');old=inv.inventory(self.p,['ep']);self.assertTrue(inv.compare(self.p,old)['preserved']);(p/'master.mp4').write_bytes(b'changed');self.assertFalse(inv.compare(self.p,old)['preserved']);self.assertEqual(inv.compare(self.p,old)['changed'],['episodes/ep/master.mp4'])

class CliTests(unittest.TestCase):
    def test_strict_cli_approval_and_checkpoint(self):
        f=m3.StrictTests();f.setUp();self.addCleanup(f.doCleanups);f.advance();p=f.p;root=p/'repo';root.mkdir();shutil.copytree(Path(studio.__file__).parent,root/'tools',ignore=shutil.ignore_patterns('__pycache__'));(root/'config').mkdir();(root/'episodes').mkdir();shutil.copytree(p,root/'episodes/pilot',ignore=shutil.ignore_patterns('repo'))
        c=dict(f.c,name='Fixture',niche='Fixture',audience='Fixture',promise='Fixture',language='en',timezone='UTC',profile='anime-longform',budget_usd=0,external_writes=True);studio.save(root/'config/channel.json',c)
        def cli(*a,ok=True):
            r=subprocess.run([sys.executable,str(root/'tools/studio.py'),*a],capture_output=True,text=True);self.assertEqual(r.returncode,0 if ok else 2,r.stderr);return json.loads(r.stdout) if ok else r.stderr
        fp=cli('fingerprint','pilot')['fingerprint'];expiry=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat();h=cli('checkpoint','pilot')['checkpoint_sha256'];self.assertFalse(cli('rollback','pilot',h)['applied'])
        cli('approve','pilot','--action','upload_private','--fingerprint',fp,'--owner-reference','synthetic fixture','--expires-at',expiry)
        self.assertFalse(cli('preflight','pilot','--action','upload_private')['external_write_authorized']);cli('preflight','pilot','--action','publish_public','--video-id','a'*11,ok=False)
        ep=root/'episodes/pilot';release=studio.load(ep/'release.json');release['privacy']='public';studio.save(ep/'release.json',release);cli('reopen','pilot','package');cli('advance','pilot','package');fp=cli('fingerprint','pilot')['fingerprint'];cli('approve','pilot','--action','publish_public','--video-id','a'*11,'--fingerprint',fp,'--owner-reference','synthetic fixture','--expires-at',expiry);cli('preflight','pilot','--action','publish_public','--video-id','b'*11,ok=False);self.assertFalse(cli('preflight','pilot','--action','publish_public','--video-id','a'*11)['external_write_authorized'])
        cli('rollback','pilot',h,ok=False)

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class IntegrationTests(unittest.TestCase):
    def test_actual_render_pack_provenance_rc_check(self):
        f=m3.StrictTests();f.setUp();self.addCleanup(f.doCleanups);p=f.p
        r=m4.ProductionTests();r.setUp();self.addCleanup(r.tearDown)
        # One scene, real image/audio; synthetic owner/evidence fixtures only.
        for n in ('one.ppm','one.wav'):shutil.copy(r.root/n,p/n)
        for n in ('master.mp4','provenance.v2.json'):(p/n).unlink()
        base=dict(provider='fixture',model='fixture',model_version='1',prompt='fixture',rights='owned',rights_status='cleared',revision='1',scenes=['s1'],references=[])
        records=[provenance.register(p,dict(base,id='i',kind='image',path='one.ppm')),provenance.register(p,dict(base,id='v',kind='voice',path='one.wav',voice_id='fixture',script_sha256=studio.digest(p/'script.md'),timing_source='measured',duration_seconds=.5))];studio.save(p/'assets.json',records)
        rp={'width':160,'height':90,'fps':24,'scenes':[{'id':'s1','image':'one.ppm','audio':'one.wav','caption':'Fixture narration','motion':'static'}]};studio.save(p/'production-render.json',rp);report=production_render.render(p/'production-render.json',p/'master.mp4',p/'cache');shutil.copy(p/'master.srt',p/'captions.srt')
        sha=studio.digest(p/'master.mp4');q=studio.load(p/'qa.json');q['master_sha256']=sha;studio.save(p/'qa.json',q);l=studio.load(p/'listening-review.json');l['master_sha256']=sha;studio.save(p/'listening-review.json',l)
        plan=pack_check.scaffold('anime-storytelling');plan.update(promise='fixture',hook='fixture',payoff='fixture',sources=[dict(id='src',path='source.txt',sha256=studio.digest(p/'source.txt'),anchor='line 1',rights='fixture',context='fixture')]);beat=plan['beats'][0];beat.update(id='s1',start=0,end=report['planned_seconds'],narration='fixture',visual='fixture',source_ids=['src']);beat.update({k:'fixture' for k in pack_check.load_pack('anime-storytelling')['fields']});studio.save(p/'pack-plan.json',plan)
        frame=studio.digest(p/'one.ppm');studio.save(p/'pack-review.json',dict(plan_sha256=action_intent.canonical_hash(plan),accepted=True,owner_reference='synthetic fixture',notes='fixture',styleframes=[dict(path='one.ppm',sha256=frame)],selected_styleframe_sha256=frame,pilot=dict(path='master.mp4',sha256=sha)))
        f.c.update(profile='anime-longform',render={'width':160,'height':90,'fps':24});f.advance();result=rc_check.check(p,f.c);self.assertEqual(result['local_rc_check'],'PASS');self.assertFalse(result['external_write_authorized']);self.assertTrue(result['media']['technical_subset_pass'])
        # Changed render plan that is not in legacy stage evidence must still fail RC check.
        rp['scenes'][0]['motion']='zoom_in';studio.save(p/'production-render.json',rp)
        with self.assertRaisesRegex(ValueError,'render report stale'):rc_check.check(p,f.c)
