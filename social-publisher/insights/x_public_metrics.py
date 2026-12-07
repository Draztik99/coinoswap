"""Official X API v2 public metrics only. No account writes or private metrics."""
import json,re
from datetime import datetime,timedelta,timezone
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from pathlib import Path
from model import SAST
from x_buffer import verified_receipts

MAX_DAILY_IDS=2
MAX_RESPONSE=256000
FIELD_MAP={'impression_count':'impressions','like_count':'likes','retweet_count':'reposts',
           'reply_count':'comments','quote_count':'quotes','bookmark_count':'saves'}
class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Unexpected API redirect')
def count(v):
    return v if type(v) is int and 0<=v<=10**12 else None
def post_id(receipt):
    u=urlsplit(receipt['public_url'])
    m=re.fullmatch(r'/coinoswap/status/([0-9]{1,25})/?',u.path,re.I)
    if u.scheme!='https' or u.netloc not in ('x.com','www.x.com','twitter.com','www.twitter.com') or not m:
        raise ValueError('Invalid verified post permalink')
    return m.group(1)
def parse(data,requested,now):
    if not isinstance(data,dict) or not isinstance(data.get('data'),list):
        raise ValueError('No valid post metrics returned')
    output={}
    for p in data['data']:
        pid=p.get('id')
        if pid not in requested or pid in output: raise ValueError('Unexpected post ID')
        raw=p.get('public_metrics')
        if not isinstance(raw,dict): continue
        values={k:count(raw.get(f)) for f,k in FIELD_MAP.items()}
        if any(v is not None for v in values.values()):
            output[pid]=dict(values=values,at=now.isoformat(timespec='seconds'))
    return output
def read(ids,token,now,opener=None):
    if not ids or len(ids)>MAX_DAILY_IDS or any(not re.fullmatch(r'[0-9]{1,25}',i) for i in ids):
        raise ValueError('Invalid request scope')
    url='https://api.x.com/2/tweets?'+urlencode({'ids':','.join(ids),'tweet.fields':'public_metrics'})
    request=Request(url,headers={'Authorization':'Bearer '+token,'Accept':'application/json','User-Agent':'CoinoSwap-Analytics/1.0'},method='GET')
    with (opener or build_opener(RejectRedirect())).open(request,timeout=15) as response:
        raw=response.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE: raise ValueError('Oversized response')
    return parse(json.loads(raw),ids,now)
def collect(previous,now,token,docs=Path('docs'),reader=read,enabled=False,daily_limit=MAX_DAILY_IDS):
    """Limit distinct attempted IDs per UTC day; preserve previous verified public counts."""
    if type(daily_limit) is not int or not 1<=daily_limit<=MAX_DAILY_IDS: raise ValueError('Invalid daily limit')
    previous=previous or {}
    utc_day=now.astimezone(timezone.utc).date().isoformat()
    state=previous.get('x_direct',{})
    same=state.get('utc_day')==utc_day
    attempted=[i for i in state.get('attempted_ids',[]) if isinstance(i,str) and re.fullmatch(r'[0-9]{1,25}',i)][:MAX_DAILY_IDS] if same else []
    receipts=verified_receipts(docs)
    known={post_id(r):r for r in receipts}
    retained={i:m for i,m in state.get('measurements',{}).items() if i in known and isinstance(m,dict)}
    result=dict(utc_day=utc_day,attempted_ids=attempted,measurements=retained,
                status='disabled',last_attempt=state.get('last_attempt'),blocked=bool(same and state.get('blocked')))
    if not enabled or not token:
        result['status']='not_configured' if enabled else 'disabled'
        return result
    if previous.get('x_account',{}).get('blocked_day')==utc_day:
        result['status']='blocked'; return result
    if result['blocked']:
        result['status']=state.get('status','blocked')
        return result
    if same and state.get('last_attempt'):
        if now-datetime.fromisoformat(state['last_attempt'])<timedelta(minutes=25):
            result['status']=state.get('status','waiting')
            return result
    eligible=[r for r in receipts if now-timedelta(hours=48)<=datetime.fromisoformat(r['published_at_sast'])<=now]
    # Preserve today's two slots for new publications. Before the end of the
    # publishing/recovery window, never spend them on yesterday's posts.
    local=now.astimezone(SAST)
    today=[r for r in eligible if datetime.fromisoformat(r['published_at_sast']).astimezone(SAST).date()==local.date()]
    if (local.hour,local.minute)<(17,30):
        eligible=[r for r in today if post_id(r) not in retained]
    else:
        # Backfill genuinely missing posts before refreshing measured posts.
        eligible.sort(key=lambda r:(post_id(r) not in retained,
            datetime.fromisoformat(r['published_at_sast']).astimezone(SAST).date()==local.date(),
            datetime.fromisoformat(r['published_at_sast'])),reverse=True)
    eligible.sort(key=lambda r:(post_id(r) not in retained,datetime.fromisoformat(r['published_at_sast'])),reverse=True)
    # Prioritize today's missing data over any backlog. On Friday a third
    # publication may need to wait for a subsequent day's unused capacity.
    ids=[]
    for r in eligible:
        i=post_id(r)
        if i in attempted or i in ids: continue
        if len(attempted)>=daily_limit: break
        attempted.append(i)
        ids.append(i)
    if not ids:
        result['status']='budget_limited' if len(attempted)>=daily_limit else 'already_sampled' if eligible else 'waiting_for_new_posts' if (local.hour,local.minute)<(17,30) else 'no_recent_posts'
        return result
    result['last_attempt']=now.isoformat(timespec='seconds')
    try:
        data=reader(ids,token,now)
        retained.update(data)
        result['status']='ok' if len(data)==len(ids) else 'partial'
    except HTTPError as e:
        result['status']='http_'+str(e.code)
        result['blocked']=e.code in (401,402,403,429)
    except Exception:
        result['status']='unavailable'
    return result
def apply(rows,state,receipts):
    """Official observations take precedence over archived Buffer snapshots."""
    bykey={r['provider_post_id']:post_id(r) for r in receipts}
    for p in rows:
        if p['platform']!='x': continue
        m=state.get('measurements',{}).get(bykey.get(p['provider_post_id']))
        if not m: continue
        try:
            at=datetime.fromisoformat(m['at'])
            if at.tzinfo is None: continue
            # A later Buffer fetch is not a newer official observation.
            if p.get('metrics_source')=='X API v2 public metrics' and p.get('collected_at_sast') and at<datetime.fromisoformat(p['collected_at_sast']): continue
            v=m['values']
        except (ValueError,TypeError,KeyError): continue
        # Do not relabel archived Buffer metrics as official X measurements.
        # Historical files remain untouched; unsupported fields stay unknown.
        for k in p['metrics']: p['metrics'][k]=None
        for k in ('likes','comments','saves'): p['metrics'][k]=count(v.get(k))
        for k in ('impressions','reposts','quotes'): p[k]=count(v.get(k))
        p['clicks']=None
        p['collected_at_sast']=at.isoformat(timespec='seconds')
        p['metrics_source']='X API v2 public metrics'
