"""Read-only LinkedIn company post insights from Buffer; no social writes."""
from datetime import datetime,timedelta
import json,math,re,sys
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'social-publisher/buffer_instagram'))
from client import Buffer,Block
from model import SAST,FIELDS,AnalyticsError
from post_catalog import FOLDERS,POST_NAMES
from buffer_readback import prioritize, read_post, exact_posts
CHANNEL_ID='6b154be75ead0a865d310410'
ORG_ID='6b154a0d1b96fdd2e6ef9435'
PAGE='https://www.linkedin.com/company/104669673'

def permalink(link):
    u=urlsplit(link or '')
    if u.scheme!='https' or u.netloc not in ('linkedin.com','www.linkedin.com') or not u.path.startswith(('/posts/','/feed/update/')):
        raise AnalyticsError('Invalid LinkedIn post permalink')
    return link

def load_records(docs):
    rows=[]
    for key,folder in FOLDERS.items():
        for p in sorted((Path(docs)/folder/'linkedin-publications').glob('*.json')):
            if p.is_symlink() or p.stat().st_size>64000: raise AnalyticsError('Invalid LinkedIn receipt')
            r=json.loads(p.read_text())
            if (r.get('platform')!='linkedin' or r.get('provider')!='Buffer' or r.get('channel_id')!=CHANNEL_ID
                or r.get('organization_id')!=ORG_ID or r.get('campaign_key')!=key or r.get('date_sast')!=p.stem
                or r.get('status') not in ('ACCEPTED','PUBLISHED','FAILED')
                or not re.fullmatch(r'[a-zA-Z0-9_-]{6,100}',r.get('buffer_post_id',''))):
                raise AnalyticsError('LinkedIn receipt identity mismatch')
            rows.append((p,r))
    return rows

def verified_receipts(docs):
    rows=[]
    for p,r in load_records(docs):
        if r['status']!='PUBLISHED': continue
        stamp=datetime.fromisoformat(r['published_at_sast'])
        if r.get('verification')!='BUFFER_AUTOMATIC_SENT_READBACK' or stamp.utcoffset() is None or stamp.astimezone(SAST).date().isoformat()!=r['date_sast']:
            raise AnalyticsError('LinkedIn publication not verified')
        permalink(r.get('public_url'))
        rows.append(dict(r,provider_post_id='buffer:'+r['buffer_post_id'],post_name=POST_NAMES[r['campaign_key']]))
    return rows

def target(api):
    orgs=api.graphql('query LinkedInOrganizations { account { organizations { id } } }')['account']['organizations']
    if ORG_ID not in [o['id'] for o in orgs]: raise Block('LinkedIn organization unavailable')
    channels=api.graphql('query LinkedInChannels($input: ChannelsInput!) { channels(input:$input) { id organizationId name service type externalLink isDisconnected allowedActions } }',{'input':{'organizationId':ORG_ID}})['channels']
    matched=[c for c in channels if c.get('id')==CHANNEL_ID and c.get('organizationId')==ORG_ID and c.get('service')=='linkedin' and c.get('type')=='page' and c.get('externalLink','').rstrip('/')==PAGE]
    if len(matched)!=1 or matched[0].get('isDisconnected') is not False or 'viewInsights' not in matched[0].get('allowedActions',[]): raise Block('LinkedIn insights access unavailable')
    return matched[0]

def reconcile(r,post):
    if (post.get('id')!=r['buffer_post_id'] or post.get('channelId')!=CHANNEL_ID or post.get('text')!=r['caption']
        or post.get('schedulingType')!='automatic' or [a.get('id') for a in post.get('assets',[])]!=[r['buffer_asset_id']]):
        raise AnalyticsError('LinkedIn delivery readback mismatch')
    state=post.get('status')
    if state=='sent':
        stamp=datetime.fromisoformat(post['sentAt'].replace('Z','+00:00'))
        if stamp.utcoffset() is None or stamp.astimezone(SAST).date().isoformat()!=r['date_sast']: raise AnalyticsError('Invalid LinkedIn sent date')
        r.update(status='PUBLISHED',buffer_status=state,verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),public_url=permalink(post.get('externalLink')))
    elif state=='error': r.update(status='FAILED',buffer_status=state)
    elif state in ('sending','scheduled'): r.update(status='ACCEPTED',buffer_status=state)
    else: raise AnalyticsError('Unexpected LinkedIn delivery state')

def verify_published_insights(row,post,channel):
    """Attribute metrics to the immutable verified publication, not mutable caption/assets."""
    if (row.get('status')!='PUBLISHED'
            or row.get('verification')!='BUFFER_AUTOMATIC_SENT_READBACK'
            or row.get('channel_id')!=CHANNEL_ID or row.get('organization_id')!=ORG_ID
            or channel.get('id')!=CHANNEL_ID or channel.get('organizationId')!=ORG_ID
            or post.get('id')!=row.get('buffer_post_id')
            or post.get('channelId')!=CHANNEL_ID
            or post.get('schedulingType')!='automatic' or post.get('status')!='sent'):
        raise AnalyticsError('Verified LinkedIn analytics identity mismatch')
    try:
        sent=datetime.fromisoformat(post['sentAt'].replace('Z','+00:00'))
        original=datetime.fromisoformat(row['published_at_sast'])
        if sent.utcoffset() is None or original.utcoffset() is None:
            raise ValueError()
        if sent.astimezone(SAST).isoformat(timespec='seconds')!=original.astimezone(SAST).isoformat(timespec='seconds'):
            raise ValueError()
        if original.astimezone(SAST).date().isoformat()!=row['date_sast']:
            raise ValueError()
        if permalink(post.get('externalLink'))!=permalink(row.get('public_url')):
            raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError,AnalyticsError):
        raise AnalyticsError('Verified LinkedIn analytics time or permalink mismatch') from None
    return (post.get('text')!=row.get('caption') or
            [a.get('id') for a in (post.get('assets') or []) if isinstance(a,dict)]!=[row.get('buffer_asset_id')])

