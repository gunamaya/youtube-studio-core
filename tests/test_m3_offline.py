import multiprocessing as mp
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import contract_v1 as v1
import workflow_queue as w


def intent(key='job', tenant='account', mode='success', **options):
    payload = {'mode': mode, **options}
    return dict(schema_version='1.0', tenant_id=tenant, producer_id='producer',
                operation='synthetic.run', mission_id='mission', domain_job_id=key,
                trace_id='trace', idempotency_key=key, grant_ref='grant',
                payload=payload, payload_sha256=v1.payload_hash(payload))


def grant(envelope):
    return dict(grant_id='grant', tenant_id='account', subject_id='producer',
                operation='synthetic.run', intent_sha256=v1.intent_hash(envelope),
                not_before='2020-01-01T00:00:00Z', expires_at='2099-01-01T00:00:00Z',
                revoked_at=None)


def queue(path, **kw):
    kw.setdefault('resolver', grant)
    kw.setdefault('limits', w.Limits(100, 10_000, 10_000, 0, 50))
    return w.WorkflowQueue(path, 'account', **kw)


def contender(path, gate, ready, output, owner):
    ready.put(owner)
    if not gate.wait(10):
        raise RuntimeError('missing race gate')
    q = queue(path)
    job = q.submit(intent())
    claim = q.claim(owner, lease_ms=30_000)
    output.put((job['job_id'], claim))


def crash_submit(path, before):
    class CrashQueue(w.WorkflowQueue):
        def _notice(self, db, state, job_id, reason, receipt_id, now):
            super()._notice(db, state, job_id, reason, receipt_id, now)
            if before:
                os._exit(41)

    q = CrashQueue(path, 'account', resolver=grant)
    q.submit(intent())
    os._exit(42)


def crash_finish(path, before):
    class CrashQueue(w.WorkflowQueue):
        def _notice(self, db, state, job_id, reason, receipt_id, now):
            super()._notice(db, state, job_id, reason, receipt_id, now)
            if before and state == 'PARTIAL':
                os._exit(43)

    q = CrashQueue(path, 'account', resolver=grant, limits=w.Limits(100, 100, 100, 0, 50))
    claim = q.claim('child', lease_ms=1000)
    assert q.begin(claim)['state'] == 'RUNNING'
    q.finish(claim)
    os._exit(44)


def late_worker(path, ready, release, output):
    q = queue(path)
    claim = q.claim('late', lease_ms=30_000)
    ready.put(q.begin(claim)['state'])
    if not release.wait(10):
        raise RuntimeError('missing overlap gate')
    try:
        q.finish(claim)
    except w.FenceError:
        output.put('FENCED')
    else:
        output.put('NOT FENCED')


def crash_backup(path, destination):
    class InterruptedSource(sqlite3.Connection):
        def backup(self, target, **kwargs):
            def die_before_publish(*_):
                os._exit(46)

            super().backup(target, pages=1, progress=die_before_publish)

    def connect():
        db = sqlite3.connect(path, factory=InterruptedSource)
        db.row_factory = sqlite3.Row
        return db

    q = queue(path)
    with patch.object(q, '_connect', connect):
        q.backup(destination)


