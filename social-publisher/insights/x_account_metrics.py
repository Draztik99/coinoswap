"""Read public CoinoSwap account totals and a budget-limited historical post sample."""
import json,re
from datetime import datetime,timedelta,timezone
from urllib.request import Request,build_opener
from urllib.parse import urlencode
from urllib.error import HTTPError
from model import SAST
from post_catalog import campaign_key
from x_public_metrics import RejectRedirect,FIELD_MAP,count,MAX_RESPONSE

USERNAME='CoinoSwap'
BLOCK_CODES=(401,402,403,429)
def get(path,params,token):
    url='https://api.x.com/2/'+path+'?'+urlencode(params)
    req=Request(url,headers={'Authorization':'Bearer '+token,'Accept':'application/json','User-Agent':'CoinoSwap-Analytics/1.0'},method='GET')
    with build_opener(RejectRedirect()).open(req,timeout=15) as response:
        raw=response.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE: raise ValueError('Oversized response')
    return json.loads(raw)

def account_record(response,now):
    r=response['data']
    if r.get('username','').lower()!=USERNAME.lower() or not re.fullmatch(r'[0-9]{1,25}',r.get('id','')) or r.get('protected') is True:
        raise ValueError('Unexpected X account')
    m=r['public_metrics']
    metrics={key:count(m.get(key)) for key in ('followers_count','following_count','tweet_count','listed_count','like_count','media_count')}
    if metrics['followers_count'] is None: raise ValueError('Missing followers count')
    return dict(id=r['id'],username=USERNAME,at=now.isoformat(timespec='seconds'),metrics=metrics)

def historical_records(response,account_id,now,limit,cutoff):
    rows=response.get('data',[])
    if not isinstance(rows,list) or len(rows)>limit: raise ValueError('Unexpected timeline length')
    output={}
    for p in rows:
        pid=p.get('id','')
        if not re.fullmatch(r'[0-9]{1,25}',pid) or p.get('author_id')!=account_id or pid in output:
            raise ValueError('Unexpected author or post')
        created=datetime.fromisoformat(p['created_at'].replace('Z','+00:00'))
        if created.tzinfo is None or created>=cutoff: raise ValueError('Invalid timeline timestamp')
        raw=p.get('public_metrics',{})
        if not isinstance(raw,dict): continue
        values={k:count(raw.get(f)) for f,k in FIELD_MAP.items()}
        output[pid]=dict(id=pid,date_sast=created.astimezone(SAST).date().isoformat(),published_at=created.astimezone(SAST).isoformat(timespec='seconds'),
                         at=now.isoformat(timespec='seconds'),campaign_key=campaign_key({'caption':p.get('text','')}),values=values)
    return output

def collect(previous,now,token,enabled=False,blocked=False,reader=get,history_enabled=True):
    prior=previous.get('x_account',{})
    utc_day=now.astimezone(timezone.utc).date().isoformat()
    state={**prior,'daily':dict(prior.get('daily',{})),'history':dict(prior.get('history',{}))}
    if not enabled or not token:
        state['status']='disabled' if not enabled else 'not_configured'
        return state
    if blocked or state.get('blocked_day')==utc_day:
        state['status']='blocked'
        return state
    # One account lookup per UTC day, including failed attempts.
    if state.get('account_attempt_day')!=utc_day:
        state['account_attempt_day']=utc_day
        try:
            rec=account_record(reader('users/by/username/'+USERNAME,{'user.fields':'public_metrics,protected'},token),now)
            if state.get('profile') and state['profile']['id']!=rec['id']: raise ValueError('Account identity changed')
            state['profile']=rec
            state['daily'][now.astimezone(SAST).date().isoformat()]={'at':rec['at'],'followers':rec['metrics']['followers_count']}
            state['daily']=dict(sorted(state['daily'].items())[-180:])
            state['status']='ok'
        except HTTPError as e:
            state['status']='http_'+str(e.code)
            if e.code in BLOCK_CODES: state['blocked_day']=utc_day
            return state
        except Exception:
            state['status']='unavailable'
            return state
    profile=state.get('profile')
    if not profile or state.get('blocked_day')==utc_day: return state
    if not history_enabled: return state
    # First page of ten older posts, then one page of five at most every seven days.
    # No pagination loop. Use older-than-48h boundary to avoid spending on recent IDs.
    attempt=state.get('history_attempt')
    if attempt and now-datetime.fromisoformat(attempt)<timedelta(days=7): return state
    state['history_attempt']=now.isoformat(timespec='seconds')
    limit=5 if state['history'] else 10
    cutoff=now-timedelta(hours=48)
    # Move backward through historical posts; newer verified posts remain tracked separately.
    if state['history']:
        cutoff=min(cutoff,min(datetime.fromisoformat(p['published_at']) for p in state['history'].values()))
    try:
        response=reader('users/'+profile['id']+'/tweets',{'max_results':limit,'exclude':'retweets,replies','tweet.fields':'public_metrics,created_at,author_id','end_time':cutoff.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')},token)
        rows=historical_records(response,profile['id'],now,limit,cutoff)
        state['history'].update(rows)
        state['history']=dict(sorted(state['history'].items(),key=lambda kv:kv[1]['published_at'],reverse=True)[:200])
        state['history_status']='ok' if rows else 'no_posts'
        state['history_at']=now.isoformat(timespec='seconds')
    except HTTPError as e:
        state['history_status']='http_'+str(e.code)
        if e.code in BLOCK_CODES: state['blocked_day']=utc_day
    except Exception:
        state['history_status']='unavailable'
    return state
