from copy import deepcopy
from pathlib import Path
import re

if __package__:
    from .contract_v1 import digest, load_payload, quantity, require, timestamp, token
else:
    from contract_v1 import digest, load_payload, quantity, require, timestamp, token

LIMITS = ('cpu_millis', 'memory_bytes', 'scratch_bytes', 'gpu_count')
VERIFICATIONS = ('VERIFIED_LOCAL', 'VERIFIED_LIVE', 'AVAILABLE_UNTESTED', 'BLOCKED',
                 'UNAVAILABLE', 'UNKNOWN', 'NOT_APPLICABLE')
CURRENCY = re.compile(r'[A-Z]{3}')


def _limits(value, *, allow_unknown):
    return (value is None and allow_unknown) or (type(value) is dict
        and (allow_unknown or set(value) == set(LIMITS)) and all(
        k in value and (quantity(value[k]) or (allow_unknown and value[k] is None)) for k in LIMITS))


def _currency(value):
    return type(value) is str and CURRENCY.fullmatch(value) is not None


def validate_capability(record):
    require(type(record) is dict, 'INVALID_CAPABILITY')
    require(all(token(record.get(k)) for k in ('tenant_id', 'capability_id', 'provider', 'adapter', 'version')),
            'INVALID_CAPABILITY_ID')
    status = record.get('verification_status')
    implementation = record.get('implementation_status')
    require(implementation in ('DECLARED', 'IMPLEMENTED') and status in VERIFICATIONS, 'INVALID_CAPABILITY_STATUS')
    pin = record.get('implementation_sha256')
    require(digest(pin) or (implementation == 'DECLARED' and pin is None), 'INVALID_IMPLEMENTATION_DIGEST')
    start, end = record.get('observed_at'), record.get('expires_at')
    if start is not None or end is not None or status in ('VERIFIED_LOCAL', 'VERIFIED_LIVE'):
        require(timestamp(start) < timestamp(end), 'INVALID_PROBE_WINDOW')
    require(type(record.get('permissions')) is list and all(token(p) for p in record['permissions']), 'INVALID_SCOPE')
    resources = record.get('resources')
    require(type(resources) is dict and all(k in resources and _limits(resources[k], allow_unknown=True)
                                           for k in ('measured', 'advertised')), 'INVALID_RESOURCE_PROFILE')
    economics = record.get('economics')
    require(type(economics) is dict and _currency(economics.get('currency')) and all(
        k in economics and (economics[k] is None or quantity(economics[k])
                             ) for k in ('cost_minor', 'quota_remaining')), 'INVALID_ECONOMICS')
    require(record.get('terms_status') in ('APPROVED', 'UNKNOWN', 'RESTRICTED'), 'INVALID_TERMS')
    for key in ('evidence', 'limitations'):
        require(type(record.get(key)) is list and all(type(x) is str and x.strip() for x in record[key]),
                'INVALID_CAPABILITY_EVIDENCE')
    if status in ('VERIFIED_LOCAL', 'VERIFIED_LIVE'):
        require(implementation == 'IMPLEMENTED' and record['evidence'], 'VERIFICATION_REQUIRES_EVIDENCE')


class CapabilityRegistry:
    """Read a trusted local snapshot; eligibility does not reserve or authorize execution."""

    def __init__(self, records):
        self._records = {}
        require(type(records) is list, 'INVALID_CAPABILITY_LIST')
        for record in records:
            validate_capability(record)
            key = (record['tenant_id'], record['capability_id'])
            require(key not in self._records, 'DUPLICATE_CAPABILITY')
            self._records[key] = deepcopy(record)

    @classmethod
    def from_file(cls, path):
        snapshot = load_payload(Path(path).read_text(encoding='utf-8'))
        require(type(snapshot) is dict and snapshot.get('schema_version') == '1.0', 'UNSUPPORTED_SCHEMA')
        return cls(snapshot.get('capabilities'))

    def eligibility(self, *, tenant_id, capability_id, operation, now, version, fingerprint, required,
                    max_cost_minor, currency, require_live=False):
        require(all(token(v) for v in (tenant_id, capability_id, operation, version)) and digest(fingerprint)
                and quantity(max_cost_minor) and _currency(currency) and type(require_live) is bool
                and _limits(required, allow_unknown=False), 'INVALID_REQUIREMENTS')
        current = timestamp(now)
        record = self._records.get((tenant_id, capability_id))
        if record is None:
            return 'UNAVAILABLE'
        if operation not in record['permissions']:
            return 'OUT_OF_SCOPE'
        if (version, fingerprint) != (record['version'], record['implementation_sha256']):
            return 'INCOMPATIBLE'
        allowed = ('VERIFIED_LIVE',) if require_live else ('VERIFIED_LIVE', 'VERIFIED_LOCAL')
        if record['verification_status'] not in allowed or record['implementation_status'] != 'IMPLEMENTED':
            return 'UNVERIFIED'
        if not timestamp(record['observed_at']) <= current < timestamp(record['expires_at']):
            return 'STALE'
        if record['terms_status'] != 'APPROVED':
            return 'TERMS_NOT_APPROVED'
        measured = record['resources']['measured']
        if measured is None or any(measured[k] is None or measured[k] < required[k] for k in LIMITS):
            return 'RESOURCE_MISMATCH'
        econ = record['economics']
        if (econ['currency'] != currency or econ['cost_minor'] is None or econ['cost_minor'] > max_cost_minor
                or not econ['quota_remaining']):
            return 'BUDGET_OR_QUOTA'
        return 'ELIGIBLE_OFFLINE'
