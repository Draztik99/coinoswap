"""Small, public aggregate-only feed; no social publishing or private events."""
import argparse,json,os,math
from pathlib import Path
from datetime import datetime,timedelta,timezone
from dashboard import load_posts,load_delivery_states,upcoming_slots,elapsed_unverified_slots,scheduled_publication,_timestamp,_has_metric_values,PLATFORM_NAMES,_slot_label
from model import SAST,FIELDS
from post_catalog import campaign_key,post_name,POST_NAMES

def count(v):
    return v if type(v) is int and 0<=v<=10**12 else None

def free_collection_check(name,run,now):
    """Expose bounded diagnostic categories, never raw exceptions or credentials."""
    from facebook_collector import CollectorUnavailable
    import re
    check=dict(at=now.isoformat(timespec='seconds'),status='ok')
    try:
        result=run()
        if result.get('unavailable_posts'):
            check.update(status='partial',reason='some_posts_unavailable')
        for field in ('posts_eligible','snapshots_created','snapshots_already_present'):
            v=result.get(field)
            if type(v) is int and 0<=v<=10000:check[field]=v
    except Exception as exc:
        reason='unexpected_collector_error'
        if isinstance(exc,CollectorUnavailable):
            r=exc.reason
            if r in ('token_invalid','auth_network_or_identity','receipt_validation','all_posts_unavailable','collector_unavailable') or re.fullmatch(r'auth_http_[1-5][0-9]{2}',r):
                reason=r
        check.update(status='error',reason=reason)
    print(name+' collection status: '+check['status']+' / '+check.get('reason','none'))
    return check

def stamp(v):
    if not v:return None
    try:
        d=datetime.fromisoformat(v)
        return d.astimezone(SAST).isoformat(timespec='seconds') if d.tzinfo else None
    except (TypeError,ValueError):return None

def buffer_summaries(root, now):
    """Export only validated provider aggregates, never credentials or raw responses."""
    result={}
    for platform in ('instagram','linkedin'):
        path=Path(root)/('buffer-summary-'+platform+'.json')
        try:
            if path.is_symlink() or path.stat().st_size>8000:continue
            data=json.loads(path.read_text())
            if data['platform']!=platform:continue
            start=datetime.strptime(data['start'],'%Y-%m-%d').date()
            end=datetime.strptime(data['end'],'%Y-%m-%d').date()
            at=stamp(data['collected_at'])
            if (end-start).days!=29 or end>now.date() or not at or datetime.fromisoformat(at)>now:continue
            m=data['metrics']
            metrics={k:count(m.get(k)) for k in ('postCount','reactions','comments','impressions','reach','views')}
            if metrics['postCount'] is None:continue
            rate=m.get('engagementRate')
            if type(rate) in (int,float) and math.isfinite(rate) and 0<=rate<=10**12:
                metrics['engagementRate']=rate
            result[platform]={'platform':platform,'start':start.isoformat(),'end':end.isoformat(),'collected_at':at,
                              'metrics':{k:v for k,v in metrics.items() if v is not None}}
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
    return result

