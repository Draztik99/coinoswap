"""Read-only X profile post insights from Buffer; no social writes."""
from datetime import datetime,timedelta
import json,math,re,sys
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'social-publisher/buffer_instagram'))
from client import Buffer,Block
from model import SAST,FIELDS,AnalyticsError
from post_catalog import FOLDERS,POST_NAMES
CHANNEL_ID='6b158d115ead0a865d347564'
ORG_ID='6b154a0d1b96fdd2e6ef9435'
PAGE='https://twitter.com/CoinoSwap'

def permalink(link):
    u=urlsplit(link or '')
    if u.scheme!='https' or u.netloc not in ('x.com','www.x.com','twitter.com','www.twitter.com') or not re.fullmatch(r'/coinoswap/status/[0-9]+/?',u.path,re.I):
        raise AnalyticsError('Invalid X post permalink')
    return link

def load_records(docs):
    rows=[]
    for key,folder in FOLDERS.items():
        for p in sorted((Path(docs)/folder/'x-publications').glob('*.json')):
            if p.is_symlink() or p.stat().st_size>64000: raise AnalyticsError('Invalid X receipt')
            r=json.loads(p.read_text())
            if (r.get('platform')!='x' or r.get('provider')!='Buffer' or r.get('channel_id')!=CHANNEL_ID
                or r.get('organization_id')!=ORG_ID or r.get('campaign_key')!=key or r.get('date_sast')!=p.stem
                or r.get('status') not in ('ACCEPTED','PUBLISHED','FAILED')
                or not re.fullmatch(r'[a-zA-Z0-9_-]{6,100}',r.get('buffer_post_id',''))):
                raise AnalyticsError('X receipt identity mismatch')
            rows.append((p,r))
    return rows

def verified_receipts(docs):
    rows=[]
    for p,r in load_records(docs):
        if r['status']!='PUBLISHED': continue
        stamp=datetime.fromisoformat(r['published_at_sast'])
        if r.get('verification')!='BUFFER_AUTOMATIC_SENT_READBACK' or stamp.utcoffset() is None or stamp.astimezone(SAST).date().isoformat()!=r['date_sast']:
            raise AnalyticsError('X publication not verified')
        permalink(r.get('public_url'))
        rows.append(dict(r,provider_post_id='buffer:'+r['buffer_post_id'],post_name=POST_NAMES[r['campaign_key']]))
    return rows

def target(api):
    orgs=api.graphql('query XOrganizations { account { organizations { id } } }')['account']['organizations']
    if ORG_ID not in [o['id'] for o in orgs]: raise Block('X organization unavailable')
    channels=api.graphql('query XChannels($input: ChannelsInput!) { channels(input:$input) { id organizationId name service type externalLink isDisconnected allowedActions } }',{'input':{'organizationId':ORG_ID}})['channels']
    matched=[c for c in channels if c.get('id')==CHANNEL_ID and c.get('organizationId')==ORG_ID and c.get('service') in ('twitter','x') and c.get('type')=='profile' and c.get('externalLink','').rstrip('/').lower() in ('https://twitter.com/coinoswap','https://x.com/coinoswap')]
    if len(matched)!=1 or matched[0].get('isDisconnected') is not False or 'viewInsights' not in matched[0].get('allowedActions',[]): raise Block('X insights access unavailable')
    return matched[0]

