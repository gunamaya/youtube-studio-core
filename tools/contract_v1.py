import hashlib
import json
import re
from datetime import datetime

VERSION = '1.0'
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}')
DIGEST = re.compile(r'[a-f0-9]{64}')
UTC = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
SCOPE = ('tenant_id', 'producer_id', 'operation', 'idempotency_key')
INTENT = (*SCOPE, 'mission_id', 'domain_job_id', 'grant_ref', 'payload_sha256')
CORRELATION = ('tenant_id', 'mission_id', 'domain_job_id', 'trace_id', 'operation')
STATES = ('SUCCEEDED', 'PARTIAL', 'UNKNOWN', 'FAILED', 'BLOCKED', 'CANCELLED', 'HELD', 'AWAITING_APPROVAL')
OUTCOMES = ('NOT_APPLICABLE', 'NOT_ATTEMPTED', 'CONFIRMED', 'UNKNOWN')
ERRORS = ('POLICY', 'RESOURCE', 'TRANSIENT', 'PERMANENT', 'UNKNOWN')


class ContractError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise ContractError(code)


def token(value):
    return type(value) is str and ID.fullmatch(value) is not None


def digest(value):
    return type(value) is str and DIGEST.fullmatch(value) is not None


def quantity(value):
    return type(value) is int and 0 <= value < 2**53


def timestamp(value):
    require(type(value) is str and UTC.fullmatch(value), 'INVALID_TIMESTAMP')
    try:
        return datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError as exc:
        raise ContractError('INVALID_TIMESTAMP') from exc


def negotiate(offered):
    if type(offered) not in (list, tuple) or any(type(item) is not str for item in offered):
        return None
    return VERSION if VERSION in offered else None


def _check_json(value):
    kind = type(value)
    if value is None or kind is bool:
        return
    if kind is int:
        require(abs(value) < 2**53, 'INTEGER_RANGE')
    elif kind is str:
        value.encode('utf-8')
    elif kind is list:
        for item in value:
            _check_json(item)
    elif kind is dict:
        for key, item in value.items():
            require(type(key) is str, 'INVALID_KEY')
            _check_json(key)
            _check_json(item)
    else:
        raise ContractError('INVALID_JSON_VALUE')


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, 'DUPLICATE_KEY')
        obj[key] = value
    return obj


def canonical_payload(value):
    try:
        _check_json(value)
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    except (UnicodeError, RecursionError) as exc:
        raise ContractError('INVALID_JSON_VALUE') from exc


def load_payload(raw):
    try:
        require(type(raw) in (bytes, str), 'INVALID_JSON_VALUE')
        value = json.loads(raw.decode('utf-8') if type(raw) is bytes else raw,
                           object_pairs_hook=_unique_object)
        canonical_payload(value)
        return value
    except (TypeError, ValueError, RecursionError) as exc:
        raise ContractError('INVALID_JSON_VALUE') from exc


def payload_hash(value):
    return hashlib.sha256(canonical_payload(value)).hexdigest()


def validate_envelope(value):
    require(type(value) is dict and value.get('schema_version') == VERSION, 'UNSUPPORTED_SCHEMA')
    require(all(token(value.get(k)) for k in (*SCOPE, 'mission_id', 'domain_job_id', 'trace_id')), 'INVALID_ID')
    require('grant_ref' in value and (value['grant_ref'] is None or token(value['grant_ref'])), 'INVALID_GRANT_REF')
    require('payload' in value and digest(value.get('payload_sha256')), 'INVALID_PAYLOAD')
    require(payload_hash(value['payload']) == value['payload_sha256'], 'PAYLOAD_HASH_MISMATCH')
    canonical_payload(value)


def intent_hash(value):
    validate_envelope(value)
    return payload_hash({k: value[k] for k in INTENT})


def compare_intents(prior, current):
    validate_envelope(prior)
    validate_envelope(current)
    if any(prior[k] != current[k] for k in SCOPE):
        return 'DIFFERENT_SCOPE'
    return 'REPLAY' if intent_hash(prior) == intent_hash(current) else 'CONFLICT'


def match_grant(envelope, trusted_record, now):
    """Match a resolver-supplied record without authenticating the issuer."""
    try:
        binding = intent_hash(envelope)
        g = trusted_record
        if type(g) is not dict or not token(envelope['grant_ref']):
            return False
        current = timestamp(now)
        return (g.get('grant_id') == envelope['grant_ref']
                and g.get('tenant_id') == envelope['tenant_id']
                and g.get('subject_id') == envelope['producer_id']
                and g.get('operation') == envelope['operation']
                and g.get('intent_sha256') == binding
                and 'revoked_at' in g and g['revoked_at'] is None
                and timestamp(g.get('not_before')) <= current < timestamp(g.get('expires_at')))
    except ContractError:
        return False


def validate_artifact(value, tenant_id):
    require(type(value) is dict and token(tenant_id) and value.get('tenant_id') == tenant_id, 'ARTIFACT_SCOPE')
    require(token(value.get('artifact_id')) and digest(value.get('sha256'))
            and quantity(value.get('size_bytes')), 'INVALID_ARTIFACT')


def validate_receipt(value, envelope):
    validate_envelope(envelope)
    require(type(value) is dict and value.get('schema_version') == VERSION, 'UNSUPPORTED_SCHEMA')
    require(all(value.get(k) == envelope[k] for k in CORRELATION), 'RECEIPT_CORRELATION')
    require(all(token(value.get(k)) for k in ('receipt_id', 'attempt_id')), 'INVALID_RECEIPT_ID')
    state, outcome = value.get('state'), value.get('external_outcome')
    require(state in STATES and outcome in OUTCOMES, 'INVALID_OUTCOME')
    require(outcome != 'UNKNOWN' or state != 'SUCCEEDED', 'UNRECONCILED_SUCCESS')
    require('error_class' not in value or value['error_class'] in ERRORS, 'INVALID_ERROR_CLASS')
    require(type(value.get('artifacts')) is list, 'INVALID_ARTIFACT_LIST')
    for artifact in value['artifacts']:
        validate_artifact(artifact, envelope['tenant_id'])
    canonical_payload(value)
    return state == 'UNKNOWN' or outcome == 'UNKNOWN'


def next_external_step(receipt, envelope):
    """Classify without granting authority to retry or perform an effect."""
    if validate_receipt(receipt, envelope) or receipt['state'] == 'UNKNOWN':
        return 'RECONCILE_ONLY'
    return 'NO_AUTOMATIC_ACTION'
