import json, pathlib, shutil, subprocess, sys, tempfile, unittest, wave, math, struct
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
import production_render as r, audio_alignment as a, media_qa as q, hyperframes_adapter as h

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);p=self.root
        for name,color in [('one',b'\xff\x22\x33'),('two',b'\x11\x99\xff')]:
            (p/f'{name}.ppm').write_bytes(b'P6\n64 48\n255\n'+color*64*48)
            with wave.open(str(p/f'{name}.wav'),'wb') as f:
                f.setparams((1,2,48000,0,'NONE','not compressed'));f.writeframes(b''.join(struct.pack('<h',int(4000*math.sin(i*2*math.pi*440/48000))) for i in range(24000)))
        self.plan={'width':160,'height':90,'fps':24,'scenes':[{'id':'a','image':'one.ppm','audio':'one.wav','motion':'zoom_in','caption':'First scene','gap':.1},{'id':'b','image':'two.ppm','audio':'two.wav','motion':'pan_left','caption':'Second scene'}],'music':{'path':'two.wav','gain_db':-24}}
        self.save()
    def tearDown(self):self.tmp.cleanup()
    def save(self):(self.root/'plan.json').write_text(json.dumps(self.plan))
    def render(self,name):return r.render(self.root/'plan.json',self.root/f'{name}.mp4',self.root/'cache')
    def test_real_render_mix_captions_and_qa(self):
        x=self.render('first');p=self.root;self.assertEqual(x['cache_hits'],0);self.assertEqual(len(x['scenes']),2);self.assertTrue(x['music_sha256']);self.assertEqual(x['caption_timing'],'scene_audio_duration_not_word_alignment');self.assertEqual(x['master_sha256'],r.sha(p/'first.mp4'));v=r.probe(p/'first.mp4');self.assertTrue(any(s['codec_type']=='subtitle' for s in v['streams']));diag=q.inspect(p/'first.mp4',160,90,24,x['planned_seconds'],p/'first.srt');self.assertTrue(diag['technical_subset_pass'],diag)
        print('M4 actual render benchmark:',json.dumps({k:x[k] for k in ('wall_seconds','cache_bytes','output_bytes','duration_seconds')}))
    def test_recovery_and_cache_invalidation(self):
        first=self.render('one-master');second=self.render('second');self.assertEqual(second['cache_hits'],2);self.assertEqual(first['master_sha256'],second['master_sha256']);self.plan['scenes'][1]['motion']='zoom_out';self.save();third=self.render('third');self.assertEqual(third['cache_hits'],1)
        with self.assertRaises(ValueError):self.render('third')
        target=self.root/'cache'/third['scenes'][0]['key']/'video.mp4';target.write_bytes(b'corrupt');fourth=self.render('fourth');self.assertEqual(fourth['cache_hits'],1);self.assertEqual(target.read_bytes(),b'corrupt')
    def test_invalid_inputs(self):
        self.plan['scenes'][1]['id']='a';self.save()
        with self.assertRaises(ValueError):self.render('bad')
        self.assertFalse((self.root/'bad.mp4').exists())
        self.plan['scenes'][1]['id']='b';self.plan['scenes'][0]['image']='../no.png';self.save()
        with self.assertRaises(ValueError):self.render('bad2')
    def test_alignment_validation(self):
        audio=self.root/'one.wav';record={'audio_sha256':r.sha(audio),'timing_kind':'provider_measured','granularity':'word','provider':'fixture','model':'fixture','cues':[{'start':0,'end':.2,'text':'First'},{'start':.2,'end':.5,'text':'word'}]};stats,srt=a.validate(audio,record);self.assertFalse(stats['independently_verified']);self.assertIn('00:00:00,500',srt);record['cues'][1]['start']=.1
        with self.assertRaises(ValueError):a.validate(audio,record)
        record['audio_sha256']='bad'
        with self.assertRaises(ValueError):a.validate(audio,record)
    def test_srt_invalid(self):
        p=self.root/'bad.srt';p.write_text('1\n00:00:00,000 --> 00:00:02,000\nToo long\n');self.assertFalse(q.srt_check(p,1)['valid'])

class HyperFramesTests(unittest.TestCase):
    def test_missing_runtime(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):h.command(t,'0.10.18')
    def test_pin_guard(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t);(p/'node_modules/hyperframes').mkdir(parents=True);(p/'node_modules/.bin').mkdir();(p/'node_modules/hyperframes/package.json').write_text('{"version":"0.10.18"}');(p/'node_modules/.bin/hyperframes').touch();(p/'package-lock.json').write_text('{}')
            with self.assertRaises(ValueError):h.command(p,'0.10.19')
            with patch.object(h.shutil,'which',return_value='/fake/node'):
                self.assertEqual(h.command(p,'0.10.18')[0],p)
                (p/'.env').touch()
                with self.assertRaises(ValueError):h.render(p,'0.10.18',p/'test.mp4')