def reconcile(r,post):
    if (post.get('id')!=r['buffer_post_id'] or post.get('channelId')!=CHANNEL_ID or post.get('text')!=r['caption']
        or post.get('schedulingType')!='automatic' or [a.get('id') for a in post.get('assets',[])]!=[r['buffer_asset_id']]):
        raise AnalyticsError('X delivery readback mismatch')
    state=post.get('status')
    if state=='sent':
        stamp=datetime.fromisoformat(post['sentAt'].replace('Z','+00:00'))
        if stamp.utcoffset() is None or stamp.astimezone(SAST).date().isoformat()!=r['date_sast']: raise AnalyticsError('Invalid X sent date')
        sent_at=stamp.astimezone(SAST).isoformat(timespec='seconds')
        link=post.get('externalLink')
        if r.get('status')=='PUBLISHED' and r.get('verification')=='BUFFER_AUTOMATIC_SENT_READBACK':
            original=permalink(r.get('public_url'))
            if sent_at!=r['published_at_sast']: raise AnalyticsError('X sent timestamp changed')
            # The exact Buffer ID, channel, caption and asset were checked above.
            # Keep the independently verified permalink when readback omits it.
            if link:
                u=urlsplit(link)
                if u.scheme=='https' and u.netloc in ('x.com','www.x.com','twitter.com','www.twitter.com'):
                    match=re.search(r'/status/([0-9]+)/?$',u.path)
                    expected=re.search(r'/status/([0-9]+)/?$',urlsplit(original).path)
                    if match and expected and match.group(1)!=expected.group(1):
                        raise AnalyticsError('X post permalink ID changed')
            link=original
        else:
            link=permalink(link)
        r.update(status='PUBLISHED',buffer_status=state,verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=sent_at,public_url=link)
    elif state=='error': r.update(status='FAILED',buffer_status=state)
    elif state in ('sending','scheduled'): r.update(status='ACCEPTED',buffer_status=state)
    else: raise AnalyticsError('Unexpected X delivery state')

def snapshot(r,post,now):
    metrics={k:None for k in FIELDS}
    observed=post.get('metricsUpdatedAt')
    raw=post.get('metrics')
    if not observed or not isinstance(raw,list) or not raw: return None
    stamp=datetime.fromisoformat(observed.replace('Z','+00:00'))
    if stamp.utcoffset() is None or stamp>now+timedelta(minutes=1): raise AnalyticsError('Invalid X metrics timestamp')
    mapping={'reach':'reach','views':'views','reactions':'reactions','likes':'likes','comments':'comments','shares':'shares','saves':'saves','impressions':'impressions','reposts':'reposts','clicks':'clicks','retweets':'reposts','replies':'comments','bookmarks':'saves','linkClicks':'link_clicks'}
    extra={k:None for k in ('impressions','reposts','clicks')}
    for item in raw:
        k=mapping.get(item.get('type'))
        if not k or item.get('unit')!='count': continue
        value=item.get('value')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or int(value)!=value: raise AnalyticsError('Invalid X metric count')
        # Provider may zero-fill unsupported counts; retain raw values.
        (extra if k in extra else metrics)[k]=int(value) if value>0 else None
    # Shares and reposts can overlap; do not manufacture interaction totals.
    return dict(schema_version=1,platform='x',provider_post_id='buffer:'+r['buffer_post_id'],campaign_key=r['campaign_key'],post_name=POST_NAMES[r['campaign_key']],date_sast=r['date_sast'],published_at_sast=r['published_at_sast'],public_url=r['public_url'],collected_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),fetched_at_sast=now.isoformat(timespec='seconds'),metrics=metrics,**extra,raw_metrics=raw,source='Buffer API / verified X company post',metric_status='partial')

def collect(docs=ROOT/'docs',now=None,api=None):
    now=now or datetime.now(SAST)
    rows=load_records(docs)
    if not rows: return dict(status='NO_POSTS',records=0,snapshots=0,failures=0)
    api=api or Buffer()
    channel=target(api)
    batch=api.posts(channel,metrics=True,since=(now-timedelta(days=31)).isoformat(),statuses=['scheduled','sending','sent','error'])
    byid={p['id']:p for p in batch}
    count=failed=pending=0
    for path,r in rows:
        try:
            if r['status']=='PUBLISHED' and now-datetime.fromisoformat(r['published_at_sast'])>timedelta(days=30): continue
            post=byid.get(r['buffer_post_id']) or api.post(r['buffer_post_id'],metrics=True)
            try:
                reconcile(r,post)
            except AnalyticsError:
                post=api.post(r['buffer_post_id'],metrics=True)
                reconcile(r,post)
            temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
            temp.replace(path)
            if r['status']=='FAILED': failed+=1; continue
            if r['status']!='PUBLISHED': pending+=1; continue
            snap=snapshot(r,post,now)
            if snap is None: pending+=1; continue
            folder=Path(docs)/'social-analytics/snapshots/x-buffer'/r['buffer_post_id']
            folder.mkdir(parents=True,exist_ok=True)
            file=folder/(now.strftime('%Y-%m-%dT%H%M%S')+'.json')
            if not file.exists(): file.write_text(json.dumps(snap,indent=2)+'\n')
            count+=1
        except Exception as exc:
            failed+=1
            print('X readback unavailable: '+(str(exc) if isinstance(exc,(Block,AnalyticsError)) else type(exc).__name__))
    return dict(status='PARTIAL' if failed else 'COLLECTED',records=len(rows),snapshots=count,pending=pending,failures=failed)

