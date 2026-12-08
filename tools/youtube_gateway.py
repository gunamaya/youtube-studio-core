#!/usr/bin/env python3
"""GET-only gateway. Transport is injected; no upload/publish methods exist."""
import argparse
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import studio

DATA = 'www.googleapis.com'
ANALYTICS = 'youtubeanalytics.googleapis.com'
ENDPOINTS = {'identity': (DATA, '/youtube/v3/channels'),
             'video': (DATA, '/youtube/v3/videos'),
             'analytics': (ANALYTICS, '/v2/reports')}

class Blocked(RuntimeError):
    pass

class HTTPFailure(Exception):
    def __init__(self, status):
        self.status = status

class Quota:
    """Conservative local attempt budget, NOT project-wide Google quota."""
    def __init__(self, path, limits, clock=lambda: dt.datetime.now(dt.timezone.utc)):
        self.path = Path(path)
        self.limits = limits
        self.clock = clock
        if set(limits) != {'data', 'analytics'} or any(type(v) is not int or v < 0 for v in limits.values()):
            raise ValueError('invalid local attempt limits')

    def reserve(self, bucket):
        day = self.clock().date().isoformat()
        state = studio.load(self.path) if self.path.exists() else {'day': day, 'used': {}}
        if state['day'] != day:
            state = {'day': day, 'used': {}}
        used = state['used'].get(bucket, 0)
        if type(used) is not int or used < 0 or used >= self.limits[bucket]:
            raise Blocked('local attempt budget exhausted')
        state['used'][bucket] = used + 1
        studio.save(self.path, state)

class Gateway:
    def __init__(self, expected_channel, transport, quota, audit, retries=2, sleep=time.sleep):
        if not re.fullmatch(r'UC[A-Za-z0-9_-]{22}', expected_channel):
            raise ValueError('invalid expected channel')
        if type(retries) is not int or not 0 <= retries <= 3:
            raise ValueError('invalid retry limit')
        self.expected = expected_channel
        self.transport, self.quota, self.audit = transport, quota, audit
        self.retries, self.sleep = retries, sleep

    def _get(self, endpoint, params):
        host, path = ENDPOINTS[endpoint]
        bucket = 'analytics' if host == ANALYTICS else 'data'
        for n in range(self.retries + 1):
            self.quota.reserve(bucket)
            try:
                result = self.transport(host, path, params)
                if not isinstance(result, dict):
                    raise Blocked('invalid API response')
                self.audit({'at': studio.now(), 'endpoint': endpoint, 'attempt': n+1, 'status': 'OK'})
                return result
            except HTTPFailure as exc:
                status = exc.status
                self.audit({'at': studio.now(), 'endpoint': endpoint, 'attempt': n+1, 'status': status})
                if status == 401:
                    raise Blocked('authorization failed; reconnect or use Studio fallback') from None
                if status not in (429, 500, 502, 503, 504) or n == self.retries:
                    raise Blocked('API read blocked (HTTP %s); verify in Studio' % status) from None
                self.sleep(2 ** n)
            except (TimeoutError, OSError):
                self.audit({'at': studio.now(), 'endpoint': endpoint, 'attempt': n+1, 'status': 'NETWORK'})
                if n == self.retries:
                    raise Blocked('network unavailable; Studio fallback') from None
                self.sleep(2 ** n)

    def whoami(self):
        data = self._get('identity', {'part':'id,snippet', 'mine':'true'})
        items = data.get('items', [])
        if len(items) != 1 or items[0].get('id') != self.expected or data.get('nextPageToken'):
            self.audit({'at': studio.now(), 'endpoint':'identity', 'status':'MISMATCH'})
            raise Blocked('authenticated channel mismatch or ambiguous')
        return {'id': self.expected, 'title': items[0].get('snippet', {}).get('title')}

    def video(self, video_id):
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id or ''):
            raise ValueError('invalid video ID')
        self.whoami()
        data = self._get('video', {'part':'snippet,status,statistics', 'id':video_id})
        items = data.get('items', [])
        if len(items) != 1 or items[0].get('id') != video_id or items[0].get('snippet',{}).get('channelId') != self.expected:
            raise Blocked('video ownership or identity mismatch')
        return data

    def analytics(self, start, end):
        start, end = map(dt.date.fromisoformat, (start, end))
        if start > end:
            raise ValueError('invalid date range')
        self.whoami()
        # Explicit channel identifier prevents an ambiguous MINE query.
        data = self._get('analytics', {'ids':'channel=='+self.expected, 'startDate':start.isoformat(),
                         'endDate':end.isoformat(), 'metrics':'views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage'})
        return {'status':'DATA' if data.get('rows') else 'NO_ROWS', 'report':data}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Blocked('redirect refused')

class MuseTransport:
    """Optional runtime adapter. Verify installed helper signatures in Muse first."""
    def __init__(self, provider):
        if not re.fullmatch(r'custom\.[a-zA-Z0-9_.-]+', provider):
            raise ValueError('invalid provider')
        import sys
        sys.path.insert(0, '/opt/muse/skills/custom-connector-setup/bin')
        from dynamic_credentials import add_surrogate_to_request, read_json_response
        self.sign, self.read = add_surrogate_to_request, read_json_response
        self.provider = provider

    def __call__(self, host, path, params):
        if (host, path) not in ENDPOINTS.values():
            raise Blocked('unapproved endpoint')
        req = urllib.request.Request('https://'+host+path+'?'+urllib.parse.urlencode(params), method='GET')
        self.sign(req, self.provider, allowed_hosts=[host])
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as res:
                return self.read(res)
        except urllib.error.HTTPError as exc:
            raise HTTPFailure(exc.code) from None

def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['whoami','video','analytics'])
    p.add_argument('--provider', default='custom.youtube')
    p.add_argument('--video-id'); p.add_argument('--start'); p.add_argument('--end')
    p.add_argument('--data-attempts', type=int, required=True)
    p.add_argument('--analytics-attempts', type=int, required=True)
    a = p.parse_args()
    c = studio.cfg()
    state = studio.safe(studio.ROOT, 'state/youtube')
    state.mkdir(parents=True, exist_ok=True)
    # One account / one writer; never share state across account installs.
    channel = c['channel_id']
    if not isinstance(channel,str) or not re.fullmatch(r'UC[A-Za-z0-9_-]{22}',channel):
        raise Blocked('configure and verify channel first')
    quota = Quota(state/(channel+'.quota.json'), {'data':a.data_attempts,'analytics':a.analytics_attempts})
    def audit(event):
        with (state/(channel+'.audit.jsonl')).open('a', encoding='utf-8') as f:
            f.write(json.dumps(event)+'\n')
    gateway = Gateway(channel, MuseTransport(a.provider), quota, audit)
    result = gateway.whoami() if a.command=='whoami' else gateway.video(a.video_id) if a.command=='video' else gateway.analytics(a.start,a.end)
    studio.out(result)

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not expose credential-bearing transport errors or URLs.
        print('BLOCKED: '+(str(exc) if isinstance(exc,Blocked) else type(exc).__name__), file=__import__('sys').stderr)
        raise SystemExit(2)
