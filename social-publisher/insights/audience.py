"""Daily public audience observations. No publishing, credentials or private events exported."""
from datetime import datetime,timedelta
import re
from urllib.parse import urlencode
from model import SAST,PAGE_ID
from x_public_metrics import count
from telegram_collector import channel_observation
from facebook_collector import graph_get,_safe_token,_RejectRedirects,META_API_VERSION
from urllib.request import build_opener,Request
import json
from pathlib import Path
from urllib.error import HTTPError
from facebook_collector import CollectorUnavailable

IG_READBACK_VERSION=3
DAYTIME_AUDIENCE={"facebook","telegram"}
AUDIENCE_MIN_INTERVAL=timedelta(hours=2)

def audience_slot(now):
    minute=now.hour*60+now.minute
    if 600<=minute<1080: return str(10+2*((minute-600)//120))
    # Allow the final 18:00 slot to execute on the next normal heartbeat.
    if 1080<=minute<1115: return "18"
    return None


class InstagramUnavailable(ValueError):
    def __init__(self,reason):
        super().__init__(reason)
        self.reason=reason

SOURCES={'facebook':'Meta Graph API Page followers','instagram':'Meta Graph API connected Instagram',
         'telegram':'Telegram public channel preview','linkedin':'LinkedIn native company follower count',
         'x':'X API v2 public account metrics'}

def meta_count(token,platform,now,opener=None):
    if not _safe_token(token):raise ValueError('missing authorization')
    if platform not in ('facebook','instagram'):raise ValueError('unsupported platform')
    client=opener or build_opener(_RejectRedirects())
    def get(identity,fields):
        url=f'https://graph.facebook.com/{META_API_VERSION}/{identity}?'+urlencode({'fields':fields})
        return graph_get(client,url=url,token=token,allowlist={url})
    def page(fields):
        data=get(PAGE_ID,'id,'+fields)
        if data.get('id')!=PAGE_ID:raise ValueError('page mismatch')
        return data
    if platform=='facebook':
        value=count(page('followers_count').get('followers_count'))
    else:
        # The current Page token may expose the linked account ID without
        # allowing nested profile expansion. Resolve only the verified Page's
        # connected account; never search or guess another account ID.
        try:
            data=page('connected_instagram_account{id,username,followers_count}').get('connected_instagram_account')
        except HTTPError as exc:
            if exc.code!=400:raise
            data=None
        except CollectorUnavailable:
            data=None
        if isinstance(data,dict) and str(data.get('username','')).lower()=='coinoswap' and count(data.get('followers_count')) is not None:
            value=count(data['followers_count'])
        else:
            if isinstance(data,dict) and data.get('username') and str(data['username']).lower()!='coinoswap':
                raise InstagramUnavailable('identity_mismatch')
            link=page('connected_instagram_account').get('connected_instagram_account')
            identity=link.get('id') if isinstance(link,dict) else None
            if not isinstance(identity,str) or not re.fullmatch(r'[0-9]{1,25}',identity):
                raise InstagramUnavailable('account_link_unavailable')
            data=get(identity,'id,username,followers_count')
            if data.get('id')!=identity or str(data.get('username','')).lower()!='coinoswap':
                raise InstagramUnavailable('identity_mismatch')
            value=count(data.get('followers_count'))
            if value is None:raise InstagramUnavailable('count_not_returned')
    if value is None:raise ValueError('count unavailable')
    return {'count':value,'at':now.isoformat(timespec='seconds')}

def instagram_public_count(token,now,reader=None):
    # Only the public profile count is permitted in the public aggregate feed.
    # Never export raw profile data, credentials or native private insights.
    if not _safe_token(token):raise InstagramUnavailable('provider_access')
    if reader is None:
        from instagram_direct_probe import get as reader
    profile=reader('me',{'fields':'user_id,username,followers_count'},token)
    if not isinstance(profile,dict) or str(profile.get('username','')).lower()!='coinoswap':
        raise InstagramUnavailable('identity_mismatch')
    if not re.fullmatch(r'[0-9]{1,30}',str(profile.get('user_id',''))):
        raise InstagramUnavailable('identity_mismatch')
    value=count(profile.get('followers_count'))
    if value is None:raise InstagramUnavailable('count_not_returned')
    return {'count':value,'at':now.isoformat(timespec='seconds')}

LINKEDIN_ORG_ID="104669673"  # Existing identity-pinned production Buffer company page.
LINKEDIN_COUNT_URL="https://api.linkedin.com/v2/networkSizes/urn:li:organization:"+LINKEDIN_ORG_ID+"?edgeType=CompanyFollowedByMember"
def linkedin_public_count(token,now,opener=None):
    """Read the exact organization's public follower count. No member data."""
    if not _safe_token(token):raise ValueError("LinkedIn authorization required")
    request=Request(LINKEDIN_COUNT_URL,headers={"Authorization":"Bearer "+token,"Accept":"application/json","X-Restli-Protocol-Version":"2.0.0","LinkedIn-Version":"202609"},method="GET")
    with (opener or build_opener(_RejectRedirects())).open(request,timeout=12) as response:
        raw=response.read(64001)
    if len(raw)>64000:raise ValueError("Oversized LinkedIn response")
    data=json.loads(raw)
    value=count(data.get("firstDegreeSize")) if isinstance(data,dict) else None
    if value is None:raise ValueError("LinkedIn count unavailable")
    return {"count":value,"at":now.isoformat(timespec="seconds")}

MANUAL_SOURCE="Buffer Insights owner-supplied observation"
MANUAL_LINKEDIN_SOURCE="LinkedIn company page owner-supplied observation"
MANUAL_SOURCES=(MANUAL_SOURCE,MANUAL_LINKEDIN_SOURCE)
MANUAL_PATH=Path("docs/social-analytics/manual-follower-observations.json")

def manual_observations(now,path=MANUAL_PATH):
    """Exact dated owner-supplied counts, not an automated provider reading."""
    try:
        if path.is_symlink() or path.stat().st_size>64000:return {}
        data=json.loads(path.read_text())
        if data.get("schema")!=1 or not isinstance(data.get("observations"),list):return {}
        result={}
        for row in data["observations"]:
            if not isinstance(row,dict):continue
            p=row.get("platform")
            if p not in ("instagram","linkedin") or row.get("account")!="CoinoSwap" or row.get("source") not in MANUAL_SOURCES:continue
            if row.get("source")==MANUAL_LINKEDIN_SOURCE and p!="linkedin":continue
            day=row.get("date_sast")
            if not isinstance(day,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",day):continue
            try:at=datetime.strptime(day,"%Y-%m-%d").replace(tzinfo=SAST)
            except ValueError:continue
            obs=observation({"count":row.get("count"),"at":at.isoformat(),"source":row["source"]},now)
            if obs:result.setdefault(p,{})[day]=obs
        return result
    except (OSError,ValueError,TypeError,AttributeError):return {}

def observation(raw,now):
    if not isinstance(raw,dict):return None
    v=count(raw.get('count'))
    try:at=datetime.fromisoformat(raw['at'])
    except (ValueError,TypeError,KeyError):return None
    if v is None or at.utcoffset() is None or at>now:return None
    result={'count':v,'at':at.astimezone(SAST).isoformat(timespec='seconds')}
    if raw.get('source') in MANUAL_SOURCES:result['source']=raw['source']
    return result

def manual_supersedes(new,old):
    # The latest committed manual record is authoritative for that date.
    # Never replace an equally dated native observation with a manual one.
    return new['at']>old['at'] or (new['at']==old['at'] and old.get('source') in MANUAL_SOURCES)

def collect(previous,now,token,*,allow_reads=False,meta=meta_count,telegram=channel_observation,x_account=None,telegram_account=None,instagram_token='',instagram=instagram_public_count,linkedin_token='',linkedin=linkedin_public_count,manual=None):
    now=now.astimezone(SAST);day=now.date().isoformat()
    result={}
    manual=manual_observations(now) if manual is None else manual
    for p,source in SOURCES.items():
        old=previous.get('audience',{}).get(p,{})
        if p=='instagram' and instagram_token: source='Instagram Login verified public follower count'
        daily={}
        for k,v in old.get('daily',{}).items():
            obs=observation(v,now)
            if obs and k==datetime.fromisoformat(obs['at']).date().isoformat():daily[k]=obs
        last=observation(old.get('latest'),now)
        checked=old.get('checked_day')
        status=old.get('status','awaiting_initial_sync')
        retry_ig=p=='instagram' and not last and (old.get('readback_version')!=IG_READBACK_VERSION or (instagram_token and old.get('source')!=source))
        reason=old.get('reason') if p=='instagram' else None
        attempts={}
        blocked=False
        attempt_at=None
        if p in DAYTIME_AUDIENCE and checked==day:
            attempts=dict(old.get('daytime_attempts',{})) if isinstance(old.get('daytime_attempts'),dict) else {}
            blocked=bool(old.get('daytime_blocked')) or status in ('http_401','http_402','http_403','http_429')
            attempt_at=observation({'count':0,'at':old.get('last_attempt_at')},now)
            attempt_at=attempt_at['at'] if attempt_at else None
        if p=='linkedin' and not linkedin_token:
            status='not_configured'
            checked=None
        elif p=='x':
            profile=(x_account or {}).get('profile') or {}
            raw={'count':profile.get('metrics',{}).get('followers_count'),'at':profile.get('at')}
            fresh=observation(raw,now)
            if fresh and (not last or fresh['at']>=last['at']):last=fresh
            for k,v in (x_account or {}).get('daily',{}).items():
                obs=observation({'count':v.get('followers'),'at':v.get('at')},now)
                if obs and k==datetime.fromisoformat(obs['at']).date().isoformat():daily[k]=obs
            status=(x_account or {}).get('status','awaiting_initial_sync')
        else:
            if p=='telegram':
                a=telegram_account or {}
                fresh=observation({'count':a.get('subscribers'),'at':a.get('at')},now)
                if fresh and (not last or fresh['at']>=last['at']):
                    last=fresh
                    if datetime.fromisoformat(fresh['at']).date().isoformat()==day:
                        checked=day;status='ok'
            slot=audience_slot(now) if p in DAYTIME_AUDIENCE else None
            # Keep the daily baseline and add at most one daytime read per
            # slot. The last observation/attempt also enforces real spacing.
            stamps=[datetime.fromisoformat(v) for v in (attempt_at,last['at'] if last else None) if v]
            due=bool(slot and slot not in attempts and not blocked and
                     (not stamps or now-max(stamps)>=AUDIENCE_MIN_INTERVAL))
            if allow_reads and ((checked!=day or retry_ig) or due) and not blocked:
                checked=day
                if p in DAYTIME_AUDIENCE:
                    attempt_at=now.isoformat(timespec='seconds')
                    if slot: attempts[slot]=attempt_at
                try:
                    if p=='telegram':
                        t=telegram(now);raw={'count':t['subscribers'],'at':t['at']}
                    elif p=='instagram' and instagram_token:raw=instagram(instagram_token,now)
                    elif p=='linkedin':raw=linkedin(linkedin_token,now)
                    else:raw=meta(token,p,now)
                    fresh=observation(raw,now)
                    if not fresh:raise ValueError('invalid observation')
                    last=fresh;status='ok';reason=None
                except InstagramUnavailable as exc:status='unavailable';reason=exc.reason
                except HTTPError as exc:status='http_'+str(exc.code);reason='provider_access' if p=='instagram' else None
                except Exception:status='unavailable';reason='readback_unavailable' if p=='instagram' else None
                if p in DAYTIME_AUDIENCE and status!='ok': blocked=True
        # Keep native provider status separate; newer native observations win.
        # The dated manual record uses midnight solely as a date-sort key.
        for key,obs in manual.get(p,{}).items():
            if key not in daily or manual_supersedes(obs,daily[key]):daily[key]=obs
            if not last or manual_supersedes(obs,last):last=obs
        if last:
            key=datetime.fromisoformat(last['at']).date().isoformat()
            if key not in daily or last['at']>=daily[key]['at']:daily[key]=last
        daily=dict(sorted(daily.items())[-180:])
        entry={'source':source,'status':status if status in ('ok','unavailable','not_supported','awaiting_initial_sync','disabled','not_configured','blocked','error') or status in ('http_400','http_401','http_403','http_429','http_402') else 'unavailable','checked_day':checked if checked==day else None,'latest':last,'daily':daily}
        if p in DAYTIME_AUDIENCE:
            entry.update(daytime_attempts=attempts,daytime_blocked=blocked,last_attempt_at=attempt_at)
        if p=='instagram':
            if allow_reads and (old.get('checked_day')!=day or retry_ig):entry['readback_version']=IG_READBACK_VERSION
            elif old.get('readback_version')==IG_READBACK_VERSION:entry['readback_version']=IG_READBACK_VERSION
            if reason in ('identity_mismatch','account_link_unavailable','count_not_returned','provider_access','readback_unavailable'):entry['reason']=reason
        # Exact date baselines: never label partial-history changes as 7/30 days.
        if last:
            latest_day=datetime.fromisoformat(last['at']).date()
            for n in (7,30):
                base=daily.get((latest_day-timedelta(days=n)).isoformat())
                entry['growth_'+str(n)]=last['count']-base['count'] if base else None
        result[p]=entry
    return result