def crash_delivery(path):
    class CrashQueue(w.WorkflowQueue):
        def _ack_delivery(self, incident):
            os._exit(45)

    CrashQueue(path, 'account').deliver_once(available=True)


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / 'queue.sqlite')
        self.now = time.time_ns() // 1_000_000
        self.q = queue(self.path, clock_ms=lambda: self.now)
        self.ctx = mp.get_context('spawn')

    def child(self, target, *args):
        p = self.ctx.Process(target=target, args=(self.path, *args))
        p.start()
        self.addCleanup(self.cleanup_child, p)
        return p

    @staticmethod
    def cleanup_child(p):
        if p.is_alive():
            p.kill()
        p.join(5)
        p.close()

    def exited(self, p, code=0):
        p.join(10)
        self.assertEqual(p.exitcode, code)

    def test_spawned_reservation_and_claim_race(self):
        gate, ready, result = self.ctx.Event(), self.ctx.Queue(), self.ctx.Queue()
        self.path += '.cold'
        children = [self.child(contender, gate, ready, result, f'worker-{n}') for n in range(4)]
        self.assertEqual(len({ready.get(timeout=10) for _ in children}), len(children))
        gate.set()
        rows = [result.get(timeout=10) for _ in children]
        for p in children:
            self.exited(p)
        self.assertEqual(len({row[0] for row in rows}), 1)
        self.assertEqual(sum(row[1] is not None for row in rows), 1)
        q = queue(self.path)
        self.assertEqual(q.submit({**intent(), 'trace_id': 'another'})['job_id'], rows[0][0])
        with self.assertRaises(w.ConflictError):
            q.submit(intent(mode='partial'))

    def test_spawn_exit_on_both_sides_of_admission_commit(self):
        self.exited(self.child(crash_submit, True), 41)
        self.assertEqual(self.q.notices(), [])
        self.exited(self.child(crash_submit, False), 42)
        row = self.q.submit(intent())
        self.assertEqual(row['state'], 'BLOCKED')
        self.assertEqual(len(self.q.notices()), 1)
        v1.validate_receipt(row['receipt'], intent())
        self.assertEqual(queue(self.path).submit(intent())['receipt'], row['receipt'])

    def test_spawn_exit_on_both_sides_of_completion_commit(self):
        self.now = time.time_ns() // 1_000_000
        first = self.q.submit(intent('first', mode='partial'))['job_id']
        self.exited(self.child(crash_finish, True), 43)
        self.assertEqual(self.q.get(first)['state'], 'RUNNING')
        self.assertEqual(self.q.notices(), [])
        self.now = time.time_ns() // 1_000_000 + 2000
        self.assertEqual(self.q.reconcile(), 1)
        self.assertEqual(self.q.get(first)['state'], 'UNKNOWN')
        self.q = queue(self.path)
        second = self.q.submit(intent('second', mode='partial'))['job_id']
        self.exited(self.child(crash_finish, False), 44)
        self.assertEqual(self.q.get(second)['receipt']['state'], 'PARTIAL')
        self.assertEqual([n['state'] for n in self.q.notices()], ['UNKNOWN', 'PARTIAL'])

    def test_timeout_overlap_no_blind_retry(self):
        first = self.q.submit(intent('first', timeout_ms=1000, max_attempts=3))['job_id']
        ready, release, result = self.ctx.Queue(), self.ctx.Event(), self.ctx.Queue()
        p = self.child(late_worker, ready, release, result)
        self.assertEqual(ready.get(timeout=10), 'RUNNING')
        self.assertIsNone(queue(self.path).claim('concurrent'))
        self.now += 5000
        second = self.q.submit(intent('second'))['job_id']
        self.assertEqual(self.q.run_once('next')['job_id'], second)
        self.assertEqual(self.q.get(first)['state'], 'UNKNOWN')
        release.set()
        self.assertEqual(result.get(timeout=10), 'FENCED')
        self.exited(p)
        self.assertIsNone(self.q.claim('next'))
        self.assertEqual(v1.next_external_step(self.q.get(first)['receipt'],
                                              intent('first', timeout_ms=1000, max_attempts=3)),
                         'RECONCILE_ONLY')

    def test_claim_expiry_same_owner_generation_and_restart(self):
        job = self.q.submit(intent())['job_id']
        old = self.q.claim('same', lease_ms=10)
        self.now += 10
        q = queue(self.path, clock_ms=lambda: self.now)
        new = q.claim('same')
        self.assertEqual(new.job_id, job)
        self.assertGreater(new.generation, old.generation)
        with self.assertRaises(w.FenceError):
            q.begin(old)
        with self.assertRaises(w.FenceError):
            q.begin(w.Claim(new.job_id, 'other', new.generation))
        self.assertEqual(q.begin(new)['state'], 'RUNNING')
        self.assertEqual(q.finish(new)['state'], 'SUCCEEDED')
        with self.assertRaises(w.FenceError):
            q.finish(new)

    def test_running_lease_expiry_denies_completion_before_reconcile(self):
        job = self.q.submit(intent())['job_id']
        claim = self.q.claim('worker', lease_ms=10)
        self.q.begin(claim)
        self.now += 10
        with self.assertRaises(w.FenceError):
            self.q.finish(claim)
        self.assertEqual(self.q.get(job)['state'], 'RUNNING')
        self.assertEqual(self.q.reconcile(), 1)
        self.assertEqual(self.q.reconcile(), 0)
        self.assertEqual(self.q.get(job)['receipt']['reason'], 'RUNNING_LEASE_EXPIRED')

    def test_raw_json_rejects_duplicate_key_without_reservation(self):
        raw = v1.canonical_payload(intent())
        with self.assertRaises(v1.ContractError):
            self.q.submit(raw[:-1] + b',"tenant_id":"account"}')
        self.assertIsNone(self.q.claim('worker'))
        self.assertEqual(self.q.submit(raw)['state'], 'QUEUED')

    def test_retry_backoff_and_exhaustion(self):
        row = self.q.submit(intent(mode='transient', max_attempts=2))
        job = row['job_id']
        first = self.q.run_once('worker')
        self.assertEqual(first['state'], 'QUEUED')
        self.assertEqual(first['receipt']['error_class'], 'TRANSIENT')
        self.assertIsNone(self.q.run_once('worker'))
        self.now = first['available_at_ms']
        final = self.q.run_once('worker')
        self.assertEqual(final['state'], 'FAILED')
        self.assertEqual(final['attempts'], 2)
        self.assertNotEqual(first['receipt']['attempt_id'], final['receipt']['attempt_id'])
        self.assertEqual(self.q.receipts(job), [first['receipt'], final['receipt']])
        self.assertEqual(self.q.get(job), final)
        self.assertIsNone(self.q.run_once('worker'))
        self.assertEqual(len(self.q.notices()), 1)

    def test_real_one_shot_timeout_is_unknown(self):
        q = queue(self.path)
        q.submit(intent(mode='slow', delay_ms=500, timeout_ms=20))
        final = q.run_once('worker')
        self.assertEqual(final['state'], 'UNKNOWN')
        self.assertEqual(final['attempts'], 1)
        self.assertIsNone(q.run_once('worker'))

    def test_controls_and_revocation_at_start(self):
        g = grant(intent())
        q = queue(self.path, resolver=lambda _: g)
        job = q.submit(intent())['job_id']
        old = q.claim('worker')
        self.assertEqual(q.control(job, 'hold')['state'], 'HELD')
        with self.assertRaises(w.FenceError):
            q.begin(old)
        self.assertIsNone(q.claim('worker'))
        self.assertEqual(q.control(job, 'resume')['state'], 'QUEUED')
        fresh = q.claim('worker')
        g['revoked_at'] = '2020-01-01T00:00:00Z'
        self.assertEqual(q.begin(fresh)['state'], 'BLOCKED')
        self.assertEqual(q.control(job, 'resume')['state'], 'BLOCKED')
        self.assertEqual(q.control(job, 'cancel')['state'], 'CANCELLED')
        self.assertEqual(q.get(job)['attempts'], 0)
        self.assertEqual(len(q.notices()), 1)

    def test_begin_checks_exact_expiry_after_lookup_with_one_clock_sample(self):
        expiry = 1893456000000  # 2030-01-01T00:00:00Z
        for offset, state in [(-1, 'RUNNING'), (0, 'BLOCKED')]:
            with self.subTest(offset=offset):
                path = Path(self.tmp.name) / f'expiry-{offset}.sqlite'
                now, calls, resolving_start = expiry - 10, [], False

                def clock():
                    calls.append(now)
                    return now

                def resolve(envelope):
                    nonlocal now
                    if resolving_start:
                        now = expiry + offset
                    return {**grant(envelope), 'expires_at': '2030-01-01T00:00:00Z'}

                q = queue(path, resolver=resolve, clock_ms=clock)
                job = q.submit(intent())['job_id']
                claim = q.claim('worker')
                resolving_start = True
                calls.clear()
                row = q.begin(claim)
                self.assertEqual(row['state'], state)
                self.assertEqual(calls, [expiry + offset])
                with closing(sqlite3.connect(path)) as sql:
                    spent, = sql.execute('SELECT spent FROM account').fetchone()
                    deadline, = sql.execute('SELECT deadline FROM jobs WHERE id=?', (job,)).fetchone()
                if offset == 0:
                    self.assertEqual((row['attempts'], spent, deadline), (0, 0, None))
                    self.assertEqual(row['receipt']['reason'], 'GRANT_DENIED')
                    self.assertEqual(row['receipt']['recorded_at_ms'], expiry)
                else:
                    self.assertEqual((row['attempts'], spent, deadline), (1, 1, expiry - 1 + 5000))

    def test_wal_retry_without_sqlite_error_code(self):
        db = Mock(spec=sqlite3.Connection)
        busy = sqlite3.OperationalError('database is locked')
        self.assertFalse(hasattr(busy, 'sqlite_errorcode'))
        db.execute.side_effect = [busy, Mock(fetchone=Mock(return_value=('wal',)))]

        with patch.object(w.time, 'sleep') as sleep:
            w.WorkflowQueue._enable_wal(db)
            sleep.assert_called_once()
        self.assertEqual(db.execute.call_count, 2)
        db.execute.assert_called_with('PRAGMA journal_mode=WAL')

        db.reset_mock()
        other = sqlite3.OperationalError('attempt to write a readonly database')
        db.execute.side_effect = other
        with patch.object(w.time, 'sleep') as sleep, self.assertRaises(sqlite3.OperationalError) as raised:
            w.WorkflowQueue._enable_wal(db)
        self.assertIs(raised.exception, other)
        db.execute.assert_called_once_with('PRAGMA journal_mode=WAL')
        sleep.assert_not_called()

    def test_begin_and_synthetic_revoke_share_the_writer_order(self):
        cached = grant(intent())
        resolved, release, revoke_entered = Event(), Event(), Event()

        def resolve(_):
            resolved.set()
            if not release.wait(5):
                raise TimeoutError('test start gate was not released')
            return cached.copy()

        job = self.q.submit(intent())['job_id']
        claim = self.q.claim('worker')
        worker = queue(self.path, resolver=resolve, clock_ms=lambda: self.now)
        revoker = queue(self.path)

        def revoke():
            with closing(sqlite3.connect(self.path, timeout=0)) as sql:
                with self.assertRaises(sqlite3.OperationalError) as busy:
                    sql.execute('BEGIN IMMEDIATE')
                self.assertEqual(str(busy.exception), 'database is locked')
                if hasattr(sqlite3, 'SQLITE_BUSY'):
                    self.assertEqual(busy.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
            revoke_entered.set()
            revoker.revoke_grant('grant')
            return revoker.get(job)['state']

        with ThreadPoolExecutor(max_workers=2) as executor:
            started = executor.submit(worker.begin, claim)
            try:
                self.assertTrue(resolved.wait(5))
                revoked = executor.submit(revoke)
                self.assertTrue(revoke_entered.wait(5))
            finally:
                release.set()
            self.assertEqual(started.result(timeout=5)['state'], 'RUNNING')
            self.assertEqual(revoked.result(timeout=5), 'RUNNING')
        self.assertEqual(self.q.finish(claim)['state'], 'SUCCEEDED')

        restarted = queue(self.path)
        denied = restarted.submit(intent('second'))
        self.assertEqual((denied['state'], denied['attempts']), ('BLOCKED', 0))
        self.assertEqual(denied['receipt']['reason'], 'GRANT_DENIED')

    def test_committed_revocation_blocks_claim_despite_stale_resolver(self):
        cached = grant(intent())
        q = queue(self.path, resolver=lambda _: cached.copy(), clock_ms=lambda: self.now)
        job = q.submit(intent())['job_id']
        claim = q.claim('worker')
        revoker = queue(self.path)
        revoker.revoke_grant('grant')
        revoker.revoke_grant('grant')
        denied = q.begin(claim)
        self.assertEqual((denied['state'], denied['attempts']), ('BLOCKED', 0))
        self.assertEqual(denied['receipt']['reason'], 'GRANT_DENIED')
        self.assertEqual(q.control(job, 'resume')['state'], 'BLOCKED')
        with closing(sqlite3.connect(self.path)) as sql:
            self.assertEqual(sql.execute('SELECT spent FROM account').fetchone(), (0,))

        snapshot = Path(self.tmp.name) / 'revoked.sqlite'
        revoker.backup(snapshot)
        restored = w.WorkflowQueue.restore(snapshot, 'account', resolver=grant, limits=q.limits)
        self.assertEqual(restored.submit(intent('other'))['receipt']['reason'], 'GRANT_DENIED')

    def test_running_hold_and_cancel_do_not_claim_known_outcomes(self):
        for action in ('hold', 'cancel'):
            with self.subTest(action=action):
                job = self.q.submit(intent(action))['job_id']
                claim = self.q.claim('worker')
                self.q.begin(claim)
                self.assertEqual(self.q.control(job, action)['state'], 'UNKNOWN')
                with self.assertRaises(w.FenceError):
                    self.q.finish(claim)
                with self.assertRaises(w.InvalidTransition):
                    self.q.control(job, 'resume')

    def test_policy_tenant_resource_and_budget_fail_closed(self):
        with self.assertRaises(w.ScopeError):
            self.q.submit(intent(tenant='other'))
        with self.assertRaises(w.ScopeError):
            w.WorkflowQueue(self.path, 'other')
        with self.assertRaises(w.ScopeError):
            self.q.get('missing')
        for key, kw, reason in [('gpu', {'resources': {'gpu_count': 1}}, 'RESOURCE_LIMIT'),
                                ('extra', {'resources': {'special_device': 1}}, 'UNSUPPORTED_RESOURCE'),
                                ('budget', {'budget_units': 0}, 'JOB_BUDGET')]:
            row = self.q.submit(intent(key, **kw))
            self.assertEqual((row['state'], row['receipt']['reason']), ('BLOCKED', reason))
        q = queue(self.path, resolver=lambda _: 1 / 0)
        self.assertEqual(q.submit(intent('offline'))['receipt']['reason'], 'RESOLVER_UNAVAILABLE')
        q = queue(self.path, limits=w.Limits(100, 100, 100, 0, 1))
        q.submit(intent('a'))
        q.submit(intent('b'))
        self.assertEqual(q.run_once('worker')['state'], 'SUCCEEDED')
        self.assertEqual(q.run_once('worker')['state'], 'BLOCKED')
        self.assertIsNone(q.run_once('worker'))
        self.assertEqual(q.submit(intent('b'))['receipt']['reason'], 'ACCOUNT_BUDGET')

    def test_allowlist_and_missing_expired_or_unbound_grant(self):
        denied = self.q.submit({**intent(), 'operation': 'youtube.publish'})
        self.assertEqual(denied['receipt']['reason'], 'ADAPTER_NOT_ALLOWLISTED')
        for key, override in [('expired', {'expires_at': '2020-01-02T00:00:00Z'}),
                              ('tenant', {'tenant_id': 'other'}),
                              ('unbound', {'intent_sha256': '0' * 64})]:
            q = queue(self.path, resolver=lambda e: {**grant(e), **override})
            self.assertEqual(q.submit(intent(key))['receipt']['reason'], 'GRANT_DENIED')
        q = queue(self.path, resolver=None)
        self.assertEqual(q.submit(intent('missing-resolver'))['receipt']['reason'], 'RESOLVER_UNAVAILABLE')
        self.assertIsNone(self.q.claim('worker'))

    def test_permanent_failure_and_retry_budget_block(self):
        self.q.submit(intent('failed', mode='failure', max_attempts=5))
        row = self.q.run_once('worker')
        self.assertEqual((row['state'], row['attempts']), ('FAILED', 1))
        self.q.submit(intent('budget', mode='transient', max_attempts=2, budget_units=1))
        row = self.q.run_once('worker')
        self.assertEqual((row['state'], row['receipt']['reason']), ('BLOCKED', 'JOB_BUDGET'))
        self.assertEqual(self.q.control(row['job_id'], 'resume')['state'], 'BLOCKED')
        self.assertIsNone(self.q.run_once('worker'))

    def test_resource_limit_is_rechecked_before_start(self):
        row = self.q.submit(intent(resources={'memory_bytes': 200}))
        claim = self.q.claim('worker')
        q = queue(self.path, clock_ms=lambda: self.now, limits=w.Limits(100, 100, 100, 0, 50))
        denied = q.begin(claim)
        self.assertEqual((denied['attempts'], denied['receipt']['reason']), (0, 'RESOURCE_LIMIT'))
        self.assertEqual(self.q.control(row['job_id'], 'resume')['state'], 'QUEUED')
        self.assertEqual(self.q.run_once('worker')['state'], 'SUCCEEDED')

    def test_outbox_down_retry_and_backup_restore(self):
        self.q.submit(intent(mode='unknown'))
        receipt = self.q.run_once('worker')['receipt']
        notice, = self.q.notices()
        self.assertEqual(notice['state'], 'UNKNOWN')
        self.assertEqual(self.q.deliver_once(available=False)['status'], 'PENDING')
        self.assertIsNone(self.q.deliver_once(available=True))
        self.assertEqual(self.q.deliveries(), [])
        restored = str(Path(self.tmp.name) / 'restored.sqlite')
        self.q.backup(restored)
        q = w.WorkflowQueue.restore(restored, 'account', resolver=grant,
                                    limits=self.q.limits, clock_ms=lambda: self.now)
        self.now += 5000
        self.assertEqual(q.deliver_once(available=True)['status'], 'DELIVERED')
        self.assertIsNone(q.deliver_once(available=True))
        delivered, = q.deliveries()
        self.assertEqual(delivered['incident_id'], notice['incident_id'])
        self.assertEqual(q.submit(intent(mode='unknown'))['receipt'], receipt)
        with closing(sqlite3.connect(restored)) as sql:
            self.assertEqual(sql.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(sql.execute('PRAGMA journal_mode').fetchone()[0], 'wal')

    def test_backup_publishes_only_completed_snapshot_and_never_replaces(self):
        destination = Path(self.tmp.name) / 'snapshot.sqlite'
        self.q.submit(intent())
        self.q.run_once('worker')

        def connect():
            class Source(sqlite3.Connection):
                def backup(source, target, *, pages=-1, progress=None, name='main', sleep=0.250):
                    def before_publish(*_):
                        self.assertFalse(destination.exists())
                        if outcome == 'failure':
                            raise RuntimeError('snapshot interrupted')
                        if outcome == 'competitor':
                            destination.write_bytes(b'keep this file')

                    super().backup(target, pages=pages, progress=before_publish, name=name, sleep=sleep)

            db = sqlite3.connect(self.path, factory=Source)
            db.row_factory = sqlite3.Row
            return db

        for outcome, error in [('failure', RuntimeError), ('competitor', FileExistsError)]:
            with self.subTest(outcome=outcome), patch.object(self.q, '_connect', connect):
                before = set(destination.parent.iterdir())
                with self.assertRaises(error) as caught:
                    self.q.backup(destination)
                if outcome == 'competitor':
                    self.assertEqual(destination.read_bytes(), b'keep this file')
                    destination.unlink()
                else:
                    self.assertEqual(str(caught.exception), 'snapshot interrupted')
                    self.assertFalse(destination.exists())
                self.assertEqual(set(destination.parent.iterdir()), before)

        outcome = 'success'
        with patch.object(self.q, '_connect', connect):
            self.q.backup(destination)
        original = destination.read_bytes()
        self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.q.backup(destination)
        self.assertEqual(destination.read_bytes(), original)

    def test_backup_process_exit_never_exposes_snapshot_and_wal_restores(self):
        destination = Path(self.tmp.name) / 'crash.sqlite'
        with closing(sqlite3.connect(self.path)) as keeper:
            keeper.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            submitted = self.q.submit(intent())
            receipt = self.q.run_once('worker')['receipt']
            self.assertGreater(Path(str(self.path) + '-wal').stat().st_size, 32)
            self.exited(self.child(crash_backup, destination), 46)
            self.assertFalse(destination.exists())
            with self.assertRaises(sqlite3.Error):
                w.WorkflowQueue.restore(destination, 'account')
            self.assertFalse(destination.exists())
            self.q.backup(destination)
            restored = w.WorkflowQueue.restore(destination, 'account')
            replay = restored.submit(intent())
            self.assertEqual(replay['job_id'], submitted['job_id'])
            self.assertEqual(replay['receipt'], receipt)

    def test_restore_rejects_missing_empty_wrong_schema_and_wrong_tenant(self):
        path = Path(self.tmp.name) / 'snapshot.sqlite'
        with self.assertRaises(sqlite3.Error):
            w.WorkflowQueue.restore(path, 'account')
        self.assertFalse(path.exists())

        path.touch()
        with self.assertRaisesRegex(ValueError, 'UNSUPPORTED_QUEUE_SCHEMA'):
            w.WorkflowQueue.restore(path, 'account')
        self.assertEqual(path.read_bytes(), b'')
        path.unlink()

        self.q.backup(path)
        original = path.read_bytes()
        with self.assertRaisesRegex(w.ScopeError, 'ACCOUNT_SCOPE'):
            w.WorkflowQueue.restore(path, 'other')
        self.assertEqual(path.read_bytes(), original)

        with closing(sqlite3.connect(path)) as sql, sql:
            sql.execute('DROP TABLE grant_revocations')
        incomplete = path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'UNSUPPORTED_QUEUE_SCHEMA'):
            w.WorkflowQueue.restore(path, 'account')
        self.assertEqual(path.read_bytes(), incomplete)

        path.unlink()
        self.q.backup(path)
        with closing(sqlite3.connect(path)) as sql, sql:
            sql.execute('DELETE FROM account')
        unbound = path.read_bytes()
        with self.assertRaisesRegex(w.ScopeError, 'ACCOUNT_SCOPE'):
            w.WorkflowQueue.restore(path, 'account')
        self.assertEqual(path.read_bytes(), unbound)

    def test_outbox_lost_ack_redelivery_and_incident_dedup(self):
        q = queue(self.path, resolver=None)
        job = q.submit(intent())['job_id']
        q.control(job, 'hold')
        q.control(job, 'resume')
        self.assertEqual(len(q.receipts(job)), 3)
        notice, = q.notices()
        self.exited(self.child(crash_delivery), 45)
        self.assertEqual(q.notices()[0]['status'], 'PENDING')
        delivery, = q.deliveries()
        self.assertEqual(delivery['incident_id'], notice['incident_id'])
        self.assertEqual(q.deliver_once(available=False)['status'], 'DELIVERED')
        self.assertEqual(q.deliveries(), [delivery])
        self.assertIsNone(q.deliver_once(available=True))

    def test_outbox_retries_are_bounded(self):
        self.q.submit(intent(mode='failure'))
        self.q.run_once('worker')
        for n in range(1, w.DELIVERY_MAX_ATTEMPTS + 1):
            result = self.q.deliver_once(available=False)
            self.assertEqual(result['attempts'], n)
            self.now = result['available']
        self.assertEqual(result['status'], 'DEAD')
        self.assertIsNone(self.q.deliver_once(available=True))
        self.assertEqual(self.q.deliveries(), [])

    def test_replaceable_wake_is_not_delivery_or_authority(self):
        self.q.submit(intent('first'))
        self.q.submit(intent('second'))
        self.assertIsNone(self.q.run_once('worker', wake=w.SyntheticWake(False)))
        wake = w.SyntheticWake(True)
        self.assertEqual(self.q.run_once('worker', wake=wake)['state'], 'SUCCEEDED')
        self.assertIsNone(self.q.run_once('worker', wake=wake))
        self.assertEqual(self.q.run_once('worker')['state'], 'SUCCEEDED')
        self.assertIsNone(self.q.run_once('worker'))
        self.assertEqual(self.q.deliveries(), [])


if __name__ == '__main__':
    unittest.main()
