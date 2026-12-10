"""Official X API v2 public metrics only. No account writes or private metrics."""
import json,re
from datetime import datetime,timedelta,timezone
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from pathlib import Path
from model import SAST
from x_buffer import verified_receipts

MAX_DAILY_IDS=8
STANDARD_DAILY_IDS=6
RECOVERY_DAY='2026-12-10'
RECOVERY_IDS={'2130643906173747433','2130594295707005222'}
def daily_ceiling(now):
    return 8 if now.astimezone(timezone.utc).date().isoformat()==RECOVERY_DAY else STANDARD_DAILY_IDS
DEFAULT_DAILY_IDS=3
FIRST_SAMPLE_AGE=timedelta(minutes=30)
MATURE_SAMPLE_AGE=timedelta(hours=18)
RECOVERY_WINDOW=timedelta(days=30)
REFRESH_AGE=timedelta(hours=24)
REFRESH_WINDOW=timedelta(days=30)
EARLY_REFRESH_AGE=timedelta(hours=18)
# At most one batch per half-hour SAST opportunity; never add billable IDs.
INTRADAY_MIN_AGE=timedelta(minutes=30)
MAX_INTRADAY_BATCHES=17
def intraday_slot(now):
    local=now.astimezone(SAST)
    minute=local.hour*60+local.minute
    if not 600<=minute<=1080: return None
    return f'{local.hour:02d}:{(local.minute//30)*30:02d}'

