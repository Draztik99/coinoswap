"""Small, public aggregate-only feed; no social publishing or private events."""
import argparse,json,os
from pathlib import Path
from datetime import datetime,timedelta
from dashboard import load_posts,load_delivery_states,upcoming_slots,scheduled_publication,_timestamp,_has_metric_values,PLATFORM_NAMES
from model import SAST,FIELDS
from post_catalog import campaign_key,POST_NAMES

def count(v):
    return v if type(v) is int and 0<=v<=10**12 else None

def stamp(v):
    if not v:return None
    try:
        d=datetime.fromisoformat(v)
        return d.astimezone(SAST).isoformat(timespec='seconds') if d.tzinfo else None
    except (TypeError,ValueError):return None

def export(posts, states, now, previous=None, checks=None):
    previous=previous or {}; checks=checks or {}
    old={(p['platform'],p['provider_post_id']):p for p in previous.get('posts',[]) if p.get('platform') in PLATFORM_NAMES}
    rows=[]
    for p in posts:
        r=dict(platform=p['platform'],provider_post_id=p['provider_post_id'],campaign_key=campaign_key(p),
            date_sast=p['date_sast'],published_at_sast=_timestamp(p).isoformat(),mode=p.get('mode'),provider=p.get('provider'),
            metrics={k:count(p['metrics'].get(k)) for k in FIELDS},collected_at_sast=stamp(p.get('collected_at_sast')),
            **{k:count(p.get(k)) for k in ('impressions','reposts','clicks')})
        prior=old.get((r['platform'],r['provider_post_id']))
        if prior and prior.get('published_at_sast')==r['published_at_sast']:
            a,b=stamp(prior.get('collected_at_sast')),r['collected_at_sast']
            if a and (not b or datetime.fromisoformat(a)>datetime.fromisoformat(b)):
                r['metrics']={k:count(prior.get('metrics',{}).get(k)) for k in FIELDS}
                r.update({k:count(prior.get(k)) for k in ('impressions','reposts','clicks')})
                r['collected_at_sast']=a
        rows.append(r)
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
        v=[p.get(k) if k in ('impressions','reposts','clicks') else p['metrics'].get(k) for p in group]
        known=[x for x in v if x is not None]
        return dict(value=sum(known) if known else None,available=len(known),total=len(group))
    platforms={}
    for name in PLATFORM_NAMES:
        group=[p for p in rows if p['platform']==name]
        stamps=[p['collected_at_sast'] for p in group if p['collected_at_sast'] and _has_metric_values(p)]
        platforms[name]=dict(posts=len(group),metrics=[metrics(group,k) for k in fields[name]],
            last_metrics=max(stamps,key=datetime.fromisoformat) if stamps else None,measured=sum(_has_metric_values(p) for p in group))
    return dict(schema=1,generated_at=now.isoformat(timespec='seconds'),kpis=kpis,platforms=platforms,
        content=[sum(p['campaign_key']==k for p in rows) for k in list(POST_NAMES)+['other']],
        coverage=[measured,len(rows)-measured],delivery=[len(current),failed,pending],link_clicks=metrics(rows,'link_clicks'),
        checks={**previous.get('checks',{}),**checks},posts=rows)

def main():
    p=argparse.ArgumentParser();p.add_argument('--previous',type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--collect-recent',action='store_true');a=p.parse_args()
    previous=json.loads(a.previous.read_text()) if a.previous and a.previous.exists() else {}
    now=datetime.now(SAST);checks={}
    if a.collect_recent:
        from facebook_collector import collect as fb
        from telegram_collector import collect as tg
        for name,run in [('facebook',lambda:fb(token=os.getenv('COINOSWAP_FB_PAGE_ACCESS_TOKEN',''),now=now,max_age_days=1)),
                         ('telegram',lambda:tg(now=now,max_age_days=1))]:
            try:
                result=run();status='partial' if result.get('unavailable_posts') else 'ok'
            except Exception:status='error'
            checks[name]=dict(at=now.isoformat(timespec='seconds'),status=status)
    data=export(load_posts(),load_delivery_states(Path('docs')),now,previous,checks)
    a.output.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    print('Public aggregate export:',len(data['posts']),'verified posts')
if __name__=='__main__':main()
