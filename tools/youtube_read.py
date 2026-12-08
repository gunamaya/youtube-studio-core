#!/usr/bin/env python3
"""Optional Muse-vault GET-only adapter. Requires runtime signature verification."""
import argparse,datetime,json,re,sys,urllib.request,urllib.parse
from pathlib import Path
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError('redirect refused')
def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['whoami','video','analytics']);p.add_argument('--expected-channel',required=True);p.add_argument('--provider',default='custom.youtube');p.add_argument('--video-id');p.add_argument('--start');p.add_argument('--end');a=p.parse_args()
    if not re.fullmatch(r'UC[A-Za-z0-9_-]{22}',a.expected_channel):raise ValueError('invalid expected channel')
    if not re.fullmatch(r'custom\.[a-zA-Z0-9_.-]+',a.provider):raise ValueError('invalid provider')
    sys.path.insert(0,'/opt/muse/skills/custom-connector-setup/bin')
    from dynamic_credentials import add_surrogate_to_request,read_json_response
    def get(host,path,params):
        req=urllib.request.Request('https://'+host+path+'?'+urllib.parse.urlencode(params),method='GET');add_surrogate_to_request(req,a.provider,allowed_hosts=[host])
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=30) as response:return read_json_response(response)
    me=get('www.googleapis.com','/youtube/v3/channels',{'part':'id,snippet','mine':'true'});items=me.get('items',[])
    if len(items)!=1 or items[0]['id']!=a.expected_channel:raise ValueError('authenticated channel mismatch or ambiguous')
    if a.command=='whoami':result={'id':items[0]['id'],'title':items[0]['snippet']['title']}
    elif a.command=='video':
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',a.video_id or ''):raise ValueError('invalid video ID')
        result=get('www.googleapis.com','/youtube/v3/videos',{'part':'snippet,status,statistics','id':a.video_id});v=result.get('items',[])
        if len(v)!=1 or v[0]['snippet']['channelId']!=a.expected_channel:raise ValueError('video not owned by expected channel')
    else:
        start,end=[datetime.date.fromisoformat(x) for x in [a.start,a.end]]
        if start>end:raise ValueError('invalid dates')
        result=get('youtubeanalytics.googleapis.com','/v2/reports',{'ids':'channel==MINE','startDate':start.isoformat(),'endDate':end.isoformat(),'metrics':'views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage'})
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    try:main()
    except Exception as e:print('Read blocked: '+type(e).__name__+'; check native connector, host registration and authorization.',file=sys.stderr);sys.exit(2)