def snapshot(r,post,now):
    metrics={k:None for k in FIELDS}
    observed=post.get('metricsUpdatedAt')
    raw=post.get('metrics')
    if not observed or not isinstance(raw,list) or not raw: return None
    stamp=datetime.fromisoformat(observed.replace('Z','+00:00'))
    if stamp.utcoffset() is None or stamp>now+timedelta(minutes=1): raise AnalyticsError('Invalid LinkedIn metrics timestamp')
    mapping={'reach':'reach','views':'views','reactions':'reactions','likes':'likes','comments':'comments','shares':'shares','saves':'saves','impressions':'impressions','reposts':'reposts','clicks':'clicks',
             'linkClicks':'link_clicks'}
    extra={k:None for k in ('impressions','reposts','clicks')}
    for item in raw:
        k=mapping.get(item.get('type'))
        if not k or item.get('unit')!='count': continue
        value=item.get('value')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or int(value)!=value: raise AnalyticsError('Invalid LinkedIn metric count')
        # Provider may zero-fill unsupported counts; retain raw values.
        (extra if k in extra else metrics)[k]=int(value) if value>0 else None
    # Shares and reposts can overlap; do not manufacture interaction totals.
    return dict(schema_version=1,platform='linkedin',provider_post_id='buffer:'+r['buffer_post_id'],campaign_key=r['campaign_key'],post_name=POST_NAMES[r['campaign_key']],date_sast=r['date_sast'],published_at_sast=r['published_at_sast'],public_url=r['public_url'],collected_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),fetched_at_sast=now.isoformat(timespec='seconds'),metrics=metrics,**extra,raw_metrics=raw,source='Buffer API / verified LinkedIn company post',metric_status=('partial' if any(v is not None for v in list(metrics.values())+list(extra.values())) else ('awaiting_initial_sync' if now-datetime.fromisoformat(r['published_at_sast'])<timedelta(hours=48) else 'metrics_unavailable')))

def collect(docs=ROOT/'docs',now=None,api=None,verified_channel=None, exact_batches=None):
    now=now or datetime.now(SAST)
    rows=load_records(docs)
    if not rows: return dict(status='NO_POSTS',records=0,snapshots=0,failures=0)
    api=api or Buffer()
    channel=verified_channel if verified_channel is not None else target(api)
    exact=exact_batches is not None
    deferred_count=0
    if exact:
        byid,batch_failures,deferred_count=exact_posts(api,rows,now,max_batches=exact_batches)
    else:
        batch=api.posts(channel,metrics=True,since=(now-timedelta(days=31)).isoformat(),statuses=['scheduled','sending','sent','error'])
        byid={p['id']:p for p in batch}
    count=failed=pending=0
    verified=0
    for path,r in prioritize(rows,byid):
        if exact and r['status']=='FAILED':
            continue
        if exact and r['buffer_post_id'] not in byid:
            continue # already counted as missing or deferred by exact-ID reader
        try:
            if r['status']=='PUBLISHED' and now-datetime.fromisoformat(r['published_at_sast'])>timedelta(days=30): continue
            if exact:
                post,deferred=byid[r['buffer_post_id']],False
            else:
                post,deferred=read_post(api,r,byid.get(r['buffer_post_id']),now,grace_hours=48)
            if deferred:
                failed+=1
                print('LinkedIn optional metrics retry deferred; verified batch retained')
            if r['status']=='PUBLISHED':
                if verify_published_insights(r,post,channel):
                    print('Verified LinkedIn publication content differs; stable analytics identity matched; receipt preserved')
            else:
                reconcile(r,post)
                temp=path.with_suffix('.tmp')
                temp.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
                temp.replace(path)
            verified+=1
            if r['status']=='FAILED': failed+=1; continue
            if r['status']!='PUBLISHED': pending+=1; continue
            snap=snapshot(r,post,now)
            if snap is None: pending+=1; continue
            folder=Path(docs)/'social-analytics/snapshots/linkedin-buffer'/r['buffer_post_id']
            folder.mkdir(parents=True,exist_ok=True)
            file=folder/(now.strftime('%Y-%m-%dT%H%M%S')+'.json')
            if not file.exists(): file.write_text(json.dumps(snap,indent=2)+'\n')
            count+=1
        except Exception as exc:
            failed+=1
            print('LinkedIn readback unavailable: '+(str(exc) if isinstance(exc,(Block,AnalyticsError)) else type(exc).__name__))
    failed+=(batch_failures+deferred_count) if exact else 0
    return dict(status='PARTIAL' if failed else 'COLLECTED',records=len(rows),snapshots=count,pending=pending,failures=failed,verified=verified,deferred=deferred_count)

if __name__=='__main__':
    result=collect()
    print(json.dumps(result))
    if result['failures']: raise SystemExit(1)
