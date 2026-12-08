import json, shutil, subprocess, sys, tempfile, unittest, wave, struct, math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg unavailable')
class RenderTest(unittest.TestCase):
 def test_two_scene_mp4(self):
    with tempfile.TemporaryDirectory() as tmp:
      p=Path(tmp)
      for i in range(2):
        (p/f'{i}.ppm').write_bytes(b'P6\n64 64\n255\n'+bytes([30+i*90,80,130])*64*64)
        with wave.open(str(p/f'{i}.wav'),'wb') as f:
          f.setparams((1,2,16000,0,'NONE','not compressed'));f.writeframes(b''.join(struct.pack('<h',int(1000*math.sin(2*math.pi*440*k/16000))) for k in range(8000)))
      (p/'plan.json').write_text(json.dumps({'width':320,'height':180,'fps':30,'scenes':[{'image':f'{i}.ppm','audio':f'{i}.wav','motion':'zoom' if i else 'static','gap':0.1} for i in range(2)]}))
      subprocess.run([sys.executable,str(ROOT/'tools/render_stills.py'),str(p/'plan.json'),str(p/'master.mp4')],check=True,capture_output=True)
      d=json.loads(subprocess.check_output([sys.executable,str(ROOT/'tools/media_probe.py'),str(p/'master.mp4')]))
      self.assertEqual({x['codec_type'] for x in d['streams']},{'video','audio'});v=next(x for x in d['streams'] if x['codec_type']=='video');self.assertEqual((v['width'],v['height']),(320,180));self.assertAlmostEqual(float(d['format']['duration']),1.2,delta=.15)
