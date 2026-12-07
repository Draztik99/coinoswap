"""One-time official Instagram Login capability check, no publishing or data export."""
import json,os,re
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.parse import urlencode,urlsplit
from urllib.error import HTTPError
from pathlib import Path
from instagram_buffer import verified_receipts
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Unexpected redirect')
def get(path,params,token):
    if not re.fullmatch(r'(?:me|[0-9]{1,30})(?:/media|/insights)?',path):
        raise ValueError('Unexpected Graph resource')
    request=Request('https://graph.instagram.com/v27.0/'+path+'?'+urlencode(params),
                    headers={'Authorization':'Bearer '+token,'Accept':'application/json'},method='GET')
    with build_opener(NoRedirect()).open(request,timeout=15) as response:
        data=response.read(512001)
    if len(data)>512000:raise ValueError('Oversized Graph response')
    return json.loads(data)
def shortcode(link):
    u=urlsplit(link or '')
    m=re.fullmatch(r'/(?:p|reel|tv)/([a-zA-Z0-9_-]+)/?',u.path)
    return m.group(1) if u.scheme=='https' and u.netloc in ('instagram.com','www.instagram.com') and m else None
def count(v):
    return type(v) is int and 0<=v<=10**12
def probe(token,docs=Path('docs'),reader=get):
    if not token:return {'status':'not_configured'}
    profile=reader('me',{'fields':'user_id,username,followers_count,media_count'},token)
    if profile.get('username','').lower()!='coinoswap':
        raise ValueError('Unexpected Instagram account')
    result={'status':'profile_verified','profile_fields':[k for k in ('followers_count','media_count') if count(profile.get(k))]}
    known={shortcode(r['public_url']) for r in verified_receipts(docs)}-{None}
    data=reader('me/media',{'fields':'id,permalink,media_type,like_count,comments_count','limit':25},token).get('data')
    if not isinstance(data,list) or len(data)>25:raise ValueError('Invalid media page')
    media=next((p for p in data if shortcode(p.get('permalink')) in known and re.fullmatch(r'[0-9]{1,30}',str(p.get('id',''))) and p.get('media_type') in ('IMAGE','CAROUSEL_ALBUM','VIDEO')),None)
    if not media:
        return {**result,'status':'no_verified_recent_match'}
    result['public_post_fields']=[k for k in ('like_count','comments_count') if count(media.get(k))]
    result['status']='post_verified'
    # Probe each field separately: a retired or media-specific metric cannot mask others.
    available=[]; unavailable=[]
    for name in ('views','reach','saved','shares','total_interactions'):
        try:
            rows=reader(str(media['id'])+'/insights',{'metric':name},token).get('data',[])
            if any(r.get('name')==name and any(count(v.get('value')) for v in r.get('values',[])) for r in rows):
                available.append(name)
            else: unavailable.append(name)
        except HTTPError as e:
            unavailable.append(name)
            if e.code in (401,403,429):break
    result.update(status='insights_verified' if available else 'insights_unavailable',available=available,unavailable=unavailable)
    return result
if __name__=='__main__':
    try:
        result=probe(os.getenv('COINOSWAP_IG_INSIGHTS_TOKEN',''))
        print(json.dumps(result))
        if result['status'] not in ('not_configured','insights_verified'):raise SystemExit(2)
    except HTTPError as e:
        print('Instagram API HTTP status:',e.code)
        raise SystemExit(2)
    except Exception as e:
        print('Instagram connection validation failed:',type(e).__name__)
        raise SystemExit(2)
