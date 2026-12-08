import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import studio, migrate_manifest

class UpgradeTests(unittest.TestCase):
 def test_migration_is_readonly_until_apply_and_drops_old_approval(self):
    with tempfile.TemporaryDirectory() as t:
     p=Path(t)/'pilot';p.mkdir();(p/'opportunity.md').write_text('fixture')
     src=p/'manifest.json';studio.save(src,{'id':'pilot','completed':{'research':studio.evidence(p,'research')},'history':[{'event':'approval_recorded'}]})
     original=src.read_bytes();m,_=migrate_manifest.plan(p);self.assertEqual(src.read_bytes(),original);self.assertEqual(m['schema_version'],2);self.assertEqual(list(m['completed']),['research']);self.assertFalse(any(x['event']=='approval_recorded' for x in m['history']))
     with self.assertRaises(ValueError):migrate_manifest.apply(p,'wrong')
     migrate_manifest.apply(p,studio.digest(src));self.assertEqual((p/'manifest.v1.backup.json').read_bytes(),original);studio.current(p,studio.load(src))
     with self.assertRaises(ValueError):migrate_manifest.plan(p)
 def test_qa_artifact_and_master_binding(self):
    with tempfile.TemporaryDirectory() as t:
     p=Path(t);(p/'master.mp4').write_bytes(b'fixture');f=p/'review.txt';f.write_text('fixture');ref={'path':'review.txt','sha256':studio.digest(f)}
     q={'master_sha256':studio.digest(p/'master.mp4'),'review_run_reference':'test','technical':{'sync':{'artifacts':[ref]}},'creative':{'motion':{'artifacts':[ref]}}}
     studio.qa_evidence(p,q);f.write_text('changed')
     with self.assertRaises(ValueError):studio.qa_evidence(p,q)
     f.write_text('fixture');(p/'master.mp4').write_bytes(b'changed')
     with self.assertRaises(ValueError):studio.qa_evidence(p,q)
 def test_stage_sequence(self):
    with tempfile.TemporaryDirectory() as t:
     with self.assertRaises(ValueError):studio.current(Path(t),{'schema_version':2,'completed':{'brief':{}}})