def export(posts, states, now, previous=None, checks=None, x_direct=None, x_receipts=(), x_account=None):
    previous=previous or {}; checks=checks or {}
    old={(p['platform'],p['provider_post_id']):p for p in previous.get('posts',[]) if p.get('platform') in PLATFORM_NAMES}
    rows=[]
    for p in posts:
        r=dict(platform=p['platform'],provider_post_id=p['provider_post_id'],campaign_key=campaign_key(p),
            date_sast=p['date_sast'],published_at_sast=_timestamp(p).isoformat(),mode=p.get('mode'),provider=p.get('provider'),metrics_source=p.get('metrics_source'),public_url=p.get('public_url'),post_name=post_name(p),slot_label=_slot_label(p),
            metrics={k:count(p['metrics'].get(k)) for k in FIELDS},collected_at_sast=stamp(p.get('collected_at_sast')),
            fetched_at_sast=stamp(p.get('fetched_at_sast')),metric_status=p.get('metric_status') if p.get('metric_status') in ('partial','complete','awaiting_initial_sync','metrics_unavailable') else None,
            **{k:count(p.get(k)) for k in ('impressions','reposts','clicks')})
        prior=old.get((r['platform'],r['provider_post_id']))
        if prior and prior.get('published_at_sast')==r['published_at_sast']:
            a,b=stamp(prior.get('collected_at_sast')),r['collected_at_sast']
            prior_measured=any(count(v) is not None for v in list(prior.get('metrics',{}).values())+[prior.get(k) for k in ('impressions','reposts','clicks')])
            current_measured=_has_metric_values(r)
            # A later empty provider response is not a new measurement.
            # Preserve the original measured timestamp, not the empty fetch time.
            if a and (not b or datetime.fromisoformat(a)>datetime.fromisoformat(b) or (prior_measured and not current_measured)):
                r['metrics']={k:count(prior.get('metrics',{}).get(k)) for k in FIELDS}
                r.update({k:count(prior.get(k)) for k in ('impressions','reposts','clicks')})
                r['collected_at_sast']=a
                if prior.get('metrics_source'):
                    r['metrics_source']=prior['metrics_source']
                    r['metric_status']=prior.get('metric_status')
                    r['fetched_at_sast']=stamp(prior.get('fetched_at_sast'))
                    r['quotes']=count(prior.get('quotes'))
        # Preserve independently verified fields across partial responses.
        # Track the observation time of each field so a new views count does
        # not falsely make an old reaction count fresh.
        current_at=stamp(r.get('collected_at_sast'))
        observed={}
        for k in (*FIELDS,'impressions','reposts','clicks'):
            v=r['metrics'].get(k) if k in FIELDS else r.get(k)
            if count(v) is not None and current_at:observed[k]=current_at
        if prior and prior.get('published_at_sast')==r['published_at_sast'] and r['platform']!='x':
            prior_at=stamp(prior.get('collected_at_sast'))
            for k in (*FIELDS,'impressions','reposts','clicks'):
                v=prior.get('metrics',{}).get(k) if k in FIELDS else prior.get(k)
                old_at=stamp(prior.get('metric_observed_at',{}).get(k)) or prior_at
                new=r['metrics'].get(k) if k in FIELDS else r.get(k)
                if count(v) is not None and old_at and (count(new) is None or not observed.get(k) or datetime.fromisoformat(old_at)>datetime.fromisoformat(observed[k])):
                    if k in FIELDS:r['metrics'][k]=v
                    else:r[k]=v
                    observed[k]=old_at
                elif count(new) is not None and current_at==prior_at and old_at:
                    observed[k]=old_at
        r['metric_observed_at']=observed
        rows.append(r)
    if x_direct:
        from x_public_metrics import apply
        apply(rows,x_direct,x_receipts)
        for row in rows:
            if row['platform']=='x' and row.get('metrics_source')=='X API v2 public metrics':
                row['metric_observed_at']={k:stamp(v) for k,v in row.get('metric_observed_at',{}).items() if k in (*FIELDS,'impressions','reposts','clicks','quotes') and stamp(v)}
    from x_public_metrics import post_id
    native={r['provider_post_id']:post_id(r) for r in x_receipts}
    for row in rows:
        if row['platform']=='x' and row['provider_post_id'] in native:
            row['native_post_id']=native[row['provider_post_id']]
    for row in rows:
        row['status']='PUBLISHED'
        if _has_metric_values(row):
            row['metric_status']='partial' if any(v is None for v in row['metrics'].values()) else 'complete'
        elif not row.get('metric_status'):
            row['metric_status']='awaiting_initial_sync'
        # Public provenance is limited to known, fixed source labels. Never
        # export arbitrary provider strings or credential-bearing values.
        source=row.get('metrics_source')
        if row.get('provider')=='Historical archive':
            row['metrics_source']='Archived verified observation'
        elif row.get('platform')=='facebook':
            row['metrics_source']='Meta Graph API verified photo readback' if source in ('Meta Graph API v27.0 verified photo readback','Meta Graph API verified photo readback') else 'Meta Graph API verified post' if row.get('collected_at_sast') else None
        elif row.get('platform')=='telegram':
            row['metrics_source']='Telegram public post counters' if row.get('collected_at_sast') else None
        elif source=='X API v2 public metrics':
            row['metrics_source']=source
            row['fetched_at_sast']=row['collected_at_sast']
        else:
            row['metrics_source']='Buffer read-only post metrics' if row.get('collected_at_sast') else None
    today=now.date(); week=today-timedelta(days=today.weekday()); month=today.replace(day=1)
    past=[p for p in rows if _timestamp(p)<=now]; scheduled=[p for p in past if scheduled_publication(p)]
    current=[p for p in past if _timestamp(p).date()==today]
    failed=sum(r.get('status')=='FAILED' and r.get('date_sast')==today.isoformat() for r in states)
    pending=sum(r.get('status')=='ACCEPTED' and r.get('date_sast')==today.isoformat() for r in states)
    upcoming=upcoming_slots(now,past); measured=sum(_has_metric_values(p) for p in rows)
    kpis=[sum(len(c) for _,_,c in upcoming),sum(_timestamp(p).date()==today for p in scheduled),
          sum(_timestamp(p).date()>=week for p in scheduled),sum(_timestamp(p).date()>=month for p in scheduled),
          len(current),len(current),failed,f'{measured} / {len(rows)}']
    fields={'facebook':['unique_viewers','views','interactions'],'instagram':['reach','views','likes'],
            'telegram':['reach','views','interactions'],'linkedin':['reach','impressions','reactions'],'x':['impressions','likes','reposts']}
    def metrics(group,k):
        v=[None if k=='unique_viewers' and p['platform']=='facebook' and p['metrics'].get(k)==0 and (p['metrics'].get('views') or 0)>0 else p.get(k) if k in ('impressions','reposts','clicks') else p['metrics'].get(k) for p in group]
        known=[x for x in v if x is not None]
        return dict(value=sum(known) if known else None,available=len(known),total=len(group))
    platforms={}
    for name in PLATFORM_NAMES:
        group=[p for p in rows if p['platform']==name]
        stamps=[p['collected_at_sast'] for p in group if p['collected_at_sast'] and _has_metric_values(p)]
        # Per-post primary metric freshness, independent of collector success.
        primary={'facebook':'views','telegram':'views','instagram':'views','linkedin':'impressions','x':'impressions'}[name]
        threshold=timedelta(hours=48 if name in ('instagram','linkedin','x') else 30)
        active=[p for p in group if timedelta(hours=24)<=now-_timestamp(p)<=timedelta(days=30)]
        missing_primary=stale_primary=0
        for p in active:
            v=p.get(primary) if primary=='impressions' else p['metrics'].get(primary)
            at=stamp(p.get('metric_observed_at',{}).get(primary))
            if count(v) is None:missing_primary+=1
            elif not at or now-datetime.fromisoformat(at)>threshold or (name=='x' and datetime.fromisoformat(at)-_timestamp(p)<timedelta(hours=18)):stale_primary+=1
        platforms[name]=dict(posts=len(group),metrics=[metrics(group,k) for k in fields[name]],
            freshness=dict(primary=primary,active=len(active),missing=missing_primary,stale=stale_primary,threshold_hours=int(threshold.total_seconds()/3600)),
            last_metrics=max(stamps,key=datetime.fromisoformat) if stamps else None,measured=sum(_has_metric_values(p) for p in group))
    return dict(schema=1,generated_at=now.isoformat(timespec='seconds'),kpis=kpis,platforms=platforms,
        content=[sum(p['campaign_key']==k for p in rows) for k in list(POST_NAMES)+['other']],
        coverage=[measured,len(rows)-measured],delivery=[len(current),failed,pending],elapsed_unverified=elapsed_unverified_slots(now,past),link_clicks=metrics(rows,'link_clicks'),
        checks={**previous.get('checks',{}),**checks},posts=rows,x_direct=x_direct if x_direct is not None else previous.get('x_direct',{}),x_account=x_account if x_account is not None else previous.get('x_account',{}))

