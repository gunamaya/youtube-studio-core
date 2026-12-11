import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import contract_v1 as c
from capability_registry import CapabilityRegistry

V = json.loads((ROOT / 'docs/contracts/fixtures-v1.json').read_text())
NOW = '2026-12-10T01:00:00Z'
END = '2026-12-10T02:00:00Z'
START = '2026-12-10T00:00:00Z'
HASH = 'a' * 64
R = dict(cpu_millis=1000, memory_bytes=100, scratch_bytes=100, gpu_count=0)


def envelope():
    return dict(schema_version='1.0', tenant_id='tenant-a', producer_id='agent-a',
                operation='render', mission_id='m', domain_job_id='j', trace_id='t',
                idempotency_key='key', payload_sha256=c.payload_hash({}), grant_ref='g', payload={})


def capability(**changes):
    return dict(dict(tenant_id='tenant-a', capability_id='ffmpeg', provider='local', adapter='cli',
                     version='9', implementation_sha256=HASH, implementation_status='IMPLEMENTED',
                     verification_status='VERIFIED_LOCAL', observed_at=START, expires_at=END,
                     permissions=['render'], resources={'measured': R, 'advertised': R},
                     economics=dict(currency='USD', cost_minor=0, quota_remaining=1),
                     terms_status='APPROVED', evidence=['test-receipt'], limitations=[]), **changes)


class ContractTest(unittest.TestCase):
    def test_version_vectors_and_additive_fields(self):
        for case in V['versions']:
            self.assertEqual(c.negotiate(case['offered']), case['selected'])
        c.validate_envelope(envelope() | V['additive_fields'])
        with self.assertRaises(c.ContractError):
            c.validate_envelope(envelope() | {'schema_version': '1.1'})

    def test_canonical_vectors_and_invalid_json(self):
        for case in V['hash_vectors']:
            self.assertEqual(c.payload_hash(case['payload']), case['sha256'])
        for raw in ('{"a":1,"a":2}', '{"a":1.5}', '{"a":9007199254740992}', '"\\ud800"'):
            with self.subTest(raw=raw), self.assertRaises(c.ContractError):
                c.load_payload(raw)

    def test_replay_and_conflict(self):
        e = envelope()
        self.assertEqual(c.compare_intents(e, e | {'trace_id': 'new-trace'}), 'REPLAY')
        self.assertEqual(c.compare_intents(e, e | {'mission_id': 'other'}), 'CONFLICT')
        self.assertEqual(c.compare_intents(e, e | {'tenant_id': 'tenant-b'}), 'DIFFERENT_SCOPE')
        self.assertEqual(c.compare_intents(e, e | {'payload': {'n': 1}, 'payload_sha256': c.payload_hash({'n': 1})}), 'CONFLICT')

    def test_grant_missing_expired_revoked_and_binding(self):
        e = envelope()
        for vector in V['grant_vectors']:
            self.assertEqual(c.intent_hash(vector['envelope']), vector['intent_sha256'])
        g = dict(grant_id='g', tenant_id='tenant-a', subject_id='agent-a', operation='render',
                 intent_sha256=c.intent_hash(e), not_before=START, expires_at=END, revoked_at=None)
        self.assertTrue(c.match_grant(e, g, NOW))
        for record in (None, g | {'expires_at': NOW}, g | {'revoked_at': NOW}, g | {'tenant_id': 'tenant-b'}, g | {'intent_sha256': HASH}):
            self.assertFalse(c.match_grant(e, record, NOW))

    def test_receipt_and_artifacts(self):
        e = envelope()
        artifact = dict(tenant_id=e['tenant_id'], artifact_id='a', sha256=HASH, size_bytes=2)
        r = {k: e[k] for k in ('schema_version', 'tenant_id', 'mission_id', 'domain_job_id', 'trace_id', 'operation')}
        r.update(receipt_id='r', attempt_id='a', artifacts=[artifact])
        for case in V['outcome_vectors']:
            value = r | {k: case[k] for k in ('state', 'external_outcome')}
            self.assertEqual(c.validate_receipt(value, e), case['reconcile'])
            self.assertEqual(c.next_external_step(value, e),
                             'RECONCILE_ONLY' if case['reconcile'] else 'NO_AUTOMATIC_ACTION')
        value = r | dict(state='SUCCEEDED', external_outcome='CONFIRMED')
        for replacement in (dict(mission_id='other'), dict(external_outcome='UNKNOWN'), dict(artifacts=[artifact | {'tenant_id': 'b'}]), *[dict(artifacts=[artifact | {'sha256': h}]) for h in V['bad_digests']]):
            with self.assertRaises(c.ContractError):
                c.validate_receipt(value | replacement, e)

    def test_registry_scope_freshness_and_measured_resources(self):
        req = dict(tenant_id='tenant-a', capability_id='ffmpeg', operation='render', now=NOW,
                   version='9', fingerprint=HASH, required=R, max_cost_minor=0, currency='USD')
        self.assertEqual(CapabilityRegistry([capability()]).eligibility(**req), 'ELIGIBLE_OFFLINE')
        with self.assertRaisesRegex(c.ContractError, 'INVALID_REQUIREMENTS'):
            CapabilityRegistry([capability()]).eligibility(**(req | {'required':R | {'accelerator_vram':1}}))
        for changes, expected in [({'tenant_id':'tenant-b'}, 'UNAVAILABLE'), ({'now':END}, 'STALE'),
                                  ({'operation':'write'}, 'OUT_OF_SCOPE'), ({'version':'8'}, 'INCOMPATIBLE'),
                                  ({'required':R | {'memory_bytes':101}}, 'RESOURCE_MISMATCH')]:
            self.assertEqual(CapabilityRegistry([capability()]).eligibility(**(req | changes)), expected)
        with self.assertRaises(c.ContractError):
            CapabilityRegistry([capability(implementation_status='DECLARED')])
        for changes, expected in [({'implementation_status':'DECLARED', 'verification_status':'AVAILABLE_UNTESTED'}, 'UNVERIFIED'),
                                   ({'verification_status':'AVAILABLE_UNTESTED'}, 'UNVERIFIED'),
                                   ({'terms_status':'UNKNOWN'}, 'TERMS_NOT_APPROVED'),
                                   ({'economics':dict(currency='USD', cost_minor=0, quota_remaining=None)}, 'BUDGET_OR_QUOTA'),
                                   ({'resources':dict(measured=None, advertised=R)}, 'RESOURCE_MISMATCH')]:
            self.assertEqual(CapabilityRegistry([capability(**changes)]).eligibility(**req), expected)