if __name__=='__main__':
    result=collect()
    print(json.dumps(result))
    if result['failures']: raise SystemExit(1)
,u.path)
                    expected=re.search(r'/status/([0-9]+)/?
    elif state=='error': r.update(status='FAILED',buffer_status=state)
    elif state in ('sending','scheduled'): r.update(status='ACCEPTED',buffer_status=state)
    else: raise AnalyticsError('Unexpected X delivery state')

def snapshot(r,post,now):
    metrics={k:None for k in FIELDS}
    observed=post.get('metricsUpdatedAt')
    raw=post.get('metrics')
    if not observed or not isinstance(raw,list) or not raw: return None
    stamp=datetime.fromisoformat(observed.replace('Z','+00:00'))
    if stamp.utcoffset() is None or stamp>now+timedelta(minutes=1): raise AnalyticsError('Invalid X metrics timestamp')
    mapping={'reach':'reach','views':'views','reactions':'reactions','likes':'likes','comments':'comments','shares':'shares','saves':'saves','impressions':'impressions','reposts':'reposts','clicks':'clicks','retweets':'reposts','replies':'comments','bookmarks':'saves','linkClicks':'link_clicks'}
    extra={k:None for k in ('impressions','reposts','clicks')}
    for item in raw:
        k=mapping.get(item.get('type'))
        if not k or item.get('unit')!='count': continue
        value=item.get('value')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or int(value)!=value: raise AnalyticsError('Invalid X metric count')
        # Provider may zero-fill unsupported counts; retain raw values.
        (extra if k in extra else metrics)[k]=int(value) if value>0 else None
    # Shares and reposts can overlap; do not manufacture interaction totals.
    return dict(schema_version=1,platform='x',provider_post_id='buffer:'+r['buffer_post_id'],campaign_key=r['campaign_key'],post_name=POST_NAMES[r['campaign_key']],date_sast=r['date_sast'],published_at_sast=r['published_at_sast'],public_url=r['public_url'],collected_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),fetched_at_sast=now.isoformat(timespec='seconds'),metrics=metrics,**extra,raw_metrics=raw,source='Buffer API / verified X company post',metric_status='partial')

def collect(docs=ROOT/'docs',now=None,api=None):
    now=now or datetime.now(SAST)
    rows=load_records(docs)
    if not rows: return dict(status='NO_POSTS',records=0,snapshots=0,failures=0)
    api=api or Buffer()
    channel=target(api)
    batch=api.posts(channel,metrics=True,since=(now-timedelta(days=31)).isoformat(),statuses=['scheduled','sending','sent','error'])
    byid={p['id']:p for p in batch}
    count=failed=pending=0
    for path,r in rows:
        try:
            if r['status']=='PUBLISHED' and now-datetime.fromisoformat(r['published_at_sast'])>timedelta(days=30): continue
            post=byid.get(r['buffer_post_id']) or api.post(r['buffer_post_id'],metrics=True)
            try:
                reconcile(r,post)
            except AnalyticsError:
                post=api.post(r['buffer_post_id'],metrics=True)
                reconcile(r,post)
            temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
            temp.replace(path)
            if r['status']=='FAILED': failed+=1; continue
            if r['status']!='PUBLISHED': pending+=1; continue
            snap=snapshot(r,post,now)
            if snap is None: pending+=1; continue
            folder=Path(docs)/'social-analytics/snapshots/x-buffer'/r['buffer_post_id']
            folder.mkdir(parents=True,exist_ok=True)
            file=folder/(now.strftime('%Y-%m-%dT%H%M%S')+'.json')
            if not file.exists(): file.write_text(json.dumps(snap,indent=2)+'\n')
            count+=1
        except Exception as exc:
            failed+=1
            print('X readback unavailable: '+(str(exc) if isinstance(exc,(Block,AnalyticsError)) else type(exc).__name__))
    return dict(status='PARTIAL' if failed else 'COLLECTED',records=len(rows),snapshots=count,pending=pending,failures=failed)