def historical_x_sampling_allowed(environ):
    # Missing/mistyped settings must never silently allocate historical paid reads.
    return environ.get('COINOSWAP_X_PRIVATE_PILOT_MODE') == 'false'

X_DAILY_LIMIT=6

def x_daily_limit(now):
    from x_public_metrics import daily_ceiling
    return daily_ceiling(now)

def exhausted_x_budget(state,now):
    """Local budget evaluation only; never represents a provider request."""
    ids=state.get('attempted_ids')
    return (state.get('utc_day')==now.astimezone(timezone.utc).date().isoformat()
            and isinstance(ids,list) and len(set(i for i in ids if isinstance(i,str) and i.isdigit()))>=x_daily_limit(now)
            and not state.get('blocked') and state.get('status') in ('ok','partial','budget_limited','already_sampled'))

# One bounded free-provider refresh after a measurement-contract upgrade.
# Stored in the serialized heartbeat feed; no paid X reads or publishing.
FACEBOOK_MEASUREMENT_REVISION = "2026-12-08-verified-zero-clicks-v1"

def facebook_upgrade_due(previous, allow_free_reads):
    return bool(allow_free_reads and previous.get('facebook_measurement_revision')!=FACEBOOK_MEASUREMENT_REVISION)

def main():
    p=argparse.ArgumentParser();p.add_argument('--previous',type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--collect-recent',action='store_true');p.add_argument('--collect-free-recent',action='store_true');a=p.parse_args()
    previous=json.loads(a.previous.read_text()) if a.previous and a.previous.exists() else {}
    now=datetime.now(SAST);checks={}
    try:
        buffer_health=json.loads(Path('docs/social-analytics/buffer-collection-health.json').read_text())
        for name in ('instagram','linkedin'):
            item=buffer_health.get(name,{})
            at=stamp(item.get('at'))
            if at and datetime.fromisoformat(at)<=now and item.get('status') in ('ok','partial','error'):
                checks[name]={'at':at,'status':item['status']}
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    last_attempt=stamp(previous.get('recent_attempt_at'))
    # Shared cadence gate covers both cron and independent workflow-run wakeups.
    recent=a.collect_recent and (not last_attempt or now-datetime.fromisoformat(last_attempt)>=timedelta(minutes=28))
    last_free=stamp(previous.get('free_attempt_at')) or last_attempt
    free_recent=(recent or a.collect_free_recent) and (not last_free or now-datetime.fromisoformat(last_free)>=timedelta(minutes=28))
    fb_upgrade=facebook_upgrade_due(previous,a.collect_free_recent or a.collect_recent)
    if free_recent or fb_upgrade:
        from facebook_collector import collect as fb
        from telegram_collector import collect as tg
        collectors=[('facebook',lambda:fb(token=os.getenv('COINOSWAP_FB_PAGE_ACCESS_TOKEN',''),now=now,max_age_days=1))]
        if free_recent:collectors.append(('telegram',lambda:tg(now=now,max_age_days=1)))
        for name,run in collectors:
            checks[name]=free_collection_check(name,run,now)
    x_state=previous.get('x_direct',{})
    x_receipts=[]
    from x_public_metrics import collect as x_collect
    from x_buffer import verified_receipts
    try:
        x_receipts=verified_receipts(Path('docs'))
        if recent:
            x_state=x_collect(previous,now,os.getenv('COINOSWAP_X_BEARER_TOKEN',''),enabled=os.getenv('COINOSWAP_X_DIRECT_METRICS_ENABLED')=='true',daily_limit=x_daily_limit(now),allow_history=historical_x_sampling_allowed(os.environ))
            checks['x']=dict(at=now.isoformat(timespec='seconds'),status=x_state['status'])
    except Exception:
        checks['x']=dict(at=now.isoformat(timespec='seconds'),status='error')
    account=previous.get('x_account',{})
    if recent:
        from x_account_metrics import collect as account_collect
        try:
            account=account_collect(previous,now,os.getenv('COINOSWAP_X_BEARER_TOKEN',''),enabled=os.getenv('COINOSWAP_X_DIRECT_METRICS_ENABLED')=='true',blocked=x_state.get('blocked',False),history_enabled=False)
        except Exception:
            account={**account,'status':'error'}
    x_state={**x_state,'daily_limit':x_daily_limit(now),'historical_sampling_enabled':historical_x_sampling_allowed(os.environ)}
    if (exhausted_x_budget(x_state,now) and
            os.getenv('COINOSWAP_X_DIRECT_METRICS_ENABLED')=='true' and
            os.getenv('COINOSWAP_X_BEARER_TOKEN') and
            (checks.get('x') or previous.get('checks',{}).get('x',{})).get('status') in ('ok','partial','budget_limited','already_sampled')):
        # Preserve the actual collector check timestamp and report a separate
        # local budget evaluation; no API read is implied by a fresh export.
        x_state['budget_evaluated_at']=now.isoformat(timespec='seconds')
    else:
        x_state.pop('budget_evaluated_at',None)
    data=export(load_posts(),load_delivery_states(Path('docs')),now,previous,checks,x_state,x_receipts,account)
    # Record the attempt even on provider failure; normal cadence handles
    # recovery, avoiding an unbounded immediate retry loop.
    data['facebook_measurement_revision']=FACEBOOK_MEASUREMENT_REVISION if fb_upgrade else previous.get('facebook_measurement_revision')
    data['recent_attempt_at']=now.isoformat(timespec='seconds') if recent else last_attempt
    data['free_attempt_at']=now.isoformat(timespec='seconds') if free_recent else last_free
    from audience import collect as audience_collect
    data['audience']=audience_collect(previous,now,os.getenv('COINOSWAP_FB_PAGE_ACCESS_TOKEN',''),
        allow_reads=free_recent,x_account=account,telegram_account=previous.get('telegram_account',{}),instagram_token=os.getenv('COINOSWAP_IG_INSIGHTS_TOKEN',''),linkedin_token=os.getenv('COINOSWAP_LINKEDIN_INSIGHTS_TOKEN',''))
    # Backward compatibility for dashboards deployed before audience cards.
    tg=data['audience']['telegram'];latest=tg['latest'] or {}
    data['telegram_account']={'subscribers':latest.get('count'),'at':latest.get('at'),
        'status':tg['status'],'source':'Telegram public channel preview'}
    data['buffer_summaries']=buffer_summaries(Path('docs/social-analytics'),now)
    # Export numeric quota observations only, never raw provider headers or keys.
    try:
        usage=json.loads(Path('docs/social-analytics/buffer-api-usage.json').read_text())
        windows={}
        for key in ('900','86400','2592000'):
            w=usage.get('windows',{}).get(key,{})
            q,r,t=(w.get(k) for k in ('quota','remaining','reset_seconds'))
            if all(type(v) is int for v in (q,r,t)) and 0<=r<=q<=1000000 and 0<=t<=int(key):
                windows[key]={'quota':q,'remaining':r,'reset_seconds':t}
        status=usage.get('status')
        data['buffer_usage']={'observed_at':stamp(usage.get('observed_at')),'attempted_at':stamp(usage.get('attempted_at')),'windows':windows,'requests':usage['requests'] if type(usage.get('requests')) is int and 0<=usage['requests']<=6 else None,'run_limit':6,'four_hour_enabled':usage.get('exact_batch_validated') is True,'status':status if status in ('attempted','ok','partial','publishing_reserve','quota_headers_unavailable','rate_limited') else 'unknown'}
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        data['buffer_usage']=previous.get('buffer_usage',{})
    a.output.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    print('Public aggregate export:',len(data['posts']),'verified posts')
if __name__=='__main__':main()