def prior_slots(state,utc_day):
    # Migrate the previous 13/16 window keys using actual attempt timestamps.
    slots={}
    raw=state.get('intraday_attempts',{})
    if not isinstance(raw,dict): raise ValueError('Invalid repeat ledger')
    for at in raw.values():
        stamp=datetime.fromisoformat(at)
        if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date().isoformat()!=utc_day:
            raise ValueError('Invalid repeat ledger timestamp')
        slot=intraday_slot(stamp)
        if slot: slots[slot]=at
    return slots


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
def collect(previous,now,token,docs=Path('docs'),reader=read,enabled=False,daily_limit=DEFAULT_DAILY_IDS,allow_history=True):
    """Limit distinct attempted IDs per UTC day; preserve previous verified public counts."""
    if type(daily_limit) is not int or not 1<=daily_limit<=daily_ceiling(now): raise ValueError('Invalid daily limit')
    previous=previous or {}
    utc_day=now.astimezone(timezone.utc).date().isoformat()
    state=previous.get('x_direct',{})
    same=state.get('utc_day')==utc_day
    attempted=[i for i in state.get('attempted_ids',[]) if isinstance(i,str) and re.fullmatch(r'[0-9]{1,25}',i)][:MAX_DAILY_IDS] if same else []
    receipts=verified_receipts(docs)
    known={post_id(r):r for r in receipts}
    retained={i:m for i,m in state.get('measurements',{}).items() if i in known and isinstance(m,dict)}
    refresh_slots=prior_slots(state,utc_day) if same else {}
    result=dict(utc_day=utc_day,attempted_ids=attempted,measurements=retained,intraday_attempts=refresh_slots,
                status='disabled',last_attempt=state.get('last_attempt'),blocked=bool(same and state.get('blocked')),
                intraday_blocked=bool(same and state.get('intraday_blocked')))
    # An absent or malformed ledger must never authorize a speculative repeat.
    if not enabled or not token:
        result['status']='not_configured' if enabled else 'disabled'
        return result
    if previous.get('x_account',{}).get('blocked_day')==utc_day:
        result['status']='blocked'; return result
    if result['blocked']:
        result['status']=state.get('status','blocked')
        return result
    if same and state.get('last_attempt'):
        if now-datetime.fromisoformat(state['last_attempt'])<timedelta(minutes=30):
            result['status']=state.get('status','waiting')
            return result
    # A sample taken shortly after publication is provisional. Revisit it
    # once mature, and reserve one weekly refresh slot for aging measurements.
    # The explicit daily limit is shared across initial and refresh reads.
    local=now.astimezone(SAST)
    recent=[r for r in receipts if now-REFRESH_WINDOW<=datetime.fromisoformat(r['published_at_sast'])<=now]
    missing=[]; early=[]; refresh=[]
    for r in recent:
        i=post_id(r);published=datetime.fromisoformat(r['published_at_sast'])
        m=retained.get(i)
        if not m or count(m.get('values',{}).get('impressions')) is None:
            if now-published<=RECOVERY_WINDOW:missing.append(r)
            continue
        try:
            observed=datetime.fromisoformat(m['at'])
            if observed.tzinfo is None or observed>now:continue
        except (KeyError,TypeError,ValueError):continue
        if observed-published<MATURE_SAMPLE_AGE and now-published>=timedelta(hours=24) and now-observed>=EARLY_REFRESH_AGE:
            early.append(r)
        elif now-observed>=REFRESH_AGE and now-published>=timedelta(hours=24):
            refresh.append(r)
    due=sorted((r for r in missing if now-datetime.fromisoformat(r['published_at_sast'])>=FIRST_SAMPLE_AGE),key=lambda r:(datetime.fromisoformat(r['published_at_sast']),post_id(r)))
    # Only unattempted candidates compete for remaining slots.
    due=[r for r in due if post_id(r) not in attempted]
    def refresh_order(r):
        return (datetime.fromisoformat(retained[post_id(r)]['at']),post_id(r))
    early=sorted((r for r in early if post_id(r) not in attempted),key=refresh_order)
    refresh=sorted((r for r in refresh if post_id(r) not in attempted),key=refresh_order)
    # Preserve today's two post slots until the publishing day is over.
    # Unused IDs may recover missed history after 18:00 SAST, but never
    # consume tomorrow's allowance during the overnight UTC reset.
    today=[r for r in due if datetime.fromisoformat(r['published_at_sast']).astimezone(SAST).date()==local.date()]
    eligible=today
    # With the expanded budget, spend spare capacity on missing and aging
    # history from 08:00 SAST, reserving today's planned two (Friday three)
    # post slots until the recovery window ends. Smaller legacy budgets
    # retain their original evening-only policy.
    if allow_history and daily_limit>=6 and 8<=local.hour<20:
        older=[r for r in due if r not in today]
        todays_attempted=sum(i in known and datetime.fromisoformat(known[i]['published_at_sast']).astimezone(SAST).date()==local.date() for i in set(attempted))
        planned=3 if local.weekday()==4 else 2
        reserve=max(0,planned-todays_attempted-len(today))
        spare=max(0,daily_limit-len(attempted)-len(today)-reserve)
        # Missing first samples always outrank aging measurements; the
        # remaining capacity goes to the oldest actual observation.
        aging=sorted(early+refresh,key=refresh_order)
        eligible=today+(older+aging)[:spare]
    elif allow_history and local.hour>=18 and intraday_slot(now) is None:
        older=[r for r in due if r not in today]
        candidates=early+refresh
        if local.weekday()==6 and not attempted and candidates:
            eligible=today+candidates[:1]+older+early+refresh
        else:
            eligible=today+older+early+refresh
    result['pending_initial']=len(due)
    result['pending_refresh']=len(early)+len(refresh)
    # A one-day, two-ID exception is restricted to the exact overdue posts.
    # It expires at UTC midnight and never increases the normal six-ID budget.
    if daily_limit>STANDARD_DAILY_IDS and allow_history:
        targeted=[r for r in early+refresh+due if post_id(r) in RECOVERY_IDS and post_id(r) not in attempted]
        eligible=targeted+eligible
    ids=[]
    for r in eligible:
        i=post_id(r)
        if i in attempted or i in ids: continue
        if len(attempted)>=daily_limit: break
        if len(attempted)>=STANDARD_DAILY_IDS and i not in RECOVERY_IDS: continue
        attempted.append(i)
        ids.append(i)
    # Prefer initial/recovery allocations. Once a daytime refresh window opens,
    # reuse only verified IDs already attempted TODAY. A failed attempt consumes
    # the window too; never spin, add new IDs, or cross the UTC billing boundary.
    slot=intraday_slot(now)
    if slot and slot not in refresh_slots and same and not result['intraday_blocked'] and len(refresh_slots)<MAX_INTRADAY_BATCHES:
        if state.get('last_attempt') and now-datetime.fromisoformat(state['last_attempt'])<INTRADAY_MIN_AGE:
            result['status']=state.get('status','waiting')
            return result
        eligible_repeat=[]
        for pid in dict.fromkeys(attempted):
            if pid not in known: continue
            if not allow_history and datetime.fromisoformat(known[pid]['published_at_sast']).astimezone(SAST).date()!=local.date(): continue
            try:
                stamp=datetime.fromisoformat(retained[pid]['at'])
                if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date().isoformat()!=utc_day or now-stamp<INTRADAY_MIN_AGE: continue
            except (KeyError,TypeError,ValueError): continue
            if count(retained[pid].get('values',{}).get('impressions')) is not None:
                eligible_repeat.append(pid)
        if eligible_repeat:
            ids=list(dict.fromkeys(ids+eligible_repeat))[:daily_limit]
            refresh_slots[slot]=now.isoformat(timespec='seconds')
    if not ids:
        result['status']='budget_limited' if len(attempted)>=daily_limit else 'already_sampled' if eligible else 'waiting_for_sample_age' if missing else 'waiting_for_refresh_window' if refresh else 'no_recent_posts'
        return result
    repeating=bool(slot and refresh_slots.get(slot)==now.isoformat(timespec='seconds'))
    if slot: refresh_slots[slot]=now.isoformat(timespec='seconds')
    result['last_attempt']=now.isoformat(timespec='seconds')
    try:
        data=reader(ids,token,now)
        for pid,new in data.items():
            if pid not in ids:continue
            old=retained.get(pid,{})
            old_values=old.get('values',{})
            values={k:count(new.get('values',{}).get(k)) for k in FIELD_MAP.values()}
            # A partial response must not erase an official measured value.
            values={k:v if v is not None else count(old_values.get(k)) for k,v in values.items()}
            at=new['at'] if count(new.get('values',{}).get('impressions')) is not None or count(old_values.get('impressions')) is None else old['at']
            times={}
            for k,v in values.items():
                if v is None:continue
                if count(new.get('values',{}).get(k)) is not None:times[k]=new['at']
                else:times[k]=old.get('metric_observed_at',{}).get(k) or old.get('at')
            retained[pid]={'values':values,'at':at,'metric_observed_at':times}
        result['status']='ok' if all(pid in data and count(data[pid].get('values',{}).get('impressions')) is not None for pid in ids) else 'partial'
        if repeating and result['status']!='ok': result['intraday_blocked']=True
    except HTTPError as e:
        if repeating: result['intraday_blocked']=True
        result['status']='http_'+str(e.code)
        result['blocked']=e.code in (401,402,403,429)
    except Exception:
        if repeating: result['intraday_blocked']=True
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
        p['metric_observed_at']={k:m.get('metric_observed_at',{}).get(k) or m['at'] for k in FIELD_MAP.values() if count(v.get(k)) is not None}
