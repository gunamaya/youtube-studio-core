import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import studio, strict_lifecycle as strict, provenance, canon_index, action_intent

class StrictTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.p=Path(tmp.name)
        p=self.p;self.c={'channel_id':'UC'+'a'*22,'owner_identity':'Owner','creative_threshold':85}
        self.m={'id':'pilot','schema_version':2,'gate_policy':'strict-m3','completed':{},'history':[]}
        for paths in studio.STAGES.values():
            for path in paths:(p/path).write_text('synthetic fixture')
        (p/'source.txt').write_text('The hero wears a blue cloak.\n')
        studio.save(p/'continuity.json',{'locks':[],'conflicts':[]})
        spec={'sources':[{'id':'chapter','path':'source.txt'}],'locks':[dict(entity='hero',field='cloak',value='blue',scope='global',source_id='chapter',start_line=1,end_line=1,quote='blue cloak')]}
        studio.save(p/'canon-spec.json',spec);studio.save(p/'canon.index.json',canon_index.index(p,spec))
        base=dict(provider='fixture',model='fixture',model_version='1',prompt='fixture',rights='owned',rights_status='cleared',revision='1',scenes=['s1'],references=[])
        (p/'still.png').write_bytes(b'fixture image');(p/'voice.wav').write_bytes(b'fixture audio')
        records=[provenance.register(p,dict(base,id='i',kind='image',path='still.png')),provenance.register(p,dict(base,id='v',kind='voice',path='voice.wav',voice_id='fixture',script_sha256=studio.digest(p/'script.md'),timing_source='measured',duration_seconds=1))]
        studio.save(p/'assets.json',records);studio.save(p/'scene-plan.json',{'scenes':['s1'],'selected':[['i','1'],['v','1']]})
        master=studio.digest(p/'master.mp4');(p/'review.txt').write_text('synthetic review evidence');ref={'path':'review.txt','sha256':studio.digest(p/'review.txt')}
        studio.save(p/'qa.json',{'producer':'A','reviewer':'B','master_sha256':master,'review_run_reference':'fixture','technical':{k:{'pass':True,'evidence':'fixture','artifacts':[ref]} for k in studio.GATES},'creative':{k:{'score':95,'evidence':'fixture','artifacts':[ref]} for k in studio.WEIGHTS}})
        studio.save(p/'listening-review.json',{'master_sha256':master,'pass':True,'reviewer':'Human fixture','owner_reference':'fixture only','notes':'synthetic record'})
        studio.save(p/'release.json',{'channel_id':self.c['channel_id'],'title':'Fixture','description':'Fixture','license':'owned','audience_made_for_kids':False,'synthetic_disclosure':False,'privacy':'private','release_at':None})
    def advance(self,stop='package'):
        for stage in studio.STAGES:
            if stage not in self.m['completed']:
                self.m['completed'][stage]=studio.evidence(self.p,stage,True)
            if stage==stop:break
        studio.save(self.p/'manifest.json',self.m)
    def test_full_strict_lifecycle_and_source_staleness(self):
        self.advance();studio.current(self.p,self.m);fp=studio.fingerprint(self.p,self.m,self.c);self.assertEqual(len(fp),64)
        (self.p/'source.txt').write_text('changed')
        with self.assertRaises(ValueError):studio.fingerprint(self.p,self.m,self.c)
    def test_changed_asset_and_missing_listening(self):
        self.advance();(self.p/'still.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):studio.current(self.p,self.m)
        (self.p/'still.png').write_bytes(b'fixture image');(self.p/'listening-review.json').unlink()
        with self.assertRaises(OSError):studio.current(self.p,self.m)
    def test_coverage_unknown_requires_bound_review(self):
        p=self.p;ledger=studio.load(p/'provenance.v2.json');ledger[0]['model']='UNKNOWN';studio.save(p/'provenance.v2.json',ledger)
        report=provenance.coverage(p,studio.load(p/'scene-plan.json'))
        with self.assertRaises(OSError):strict.check_stage(p,'assets')
        studio.save(p/'provenance-review.json',{'accepted':True,'owner_reference':'fixture','report_sha256':'bad'})
        with self.assertRaisesRegex(ValueError,'exact report'):strict.check_stage(p,'assets')
        studio.save(p/'provenance-review.json',{'accepted':True,'owner_reference':'fixture','report_sha256':action_intent.canonical_hash(report)})
        self.assertIn('provenance-review.json',strict.check_stage(p,'assets'))
    def test_listening_is_bound_to_master(self):
        r=studio.load(self.p/'listening-review.json');r['master_sha256']='bad';studio.save(self.p/'listening-review.json',r)
        with self.assertRaisesRegex(ValueError,'listening review is stale'):strict.check_stage(self.p,'qa')
    def test_action_receipt_and_wrong_target(self):
        self.advance();fp=studio.fingerprint(self.p,self.m,self.c);expiry=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat()
        r=strict.record_receipt(self.p,self.c,fp,'upload_private',None,'fixture',expiry);r['event']='approval_recorded'
        self.assertFalse(strict.validate_receipt(self.p,self.c,fp,'upload_private',None,[r])['external_write_authorized'])
        with self.assertRaisesRegex(ValueError,'no matching'):strict.validate_receipt(self.p,self.c,fp,'publish_public','a'*11,[r])
        r['receipt']['expires_at']='2000-01-01T00:00:00+00:00'
        with self.assertRaisesRegex(ValueError,'expired'):strict.validate_receipt(self.p,self.c,fp,'upload_private',None,[r])
    def test_checkpoint_rollback_never_restores_approval_or_media(self):
        self.advance('script');sha=strict.checkpoint(self.p,self.m)['checkpoint_sha256'];self.advance();self.m['history'].append({'event':'approval_recorded'})
        studio.save(self.p/'manifest.json',self.m);before=(self.p/'manifest.json').read_bytes()
        self.assertFalse(strict.rollback(self.p,self.m,sha)['applied']);self.assertEqual(before,(self.p/'manifest.json').read_bytes())
        result=strict.rollback(self.p,self.m,sha,True);self.assertTrue(result['applied']);self.assertEqual(list(self.m['completed']),['research','brief','script']);self.assertEqual(self.m['history'][-1]['event'],'reopened');self.assertTrue((self.p/'master.mp4').exists())
    def test_rollback_refuses_changed_retained_evidence(self):
        self.advance('script');sha=strict.checkpoint(self.p,self.m)['checkpoint_sha256'];(self.p/'source.txt').write_text('changed')
        with self.assertRaises(ValueError):strict.rollback(self.p,self.m,sha,True)
    def test_voice_script_hash_mismatch(self):
        ledger=studio.load(self.p/'provenance.v2.json');ledger[1]['script_sha256']='a'*64;studio.save(self.p/'provenance.v2.json',ledger)
        with self.assertRaisesRegex(ValueError,'voice script hash mismatch'):strict.check_stage(self.p,'assets')
    def test_cli_strict_default_and_refuses_incomplete_gate(self):
        import shutil, subprocess
        root=self.p/'repo';root.mkdir();shutil.copytree(Path(studio.__file__).parent,root/'tools',ignore=shutil.ignore_patterns('__pycache__'))
        (root/'config').mkdir();c=dict(self.c,name='Fixture',niche='Fixture',audience='Fixture',promise='Fixture',language='en',timezone='UTC',profile='anime-longform',budget_usd=0,external_writes=False);studio.save(root/'config/channel.json',c)
        def call(*args,ok=True):
            r=subprocess.run([sys.executable,str(root/'tools/studio.py'),*args],capture_output=True,text=True)
            self.assertEqual(r.returncode,0 if ok else 2,r.stderr);return json.loads(r.stdout) if ok else r.stderr
        call('new','pilot');p=root/'episodes/pilot';self.assertEqual(studio.load(p/'manifest.json')['gate_policy'],'strict-m3')
        for stage in ('research','brief','script'):
            for name in studio.STAGES[stage]:shutil.copy(self.p/name,p/name)
        call('advance','pilot','research');call('advance','pilot','brief');call('advance','pilot','script',ok=False)
        for name in ('source.txt','canon-spec.json','canon.index.json'):shutil.copy(self.p/name,p/name)
        call('advance','pilot','script');(p/'source.txt').write_text('changed');self.assertEqual(call('status','pilot')['recovery_stage'],'script')
