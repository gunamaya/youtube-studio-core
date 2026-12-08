import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import studio, youtube_gateway as yt, provenance, canon_index, action_intent

CHANNEL='UC'+'a'*22
VIDEO='a'*11
class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.events=[];self.calls=[];self.sleeps=[]
    def gateway(self, responses, limit=10):
        responses=iter(responses)
        def transport(host,path,params):
            self.calls.append((host,path,params));r=next(responses)
            if isinstance(r,Exception):raise r
            return r
        return yt.Gateway(CHANNEL,transport,yt.Quota(self.root/'q.json',{'data':limit,'analytics':limit}),self.events.append,sleep=self.sleeps.append)
    def identity(self, channel=CHANNEL):return {'items':[{'id':channel,'snippet':{'title':'Fixture'}}]}
    def test_401_stops_and_no_second_request(self):
        g=self.gateway([yt.HTTPFailure(401)])
        with self.assertRaisesRegex(yt.Blocked,'authorization'):g.video(VIDEO)
        self.assertEqual(len(self.calls),1);self.assertEqual(self.sleeps,[])
    def test_mismatch_stops_before_data_read(self):
        g=self.gateway([self.identity('UC'+'b'*22)])
        with self.assertRaisesRegex(yt.Blocked,'mismatch'):g.video(VIDEO)
        self.assertEqual(len(self.calls),1)
    def test_transient_retry_and_empty_analytics(self):
        g=self.gateway([yt.HTTPFailure(429),yt.HTTPFailure(503),self.identity(),{'rows':[]}])
        r=g.analytics('2026-01-01','2026-01-02');self.assertEqual(r['status'],'NO_ROWS');self.assertEqual(self.sleeps,[1,2]);self.assertEqual(self.calls[-1][2]['ids'],'channel=='+CHANNEL)
        self.assertEqual(studio.load(self.root/'q.json')['used'],{'data':3,'analytics':1})
        self.assertNotIn('channelId',str(self.events))
    def test_budget_persists_and_refuses(self):
        self.gateway([self.identity()],1).whoami()
        with self.assertRaisesRegex(yt.Blocked,'budget'):self.gateway([],1).whoami()
    def test_reject_foreign_video(self):
        g=self.gateway([self.identity(),{'items':[{'id':VIDEO,'snippet':{'channelId':'UC'+'b'*22}}]}])
        with self.assertRaises(yt.Blocked):g.video(VIDEO)
    def test_403_no_retry(self):
        g=self.gateway([yt.HTTPFailure(403)])
        with self.assertRaises(yt.Blocked):g.whoami()
        self.assertEqual(len(self.calls),1)

class ProvenanceTests(unittest.TestCase):
    def test_coverage_and_legacy_preservation(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'assets.json').write_text('legacy untouched');(p/'still.png').write_bytes(b'image');(p/'voice.wav').write_bytes(b'audio')
            base=dict(provider='fixture',model='UNKNOWN',model_version='UNKNOWN',prompt='test',rights='owner fixture',rights_status='cleared',revision='1',references=[],scenes=['s1'])
            image=provenance.register(p,dict(base,id='i',path='still.png',kind='image'))
            plan={'scenes':['s1'],'selected':[['i','1']]};self.assertEqual(provenance.coverage(p,plan)['missing'],{'s1':['voice']})
            voice=provenance.register(p,dict(base,id='v',path='voice.wav',kind='voice',voice_id='voice',script_sha256='UNKNOWN',timing_source='estimated',duration_seconds=2))
            plan['selected'].append(['v','1']);self.assertEqual(provenance.coverage(p,plan)['status'],'REVIEW_UNKNOWN');self.assertEqual((p/'assets.json').read_text(),'legacy untouched')
            with self.assertRaises(ValueError):provenance.register(p,image)
            (p/'still.png').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):provenance.coverage(p,plan)
    def test_rights_unknown_blocks(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'x').write_bytes(b'x');r=dict(id='i',path='x',kind='image',provider='test',model='test',model_version='1',prompt='test',rights='UNKNOWN',rights_status='unknown',revision='1',references=[],scenes=['s'])
            provenance.register(p,r);self.assertEqual(provenance.coverage(p,{'scenes':['s'],'selected':[['i','1']]})['rights_blockers'],[['i','1']])

class CanonTests(unittest.TestCase):
    def test_quote_conflict_search_and_stale(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'source.txt').write_text('The cloak is blue.\nThe cloak is red.\n')
            base=dict(entity='hero',field='cloak',scope='global',source_id='chapter')
            spec={'sources':[{'id':'chapter','path':'source.txt'}],'locks':[dict(base,value='blue',quote='The cloak is blue.',start_line=1,end_line=1),dict(base,value='red',quote='The cloak is red.',start_line=2,end_line=2)]}
            data=canon_index.index(p,spec);self.assertEqual(len(data['conflicts']),1);self.assertEqual(len(canon_index.search(p,data,'hero cloak')['matches']),2)
            spec['locks'][0]['quote']='fabricated'
            with self.assertRaisesRegex(ValueError,'quote mismatch'):canon_index.index(p,spec)
            (p/'source.txt').write_text('changed')
            with self.assertRaisesRegex(ValueError,'stale'):canon_index.search(p,data,'hero')

class IntentTests(unittest.TestCase):
    def test_intent_binds_exact_payload_and_expiry(self):
        now=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc);fp='a'*64
        a=action_intent.intent(CHANNEL,fp,'schedule',VIDEO,'2026-01-02T10:00:00+07:00',{'privacy':'private'})
        r=action_intent.receipt(a,'Owner','fixture','2026-01-01T01:00:00+00:00')
        self.assertFalse(action_intent.check(a,r,'Owner',now)['external_write_authorized'])
        b=action_intent.intent(CHANNEL,fp,'schedule',VIDEO,'2026-01-02T11:00:00+07:00',{'privacy':'private'})
        with self.assertRaisesRegex(ValueError,'intent changed'):action_intent.check(b,r,'Owner',now)
        with self.assertRaisesRegex(ValueError,'expired'):action_intent.check(a,r,'Owner',now+dt.timedelta(hours=2))
        with self.assertRaises(ValueError):action_intent.intent(CHANNEL,fp,'publish_public',None,payload={})
