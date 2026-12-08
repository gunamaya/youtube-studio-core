import unittest, tempfile, shutil, subprocess, sys, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class LifecycleTest(unittest.TestCase):
 def test_action_specific_and_stale_approval(self):
    with tempfile.TemporaryDirectory() as t:
      r=Path(t);(r/'tools').mkdir();shutil.copy(ROOT/'tools/studio.py',r/'tools');(r/'config').mkdir();c=json.loads((ROOT/'config/channel.example.json').read_text());c.update(name='Demo',niche='Demo',audience='Demo',promise='Demo',owner_identity='Owner',channel_id='UC'+'a'*22,external_writes=True);(r/'config/channel.json').write_text(json.dumps(c))
      def call(*args,ok=True):
        p=subprocess.run([sys.executable,str(r/'tools/studio.py'),*args],capture_output=True,text=True);self.assertEqual(p.returncode,0 if ok else 2,p.stderr);return json.loads(p.stdout) if ok else p.stderr
      call('new','test','--legacy-shadow');p=r/'episodes/test';call('advance','test','brief',ok=False)
      import hashlib
      (p/'asset.png').write_bytes(b'synthetic asset fixture');a={'id':'asset','path':'asset.png','prompt':'fixture','provider':'local','model':'none','rights':'owned','references':[]};(p/'asset-record.json').write_text(json.dumps(a));call('asset','test','asset-record.json')
      for n in ['opportunity.md','brief.md','packaging.md','script.md','script-approval.md','design.md','storyboard.md','styleframe-approval.md','audio-plan.md','asset-review.md','master.mp4','render-log.md','thumbnail.png','captions.srt']:(p/n).write_text('synthetic gate fixture only')
      q=json.loads((ROOT/'templates/qa.example.json').read_text());q.update(producer='Producer',reviewer='Reviewer');q['technical']={k:{'pass':True,'evidence':'test fixture'} for k in q['technical']};q['creative']={k:{'score':95,'evidence':'test fixture'} for k in q['creative']};q.update(master_sha256=hashlib.sha256((p/'master.mp4').read_bytes()).hexdigest(),review_run_reference='synthetic test');(p/'review.txt').write_text('fixture evidence');
      for section in ('technical','creative'):
       for item in q[section].values():item['artifacts']=[{'path':'review.txt','sha256':hashlib.sha256((p/'review.txt').read_bytes()).hexdigest()}]
      (p/'qa.json').write_text(json.dumps(q));x=json.loads((ROOT/'templates/release.example.json').read_text());x.update(channel_id=c['channel_id'],title='Test',description='Test',license='owned',audience_made_for_kids=False,synthetic_disclosure=False);(p/'release.json').write_text(json.dumps(x))
      for stage in ['research','brief','script','direction','audio','assets','render','qa','package']:call('advance','test',stage)
      fp=call('fingerprint','test')['fingerprint'];call('preflight','test','--action','upload_private',ok=False);call('approve','test','--action','upload_private','--owner-reference','synthetic test reference','--fingerprint',fp);self.assertEqual(call('preflight','test','--action','upload_private')['local_preflight'],'PASS');call('preflight','test','--action','publish_public',ok=False)
      (p/'master.mp4').write_text('changed');call('preflight','test','--action','upload_private',ok=False);call('reopen','test','render');self.assertEqual(call('status','test')['next'],'render')
