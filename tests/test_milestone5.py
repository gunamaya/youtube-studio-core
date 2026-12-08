import copy
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import pack_check as pc
import studio
import action_intent

class PackTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.p=Path(self.temp.name)
        for name,data in [('source.txt',b'fixture source'),('frame.png',b'fixture frame bytes'),('pilot.mp4',b'fixture video bytes')]:
            (self.p/name).write_bytes(data)
    def ref(self,name):
        return {'path':name,'sha256':studio.digest(self.p/name)}
    def plan(self,pack='science-explainer'):
        v=pc.scaffold(pack); v.update(promise='answer',hook='question',payoff='mechanism')
        v['sources']=[dict(self.ref('source.txt'),id='src',anchor='line 1',rights='fixture only',context='test source')]
        b=v['beats'][0]; b.update(narration='narration',visual='evidence',source_ids=['src'],end=2)
        for f in pc.load_pack(pack)['fields']:b[f]='fixture detail'
        return v
    def test_all_packs(self):
        for pack in pc.PACKS:
            with self.subTest(pack=pack):
                result=pc.validate(self.p,self.plan(pack),pc.load_pack(pack)['profile'])
                self.assertEqual(result['status'],'STRUCTURAL_PASS');self.assertFalse(result['actual_timing_verified'])
    def test_empty_scaffold_refusal(self):
        with self.assertRaises(ValueError):pc.validate(self.p,pc.scaffold('anime-storytelling'),'anime-longform')
    def test_wrong_profile(self):
        with self.assertRaises(ValueError):pc.validate(self.p,self.plan(),'anime-longform')
    def test_source_drift(self):
        plan=self.plan();(self.p/'source.txt').write_text('changed')
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts')
    def test_bad_source_reference(self):
        plan=self.plan();plan['beats'][0]['source_ids']=['missing']
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts')
    def test_label_hold(self):
        plan=self.plan();plan['beats'][0]['labels']=[dict(text='~70',start=1.65,end=2,minimum_hold=.5)]
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts')
        plan['beats'][0]['labels'][0]['start']=1.5
        pc.validate(self.p,plan,'science-shorts')
    def test_render_order(self):
        plan=self.plan(); b=copy.deepcopy(plan['beats'][0]);b.update(id='scene-002',start=2,end=4);plan['beats'].append(b)
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts',{'scenes':[{'id':'scene-002'},{'id':'scene-001'}]})
        self.assertTrue(pc.validate(self.p,plan,'science-shorts',{'scenes':[{'id':'scene-001'},{'id':'scene-002'}]})['render_order_checked'])
    def test_invalid_timeline(self):
        plan=self.plan();plan['beats'][0]['start']=.1
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts')
    def test_review_stale(self):
        plan=self.plan();r=dict(plan_sha256=action_intent.canonical_hash(plan),accepted=True,owner_reference='fixture',notes='fixture',styleframes=[self.ref('frame.png')],selected_styleframe_sha256=self.ref('frame.png')['sha256'],pilot=self.ref('pilot.mp4'))
        self.assertFalse(pc.review(self.p,plan,r,'science-shorts')['owner_consent_authenticated'])
        plan['hook']='different'
        with self.assertRaises(ValueError):pc.review(self.p,plan,r,'science-shorts')
    def test_path_traversal(self):
        plan=self.plan();plan['sources'][0]['path']='../source.txt'
        with self.assertRaises(ValueError):pc.validate(self.p,plan,'science-shorts')
