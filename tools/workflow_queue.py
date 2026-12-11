"""Account-local workflow queue. The only executor and receiver are synthetic."""

import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

if __package__:
    from . import contract_v1 as v1
else:
    import contract_v1 as v1


class ScopeError(ValueError):
    pass


class ConflictError(ValueError):
    pass


class FenceError(ValueError):
    pass


class InvalidTransition(ValueError):
    pass


RESOURCE_KEYS = ('cpu_millis', 'memory_bytes', 'scratch_bytes', 'gpu_count')
PAYLOAD_KEYS = {'mode', 'resources', 'budget_units', 'max_attempts', 'timeout_ms', 'delay_ms'}
OUTCOMES = {
    'success': ('SUCCEEDED', 'NOT_APPLICABLE', None, 'SYNTHETIC_SUCCESS'),
    'slow': ('SUCCEEDED', 'NOT_APPLICABLE', None, 'SYNTHETIC_SUCCESS'),
    'transient': ('FAILED', 'NOT_ATTEMPTED', 'TRANSIENT', 'SYNTHETIC_TRANSIENT'),
    'failure': ('FAILED', 'NOT_APPLICABLE', 'PERMANENT', 'SYNTHETIC_FAILURE'),
    'partial': ('PARTIAL', 'NOT_APPLICABLE', 'PERMANENT', 'SYNTHETIC_PARTIAL'),
    'unknown': ('UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'SYNTHETIC_UNKNOWN'),
}
INCIDENT_STATES = {'FAILED', 'BLOCKED', 'PARTIAL', 'UNKNOWN'}
RETRY_MS = 1000
DELIVERY_MAX_ATTEMPTS = 5
MAX_LEASE_MS = 60_000
MAX_TIMEOUT_MS = 30_000
MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class Limits:
    cpu_millis: int
    memory_bytes: int
    scratch_bytes: int
    gpu_count: int
    budget_units: int

    def __post_init__(self):
        if not all(v1.quantity(getattr(self, k)) for k in (*RESOURCE_KEYS, 'budget_units')):
            raise ValueError('INVALID_LIMIT')


@dataclass(frozen=True)
class Claim:
    job_id: str
    owner: str
    generation: int


class ManualWake:
    def take(self):
        return True


class SyntheticWake:
    def __init__(self, pending=False):
        self.pending = pending is True

    def take(self):
        ready, self.pending = self.pending, False
        return ready


SCHEMA_VERSION = 2
SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS account (
        singleton INTEGER PRIMARY KEY CHECK(singleton = 1), tenant TEXT NOT NULL,
        spent INTEGER NOT NULL DEFAULT 0 CHECK(spent >= 0))''',
    '''CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, producer TEXT NOT NULL, operation TEXT NOT NULL,
        idempotency_key TEXT NOT NULL, intent_hash TEXT NOT NULL, envelope BLOB NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('QUEUED','CLAIMED','RUNNING','HELD','BLOCKED',
            'CANCELLED','SUCCEEDED','FAILED','PARTIAL','UNKNOWN')),
        created INTEGER NOT NULL, available INTEGER NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
        owner TEXT, lease_until INTEGER, deadline INTEGER, attempts INTEGER NOT NULL DEFAULT 0,
        receipt BLOB, UNIQUE(producer, operation, idempotency_key))''',
    '''CREATE INDEX IF NOT EXISTS queue_due ON jobs(state, available, created)''',
    '''CREATE TABLE IF NOT EXISTS receipts (
        seq INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
        receipt_id TEXT NOT NULL UNIQUE, receipt BLOB NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS outbox (
        seq INTEGER PRIMARY KEY, incident_id TEXT NOT NULL UNIQUE,
        job_id TEXT NOT NULL REFERENCES jobs(id), state TEXT NOT NULL, reason TEXT NOT NULL,
        receipt_id TEXT NOT NULL REFERENCES receipts(receipt_id), available INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','DELIVERED','DEAD')),
        attempts INTEGER NOT NULL DEFAULT 0, UNIQUE(job_id, state, reason))''',
    '''CREATE INDEX IF NOT EXISTS outbox_due ON outbox(status, available, seq)''',
    '''CREATE TABLE IF NOT EXISTS deliveries (
        incident_id TEXT PRIMARY KEY REFERENCES outbox(incident_id), received_at_ms INTEGER NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS grant_revocations (
        grant_ref TEXT NOT NULL PRIMARY KEY)''',
)


def _clock_ms():
    return time.time_ns() // 1_000_000


def _new_id():
    return uuid4().hex


def _bounded(value, maximum):
    return type(value) is int and 1 <= value <= maximum


def _retry_delay(attempt):
    return RETRY_MS * 2 ** (attempt - 1)


def _job_budget(payload):
    return payload.get('budget_units', payload.get('max_attempts', 1))


class WorkflowQueue:
    """Bind one trusted local caller and one database to a tenant; no auth endpoint."""

    def __init__(self, path, tenant, *, resolver=None, limits=None, clock_ms=_clock_ms,
                 _restore=False):
        if not v1.token(tenant):
            raise ScopeError('INVALID_TENANT')
        self.path = Path(path).resolve()
        self.tenant = tenant
        self.resolver = resolver
        self.limits = limits
        self.clock = clock_ms
        if not _restore:
            try:
                self.path.touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                pass
            with closing(self._connect()) as db:
                self._enable_wal(db)
        with self._write() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == SCHEMA_VERSION:
                self._require_schema(db, SCHEMA)
                self._scope(db)
            elif _restore or version not in (0, 1):
                raise ValueError('UNSUPPORTED_QUEUE_SCHEMA')
            else:
                self._require_schema(db, SCHEMA[:-1] if version == 1 else ())
                if version == 1:
                    self._scope(db)
                    db.execute(SCHEMA[-1])
                else:
                    for statement in SCHEMA:
                        db.execute(statement)
                    db.execute('INSERT INTO account(singleton, tenant) VALUES (1, ?)', (tenant,))
                db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
        if _restore:
            with closing(self._connect()) as db:
                self._enable_wal(db)

    @classmethod
    def restore(cls, path, tenant, *, resolver=None, limits=None, clock_ms=_clock_ms):
        """Open an isolated snapshot without initializing or migrating it."""
        return cls(path, tenant, resolver=resolver, limits=limits, clock_ms=clock_ms, _restore=True)

    @staticmethod
    def _require_schema(db, statements):
        expected = {sql.replace(' IF NOT EXISTS', '') for sql in statements}
        found = {row[0] for row in db.execute("SELECT sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'")}
        if found != expected:
            raise ValueError('UNSUPPORTED_QUEUE_SCHEMA')

    @staticmethod
    def _enable_wal(db):
        deadline = time.monotonic() + 5
        while True:
            try:
                if db.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
                    raise RuntimeError('WAL_REQUIRED')
                return
            except sqlite3.OperationalError as exc:
                # Switching journal mode can return BUSY before the connection's busy timer.
                error_code = getattr(exc, 'sqlite_errorcode', None)
                if error_code is None:
                    # Python 3.10 exposes the SQLite message but no result code.
                    busy = str(exc) == 'database is locked'
                else:
                    busy = error_code == sqlite3.SQLITE_BUSY
                if not busy or time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)

    def _connect(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=5, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA synchronous=FULL')
            return db
        except BaseException:
            db.close()
            raise

    @contextmanager
    def _write(self):
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            yield db

    def _scope(self, db):
        row = db.execute('SELECT tenant FROM account WHERE singleton=1').fetchone()
        if row is None or row['tenant'] != self.tenant:
            raise ScopeError('ACCOUNT_SCOPE')

    @staticmethod
    def _job(db, job_id):
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        if row is None:
            raise ScopeError('JOB_NOT_FOUND')
        return row

    @staticmethod
    def _view(row):
        return dict(job_id=row['id'], state=row['state'], generation=row['generation'],
                    attempts=row['attempts'], available_at_ms=row['available'],
                    receipt=v1.load_payload(row['receipt']) if row['receipt'] else None)

    def get(self, job_id):
        with closing(self._connect()) as db:
            self._scope(db)
            return self._view(self._job(db, job_id))

    def receipts(self, job_id):
        with closing(self._connect()) as db:
            self._scope(db)
            self._job(db, job_id)
            return [v1.load_payload(row['receipt']) for row in db.execute(
                'SELECT receipt FROM receipts WHERE job_id=? ORDER BY seq', (job_id,))]

    def _policy_denial(self, envelope, db, attempts):
        if envelope['operation'] != 'synthetic.run':
            return 'POLICY', 'ADAPTER_NOT_ALLOWLISTED'
        payload = envelope['payload']
        if (type(payload) is not dict or type(payload.get('mode')) is not str
                or payload['mode'] not in OUTCOMES or payload.keys() - PAYLOAD_KEYS):
            return 'POLICY', 'UNSUPPORTED_PAYLOAD'
        if (not _bounded(payload.get('max_attempts', 1), MAX_ATTEMPTS)
                or not _bounded(payload.get('timeout_ms', 5000), MAX_TIMEOUT_MS)
                or not v1.quantity(payload.get('delay_ms', 0))
                or payload.get('delay_ms', 0) > MAX_TIMEOUT_MS
                or ('delay_ms' in payload and payload['mode'] != 'slow')):
            return 'POLICY', 'INVALID_EXECUTION_BOUNDS'
        resources = payload.get('resources', {})
        if (type(resources) is not dict or resources.keys() - set(RESOURCE_KEYS)
                or not all(v1.quantity(value) for value in resources.values())):
            return 'RESOURCE', 'UNSUPPORTED_RESOURCE'
        if not isinstance(self.limits, Limits):
            return 'RESOURCE', 'LIMITS_UNAVAILABLE'
        if any(value > getattr(self.limits, key) for key, value in resources.items()):
            return 'RESOURCE', 'RESOURCE_LIMIT'
        budget = _job_budget(payload)
        if not _bounded(budget, 2**53 - 1) or attempts >= budget:
            return 'RESOURCE', 'JOB_BUDGET'
        if self.limits.budget_units <= db.execute('SELECT spent FROM account').fetchone()[0]:
            return 'RESOURCE', 'ACCOUNT_BUDGET'
        return None

    def _resolve_grant(self, envelope, db):
        if db.execute('SELECT 1 FROM grant_revocations WHERE grant_ref=?',
                      (envelope['grant_ref'],)).fetchone() is not None:
            return ('POLICY', 'GRANT_DENIED'), None
        if not callable(self.resolver):
            return ('POLICY', 'RESOLVER_UNAVAILABLE'), None
        try:
            record = self.resolver(v1.load_payload(v1.canonical_payload(envelope)))
        except Exception:
            return ('POLICY', 'RESOLVER_UNAVAILABLE'), None
        return None, record

    def _decision(self, envelope, db, *, attempts=0):
        denial, record = self._policy_denial(envelope, db, attempts), None
        if denial is None:
            denial, record = self._resolve_grant(envelope, db)
        now = self.clock()
        if denial is None:
            utc = datetime.fromtimestamp(now // 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            if not v1.match_grant(envelope, record, utc):
                denial = 'POLICY', 'GRANT_DENIED'
        return denial, now

    def revoke_grant(self, grant_ref):
        if not v1.token(grant_ref):
            raise ValueError('INVALID_GRANT_REF')
        with self._write() as db:
            self._scope(db)
            db.execute('INSERT OR IGNORE INTO grant_revocations(grant_ref) VALUES (?)', (grant_ref,))

    def submit(self, envelope):
        raw = envelope if type(envelope) in (str, bytes) else v1.canonical_payload(envelope)
        envelope = v1.load_payload(raw)
        binding = v1.intent_hash(envelope)
        if envelope['tenant_id'] != self.tenant:
            raise ScopeError('ACCOUNT_SCOPE')
        with self._write() as db:
            self._scope(db)
            scope = tuple(envelope[k] for k in ('producer_id', 'operation', 'idempotency_key'))
            prior = db.execute('SELECT * FROM jobs WHERE producer=? AND operation=? AND idempotency_key=?',
                               scope).fetchone()
            if prior is not None:
                if prior['intent_hash'] != binding:
                    raise ConflictError('IDEMPOTENCY_CONFLICT')
                return self._view(prior)
            denial, now = self._decision(envelope, db)
            job_id = _new_id()
            db.execute('''INSERT INTO jobs(id, producer, operation, idempotency_key, intent_hash,
                         envelope, state, created, available) VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?)''',
                       (job_id, *scope, binding, v1.canonical_payload(envelope), now, now))
            row = self._job(db, job_id)
            if denial:
                row = self._end(db, row, 'BLOCKED', 'NOT_ATTEMPTED', *denial, now)
            return self._view(row)

    def _notice(self, db, state, job_id, reason, receipt_id, now):
        db.execute('''INSERT INTO outbox(incident_id, job_id, state, reason, receipt_id, available)
                      VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(job_id, state, reason) DO NOTHING''',
                   (_new_id(), job_id, state, reason, receipt_id, now))

    def _end(self, db, row, state, outcome, error, reason, now, *, retry_at=None):
        envelope = v1.load_payload(row['envelope'])
        receipt = {k: envelope[k] for k in v1.CORRELATION}
        attempt_id = f"{row['id']}:{row['attempts']}" if row['state'] == 'RUNNING' else _new_id()
        receipt.update(schema_version=v1.VERSION, receipt_id=_new_id(), attempt_id=attempt_id,
                       state=state, external_outcome=outcome, artifacts=[], reason=reason,
                       recorded_at_ms=now, source='SYNTHETIC_QUEUE')
        if error is not None:
            receipt['error_class'] = error
        v1.validate_receipt(receipt, envelope)
        encoded = v1.canonical_payload(receipt)
        db.execute('INSERT INTO receipts(job_id, receipt_id, receipt) VALUES (?, ?, ?)',
                   (row['id'], receipt['receipt_id'], encoded))
        db.execute('''UPDATE jobs SET state=?, owner=NULL, lease_until=NULL, deadline=NULL,
                      available=?, receipt=? WHERE id=?''',
                   (state if retry_at is None else 'QUEUED',
                    row['available'] if retry_at is None else retry_at, encoded, row['id']))
        if retry_at is None and state in INCIDENT_STATES:
            self._notice(db, state, row['id'], reason, receipt['receipt_id'], now)
        return self._job(db, row['id'])

    def _reconcile(self, db, now):
        expired = db.execute('''SELECT * FROM jobs WHERE state IN ('CLAIMED','RUNNING')
                                AND (lease_until<=? OR deadline<=?) ORDER BY created, id''',
                             (now, now)).fetchall()
        for row in expired:
            if row['state'] == 'CLAIMED':
                db.execute("UPDATE jobs SET state='QUEUED', owner=NULL, lease_until=NULL WHERE id=?",
                           (row['id'],))
            else:
                reason = ('TIMEOUT' if row['deadline'] <= row['lease_until']
                          else 'RUNNING_LEASE_EXPIRED')
                self._end(db, row, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', reason, now)
        return len(expired)

    def reconcile(self):
        with self._write() as db:
            self._scope(db)
            return self._reconcile(db, self.clock())

    def claim(self, owner, *, lease_ms=MAX_LEASE_MS):
        if not v1.token(owner) or not _bounded(lease_ms, MAX_LEASE_MS):
            raise ValueError('INVALID_CLAIM')
        with self._write() as db:
            self._scope(db)
            now = self.clock()
            self._reconcile(db, now)
            if db.execute("SELECT 1 FROM jobs WHERE state IN ('CLAIMED','RUNNING') LIMIT 1").fetchone():
                return None
            row = db.execute("""SELECT id, generation FROM jobs WHERE state='QUEUED' AND available<=?
                                ORDER BY available, created, rowid LIMIT 1""", (now,)).fetchone()
            if row is None:
                return None
            generation = row['generation'] + 1
            db.execute("UPDATE jobs SET state='CLAIMED', generation=?, owner=?, lease_until=? WHERE id=?",
                       (generation, owner, now + lease_ms, row['id']))
            return Claim(row['id'], owner, generation)

    def _fenced_row(self, db, claim, state):
        if (not isinstance(claim, Claim) or not v1.token(claim.job_id)
                or not v1.token(claim.owner) or type(claim.generation) is not int):
            raise FenceError('INVALID_FENCE')
        row = self._job(db, claim.job_id)
        if row['state'] != state or row['owner'] != claim.owner or row['generation'] != claim.generation:
            raise FenceError('STALE_FENCE')
        return row

    @staticmethod
    def _check_fence_time(row, now):
        if row['lease_until'] <= now or (row['deadline'] is not None and row['deadline'] <= now):
            raise FenceError('STALE_FENCE')

    def _fence(self, db, claim, state, now):
        row = self._fenced_row(db, claim, state)
        self._check_fence_time(row, now)
        return row

    def begin(self, claim):
        with self._write() as db:
            self._scope(db)
            row = self._fenced_row(db, claim, 'CLAIMED')
            envelope = v1.load_payload(row['envelope'])
            denial, now = self._decision(envelope, db, attempts=row['attempts'])
            self._check_fence_time(row, now)
            payload = envelope['payload']
            if denial:
                return self._view(self._end(db, row, 'BLOCKED', 'NOT_ATTEMPTED', *denial, now))
            # Charging before execution preserves the budget across ambiguous crashes.
            db.execute('UPDATE account SET spent=spent+1 WHERE singleton=1')
            db.execute("UPDATE jobs SET state='RUNNING', attempts=attempts+1, deadline=? WHERE id=?",
                       (now + payload.get('timeout_ms', 5000), row['id']))
            return self._view(self._job(db, row['id']))

    def finish(self, claim):
        with closing(self._connect()) as db:
            self._scope(db)
            row = self._fence(db, claim, 'RUNNING', self.clock())
            payload = v1.load_payload(row['envelope'])['payload']
        remaining = min(row['deadline'], row['lease_until']) - self.clock()
        delay = payload.get('delay_ms', 0)
        if delay and remaining > 0:
            time.sleep(min(delay, remaining) / 1000)
        timed_out = delay >= remaining
        with self._write() as db:
            self._scope(db)
            now = self.clock()
            row = self._fence(db, claim, 'RUNNING', now)
            if timed_out:
                reason = 'TIMEOUT' if row['deadline'] <= row['lease_until'] else 'RUNNING_LEASE_EXPIRED'
                return self._view(self._end(db, row, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', reason, now))
            state, outcome, error, reason = OUTCOMES[payload['mode']]
            retry_at = None
            if error == 'TRANSIENT' and row['attempts'] < payload.get('max_attempts', 1):
                if row['attempts'] < _job_budget(payload):
                    retry_at = now + _retry_delay(row['attempts'])
                else:
                    state, error, reason = 'BLOCKED', 'RESOURCE', 'JOB_BUDGET'
            return self._view(self._end(db, row, state, outcome, error, reason, now, retry_at=retry_at))

    def control(self, job_id, action):
        if action not in ('hold', 'resume', 'cancel'):
            raise InvalidTransition('INVALID_ACTION')
        with self._write() as db:
            self._scope(db)
            row = self._job(db, job_id)
            state, now = row['state'], self.clock()
            target = {'hold': 'HELD', 'resume': 'QUEUED', 'cancel': 'CANCELLED'}[action]
            if state == target:
                return self._view(row)
            if action == 'resume' and state in ('HELD', 'BLOCKED'):
                denial, now = self._decision(v1.load_payload(row['envelope']), db, attempts=row['attempts'])
                if denial:
                    if state != 'BLOCKED' or v1.load_payload(row['receipt'])['reason'] != denial[1]:
                        row = self._end(db, row, 'BLOCKED', 'NOT_ATTEMPTED', *denial, now)
                else:
                    db.execute("UPDATE jobs SET state='QUEUED' WHERE id=?", (job_id,))
                    row = self._job(db, job_id)
            elif action != 'resume' and state == 'RUNNING':
                row = self._end(db, row, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', f'{action.upper()}_IN_FLIGHT', now)
            elif action != 'resume' and state in ('QUEUED', 'CLAIMED', 'HELD', 'BLOCKED'):
                row = self._end(db, row, target, 'NOT_ATTEMPTED', None, f'OPERATOR_{action.upper()}', now)
            else:
                raise InvalidTransition(f'{action}:{state}')
            return self._view(row)

    def run_once(self, owner, *, wake=None):
        signal = ManualWake() if wake is None else wake
        if signal.take() is not True:
            return None
        claim = self.claim(owner)
        if claim is None:
            return None
        try:
            started = self.begin(claim)
            return self.finish(claim) if started['state'] == 'RUNNING' else started
        except FenceError:
            self.reconcile()
            return self.get(claim.job_id)

    def notices(self):
        with closing(self._connect()) as db:
            self._scope(db)
            return [dict(row) for row in db.execute('SELECT * FROM outbox ORDER BY seq')]

    def deliveries(self):
        with closing(self._connect()) as db:
            self._scope(db)
            return [dict(row) for row in db.execute('''SELECT d.* FROM deliveries AS d
                        JOIN outbox AS o USING (incident_id) ORDER BY o.seq''')]

    def deliver_once(self, *, available):
        """Receive one due notice into a deduplicating synthetic inbox, then ack."""
        if type(available) is not bool:
            raise ValueError('INVALID_RECEIVER_STATE')
        with self._write() as db:
            self._scope(db)
            now = self.clock()
            row = db.execute("""SELECT * FROM outbox WHERE status='PENDING' AND available<=?
                                ORDER BY seq LIMIT 1""", (now,)).fetchone()
            if row is None:
                return None
            incident = row['incident_id']
            received = db.execute('SELECT 1 FROM deliveries WHERE incident_id=?', (incident,)).fetchone()
            if received is None:
                attempts = row['attempts'] + 1
                status = 'DEAD' if not available and attempts == DELIVERY_MAX_ATTEMPTS else 'PENDING'
                due = now if available else now + _retry_delay(attempts)
                db.execute('UPDATE outbox SET attempts=?, available=?, status=? WHERE incident_id=?',
                           (attempts, due, status, incident))
                if not available:
                    return dict(db.execute('SELECT * FROM outbox WHERE incident_id=?', (incident,)).fetchone())
                db.execute('INSERT INTO deliveries VALUES (?, ?)', (incident, now))
        # A lost ack leaves the inbox receipt available for the next invocation.
        return self._ack_delivery(incident)

    def _ack_delivery(self, incident):
        with self._write() as db:
            self._scope(db)
            db.execute("""UPDATE outbox SET status='DELIVERED' WHERE incident_id=? AND status='PENDING'
                          AND EXISTS (SELECT 1 FROM deliveries WHERE incident_id=?)""", (incident, incident))
            return dict(db.execute('SELECT * FROM outbox WHERE incident_id=?', (incident,)).fetchone())

    def backup(self, destination):
        """Snapshot committed WAL contents to a new path, never over a live queue."""
        path = Path(destination)
        if os.path.lexists(path):
            raise FileExistsError(path)
        with closing(self._connect()) as source:
            self._scope(source)
            with TemporaryDirectory(prefix='.queue-backup-', dir=path.parent) as staging:
                snapshot = Path(staging) / 'snapshot.sqlite'
                snapshot.touch(mode=0o600, exist_ok=False)
                with closing(sqlite3.connect(snapshot)) as target:
                    source.backup(target)
                    if target.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
                        raise RuntimeError('BACKUP_REQUIRES_SINGLE_FILE')
                os.link(snapshot, path)
