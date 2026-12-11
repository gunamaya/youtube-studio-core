import sys,tempfile,unittest,json,subprocess,shutil,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import studio


class DoctorTests(unittest.TestCase):
    def test_media_version_floor(self):
        cases = [
            ("4.4.2", "6.1.1", "ffmpeg 4.4.2"),
            ("6.1.1", "6.1.1-3ubuntu5", None),
            ("6.1.1", "6.1.0", "ffprobe 6.1.0"),
            ("N-123456-gabcdef", "6.1.1", "unrecognized ffmpeg version"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for ffmpeg, ffprobe, error in cases:
                with self.subTest(ffmpeg=ffmpeg, ffprobe=ffprobe):
                    for name, version in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)):
                        executable = Path(folder) / name
                        executable.write_text(f"#!/bin/sh\nprintf '%s\\n' '{name} version {version}'\n")
                        executable.chmod(0o755)
                    result = subprocess.run(
                        [sys.executable, studio.__file__, "doctor"],
                        env={**os.environ, "PATH": folder},
                        capture_output=True, text=True, check=False,
                    )
                    if error:
                        self.assertEqual(result.returncode, 2)
                        self.assertIn(error, result.stderr)
                        if not error.startswith("unrecognized"):
                            self.assertIn("below the tested minimum 6.1.1", result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stderr, "")
                        executables = json.loads(result.stdout)["executables"]
                        self.assertEqual(executables["ffmpeg"], str(Path(folder) / "ffmpeg"))
                        self.assertEqual(executables["ffprobe"], str(Path(folder) / "ffprobe"))


class CoreTests(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory();self.r=Path(self.t.name);self.old=studio.ROOT;studio.ROOT=self.r
    c=json.loads((self.old/'config/channel.example.json').read_text());c.update(name='Test',niche='Science',audience='General',promise='Explain',owner_identity='Owner',channel_id='UC'+'a'*22,external_writes=True);studio.save(self.r/'config/channel.json',c);self.c=c
    self.p=studio.ep('pilot');self.p.mkdir(parents=True);self.m={'schema_version':2,'id':'pilot','completed':{},'history':[]}
 def tearDown(self):studio.ROOT=self.old;self.t.cleanup()
 def test_config(self):self.assertEqual(studio.cfg()['name'],'Test')
 def test_paths(self):
    with self.assertRaises(ValueError):studio.safe(self.p,'../x')
    with self.assertRaises(ValueError):studio.ep('../x')
 def test_continuity(self):
    lock={'entity':'x','field':'eye','value':'left','source':'https://example.org','anchor':'p1'};studio.save(self.p/'continuity.json',{'locks':[lock], 'conflicts':[]});self.assertEqual(studio.continuity(self.p),1)
    studio.save(self.p/'continuity.json',{'locks':[lock,dict(lock,value='right')],'conflicts':[]})
    with self.assertRaises(ValueError):studio.continuity(self.p)
 def test_assets_hash(self):
    f=self.p/'a.png';f.write_bytes(b'asset');a={'id':'a','path':'a.png','sha256':studio.digest(f),'prompt':'test','provider':'UNKNOWN','model':'UNKNOWN','rights':'owned','created_at':studio.now(),'references':[]};studio.save(self.p/'assets.json',[a]);self.assertEqual(studio.assets(self.p),1);f.write_bytes(b'changed')
    with self.assertRaises(ValueError):studio.assets(self.p)
 def test_qa(self):
    q={'producer':'a','reviewer':'b','technical':{k:{'pass':True,'evidence':'sample'} for k in studio.GATES},'creative':{k:{'score':90,'evidence':'sample'} for k in studio.WEIGHTS}};(self.p/'master.mp4').write_bytes(b'fixture');(self.p/'review.txt').write_text('fixture evidence');q.update(master_sha256=studio.digest(self.p/'master.mp4'),review_run_reference='test-run');
    for section in ('technical','creative'):
     for item in q[section].values():item['artifacts']=[{'path':'review.txt','sha256':studio.digest(self.p/'review.txt')}]
    studio.save(self.p/'qa.json',q);self.assertEqual(studio.qa(self.p,self.c),90)
    q['technical']['sync']['pass']=False;studio.save(self.p/'qa.json',q)
    with self.assertRaises(ValueError):studio.qa(self.p,self.c)
    q['technical']['sync']['pass']=True;q['reviewer']='A';studio.save(self.p/'qa.json',q)
    with self.assertRaises(ValueError):studio.qa(self.p,self.c)
 def test_stale(self):
    f=self.p/'opportunity.md';f.write_text('evidence');self.m['completed']['research']=studio.evidence(self.p,'research');studio.current(self.p,self.m);f.write_text('revision')
    with self.assertRaises(ValueError):studio.current(self.p,self.m)
 def test_release_identity(self):
    x={'channel_id':self.c['channel_id'],'title':'x','description':'x','license':'owned','audience_made_for_kids':False,'synthetic_disclosure':False,'privacy':'private','release_at':None};studio.save(self.p/'release.json',x);self.assertEqual(studio.release(self.p,self.c)['privacy'],'private');x['channel_id']='wrong';studio.save(self.p/'release.json',x)
    with self.assertRaises(ValueError):studio.release(self.p,self.c)
if __name__=='__main__':unittest.main()
