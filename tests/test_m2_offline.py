import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import render_contract as r


class ContractTests(unittest.TestCase):
    def test_cumulative_rounding_and_no_narration_trim(self):
        rows = r.timeline([(2001, 0, 0)] * 7, 24)
        self.assertEqual([row['end_frame'] for row in rows], list(range(2, 9)))
        self.assertEqual(rows[-1]['voice_end_sample'], 14007)
        self.assertEqual(rows[-1]['end_pts'], 16000)
        self.assertEqual(rows[1]['voice_start_sample'], 2001)
        self.assertEqual(rows[0]['alignment_error_samples'], 0)
        self.assertEqual(rows[1]['alignment_error_samples'], 1999)

    def test_subtitle_timing_and_safe_area(self):
        row = r.timeline([(14401, 4800, 2400)], 24)[0]
        layout = {'safe_area': [500, 500, 9500, 8500], 'caption_box': [1000, 6500, 9000, 8300]}
        cue = r.subtitle('Synthetic caption', row, layout)
        self.assertEqual((cue['start_ms'], cue['end_ms']), (0, 300))
        with self.assertRaisesRegex(ValueError, 'safe area'):
            r.subtitle('Synthetic caption', row, {**layout, 'caption_box': [1000, 6500, 9000, 8600]})
        with self.assertRaisesRegex(ValueError, 'caption'):
            r.subtitle('line\n\nline', row, layout)

    def test_stale_receipt_is_not_a_cache_hit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = r.Cache(root, 'test-runtime', False)
            key, entry, _ = cache.obtain('scene', {'gap_samples': 480}, [], lambda _: None)
            receipt = entry / 'receipt.json'
            changed = json.loads(receipt.read_text())
            changed['manifest']['dependencies']['gap_samples'] = 0
            receipt.write_text(json.dumps(changed))
            read_only = r.Cache(root, 'test-runtime', True)
            with self.assertRaisesRegex(ValueError, 'assembly-only'):
                read_only.obtain('scene', {'gap_samples': 480}, [], lambda _: self.fail('unexpected build'))
            self.assertEqual(cache.obtain('scene', {'gap_samples': 480}, [], lambda _: None)[0], key)
            self.assertEqual(cache.stats['quarantined'], 1)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / 'cache'
        self.plan: dict[str, Any] = {
            'contract_version': '1.0', 'adapter': 'ffmpeg-stills',
            'width': 64, 'height': 48, 'fps': 24,
            'subtitles': {'safe_area': [500, 500, 9500, 8500], 'caption_box': [1000, 6500, 9000, 8300]},
            'scenes': [],
        }
        for i, samples in enumerate((25001, 20137, 20137)):
            stem = f's{i}'
            (self.root / f'{stem}.ppm').write_bytes(b'P6\n64 48\n255\n' + bytes([50 * i, 80, 130]) * 64 * 48)
            with wave.open(str(self.root / f'{stem}.wav'), 'wb') as f:
                f.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
                f.writeframes(b''.join(struct.pack('<h', int(4500 * math.sin(k * .06))) for k in range(samples)))
            self.plan['scenes'].append({'id': stem, 'image': f'{stem}.ppm', 'audio': f'{stem}.wav',
                                        'expected_voice_samples': samples, 'caption': stem, 'motion': 'zoom_in'})
        self.plan['scenes'][0].update(gap_ms=20, end_hold_ms=15)
        self.plan['music'] = {'path': 's2.wav', 'gain_db': -24}

    def run_render(self, name, **kwargs):
        plan = self.root / 'plan.json'
        plan.write_text(json.dumps(self.plan))
        return r.render(plan, self.root / f'{name}.mp4', self.cache, **kwargs)

    def entry(self, key):
        return self.cache / 'render-v1' / key

    def test_real_output_and_assembly_only(self):
        first = self.run_render('first')
        second = self.run_render('second', assembly_only=True)
        self.assertEqual(first['lineage'], second['lineage'])
        self.assertEqual(second['cache']['built'], 0)
        self.assertEqual(first['technical']['video_frames'], 34)
        self.assertEqual(first['technical']['last_video_pts'], 66000)
        self.assertEqual(first['technical']['post_loudnorm_sample_rate'], 48000)
        self.assertEqual(first['technical']['post_loudnorm_samples'], 68000)
        self.assertEqual(first['technical']['subtitle_cues'], 3)
        self.assertEqual(first['technical']['timeline'][0]['gap_samples'], 960)
        self.assertEqual(first['technical']['timeline'][0]['end_hold_samples'], 720)
        self.assertEqual(first['technical']['final_quantization_silence_samples'], 1045)
        self.assertTrue(first['technical']['av_decode_pass'])
        master = self.root / 'first.mp4'
        audio = next(s for s in r.media_info(master) if s['codec_type'] == 'audio')
        self.assertEqual((audio['start_pts'], audio['time_base'], audio['duration_ts']), (0, '1/48000', 68000))
        self.assertEqual(first['technical']['master_audio_stream_duration_samples'], audio['duration_ts'])
        packets = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                                                      '-show_entries', 'packet=pts,duration', '-of', 'json', str(master)]))['packets']
        self.assertEqual((packets[-1]['pts'], packets[-1]['duration']), (67584, 416))
        self.assertEqual(first['technical']['master_audio_first_packet_pts'], packets[0]['pts'])
        self.assertEqual(first['technical']['master_audio_signaled_skip_samples'], 1024)
        self.assertEqual(packets[0]['pts'], -1024)
        pcm = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(master),
                                       '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'])
        decoded, partial = divmod(len(pcm), 4)  # stereo s16le bytes per sample frame
        self.assertEqual(partial, 0)
        self.assertIn(decoded, (68000, 68608))  # trimmed by the decoder or a complete final 1024-sample frame
        self.assertEqual(first['technical']['master_audio_decoded_samples'], decoded)
        self.assertEqual(first['technical']['master_audio_decoded_tail_samples'], decoded - 68000)
        self.assertEqual(first['lineage']['artifacts']['master']['sha256'], r.sha(master))
        self.assertEqual(json.loads(master.with_suffix('.render.json').read_text())['technical'], first['technical'])
        creative = json.loads(master.with_suffix('.creative.json').read_text())
        self.assertEqual(creative['master_sha256'], r.sha(master))
        self.assertEqual(creative['status'], 'not_reviewed')
        self.assertEqual(first['technical']['subtitle_placement'], 'player_controlled')

    def test_partial_cache_corruption_and_layer_invalidation(self):
        first = self.run_render('first')
        scene = first['lineage']['scenes'][0]
        bad = self.entry(scene['visual_key']) / 'video.mp4'
        original = bad.read_bytes()
        corrupt = original[:-1] + bytes([original[-1] ^ 1])
        bad.write_bytes(corrupt)
        with self.assertRaisesRegex(ValueError, 'assembly-only'):
            self.run_render('missing', assembly_only=True)
        self.assertFalse((self.root / 'missing.mp4').exists())
        repaired = self.run_render('repaired')
        self.assertEqual(repaired['cache']['built'], 1)
        self.assertEqual(repaired['cache']['quarantined'], 1)
        self.assertTrue(any(p.read_bytes() == corrupt for p in bad.parent.parent.glob('.quarantine-*/video.mp4')))
        self.run_render('hit', assembly_only=True)
        self.plan['scenes'][0]['caption'] = 'Edited subtitle'
        captions = self.run_render('captions', assembly_only=True)
        self.assertEqual(captions['lineage']['scenes'], repaired['lineage']['scenes'])
        self.assertNotEqual(captions['lineage']['artifacts']['captions'], repaired['lineage']['artifacts']['captions'])
        self.plan['scenes'][0]['motion'] = 'zoom_out'
        motion = self.run_render('motion')
        self.assertEqual(motion['cache']['built'], 2)
        self.assertEqual(motion['lineage']['scenes'][0]['narration_key'], scene['narration_key'])
        self.assertNotEqual(motion['lineage']['scenes'][0]['visual_key'], scene['visual_key'])

    def test_interrupted_publication_resume_and_immutability(self):
        real_publish = r.publish

        def interrupted(src, dst):
            if dst.suffix == '.mp4':
                raise InterruptedError('fixture at final link')
            real_publish(src, dst)

        with patch.object(r, 'publish', side_effect=interrupted), self.assertRaises(InterruptedError):
            self.run_render('interrupted')
        master = self.root / 'interrupted.mp4'
        self.assertTrue(master.with_suffix('.render.json').is_file())
        self.assertFalse(master.exists())
        self.plan['scenes'][0]['caption'] = 'Different plan'
        with self.assertRaisesRegex(ValueError, 'pending render identity'):
            self.run_render('interrupted', assembly_only=True)
        self.plan['scenes'][0]['caption'] = 's0'
        self.run_render('interrupted', assembly_only=True)
        with self.assertRaisesRegex(ValueError, 'new MP4'):
            self.run_render('interrupted')
        self.assertTrue(master.is_file())

    def test_lock_overlap_and_early_voice_mismatch(self):
        with r.lock_directories([self.root]), self.assertRaisesRegex(ValueError, 'in use'):
            self.run_render('locked')
        self.plan['scenes'][0]['expected_voice_samples'] += 1
        with self.assertRaisesRegex(ValueError, 'narration sample count'):
            self.run_render('mismatch')
        self.assertFalse((self.root / 'mismatch.mp4').exists())

    def test_refuses_unrelated_sidecar_and_unrecognized_contract(self):
        sidecar = self.root / 'existing.srt'
        sidecar.write_text('unrelated')
        with self.assertRaisesRegex(ValueError, 'unrelated sidecar'):
            self.run_render('existing')
        self.assertEqual(sidecar.read_text(), 'unrelated')
        self.plan['contract_version'] = '2.0'
        with self.assertRaisesRegex(ValueError, 'unsupported renderer contract'):
            self.run_render('unsupported')
        self.assertFalse((self.root / 'unsupported.mp4').exists())

    def test_interrupted_cache_commit(self):
        original_rename = Path.rename
        seen = 0

        def interrupt_once(src, dst):
            nonlocal seen
            if src.name.startswith('.work-'):
                seen += 1
                if seen == 2:
                    raise InterruptedError('fixture before cache commit')
            return original_rename(src, dst)

        with patch.object(Path, 'rename', interrupt_once), self.assertRaises(InterruptedError):
            self.run_render('attempt')
        self.assertFalse((self.root / 'attempt.mp4').exists())
        resumed = self.run_render('attempt')
        self.assertGreaterEqual(resumed['cache']['hits'], 1)
        self.assertTrue((self.root / 'attempt.mp4').is_file())

    def test_cli_plan_at_30fps_without_music_or_captions(self):
        self.plan['fps'] = 30
        self.plan.pop('music')
        self.plan.pop('subtitles')
        for scene in self.plan['scenes']:
            scene.pop('caption')
        plan = self.root / 'plan.json'
        plan.write_text(json.dumps(self.plan))
        master = self.root / 'cli.mp4'
        command = [sys.executable, '-B', str(ROOT / 'tools' / 'production_render.py'), str(plan), str(master),
                   '--cache', str(self.cache), '--render-contract', '1.0']
        result = json.loads(subprocess.check_output(command))
        self.assertEqual(result['technical']['last_video_pts'], 65600)
        self.assertEqual(result['technical']['subtitle_placement'], 'not_applicable')
        self.assertEqual(master.with_suffix('.srt').read_bytes(), b'')
