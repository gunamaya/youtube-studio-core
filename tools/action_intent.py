#!/usr/bin/env python3
"""Canonical action intents and local receipts; NOT an authentication service."""
import datetime as dt
import hashlib
import json
import re
import studio

ACTIONS={'upload_private','upload_unlisted','schedule','publish_public','set_thumbnail','set_captions','update_metadata'}

def canonical_hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()

def intent(channel, package, action, video_id=None, release_at=None, payload=None):
    studio.require(isinstance(channel,str) and re.fullmatch(r'UC[A-Za-z0-9_-]{22}',channel),'invalid channel')
    studio.require(isinstance(package,str) and re.fullmatch(r'[a-f0-9]{64}',package),'invalid package fingerprint')
    studio.require(action in ACTIONS,'unknown action')
    if action.startswith('upload_'):
        studio.require(video_id is None,'upload must not target existing video')
    else:
        studio.require(isinstance(video_id,str) and re.fullmatch(r'[A-Za-z0-9_-]{11}',video_id),'exact existing video required')
    if action=='schedule':
        studio.require(isinstance(release_at,str),'schedule time required')
        date=dt.datetime.fromisoformat(release_at)
        studio.require(date.utcoffset() is not None,'schedule requires timezone')
        release_at=date.astimezone(dt.timezone.utc).isoformat()
    else:studio.require(release_at is None,'unexpected schedule time')
    studio.require(isinstance(payload,dict),'exact action payload required')
    return {'channel_id':channel,'package_fingerprint':package,'action':action,'video_id':video_id,'release_at':release_at,'payload_sha256':canonical_hash(payload)}

def receipt(action_intent, owner_identity, owner_reference, expires_at):
    studio.require(studio.text(owner_identity) and studio.text(owner_reference),'owner consent reference required')
    expiry=dt.datetime.fromisoformat(expires_at)
    studio.require(expiry.utcoffset() is not None,'expiry requires timezone')
    return {'intent_sha256':canonical_hash(action_intent),'owner_identity':owner_identity,'owner_reference':owner_reference,'expires_at':expiry.isoformat(),'authentication':'UNVERIFIED_LOCAL_RECORD'}

def check(action_intent, record, expected_owner, now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    studio.require(record['intent_sha256']==canonical_hash(action_intent),'intent changed')
    studio.require(record['owner_identity']==expected_owner and studio.text(record['owner_reference']),'wrong owner or missing reference')
    studio.require(dt.datetime.fromisoformat(record['expires_at'])>now,'receipt expired')
    if action_intent['action']=='schedule':
        studio.require(dt.datetime.fromisoformat(action_intent['release_at'])>now,'schedule is not in future')
    # Never return authorization to perform a write: platform verification is separate.
    return {'local_binding':'PASS','external_write_authorized':False,'required_next':'verify trusted owner consent and live channel, then use authorized manual route'}