if __name__=='__main__':
    result=collect()
    print(json.dumps(result))
    if result['failures']: raise SystemExit(1)
,urlsplit(original).path)
                    if match and expected and match.group(1)!=expected.group(1):
                        raise AnalyticsError('X post permalink ID changed')
            link=original
        else:
            link=permalink(link)
        r.update(status='PUBLISHED',buffer_status=state,verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=sent_at,public_url=link)
    elif state=='error': r.update(status='FAILED',buffer_status=state)
    elif state in ('sending','scheduled'): r.update(status='ACCEPTED',buffer_status=state)
    else: raise AnalyticsError('Unexpected X delivery state')

def snapshot(r,post,now):
    metrics={k:None for k in FIELDS}
    observed=post.get('metricsUpdatedAt')
    raw=post.get('metrics')
    if not observed or not isinstance(raw,list) or not raw: return None
    stamp=datetime.fromisoformat(observed.replace('Z','+00:00'))
    if stamp.utcoffset() is None or stamp>now+timedelta(minutes=1): raise AnalyticsError('Invalid X metrics timestamp')
    mapping={'reach':'reach','views':'views','reactions':'reactions','likes':'likes','comments':'comments','shares':'shares','saves':'saves','impressions':'impressions','reposts':'reposts','clicks':'clicks','retweets':'reposts','replies':'comments','bookmarks':'saves','linkClicks':'link_clicks'}
    extra={k:None for k in ('impressions','reposts','clicks')}
    for item in raw:
        k=mapping.get(item.get('type'))
        if not k or item.get('unit')!='count': continue
        value=item.get('value')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or int(value)!=value: raise AnalyticsError('Invalid X metric count')
        # Provider may zero-fill unsupported counts; retain raw values.
        (extra if k in extra else metrics)[k]=int(value) if value>0 else None
    # Shares and reposts can overlap; do not manufacture interaction totals.
    return dict(schema_version=1,platform='x',provider_post_id='buffer:'+r['buffer_post_id'],campaign_key=r['campaign_key'],post_name=POST_NAMES[r['campaign_key']],date_sast=r['date_sast'],published_at_sast=r['published_at_sast'],public_url=r['public_url'],collected_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),fetched_at_sast=now.isoformat(timespec='seconds'),metrics=metrics,**extra,raw_metrics=raw,source='Buffer API / verified X company post',metric_status='partial')

def collect(docs=ROOT/'docs',now=None,api=None):
    now=now or datetime.now(SAST)
    rows=load_records(docs)
    if not rows: return dict(status='NO_POSTS',records=0,snapshots=0,failures=0)
    api=api or Buffer()
    channel=target(api)
    batch=api.posts(channel,metrics=True,since=(now-timedelta(days=31)).isoformat(),statuses=['scheduled','sending','sent','error'])
    byid={p['id']:p for p in batch}
    count=failed=pending=0
    for path,r in rows:
        try:
            if r['status']=='PUBLISHED' and now-datetime.fromisoformat(r['published_at_sast'])>timedelta(days=30): continue
            post=byid.get(r['buffer_post_id']) or api.post(r['buffer_post_id'],metrics=True)
            try:
                reconcile(r,post)
            except AnalyticsError:
                post=api.post(r['buffer_post_id'],metrics=True)
                reconcile(r,post)
            temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
            temp.replace(path)
            if r['status']=='FAILED': failed+=1; continue
            if r['status']!='PUBLISHED': pending+=1; continue
            snap=snapshot(r,post,now)
            if snap is None: pending+=1; continue
            folder=Path(docs)/'social-analytics/snapshots/x-buffer'/r['buffer_post_id']
            folder.mkdir(parents=True,exist_ok=True)
            file=folder/(now.strftime('%Y-%m-%dT%H%M%S')+'.json')
            if not file.exists(): file.write_text(json.dumps(snap,indent=2)+'\n')
            count+=1
        except Exception as exc:
            failed+=1
            print('X readback unavailable: '+(str(exc) if isinstance(exc,(Block,AnalyticsError)) else type(exc).__name__))
    return dict(status='PARTIAL' if failed else 'COLLECTED',records=len(rows),snapshots=count,pending=pending,failures=failed)

if __name__=='__main__':
    result=collect()
    print(json.dumps(result))
    if result['failures']: raise SystemExit(1)
