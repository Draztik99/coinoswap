"""Static black-and-gold CoinoSwap social analytics dashboard from verified data.

No network calls, post creation, or user-data inference. Missing metrics stay N/A.
All HTML is escaped, no client-side API credentials or third-party scripts.
"""
from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
from datetime import datetime, timedelta
from collections import Counter
from urllib.parse import quote
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"daily-rates"))
from model import FIELDS, PAGE_ID, SAST, safe_url, AnalyticsError
from posting_slots import slot_for_date, holiday
from telegram_collector import load_telegram_receipts
from instagram_buffer import verified_receipts as instagram_buffer_receipts, load_records as instagram_records
from linkedin_buffer import verified_receipts as linkedin_buffer_receipts, load_records as linkedin_records
from x_buffer import verified_receipts as x_buffer_receipts, load_records as x_records
from post_catalog import POST_NAMES, campaign_key, post_name, receipt_sources, load_receipts, ReceiptError
from linkedin_native_clicks import observations as linkedin_click_observations

FACEBOOK_RECEIPTS=Path("docs/daily-rates/facebook-publications")
SNAPSHOTS=Path("docs/social-analytics/snapshots")
OUTPUT=Path("docs/social-analytics/index.html")
LOGO_SOURCE = Path(__file__).resolve().parents[2] / "docs/why-swap/brand/logos/2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png"

def audience_field(post):
    return "unique_viewers" if post["platform"] == "facebook" else "reach"

def audience_label(platform):
    return "Unique viewers" if platform == "facebook" else "Reach"

def audience_discrepancy(post):
    return (post["platform"] == "facebook"
            and post["metrics"].get("unique_viewers") == 0
            and (post["metrics"].get("views") or 0) > 0)

def copy_logo(output_directory):
    destination = Path(output_directory) / "assets/coinoswap-logo.png"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(LOGO_SOURCE, destination)


def _esc(value):
    return html.escape(str(value),quote=True)

# Presentation policy: one primary exposure metric per platform. Raw counts
# remain independent in the feed, detailed table and CSV.
EXPOSURE_FIELDS={"facebook":"views","instagram":"views","telegram":"views","linkedin":"impressions","x":"impressions"}

def exposure_value(post):
    field=EXPOSURE_FIELDS[post["platform"]]
    value=post.get(field) if field=="impressions" else post["metrics"].get(field)
    return value if type(value) is int and value>=0 else None

def exposure_label(post,now):
    value=exposure_value(post)
    if value is not None:
        unit=EXPOSURE_FIELDS[post["platform"]]
        return f"{value:,} "+(unit[:-1] if value==1 else unit)
    grace=timedelta(hours=48 if post["platform"]=="linkedin" else 24)
    return "Pending" if now-_timestamp(post)<grace else "Unavailable"

def _metric(value):
    if value is None:
        return "N/A"
    if isinstance(value,bool) or not isinstance(value,int) or value<0:
        raise AnalyticsError("invalid dashboard metric")
    return f"{value:,}"

def _has_metric_values(post):
    values=list(post.get("metrics",{}).values())+[post.get("impressions"),post.get("reposts"),post.get("clicks")]
    return any(value is not None for value in values)


def _buffer_pending_state(post, now):
    if post.get("provider") != "Buffer" or _has_metric_values(post):
        return None
    grace = timedelta(hours=48 if post["platform"] == "linkedin" else 24)
    return "awaiting_initial_sync" if now - _timestamp(post) < grace else "metrics_unavailable"


def _read_json(path: Path):
    if path.stat().st_size>256_000:
        raise AnalyticsError("analytics source exceeds safe size")
    return json.loads(path.read_text(encoding="utf-8"))

def _timestamp(record):
    try:
        t=datetime.fromisoformat(record["published_at_sast"])
        if t.tzinfo is None or t.utcoffset() is None:
            raise ValueError("naive")
        return t.astimezone(SAST)
    except (KeyError,TypeError,ValueError) as exc:
        raise AnalyticsError("invalid post publication time") from exc

def select_latest_snapshots(root: Path) -> dict:
    result={}
    if not root.is_dir():
        return result
    for path in sorted(root.glob("**/*.json")):
        obj=_read_json(path)
        records=obj.get("records") if isinstance(obj,dict) and "records" in obj else [obj]
        if not isinstance(records,list):
            raise AnalyticsError("invalid analytics batch")
        for record in records:
            if not isinstance(record,dict) or record.get("platform") not in {"facebook","instagram","telegram","linkedin","x"}:
                raise AnalyticsError("invalid analytics post")
            pid=record.get("provider_post_id")
            if not isinstance(pid,str) or not pid:
                raise AnalyticsError("missing verified post ID")
            key=(record["platform"],pid)
            observed=record.get("collected_at_sast")
            if not isinstance(observed,str):
                raise AnalyticsError("missing snapshot collection timestamp")
            try:
                dt=datetime.fromisoformat(observed)
                if dt.tzinfo is None or dt.utcoffset() is None:
                    raise ValueError()
            except ValueError as exc:
                raise AnalyticsError("invalid analytics collection time") from exc
            fetched=record.get("fetched_at_sast") or observed
            try:
                fetched_dt=datetime.fromisoformat(fetched)
                if fetched_dt.tzinfo is None or fetched_dt.utcoffset() is None:
                    raise ValueError()
            except (TypeError,ValueError) as exc:
                raise AnalyticsError("invalid analytics fetch time") from exc
            order=(dt,fetched_dt)
            previous=result.get(key)
            if previous is None:
                result[key]=record
            else:
                prev_collected=datetime.fromisoformat(previous["collected_at_sast"])
                prev_fetched=datetime.fromisoformat(previous.get("fetched_at_sast") or previous["collected_at_sast"])
                # Keep measured snapshots ahead of empty observations. Empty
                # provider responses cannot erase verified historical data.
                previous_measured=_has_metric_values(previous)
                current_measured=_has_metric_values(record)
                if (current_measured and not previous_measured) or (
                        current_measured==previous_measured and order>(prev_collected,prev_fetched)):
                    result[key]=record
    return result

def load_posts(*, facebook_receipts: Path=FACEBOOK_RECEIPTS,
               snapshots: Path=SNAPSHOTS) -> list[dict]:
    latest=select_latest_snapshots(snapshots)
    results=[]
    try:
        receipts = load_receipts(receipt_sources(facebook_receipts))
    except ReceiptError as exc:
        raise AnalyticsError(str(exc)) from exc
    for r in receipts:
        pid = r['provider_post_id']
        link = safe_url(r.get('public_url'), {'facebook.com', 'www.facebook.com', 'm.facebook.com'})
        post = latest.get(('facebook', pid))
        if post is not None and (post.get('date_sast') != r['date_sast'] or post.get('public_url') != link):
            raise AnalyticsError('Facebook metrics mismatch verified receipt')
        results.append({
            'platform': 'facebook', 'provider_post_id': pid, 'provider': 'Meta Graph API',
            'campaign_key': r['campaign_key'], 'post_name': post_name(r),
            'mode': r.get('mode'), 'date_sast': r['date_sast'],
            'published_at_sast': r['published_at_sast'], 'public_url': link,
            'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
            'collected_at_sast': post['collected_at_sast'] if post else None,
            'status': 'Measured' if post and _has_metric_values(post) else 'Metrics pending',
            'metrics_source': post.get('source') if post else None,
            'metric_status': post.get('metric_status') if post else 'awaiting_initial_sync',
            'fetched_at_sast': post.get('fetched_at_sast',post.get('collected_at_sast')) if post else None,
        })
    docs = Path(facebook_receipts).parent.parent
    if Path(facebook_receipts).parent.name == 'daily-rates' and docs.name == 'docs':
        for r in load_telegram_receipts(docs):
            post = latest.get(('telegram', r['provider_post_id']))
            if post is not None and any(post.get(name) != r[name] for name in ('date_sast', 'public_url', 'published_at_sast')):
                raise AnalyticsError('Telegram metrics mismatch verified receipt')
            results.append({
                'platform': 'telegram', 'provider_post_id': r['provider_post_id'], 'provider': 'Telegram public counters',
                'campaign_key': r['campaign_key'], 'post_name': post_name(r),
                'mode': r.get('mode'), 'date_sast': r['date_sast'],
                'published_at_sast': r['published_at_sast'], 'public_url': r['public_url'],
                'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
                'collected_at_sast': post['collected_at_sast'] if post else None,
                'status': 'Measured' if post and _has_metric_values(post) else 'Metrics pending',
            'metrics_source': post.get('source') if post else None,
            'metric_status': post.get('metric_status') if post else 'awaiting_initial_sync',
            'fetched_at_sast': post.get('fetched_at_sast',post.get('collected_at_sast')) if post else None,
            })
    buffer_ids = set()
    if Path(facebook_receipts).parent.name == 'daily-rates' and docs.name == 'docs':
        for r in instagram_buffer_receipts(docs):
            pid = r['provider_post_id']
            post = latest.get(('instagram', pid))
            if post is not None and any(post.get(name) != r[name] for name in ('date_sast', 'public_url', 'published_at_sast')):
                raise AnalyticsError('Buffer Instagram metrics mismatch verified receipt')
            buffer_ids.add(pid)
            results.append({
                'platform': 'instagram', 'provider_post_id': pid, 'provider': 'Buffer',
                'campaign_key': r['campaign_key'], 'post_name': post_name(r), 'mode': r.get('mode'),
                'date_sast': r['date_sast'], 'published_at_sast': r['published_at_sast'], 'public_url': r['public_url'],
                'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
                'collected_at_sast': post['collected_at_sast'] if post else None,
                'fetched_at_sast': post.get('fetched_at_sast') if post else None,
                'metrics_source': post.get('source') if post else None,
                'metric_status': post.get('metric_status') if post else 'awaiting_initial_sync',
                'status': 'Measured' if post and _has_metric_values(post) else 'Metrics pending',
            })
    linkedin_ids = set()
    if Path(facebook_receipts).parent.name == 'daily-rates' and docs.name == 'docs':
        for r in linkedin_buffer_receipts(docs):
            pid = r['provider_post_id']
            post = latest.get(('linkedin', pid))
            if post is not None and any(post.get(name) != r[name] for name in ('date_sast', 'public_url', 'published_at_sast')):
                raise AnalyticsError('Buffer LinkedIn metrics mismatch verified receipt')
            linkedin_ids.add(pid)
            results.append({
                'platform': 'linkedin', 'provider_post_id': pid, 'provider': 'Buffer',
                'campaign_key': r['campaign_key'], 'post_name': post_name(r), 'mode': r.get('mode'),
                'date_sast': r['date_sast'], 'published_at_sast': r['published_at_sast'], 'public_url': r['public_url'],
                'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
                'impressions': post.get('impressions') if post else None,
                'reposts': post.get('reposts') if post else None,
                'clicks': post.get('clicks') if post else None,
                'collected_at_sast': post['collected_at_sast'] if post else None,
                'fetched_at_sast': post.get('fetched_at_sast') if post else None,
                'metrics_source': post.get('source') if post else None,
                'metric_status': post.get('metric_status') if post else 'awaiting_initial_sync',
                'status': 'Measured' if post and _has_metric_values(post) else 'Metrics pending',
            })
    x_ids = set()
    if Path(facebook_receipts).parent.name == 'daily-rates' and docs.name == 'docs':
        for r in x_buffer_receipts(docs):
            pid = r['provider_post_id']
            post = latest.get(('x', pid))
            if post is not None and any(post.get(name) != r[name] for name in ('date_sast', 'public_url', 'published_at_sast')):
                raise AnalyticsError('Buffer X metrics mismatch verified receipt')
            x_ids.add(pid)
            results.append({
                'platform': 'x', 'provider_post_id': pid, 'provider': 'Buffer',
                'campaign_key': r['campaign_key'], 'post_name': post_name(r), 'mode': r.get('mode'),
                'date_sast': r['date_sast'], 'published_at_sast': r['published_at_sast'], 'public_url': r['public_url'],
                'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
                'impressions': post.get('impressions') if post else None,
                'reposts': post.get('reposts') if post else None,
                'clicks': post.get('clicks') if post else None,
                'collected_at_sast': post['collected_at_sast'] if post else None,
                'fetched_at_sast': post.get('fetched_at_sast') if post else None,
                'metrics_source': post.get('source') if post else None,
                'metric_status': post.get('metric_status') if post else 'awaiting_initial_sync',
                'status': 'Measured' if post and _has_metric_values({'metrics':post['metrics'],'impressions':post.get('impressions'),'reposts':post.get('reposts'),'clicks':post.get('clicks')}) else 'Metrics pending',
            })
    for (platform,_),post in latest.items():
        if platform=="x" and post["provider_post_id"] not in x_ids:
            raise AnalyticsError("X snapshot lacks verified delivery receipt")
        if platform=="linkedin" and post["provider_post_id"] not in linkedin_ids:
            raise AnalyticsError("LinkedIn snapshot lacks verified delivery receipt")
        if platform!="instagram":
            continue
        if str(post['provider_post_id']).startswith('buffer:'):
            if post['provider_post_id'] not in buffer_ids:
                raise AnalyticsError('Buffer Instagram snapshot lacks verified delivery receipt')
            continue
        if any(p['platform'] == 'instagram' and p['public_url'].rstrip('/') == post.get('public_url', '').rstrip('/') for p in results):
            continue
        safe_url(post.get("public_url"),{"instagram.com","www.instagram.com"})
        results.append({
            "platform":"instagram", "provider_post_id":post["provider_post_id"],
            "campaign_key":campaign_key(post), "post_name":post_name(post),
            "date_sast":post["date_sast"],
            "published_at_sast":post["published_at_sast"],
            "public_url":post["public_url"],"metrics":{name:post["metrics"].get(name) for name in FIELDS},
            "collected_at_sast":post["collected_at_sast"],"status":"Measured",
            "provider":"Historical archive","metrics_source":post.get("source","Archived verified observation"),
        })
    return sorted(results,key=_timestamp,reverse=True)

def _selected_slot(day):
    try:
        d=datetime.strptime(day,"%Y-%m-%d").date()
        h,m=slot_for_date(d)
        return f"{h:02d}:{m:02d}"
    except (ValueError,TypeError):
        return "N/A"

def _slot_label(post):
    key = campaign_key(post)
    if key == 'why_swap':
        selected = '10:30'
    elif key == 'weekly_gainers':
        selected = '15:00'
    elif key == 'daily_rates':
        selected = _selected_slot(post['date_sast'])
    else:
        return 'N/A'
    if post.get('platform') == 'telegram' or post.get('provider') == 'Buffer':
        mode = str(post.get('mode', ''))
        if mode.startswith('MANUAL'):
            return 'Manual / test'
        if mode.startswith('INDEPENDENT'):
            actual = _timestamp(post)
            h, m = map(int, selected.split(':'))
            target = actual.replace(hour=h, minute=m, second=0, microsecond=0)
            if not timedelta(0) <= actual - target <= timedelta(hours=2):
                return 'Manual / off-slot'
            return selected + ' · independent'
        return selected + ' · after Facebook'
    actual = _timestamp(post).strftime('%H:%M')
    if post.get('mode') == 'MANUAL':
        return 'Manual / off-slot'
    return selected if selected == actual else 'Manual / off-slot'

def _latest_sync(posts: list[dict], *, platform: str, now: datetime) -> str:
    stamps=[]
    for item in posts:
        if item.get("platform") != platform or not _has_metric_values(item):
            continue
        raw=item.get("collected_at_sast")
        if raw is None:
            continue
        try:
            stamp_value=datetime.fromisoformat(raw)
            if stamp_value.tzinfo is None or stamp_value.utcoffset() is None:
                raise ValueError()
            stamps.append(stamp_value.astimezone(SAST))
        except (TypeError,ValueError,AttributeError) as exc:
            raise AnalyticsError("invalid metrics freshness timestamp") from exc
    if not stamps:
        return "No metrics collected"
    latest=max(stamps)
    seconds=(now-latest).total_seconds()
    if seconds < -60:
        raise AnalyticsError("future metrics timestamp")
    status="STALE" if seconds > 36*3600 else "Current"
    return f"{latest:%Y-%m-%d %H:%M} SAST · {status}"


def _card(label,number,note):
    return (f'<div class="card"><div class="card-label">{_esc(label)}</div>'
            f'<div class="card-value">{_esc(number)}</div><div class="note">{_esc(note)}</div></div>')

PLATFORM_NAMES={"facebook":"Facebook","instagram":"Instagram","telegram":"Telegram","linkedin":"LinkedIn","x":"X"}
PLATFORM_COLORS={"facebook":"#367cf5","instagram":"#e9498d","telegram":"#22b5dd","linkedin":"#7aa6e8","x":"#979ba2"}
PLATFORM_MARKS={"facebook":"f","instagram":"◎","telegram":"➤","linkedin":"in","x":"𝕏"}

def load_delivery_states(docs):
    """Terminal provider records only; absence is not proof of success."""
    return [r for reader in (instagram_records,linkedin_records,x_records)
            for _,r in reader(Path(docs))]

def scheduled_publication(post):
    """Classify from positive evidence, never from missing mode."""
    mode=str(post.get("mode") or "").upper()
    if mode in ("SCHEDULED","RANDOMIZED"):
        return True
    if mode.startswith("MANUAL"):
        return False
    if mode.startswith("INDEPENDENT"):
        return "independent" in _slot_label(post)
    # Legacy mirrored posts have no trustworthy schedule attribution.
    return False

def upcoming_slots(now,posts):
    """Seven-day recurrence projection, not a remote queue or send guarantee."""
    existing={(p["platform"],campaign_key(p),p["date_sast"]) for p in posts}
    result=[]
    for offset in range(8):
        day=now.date()+timedelta(days=offset)
        if holiday(day): continue
        h,m=slot_for_date(day)
        events=[("daily_rates",h,m)]
        if day.weekday()<5: events.append(("why_swap",10,30))
        if day.weekday()==4: events.append(("weekly_gainers",15,0))
        for key,hour,minute in events:
            target=datetime(day.year,day.month,day.day,hour,minute,tzinfo=SAST)
            if not now<target<=now+timedelta(days=7): continue
            channels=[name for name in PLATFORM_NAMES if (name,key,day.isoformat()) not in existing]
            if channels: result.append((target,key,channels))
    return sorted(result)

def elapsed_unverified_slots(now,posts):
    """Elapsed recurring opportunities, not proven failed attempts.
    No provider requests; pauses and exhausted queues may explain absence.
    Telegram daily has a later recovery deadline than other routes.
    """
    now=now.astimezone(SAST)
    midnight=now.replace(hour=0,minute=0,second=0,microsecond=0)
    rows=[]
    for target,key,channels in upcoming_slots(midnight,posts):
        if target.date()!=now.date(): continue
        for channel in channels:
            deadline=target+timedelta(hours=2)
            if key=="daily_rates" and channel=="telegram":
                deadline=max(deadline,now.replace(hour=17,minute=30,second=0,microsecond=0))
            if now>deadline: rows.append(dict(platform=channel,campaign=key,target_sast=target.isoformat()))
    return rows

def donut(title,items,center_label):
    """CSS donut and text legend from count data, without scripts."""
    total=sum(n for _,n,_ in items)
    start=0
    stops=[]
    legend=[]
    for label,n,color in items:
        end=start+(100*n/total if total else 0)
        if n: stops.append(f"{color} {start:.6f}% {end:.6f}%")
        pct=f"{100*n/total:.1f}%" if total else "0%"
        legend.append('<li><span class="legend-name"><i style="background:'+color+'"></i>'+_esc(label)+'</span><strong>'+_esc(n)+' <small>'+pct+'</small></strong></li>')
        start=end
    bg="conic-gradient("+",".join(stops)+")" if stops else "#303239"
    return ('<article class="chart-card"><h3>'+_esc(title)+'</h3><div class="donut-layout">'
            '<div class="donut" role="img" aria-label="'+_esc(title+': '+', '.join(f'{label} {n}' for label,n,_ in items))+'" style="background:'+bg+'">'
            '<div><b>'+_esc(total)+'</b><span>'+_esc(center_label)+'</span></div></div>'
            '<ul class="legend">'+''.join(legend)+'</ul></div></article>')

def operations(posts,now,delivery_states):
    today=now.date()
    week=today-timedelta(days=today.weekday())
    month=today.replace(day=1)
    past=[p for p in posts if _timestamp(p)<=now]
    current=[p for p in past if _timestamp(p).date()==today]
    scheduled=[p for p in past if scheduled_publication(p)]
    upcoming=upcoming_slots(now,past)
    failed=None if delivery_states is None else sum(r.get("status")=="FAILED" and r.get("date_sast")==today.isoformat() for r in delivery_states)
    pending=None if delivery_states is None else sum(r.get("status")=="ACCEPTED" and r.get("date_sast")==today.isoformat() for r in delivery_states)
    count=sum(len(channels) for _,_,channels in upcoming)
    kpis=[
        ("Upcoming scheduled posts",count,"Planned opportunities · next 7 days","▦"),
        ("Scheduled published today",sum(_timestamp(p).date()==today for p in scheduled),"Confirmed scheduled deliveries","◷"),
        ("Scheduled published this week",sum(_timestamp(p).date()>=week for p in scheduled),"Monday to today · SAST","▤"),
        ("Scheduled published this month",sum(_timestamp(p).date()>=month for p in scheduled),"Calendar month · SAST","▦"),
        ("Published today",len(current),f"{sum(_timestamp(p).date()==today for p in scheduled)} scheduled · {len(current)-sum(_timestamp(p).date()==today for p in scheduled)} other verified","➤"),
        ("Successful today",len(current),"Confirmed publication receipts","✓"),
        ("Recorded failed today",_metric(failed),"Buffer terminal failures only","×"),
        ("Posts with metric values",f"{sum(_has_metric_values(p) for p in posts)} / {len(posts)}","At least one usable metric","◉"),
    ]
    cards=''.join('<div class="card kpi" data-kpi="'+str(i)+'"><span class="kpi-icon">'+icon+'</span><div class="card-label">'+_esc(label)+'</div><div class="card-value">'+_esc(value)+'</div><div class="note">'+_esc(note)+'</div></div>' for i,(label,value,note,icon) in enumerate(kpis) if i not in (1,5,6))
    rows=''.join('<li><time>'+_esc(t.strftime("%a %d %b · %H:%M"))+'</time><div><strong>'+_esc(POST_NAMES[key])+'</strong><small>'+_esc(" · ".join(PLATFORM_NAMES[c] for c in channels))+'</small></div><b>'+str(len(channels))+'</b></li>' for t,key,channels in upcoming[:6])
    schedule=('<ul class="schedule-list">'+rows+'</ul>' if rows else '<p class="empty">No upcoming opportunities in this window.</p>')
    # Success and failures are not a complete attempt denominator across platforms.
    health='<div class="delivery-stats"><div><span>Recorded failures</span><b class="bad">'+_esc(_metric(failed))+'</b></div><div><span>Accepted / pending</span><b>'+_esc(_metric(pending))+'</b></div></div><p class="note">Failure and pending counts cover stored Buffer receipts only; Facebook and Telegram failure telemetry is not complete. No overall success rate is inferred.</p>'
    missing=elapsed_unverified_slots(now,past)
    health+='<p class="note" id="elapsed-unverified">'+_esc(str(len(missing))+" elapsed planned deliveries without a verified receipt today (may include pauses or exhausted queues).")+'</p>'
    return cards,schedule,health

def sunrise_background():
    # Self-contained, decorative vector artwork; no external requests or scripts.
    svg="""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 560"><defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#302c32"/><stop offset=".55" stop-color="#ad6638"/><stop offset="1" stop-color="#e9b36e"/></linearGradient><radialGradient id="sun"><stop stop-color="#fff1b7"/><stop offset=".14" stop-color="#ffd085" stop-opacity=".9"/><stop offset=".65" stop-color="#d88a43" stop-opacity=".16"/><stop offset="1" stop-color="#d88a43" stop-opacity="0"/></radialGradient><linearGradient id="fog" x2="0" y2="1"><stop stop-color="#e9b47c" stop-opacity=".5"/><stop offset="1" stop-color="#c9a88a" stop-opacity="0"/></linearGradient></defs><path fill="url(#sky)" d="M0 0H1600V560H0Z"/><ellipse cx="1125" cy="110" rx="390" ry="250" fill="url(#sun)"/><path fill="#5b4644" d="M0 195 110 154 240 180 375 123 540 210 710 145 830 183 990 109 1120 191 1280 122 1400 160 1600 100V560H0Z"/><path fill="#3f3e40" d="M0 245 145 190 240 222 410 177 590 270 720 194 870 239 1030 190 1210 270 1380 205 1600 160V560H0Z"/><path fill="url(#fog)" d="M0 242Q240 190 500 271T1000 245T1600 230V390H0Z"/><path fill="#252d30" d="M0 183 180 263 315 224 460 320 650 264 805 340 980 285 1190 353 1370 243 1600 285V560H0Z"/><path fill="url(#fog)" d="M0 310Q230 280 470 352T930 330T1600 310V440H0Z"/><path fill="#151b20" d="M0 245 150 302 300 354 445 331 620 405 840 370 1000 432 1160 347 1400 389 1600 290V560H0Z"/></svg>"""
    return "data:image/svg+xml,"+quote(svg,safe="")

def render(*, posts: list[dict], now: datetime, delivery_states=None) -> str:
    if now.tzinfo is None or now.utcoffset() is None:
        raise AnalyticsError("report clock must be timezone-aware")
    now=now.astimezone(SAST)
    fb=sum(p["platform"]=="facebook" for p in posts)
    ig=sum(p["platform"]=="instagram" for p in posts)
    li=sum(p["platform"]=="linkedin" for p in posts)
    xp=sum(p["platform"]=="x" for p in posts)
    measured=sum(_has_metric_values(p) for p in posts)
    mature=[p for p in posts if (now-_timestamp(p)).total_seconds()>=86400]
    comparable=[p for p in mature if p["platform"] == "facebook" and p["metrics"].get("views") is not None]
    best=max(comparable,key=lambda x:x["metrics"]["views"]) if comparable else None
    best_txt=(f'{post_name(best)} · {best["platform"].title()} · {best["metrics"]["views"]:,}' if best else "N/A")
    cards=("".join([
        _card("Verified Facebook posts",str(fb),"GitHub Page receipts"),
        _card("Tracked Instagram posts",str(ig),"Buffer publishing · historical snapshots retained"),
        _card("Tracked LinkedIn posts",str(li),"Verified Buffer company posts"),
        _card("Tracked X posts",str(xp),"Verified Buffer profile posts"),
        _card("Posts with metric values",f"{measured} / {len(posts)}","At least one usable provider measurement"),
        _card("Highest 24h+ Facebook views",best_txt,"Total displays or plays · mature posts"),
    ]))
    operations_cards,schedule_html,delivery_html=operations(posts,now,delivery_states)
    platform_counts=Counter(p["platform"] for p in posts)
    content_counts=Counter(campaign_key(p) for p in posts)
    charts=donut("Platform share",[(name,platform_counts[key],PLATFORM_COLORS[key]) for key,name in PLATFORM_NAMES.items()],"Posts")
    content_palette=["#f5b942","#d99128","#7960d8","#737d88"]
    charts+=donut("Content type distribution",[(name,content_counts[key],color) for (key,name),color in zip(list(POST_NAMES.items())+[("other","Other")],content_palette)],"Posts")

    fb_sync = _latest_sync(posts,platform="facebook",now=now)
    ig_sync = _latest_sync(posts,platform="instagram",now=now)
    tg_sync = _latest_sync(posts,platform="telegram",now=now)
    li_sync = _latest_sync(posts,platform="linkedin",now=now)
    x_sync = _latest_sync(posts,platform="x",now=now)

    # Aggregate only measured values. Unknown != zero; explicitly show coverage.
    def platform_summary(platform):
        group=[p for p in posts if p["platform"]==platform]
        measured=[p for p in group if _has_metric_values(p)]
        def total(field):
            vals=[None if field=="unique_viewers" and audience_discrepancy(p) else p.get(field) if field in ("impressions","reposts","clicks") else p["metrics"].get(field) for p in group]
            known=[v for v in vals if v is not None]
            return (f"{sum(known):,}" if known else "N/A",len(known),len(vals))
        if platform=="x":
            tiles=[("Impressions","impressions"),("Likes","likes"),("Reposts","reposts"),("Comments","comments")]
        elif platform=="instagram":
            tiles=[("Views","views"),("Summed post reach","reach"),("Likes","likes")]
        elif platform in ("telegram","facebook"):
            tiles=[("Views","views")]
        else:
            tiles=[("Impressions","impressions"),("Summed post reach","reach")]
        freshness=_latest_sync(posts,platform=platform,now=now)
        if platform in ("instagram","linkedin","x") and any(p.get("provider")=="Buffer" for p in group):
            states={_buffer_pending_state(p,now) for p in group}
            if "metrics_unavailable" in states:
                summary_note="Some Buffer posts still have no usable metrics beyond the usual ingestion window. Check native analytics and Buffer channel permissions."
            elif "awaiting_initial_sync" in states:
                window="24–48 hours for LinkedIn" if platform=="linkedin" else "up to 24 hours"
                summary_note="Recent Buffer posts are awaiting usable metrics. Initial ingestion can take "+window+". Historical measured values are retained."
            else:
                summary_note="Provider-reported post totals only. Missing or ambiguous zero-filled values remain N/A."
        elif platform=="telegram":
            summary_note="Public views are approximate and include forwarded copies and repeat views. Reactions count only explicit non-paid public counters; missing counts, forwards and unique reach are unavailable."
        else:
            summary_note="Views include repeat displays. Unique viewer counts are retained in the full report; zeros alongside positive views are flagged for investigation."
        tile_html=[]
        for label,field in tiles:
            value,covered,denominator=total(field)
            tile_html.append('<div data-metric="'+_esc(field)+'"'+(' data-optional-metric="true"'+(' hidden' if not covered else '') if field!=EXPOSURE_FIELDS[platform] else '')+'><span>'+_esc(label)+'</span><strong>'+_esc(value)+'</strong><small>'+_esc(covered)+' / '+_esc(denominator)+' available</small></div>')
        if platform in ("telegram","facebook"):
            views=[p["metrics"]["views"] for p in group if p["metrics"].get("views") is not None]
            average=f"{sum(views)/len(views):,.1f}" if views else "N/A"
            tile_html.append('<div data-metric="average-views"><span>Avg. views / post</span><strong>'+_esc(average)+'</strong><small>Measured posts only</small></div>')
        if platform in ("facebook","telegram"):
            optional=(("Reactions","reactions"),("Comments","comments"),("Shares","shares")) if platform=="facebook" else (("Public reactions","reactions"),)
            for label,field in optional:
                value,covered,denominator=total(field)
                tile_html.append('<div data-optional-metric="true" data-metric="'+field+'"'+(' hidden' if not covered else '')+'><span>'+label+'</span><strong>'+_esc(value)+'</strong><small>'+_esc(covered)+' / '+_esc(denominator)+' available</small></div>')
        platform_name="LinkedIn" if platform=="linkedin" else "X" if platform=="x" else platform.title()
        return ('<article class="platform-card"><div class="platform-head"><div>'
                '<div class="platform-title"><span class="platform-icon" aria-hidden="true" style="background:'+PLATFORM_COLORS[platform]+'">'+PLATFORM_MARKS[platform]+'</span><h3>'+_esc(platform_name)+'</h3></div></div>'
                '<span class="tiny-pill">'+_esc(len(group))+(" post" if len(group)==1 else " posts")+'</span></div>'
                '<div class="audience-tile" data-view-empty="true" id="audience-'+platform+'"><div class="audience-top"><span>'+("Channel subscribers" if platform=="telegram" else "Page followers" if platform in ("facebook","linkedin") else "Followers")+'</span><strong id="audience-count-'+platform+'">N/A</strong></div><small id="audience-growth-'+platform+'">30-day growth: awaiting history</small><small id="audience-status-'+platform+'">Awaiting daily observation</small></div>'
                '<div class="platform-grid">'+''.join(tile_html)+'</div>'+(
                    '<div id="linkedin-post-clicks" data-observations="'+_esc(json.dumps(linkedin_click_observations(group,now.astimezone(SAST).date()),separators=(",",":")))+'">'
                    '<div class="linkedin-click-grid"><div><span>Post clicks (all)</span><strong id="li-post-clicks">N/A</strong><small id="li-post-clicks-note">Awaiting verified observations</small></div>'
                    '<div><span>Post CTR (all clicks)</span><strong id="li-post-ctr">N/A</strong><small id="li-post-ctr-note">Matched post impressions</small></div></div>'
                    '<details><summary>Click measurement details</summary><p class="note" id="li-click-source">Native company post observations and verified Buffer counts only. Not website clicks.</p><div id="li-click-rows"></div></details></div>'
                    if platform=="linkedin" else '')+('<!--BUFFER_SUMMARY:'+platform+'-->' if platform in ('instagram','linkedin') else '')+
                '<div class="platform-foot"><details><summary>Measurement notes</summary>'+_esc(summary_note)+'</details><small>'+_esc(len(measured))+' / '+_esc(len(group))+' posts measured'+'</small></div>'
                '</article>')

    platform_cards=platform_summary("facebook")+platform_summary("instagram")+platform_summary("telegram")+platform_summary("linkedin")+platform_summary("x")
    # Compare one metric on one platform. Views are not unique people.
    view_posts=[p for p in posts[:90] if p["platform"] == "facebook" and p["metrics"].get("views") is not None]
    if len(view_posts)>=2:
        peaks=max(p["metrics"]["views"] for p in view_posts)
        reach_bars="".join(
            '<div class="reach-row"><div class="reach-meta"><span>'
            +_esc(post_name(p)+" · "+p["date_sast"] )+'</span><b>'
            +_esc(f'{p["metrics"]["views"]:,}')+'</b></div>'
            +'<div class="track"><div class="fill" style="width:'
            +str(round(100*p["metrics"]["views"]/peaks,1) if peaks else 0)
            +'%"></div></div></div>'
            for p in view_posts[:12]
        )
        chart_note="Up to 12 recent Facebook posts. Views count displays or plays, including repeat views. Post ages may differ."
    else:
        reach_bars='<p class="empty">A views comparison needs at least two Facebook posts with measured views. No values have been estimated.</p>'
        chart_note="Waiting for comparable verified Facebook views."
    data_quality=(
        f'{measured} of {len(posts)} posts have usable metric values. '
        f'{sum(p["metrics"].get(audience_field(p)) is not None for p in posts)} have measured audience counts. '
        'Unknown measurements remain N/A; totals include only known values.'
        + (' Facebook returned zero Unique viewers on posts with nonzero Views; use Views for performance comparisons.'
           if any(audience_discrepancy(p) for p in posts) else '')
    )

    # Coverage diagnostics describe tracked evidence, not all posts on social media.
    def health_row(platform):
        group=[p for p in posts if p["platform"]==platform]
        stamped=[]
        for item in group:
            raw=item.get("collected_at_sast")
            if raw:
                stamped.append(datetime.fromisoformat(raw).astimezone(SAST))
        latest=max(stamped) if stamped else None
        age_hours=(now-latest).total_seconds()/3600 if latest else None
        buffer_platform=platform in ("instagram","linkedin","x") and any(p.get("provider")=="Buffer" for p in group)
        measured_reach=sum(_has_metric_values(p) for p in group) if buffer_platform else sum(p["metrics"].get("views" if platform == "telegram" else audience_field(p)) is not None for p in group)
        pending_states={_buffer_pending_state(p,now) for p in group} if buffer_platform else set()
        if not group:
            label="NO TRACKED POSTS"
            explanation="No verified posts in this reporting source. This does not prove no posts were published."
        elif "metrics_unavailable" in pending_states:
            label="METRICS UNAVAILABLE"
            explanation="At least one verified Buffer post has no usable data after the usual ingestion window. Review native analytics and Buffer permissions."
        elif "awaiting_initial_sync" in pending_states:
            label="AWAITING FIRST SYNC" if measured_reach==0 else "PARTIAL / SYNC PENDING"
            explanation="Recent verified Buffer posts are awaiting usable data. Historical measurements remain available."
        elif not latest:
            label="NO METRICS"
            explanation="Tracked posts exist, but no metric snapshots are available."
        elif age_hours > 36:
            label="STALE SNAPSHOT"
            explanation="Latest stored metrics are older than 36 hours at report generation."
        elif buffer_platform:
            label="PARTIAL COVERAGE" if measured_reach < len(group) else "CURRENT SNAPSHOT"
            explanation="Buffer supplies only the metrics reported by the network. Missing and ambiguous zero-filled values remain N/A."
        elif platform == 'telegram':
            label = 'PUBLIC VIEWS' if measured_reach == len(group) else 'PARTIAL COVERAGE'
            explanation = 'Public post views are approximate and include forwards and repeat views. Unique reach, interactions and comments are unavailable from this source.'
        elif any(audience_discrepancy(p) for p in group):
            label="AUDIENCE CHECK"
            explanation="Facebook returned zero Unique viewers despite nonzero Views. Use Views for comparisons; do not interpret this as nobody seeing the posts."
        elif measured_reach < len(group):
            label="PARTIAL COVERAGE"
            explanation="Recent snapshots exist, but audience counts are unavailable for some tracked posts."
        else:
            label="CURRENT SNAPSHOT"
            explanation="Stored metrics are recent; completeness beyond tracked posts is not established."
        measure_name="public views" if platform=="telegram" else "usable metrics" if buffer_platform else audience_label(platform).lower()
        count_label=f"{measured_reach}/{len(group)} tracked posts have {measure_name}"
        return ('<div class="health-row"><div><strong>'+_esc(("LinkedIn" if platform=="linkedin" else platform.title()))+'</strong>'
                '<p>'+_esc(explanation)+'</p></div><div class="health-side">'
                '<span class="health-label">'+_esc(label)+'</span>'
                '<small>'+_esc(count_label)+'</small></div></div>')
    health_html=health_row("facebook")+health_row("instagram")+health_row("telegram")+health_row("linkedin")+health_row("x")
    week_count=sum((now-_timestamp(p)).total_seconds() <= 7*86400
                   and (now-_timestamp(p)).total_seconds() >= 0 for p in posts)
    month_count=sum((now-_timestamp(p)).total_seconds() <= 30*86400
                    and (now-_timestamp(p)).total_seconds() >= 0 for p in posts)

    table=[]
    for p in posts[:10]:
        date=p["date_sast"]
        t=_timestamp(p).strftime("%H:%M")
        metric=p["metrics"]
        for name in FIELDS:
            if name not in metric:
                raise AnalyticsError("incomplete metric schema")
        date_label=f"{date} · {t}"
        platform="LinkedIn" if p["platform"]=="linkedin" else p["platform"].title()
        age=(now-_timestamp(p)).total_seconds()/3600
        maturity="24h+" if age>=24 else "New (<24h)"
        last_sync=p.get("collected_at_sast") if _has_metric_values(p) else None
        sync_label=(datetime.fromisoformat(last_sync).astimezone(SAST).strftime("%Y-%m-%d %H:%M")
                    if last_sync else "N/A")
        pending_state=_buffer_pending_state(p,now)
        if pending_state=="awaiting_initial_sync":
            sync_label="Awaiting first Buffer sync"
        elif pending_state=="metrics_unavailable":
            sync_label="Buffer metrics unavailable"
        if last_sync and (now-datetime.fromisoformat(last_sync).astimezone(SAST)).total_seconds()>36*3600:
            sync_label+=" · STALE"
        table.append(
            "<tr><td>"+_esc(platform)+"</td><td class=\"post-name\">"+_esc(post_name(p))+"</td><td>"+_esc(date_label)+"</td>"
            "<td>"+_esc(_slot_label(p))+"</td>"
            "<td>"+_esc(("Not supported" if p["platform"] in ("telegram","x") and metric.get(audience_field(p)) is None else _metric(metric.get(audience_field(p)))) + ("*" if audience_discrepancy(p) else ""))+"</td>"
            "<td class=\"exposure-cell\">"+_esc(exposure_label(p,now))+"</td>"
            "<td class=\"raw-metric\">"+_esc(_metric(metric["views"]) if p["platform"] in ("facebook","telegram","instagram") or metric["views"] is not None else "Not supported")+"</td>"
            "<td class=\"raw-metric\">"+_esc(_metric(p.get("impressions")) if p["platform"] in ("linkedin","x") or p.get("impressions") is not None else "Not supported")+"</td>"
            "<td>"+_esc(_metric(metric["interactions"]))+"</td>"
            "<td>"+_esc(_metric(metric["reactions"] if metric["reactions"] is not None else metric["likes"]))+"</td>"
            "<td>"+_esc(_metric(metric["comments"]))+"</td>"
            "<td>"+_esc(_metric(metric["shares"]))+"</td>"
            "<td>"+_esc(_metric(metric["saves"]))+"</td>"
            "<td>"+_esc(_metric(p.get("reposts")))+"</td>"
            "<td>"+_esc(_metric(metric.get("link_clicks")))+"</td>"
            "<td>"+_esc(maturity)+"</td>"
            "<td>"+_esc(sync_label)+"</td>"
            '<td><a href="'+_esc(p["public_url"])+'" target="_blank" rel="noopener noreferrer">View post</a></td></tr>'
        )
    table_html="".join(table) if table else '<tr><td colspan="18">No verified posts yet. Metrics will appear after collection.</td></tr>'
    template="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoinoSwap | Social Analytics</title>
<style>
.brand-logo{display:block;width:230px;max-width:100%;height:auto;margin:0 0 24px}.cards.series-cards{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));margin-bottom:20px}.post-name{font-weight:700;color:var(--gold)}
:root{color-scheme:dark;--bg:#0d0e10;--panel:#191a1d;--panel2:#151618;--stroke:#37332b;--gold:#e8bd64;--goldsoft:#bda06c;--ink:#f5f1e8;--muted:#b7afa0;--quiet:#918c85}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;min-width:320px;padding:0;background:radial-gradient(ellipse at 15% 0%,#292319 0,transparent 36%),var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Arial,sans-serif}main{max-width:1440px;margin:0 auto;padding:34px 34px 60px}a{color:var(--gold);text-underline-offset:3px}a:hover{color:#ffdc96}a:focus-visible{outline:2px solid var(--gold);outline-offset:4px;border-radius:3px}.eyebrow{font-size:11px;letter-spacing:.19em;color:var(--gold);font-weight:800;text-transform:uppercase}h1{font-size:clamp(26px,3.2vw,40px);letter-spacing:-.04em;line-height:1.12;margin:10px 0 14px;font-weight:750}h2{font-size:21px;letter-spacing:-.02em;margin:0 0 8px}h3{margin:5px 0 0;font-size:22px}p{margin:0 0 16px}.muted,.note{color:var(--muted);font-size:13px}.head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;flex-wrap:wrap;padding:12px 0 26px;border-bottom:1px solid var(--stroke)}.head .muted{margin:0}.pill,.tiny-pill{display:inline-flex;align-items:center;gap:7px;border:1px solid #70572d;border-radius:99px;padding:7px 13px;color:var(--gold);font-size:11px;letter-spacing:.055em;font-weight:700}.tiny-pill{border-color:#454137;padding:4px 9px;color:var(--muted);letter-spacing:0}.topnav{display:flex;gap:10px;flex-wrap:wrap;margin-top:19px}.topnav a{display:inline-block;padding:7px 12px;border:1px solid var(--stroke);background:#161618;border-radius:8px;text-decoration:none;font-size:12px;color:var(--muted)}.topnav a:hover{border-color:var(--gold);color:var(--gold)}.section-head{display:flex;align-items:baseline;justify-content:space-between;gap:14px;flex-wrap:wrap;margin:34px 0 16px}.section-head p{margin:0}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:22px 0 10px}.card{background:linear-gradient(160deg,#222019,var(--panel) 70%);border:1px solid var(--stroke);border-radius:15px;padding:21px;min-height:136px}.card-label{font-size:12px;color:#c4b9a8}.card-value{font-size:clamp(24px,2.8vw,34px);letter-spacing:-.025em;color:var(--gold);font-weight:800;margin:11px 0 5px}.note{font-size:11px}.platform-layout{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.platform-card,.reach-card,.quality-card{background:var(--panel2);border:1px solid var(--stroke);border-radius:15px;padding:22px}.platform-head{display:flex;justify-content:space-between;align-items:start;gap:15px}.platform-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:20px}.platform-grid div{border-right:1px solid #302e2b;padding-right:8px;min-width:0}.platform-grid div:last-child{border:0}.platform-grid span,.platform-grid small{display:block;color:var(--muted);font-size:11px}.platform-grid strong{display:block;font-size:25px;color:var(--gold);margin:4px 0;letter-spacing:-.03em}.platform-foot{color:var(--muted);font-size:11px;margin:17px 0 0;padding-top:12px;border-top:1px solid var(--stroke)}.analysis-grid{display:grid;grid-template-columns:1.15fr 1fr;gap:16px}.reach-meta{display:flex;justify-content:space-between;gap:10px;font-size:12px;margin:10px 0 6px}.reach-meta span{color:var(--muted)}.track{height:9px;background:#333029;border-radius:12px;overflow:hidden}.fill{height:100%;background:linear-gradient(90deg,#916929,#f2cd7c);border-radius:12px}.empty{border:1px dashed #4e4435;border-radius:10px;padding:19px;color:var(--muted);font-size:13px;margin:15px 0}.quality-card p{color:var(--muted);font-size:13px;line-height:1.7}.quality-card strong{color:var(--ink)}.report-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:25px 0 16px}.download{padding:11px 16px;background:var(--gold);color:#181713;border-radius:9px;font-weight:800;font-size:12px;text-decoration:none}.download:hover{background:#ffdc91;color:#181713}.table-scroll{overflow-x:auto;border:1px solid var(--stroke);border-radius:13px;scrollbar-color:#94713f #1b1b1b}table{width:100%;min-width:960px;border-collapse:collapse;background:#171719}th,td{padding:15px 13px;text-align:left;border-bottom:1px solid #34302b;font-size:12px;white-space:nowrap}th{text-transform:uppercase;letter-spacing:.055em;color:#ffda89;font-size:12px;font-weight:800;background:#2c281f;position:sticky;top:0;white-space:nowrap;text-shadow:0 1px 1px #111}tbody tr:hover{background:#27231c}tbody tr:last-child td{border-bottom:0}.status-note{color:var(--muted);font-size:12px;margin:12px 0 0}.measurement{padding:20px;background:#18191b;border:1px solid var(--stroke);border-radius:13px;color:var(--muted);font-size:13px;line-height:1.7}footer{margin-top:29px;padding-top:17px;border-top:1px solid var(--stroke);color:var(--quiet);font-size:11px}.health-panel{background:var(--panel2);border:1px solid var(--stroke);border-radius:15px;padding:21px}.health-row{display:flex;justify-content:space-between;gap:20px;padding:16px 0;border-top:1px solid var(--stroke)}.health-row:first-child{border-top:0;padding-top:3px}.health-row p{font-size:12px;color:var(--muted);margin:4px 0 0;max-width:650px}.health-side{min-width:155px;text-align:right}.health-label{font-size:11px;color:var(--gold);font-weight:800;letter-spacing:.035em}.health-side small{display:block;color:var(--muted);font-size:11px;margin-top:6px}.tracking-stats{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}.tracking-stats span{border:1px solid var(--stroke);padding:6px 9px;border-radius:8px;font-size:12px;color:var(--muted)}@media(max-width:650px){.health-row{flex-direction:column;gap:8px}.health-side{text-align:left}}
@media(max-width:1050px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.analysis-grid{grid-template-columns:1fr}}@media(max-width:700px){main{padding:18px 15px 48px}.head{padding-top:9px}.platform-layout{grid-template-columns:1fr}.platform-card,.reach-card,.quality-card{padding:17px}.card{padding:17px;min-height:124px}.platform-grid strong{font-size:21px}.report-bar{align-items:flex-start}.grid{gap:9px}}@media(max-width:370px){.grid{grid-template-columns:1fr}.platform-grid{gap:7px}}

/* CoinoSwap corporate dashboard 2026 — static, responsive, no JS. */
:root{--bg:#0c0e11;--panel:#181a1e;--panel2:#14171b;--stroke:#3a3731;--gold:#f0b443;--ink:#f3f4f5;--muted:#b5b8c1;--quiet:#9096a0}
body{background:var(--bg);font:14px/1.55 system-ui,-apple-system,"Segoe UI",Arial,sans-serif}
body:before{content:"";position:fixed;inset:0;z-index:-1;background:linear-gradient(180deg,rgba(12,14,17,.22),#0c0e11 64%),url("__SUNRISE__") center top/cover no-repeat;pointer-events:none}
.shell{display:grid;grid-template-columns:240px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;padding:28px 17px;background:linear-gradient(165deg,#101316,#0b0e10 75%);border-right:1px solid #37332c;display:flex;flex-direction:column;gap:28px;overflow:auto}
.sidebar .brand-logo{width:202px;margin:8px auto 14px}.sidebar nav{display:grid;gap:7px}.sidebar nav a{color:var(--ink);text-decoration:none;padding:12px 13px;border:1px solid transparent;border-radius:10px;display:flex;gap:13px;align-items:center;font-weight:550}.sidebar nav a:hover,.sidebar nav a:focus-visible{background:#25231f;border-color:#66512b}.sidebar nav a:first-child{background:linear-gradient(100deg,#503811,#25201a);border-color:#9b742e;color:#ffd078}.nav-icon{font-size:18px;color:#e9ad43;min-width:22px;text-align:center}.side-foot{margin-top:auto;border:1px solid #4a3921;padding:17px;border-radius:12px;color:#bfc0c4;font-size:12px}.side-foot strong{display:block;color:var(--gold);margin-bottom:5px}
main{max-width:1780px;width:100%;margin:auto;padding:30px 28px 48px;min-width:0}.head{padding:3px 0 24px;border-bottom:1px solid #ffffff19;align-items:center;gap:20px}.head h1{font-size:clamp(25px,2.7vw,38px);letter-spacing:-.035em;margin:5px 0 6px}.head .muted{color:#e1e0dd}.head .eyebrow{letter-spacing:.14em}.section-head{margin:27px 0 13px}.section-head h2{font-size:21px}.eyebrow{color:#eab64f;letter-spacing:.13em}.grid{gap:12px;margin:0;grid-template-columns:repeat(4,minmax(0,1fr))}.card,.chart-card,.platform-card,.reach-card,.quality-card,.health-panel,.measurement,.table-scroll{background:linear-gradient(145deg,rgba(40,39,35,.89),rgba(19,22,26,.97) 75%);border:1px solid #424038;border-radius:14px;box-shadow:0 10px 28px #0002}.card{padding:17px;min-height:118px}.card-value{color:#f4c66a;font-size:clamp(23px,2.6vw,34px);margin:7px 0 2px;font-variant-numeric:tabular-nums}.card-label{color:#e5e4e1;font-size:12px;line-height:1.4}.kpi{position:relative;padding-left:54px}.kpi-icon{position:absolute;left:14px;top:17px;width:30px;height:30px;border-radius:8px;background:#51391b;color:#ffc763;display:grid;place-items:center;font-size:19px}.note{color:#aeb2ba;font-size:11px}.chart-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:17px 0}.chart-card{padding:18px;min-width:0}.chart-card h3,.reach-card h3,.quality-card h3{font-size:17px;letter-spacing:-.02em;margin:0 0 16px}.donut-layout{display:flex;align-items:center;gap:17px;flex-wrap:wrap}.donut{width:132px;height:132px;border-radius:50%;padding:20px;display:grid;place-items:center;flex-shrink:0}.donut>div{width:100%;height:100%;border-radius:50%;background:#16191d;display:flex;flex-direction:column;align-items:center;justify-content:center}.donut b{font-size:26px;font-variant-numeric:tabular-nums;color:#f4f4f5}.donut span{font-size:11px;color:var(--muted)}.legend{list-style:none;padding:0;margin:0;flex:1;min-width:130px;display:grid;gap:8px;font-size:11px}.legend li{display:flex;justify-content:space-between;gap:8px;align-items:center}.legend-name{display:flex;gap:7px;align-items:center}.legend i{display:inline-block;width:9px;height:9px;border-radius:50%;flex-shrink:0}.legend strong{white-space:nowrap;font-variant-numeric:tabular-nums}.legend small{color:var(--muted);font-weight:400;margin-left:3px}
.platform-layout{grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.platform-card{padding:16px;min-width:0}.platform-head{align-items:center;gap:5px;flex-wrap:wrap}.platform-title{display:flex;gap:8px;align-items:center}.platform-head h3{font-size:16px;margin:0}.platform-icon{display:inline-grid;place-items:center;color:white;width:25px;height:25px;border-radius:8px;font-size:15px;font-weight:800}.platform-grid{display:grid;grid-template-columns:1fr;gap:5px;margin-top:14px}.platform-grid div{display:grid;grid-template-columns:1fr auto;align-items:baseline;padding:7px 0;border-right:0;border-bottom:1px solid #ffffff0d}.platform-grid strong{margin:0;font-size:19px;font-variant-numeric:tabular-nums}.platform-grid small{grid-column:1 / -1;font-size:10px;color:var(--quiet)}.linkedin-click-grid>div{display:grid;grid-template-columns:1fr auto;align-items:baseline;padding:7px 0;border-bottom:1px solid #ffffff0d}.linkedin-click-grid strong{font-size:19px;font-variant-numeric:tabular-nums}.linkedin-click-grid small{grid-column:1 / -1;font-size:10px;color:var(--quiet)}#linkedin-post-clicks details{font-size:11px;margin-top:8px}.platform-foot{line-height:1.55;color:#b7bbc4}.tiny-pill{font-size:10px;padding:3px 7px}
.ops-grid{display:grid;grid-template-columns:1.3fr 1fr;gap:14px}.schedule-list{list-style:none;padding:0;margin:0}.schedule-list li{display:grid;grid-template-columns:minmax(95px,1fr) minmax(0,1.5fr) auto;align-items:center;gap:12px;padding:11px 0;border-top:1px solid #ffffff10}.schedule-list li:first-child{border:0}.schedule-list time{font-size:12px;color:#eac170;font-variant-numeric:tabular-nums}.schedule-list strong,.schedule-list small{display:block}.schedule-list small{font-size:11px;color:var(--muted)}.schedule-list b{color:var(--gold);font-size:15px}.delivery-stats{display:grid;gap:10px;margin:18px 0}.delivery-stats div{display:flex;align-items:center;justify-content:space-between;background:#ffffff05;padding:10px 12px;border-radius:9px}.delivery-stats b{font-size:24px;font-variant-numeric:tabular-nums}.good{color:#6bd490}.bad{color:#f18d8b}.traffic-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.report-bar{margin:12px 0}.series-cards{display:none!important}.table-scroll{max-height:650px;scrollbar-color:#95723d #17191c}table{background:#14171b}th{background:#2a2925;color:#edc371;font-size:11px;z-index:1}th,td{padding:12px 13px;border-color:#ffffff10;font-variant-numeric:tabular-nums}tbody tr:nth-child(even){background:#ffffff03}.health-panel{padding:18px}.health-row{padding:12px 0}.health-label{color:#e8ba64}.analysis-grid{grid-template-columns:1.2fr 1fr}.reach-card,.quality-card{padding:18px}.measurement{font-size:12px}.download-wrap{margin:10px 0 0}.download{display:inline-block;background:#e7b754;color:#151618}.pill{white-space:nowrap}
@media(min-width:1600px){.grid{grid-template-columns:repeat(8,minmax(0,1fr))}.kpi{padding:14px;min-height:145px}.kpi-icon{position:static;margin-bottom:9px}.card-value{font-size:28px}}
@media(max-width:1250px){.shell{grid-template-columns:205px minmax(0,1fr)}main{padding:24px 19px}.platform-layout{grid-template-columns:repeat(3,minmax(0,1fr))}.chart-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){.shell{grid-template-columns:1fr}.sidebar{position:static;height:auto;gap:10px;padding:15px;overflow:visible}.sidebar .brand-logo{width:170px;margin:0}.sidebar nav{display:flex;flex-wrap:wrap;gap:5px}.sidebar nav a{font-size:12px;padding:7px 9px;gap:6px}.nav-icon{font-size:14px;min-width:auto}.side-foot{display:none}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.ops-grid,.analysis-grid{grid-template-columns:1fr}.platform-layout{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){main{padding:17px 12px}.chart-grid,.traffic-grid,.platform-layout{grid-template-columns:1fr}.grid{gap:8px}.card{padding:12px;min-height:112px}.kpi-icon{position:static;margin-bottom:7px}.card-value{font-size:25px}.head .pill{font-size:10px}.donut{width:120px;height:120px}.schedule-list li{gap:8px}.sidebar nav a{font-size:11px}.platform-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.platform-grid div{display:block}.platform-grid strong{font-size:17px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
.si-controls{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:16px}.si-controls label{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:12px}.si-custom{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.si-custom input,.si-custom button{background:#171a1e;color:var(--ink);border:1px solid #5a5143;border-radius:7px;padding:7px 9px;font:inherit;color-scheme:dark;max-width:100%}.si-custom button{cursor:pointer;color:var(--gold)}.si-custom button:focus-visible,.si-custom input:focus-visible{outline:2px solid var(--gold);outline-offset:2px}.si-controls select{background:#171a1e;color:var(--ink);border:1px solid #5a5143;border-radius:7px;padding:8px 12px;font:inherit;color-scheme:dark}.si-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:14px}.si-grid>div{padding:14px;background:#ffffff05;border:1px solid #ffffff13;border-radius:9px}.si-grid span,.si-grid small{display:block;color:var(--muted);font-size:11px}.si-grid b{display:block;color:var(--gold);font-size:26px;margin:5px 0;font-variant-numeric:tabular-nums}.si-breakdown{display:grid;gap:9px}.si-breakdown>div{display:grid;grid-template-columns:130px 1fr 85px;align-items:center;gap:12px;font-size:12px}.si-breakdown strong{text-align:right;font-variant-numeric:tabular-nums}.si-breakdown .track{height:7px}@media(max-width:650px){.si-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.si-breakdown>div{grid-template-columns:100px 1fr 60px;gap:7px}}.header-meta{display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap}.header-chip{display:inline-flex;align-items:center;gap:8px;white-space:nowrap;padding:8px 12px;border-radius:8px;background:rgba(17,20,23,.76);border:1px solid #ffffff26;color:#e4e5e8;font-size:12px;font-weight:600;font-variant-numeric:tabular-nums}.header-version{color:#f1c576;border-color:#ac85495c}.header-heartbeat{color:#e9b85e}.heartbeat-dot{width:8px;height:8px;border-radius:50%;background:currentColor;flex-shrink:0}.header-heartbeat.active{color:#70dc9a;border-color:#54b67c50}.header-heartbeat.active .heartbeat-dot{box-shadow:0 0 0 3px #70dc9a20;animation:heartbeat-pulse 2.6s ease-in-out infinite}.header-heartbeat.warning{color:#efbc69;border-color:#efbc6955}.header-updated time{font-variant-numeric:tabular-nums}@keyframes heartbeat-pulse{0%,100%{box-shadow:0 0 0 3px #70dc9a20}50%{box-shadow:0 0 0 6px #70dc9a05}}@media(prefers-reduced-motion:reduce){.header-heartbeat.active .heartbeat-dot{animation:none}}@media(max-width:720px){.header-meta{justify-content:flex-start;gap:6px}.header-chip{font-size:11px;padding:6px 9px}.head{gap:12px}}.hb-good{color:#6bd490}.hb-warn{color:#f4c66a}.heartbeat-panel small{font-size:10px;line-height:1.4;color:var(--muted)}@media(max-width:900px){.sidebar .heartbeat-panel{display:block;margin-top:0}.heartbeat-panel>div{display:none!important}}/* v2.2 compact reading density; preserve legibility and responsive layout. */
body{font-size:14px;line-height:1.45}main{padding:20px 22px 32px}.head{padding-bottom:14px}.head h1{font-size:clamp(24px,2.1vw,31px)}.section-head{margin:20px 0 9px}.section-head h2{font-size:19px}.grid,.chart-grid,.ops-grid,.traffic-grid,.platform-layout,.analysis-grid{gap:10px}.card,.chart-card,.platform-card,.reach-card,.quality-card,.health-panel,.measurement{border-radius:10px;padding:12px;box-shadow:none}.card{min-height:90px}.card-value{font-size:25px;margin:4px 0 2px}.kpi{padding-left:43px}.kpi-icon{left:10px;top:12px;width:25px;height:25px;font-size:15px}.chart-grid{margin:10px 0}.chart-card h3,.reach-card h3,.quality-card h3{font-size:15px;margin-bottom:9px}.donut{width:96px;height:96px;padding:14px}.donut b{font-size:21px}.donut-layout{gap:10px}.legend{gap:5px}.platform-grid{margin-top:8px;gap:2px}.platform-grid div{padding:5px 0}.platform-grid strong{font-size:18px}.platform-foot{margin:8px 0 0;padding-top:7px;font-size:11px;line-height:1.4}.platform-foot details{margin-bottom:5px}.platform-foot summary{cursor:pointer;color:var(--muted)}.platform-foot small{display:block;font-size:11px}.platform-head h3{font-size:15px}.schedule-list li{padding:7px 0;gap:8px}.delivery-stats{gap:6px;margin:8px 0}.delivery-stats div{padding:7px 9px}.delivery-stats b{font-size:20px}.si-controls{margin-bottom:9px}.si-controls select{padding:5px 8px}.si-grid{gap:7px;margin-bottom:9px}.si-grid>div{padding:9px}.si-grid b{font-size:21px;margin:3px 0}.si-breakdown{gap:6px}.health-row{padding:7px 0}.health-side small{margin-top:3px}th,td{padding:7px 9px;font-size:12px}.table-scroll{max-height:430px;border-radius:9px}.download{padding:7px 11px}.sidebar{padding:18px 12px;gap:16px}.sidebar .brand-logo{width:175px;margin:5px auto}.sidebar nav{gap:4px}.sidebar nav a{padding:8px 10px;font-size:13px}.side-foot{padding:10px}.header-chip{padding:5px 8px}.header-heartbeat.active .heartbeat-dot{animation:none}.diagnostic-fold{padding:9px 12px;border:1px solid var(--stroke);border-radius:9px;background:var(--panel2);margin:10px 0}.diagnostic-fold>summary{cursor:pointer;font-weight:650;color:var(--gold);font-size:13px}.buffer-card-note{font-size:11px;line-height:1.35;margin:8px 0 0;padding-top:7px;border-top:1px solid var(--stroke);color:var(--muted)}.buffer-card-note b{color:var(--gold);font-size:13px}
@media(min-width:901px){.shell{grid-template-columns:190px minmax(0,1fr)}.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.platform-layout{grid-template-columns:repeat(5,minmax(0,1fr))}.chart-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(min-width:901px) and (max-width:1150px){.platform-layout{grid-template-columns:repeat(3,minmax(0,1fr))}.chart-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(min-width:1600px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.kpi-icon{position:absolute;margin:0}}
@media(max-width:900px){main{padding:14px 12px}.sidebar{padding:10px}.sidebar nav a{padding:6px 8px}}
@media(max-width:520px){.kpi{padding:10px}.kpi-icon{position:static;margin:0 0 4px}.card-value{font-size:23px}.platform-grid strong{font-size:17px}}
/* Mobile navigation and contained responsive reporting. */
.mobile-menu-toggle{display:none}.shell,main,section,.chart-card,.platform-card{min-width:0}.table-scroll{max-width:100%;overscroll-behavior-inline:contain}
@media(max-width:900px){html{scroll-padding-top:80px}.shell{display:block}.sidebar{position:sticky;top:0;z-index:20;height:auto;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:0;background:#111418;border-right:0;border-bottom:1px solid var(--stroke);padding:10px 14px}.sidebar>a{min-width:0;display:inline-flex;align-items:center}.sidebar .brand-logo{width:156px;max-width:100%;margin:0}.sidebar nav{grid-column:1/-1;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;padding-top:10px;max-height:65vh;overflow-y:auto}.sidebar nav a{min-height:44px;padding:9px 10px;font-size:13px}.sidebar nav a:first-child{background:transparent;border-color:transparent;color:var(--ink)}.sidebar nav a[aria-current="location"]{background:#3b2d17;color:#ffd078;border-color:#9b742e}.sidebar .heartbeat-panel{display:none}.sidebar.menu-enhanced .mobile-menu-toggle{display:inline-flex;align-items:center;justify-content:center;gap:7px;padding:8px 12px;min-height:44px;border:1px solid #6b5634;border-radius:8px;background:#25231f;color:var(--ink);font:600 14px system-ui;cursor:pointer}.sidebar.menu-enhanced:not(.menu-open) nav{display:none}.mobile-menu-toggle:focus-visible{outline:2px solid var(--gold);outline-offset:2px}.head{display:block}.head h1{font-size:25px}.header-meta{justify-content:flex-start;margin-top:10px}.header-updated{font-size:12px}.grid,.platform-layout,.si-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.chart-grid,.ops-grid,.analysis-grid{grid-template-columns:1fr}.chart-card,.platform-card,.card{min-width:0}.table-scroll{max-height:none;overflow-x:auto}.table-scroll table{min-width:760px}.download{min-height:44px;display:inline-flex;align-items:center}.si-controls{gap:8px}.si-controls label{flex:1;min-width:125px}.si-controls select{min-height:40px;max-width:100%;font-size:14px}.platform-grid{grid-template-columns:1fr}.platform-grid div{display:grid}.platform-grid strong{font-size:18px}.platform-foot small{overflow-wrap:anywhere}.schedule-list li{grid-template-columns:minmax(82px,1fr) minmax(0,1.5fr) auto}.si-breakdown>div{grid-template-columns:minmax(80px,110px) minmax(0,1fr) 52px}.si-breakdown>div>span{overflow-wrap:anywhere}.status-note,.note{font-size:12px}.report-bar{margin:8px 0}.report-bar p{margin-bottom:4px;overflow-wrap:anywhere}}
@media(max-width:520px){main{padding:12px 12px 28px}.sidebar{padding:8px 12px}.grid{gap:7px}.platform-layout{gap:8px}.platform-card{padding:10px}.platform-head h3{font-size:14px}.platform-grid span{font-size:11px}.platform-icon{width:22px;height:22px}.traffic-grid{grid-template-columns:1fr}.card-label{font-size:12px}.card-value{font-size:23px}.si-grid b{font-size:20px}.si-grid>div{padding:8px}.header-chip{font-size:11px}.head .muted{line-height:1.45}.chart-card table td:first-child,.chart-card table th:first-child{position:sticky;left:0;background:#1d2023;z-index:2}#performance table td:first-child,#performance table th:first-child{position:sticky;left:0;background:#1d2023;z-index:2}#performance table th:first-child{z-index:3}}
@media(max-width:355px){.platform-layout{grid-template-columns:1fr}.sidebar nav{grid-template-columns:1fr}.sidebar .brand-logo{width:140px}}
/* Version 2.4: compact reporting and configurable section visibility. */
.chart-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.traffic-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.report-display{min-width:0}.report-display>label{display:inline-block;padding:8px 6px;font-size:13px;color:var(--gold);cursor:pointer}.report-display>input{accent-color:#e7b754}.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(4),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(5),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(7),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(8),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(9),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(12),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(13),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(14),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(16),.report-display:not(:has(#report-full:checked)) table :is(th,td):nth-child(17){display:none}.report-display:not(:has(#report-full:checked)) table{min-width:760px}.report-display table{width:100%}.system-summary{padding:8px 0;border-bottom:1px solid #ffffff15}.system-summary p{margin:4px 0}.health-side{min-width:0;overflow-wrap:anywhere}.health-side small{display:block}.collection-good{color:#70dc9a}.collection-warn{color:#efbc69}[hidden]{display:none!important}.measurement summary,.diagnostic-fold summary{cursor:pointer}.analysis-grid{margin-top:10px}
@media(max-width:720px){.chart-grid,.traffic-grid{grid-template-columns:1fr}.health-row{gap:8px}.health-side{max-width:68%}}
.audience-tile{padding:9px 0 10px;margin-bottom:4px;border-bottom:1px solid #ffffff18}.audience-top{display:flex;align-items:center;justify-content:space-between;gap:5px}.audience-top span{font-size:12px;color:#c2c5cc}.audience-top strong{color:#efb549;font-size:22px;line-height:1.2;font-variant-numeric:tabular-nums}.audience-tile small{display:block;font-size:10px;color:#b2b6be;margin-top:4px;overflow-wrap:anywhere}
.view-settings{margin:16px 0;padding:12px 16px;background:var(--panel2);border:1px solid var(--stroke);border-radius:12px}.view-settings summary{font-weight:700;color:var(--gold);cursor:pointer}.view-settings p{margin:8px 0}.view-options{display:grid;grid-template-columns:repeat(auto-fit,minmax(215px,1fr));gap:8px 18px;margin:10px 0}.view-switch{display:flex;align-items:center;gap:9px;cursor:pointer;font-size:12px}.view-switch input{appearance:none;position:relative;flex:0 0 34px;width:34px;height:20px;border:1px solid #626268;border-radius:20px;background:#36383e;cursor:pointer;margin:0}.view-switch input:before{content:"";position:absolute;left:2px;top:2px;width:14px;height:14px;background:#c8cbd0;border-radius:50%;transition:transform .15s}.view-switch input:checked{background:#967026;border-color:var(--gold)}.view-switch input:checked:before{background:#fff1c3;transform:translateX(14px)}.view-switch input:focus-visible,#view-reset:focus-visible{outline:2px solid var(--gold);outline-offset:3px}#view-reset{border:1px solid var(--stroke);background:#25231f;color:var(--gold);padding:6px 12px;border-radius:7px;cursor:pointer} [data-view-hidden="true"],body[data-hide-unavailable="true"] [data-view-empty="true"]{display:none!important}.sidebar nav a[hidden]{display:none!important}@media(prefers-reduced-motion:reduce){.view-switch input:before{transition:none}}
#link-coverage .section-head{margin:0 0 12px;flex-wrap:wrap;gap:6px}
#link-coverage h3{margin:0}
#link-period{font-size:12px;color:var(--gold)}
#link-coverage .link-platforms{grid-template-columns:repeat(auto-fit,minmax(min(100%,155px),1fr))}
.link-platforms small+small{margin-top:5px}
.link-platforms [hidden]{display:none!important}
 .link-platforms b[data-missing="true"]{color:var(--muted);font-size:24px}
#link-breakdowns{margin-top:12px}
#link-breakdowns summary{cursor:pointer;color:var(--gold);font-size:13px;margin-bottom:10px}
</style></head><body><div class="shell"><aside class="sidebar"><a href="#overview" aria-label="CoinoSwap dashboard"><img class="brand-logo" src="assets/coinoswap-logo.png" alt="CoinoSwap — by Coinoisseurs" width="2048" height="558"></a><button type="button" id="mobile-menu-toggle" class="mobile-menu-toggle" aria-controls="dashboard-navigation" aria-expanded="false"><span aria-hidden="true">☰</span><span id="mobile-menu-label">Menu</span></button><nav id="dashboard-navigation" aria-label="Dashboard navigation"><a href="#overview"><span class="nav-icon">▦</span>Dashboard</a><a href="#publishing"><span class="nav-icon">➤</span>Publishing</a><a href="#channels"><span class="nav-icon">▥</span>Platform Insights</a><a href="#social-insights"><span class="nav-icon">◉</span>Period Insights</a><a href="#x-account-insights"><span class="nav-icon">𝕏</span>X Account Insights</a><a href="#traffic"><span class="nav-icon">↗</span>Outbound traffic</a><a href="#performance"><span class="nav-icon">▤</span>Reports</a><a href="#health"><span class="nav-icon">✓</span>System health</a></nav><div class="side-foot heartbeat-panel"><strong>System heartbeat</strong><span id="hb-status" data-build-at="__ASOF__" role="status">Waiting for lightweight data feed</span><br><small>Last export: <span id="hb-updated">Not checked</span></small></div></aside><main id="overview">
<div class="head"><div><div class="eyebrow">PERFORMANCE INTELLIGENCE</div><h1>Social Publishing Analytics</h1>
<p class="muted header-updated">Feed updated: <time id="header-updated">Awaiting feed</time></p></div><div class="header-meta"><span id="header-heartbeat" class="header-chip header-heartbeat pending" role="status" title="Lightweight dashboard feed status"><span class="heartbeat-dot" aria-hidden="true"></span><span id="header-heartbeat-label">Checking heartbeat</span></span><span class="header-chip" id="header-collection" role="status">Collection not checked</span><span class="header-chip header-date"><time id="header-today" datetime="__TODAY_ISO__">__TODAY__</time></span><span class="header-chip header-version">Version 2.4</span></div></div>
<details id="dashboard-view-settings" class="view-settings"><summary>Dashboard layout</summary><p class="note">Choose visible sections. Changes affect this browser only, not collection or publishing.</p><div class="view-options"><label class="view-switch"><input type="checkbox" role="switch" id="view-hide-unavailable" checked><span>Hide unavailable metrics</span></label><label class="view-switch" data-view-control="publishing"><input type="checkbox" role="switch" data-view-toggle="publishing" checked><span>Publishing schedule</span></label><label class="view-switch" data-view-control="channels"><input type="checkbox" role="switch" data-view-toggle="channels" checked><span>Platform insights</span></label><label class="view-switch" data-view-control="social-insights"><input type="checkbox" role="switch" data-view-toggle="social-insights" checked><span>Period insights</span></label><label class="view-switch" data-view-control="x-account-insights"><input type="checkbox" role="switch" data-view-toggle="x-account-insights" checked><span>X account insights</span></label><label class="view-switch" data-view-control="traffic"><input type="checkbox" role="switch" data-view-toggle="traffic" checked><span>Outbound traffic</span></label><label class="view-switch" data-view-control="private-x-clicks"><input type="checkbox" role="switch" data-view-toggle="private-x-clicks" checked><span>Private X clicks</span></label><label class="view-switch" data-view-control="tracked-clicks"><input type="checkbox" role="switch" data-view-toggle="tracked-clicks" checked><span>Independent redirect tracking</span></label><label class="view-switch" data-view-control="performance"><input type="checkbox" role="switch" data-view-toggle="performance" checked><span>Publication reports</span></label><label class="view-switch" data-view-control="charts"><input type="checkbox" role="switch" data-view-toggle="charts" checked><span>Distribution charts</span></label><label class="view-switch" data-view-control="provider-totals"><input type="checkbox" role="switch" data-view-toggle="provider-totals" checked><span>Buffer provider totals</span></label><label class="view-switch" data-view-control="diagnostics"><input type="checkbox" role="switch" data-view-toggle="diagnostics" checked><span>Detailed diagnostics</span></label></div><button id="view-reset" type="button">Reset layout</button></details><div class="section-head"><div><div class="eyebrow">OVERVIEW</div><h2>Publishing at a glance</h2></div></div><div class="grid">__OPERATIONS__</div><div class="chart-grid" data-view-group="charts">__CHARTS__</div>
<section id="publishing" data-view-group="publishing"><div class="section-head"><div><div class="eyebrow">OPERATIONS</div><h2>Publishing schedule &amp; health</h2></div></div><div class="ops-grid"><article class="chart-card"><h3>Next planned publishing slots</h3>__UPCOMING__<p class="note">Projection from configured recurring slots, not a live Buffer queue. Why Swap depends on approved assets and queue eligibility. Telegram campaigns use an independent schedule. Pauses and availability may change.</p></article><article class="chart-card"><h3>Publishing health today</h3>__DELIVERY__</article></div></section>
<section id="channels" data-view-group="channels"><div class="section-head"><div><div class="eyebrow">CHANNELS</div><h2>Platform performance</h2></div></div><div class="platform-layout">__PLATFORMS__</div></section>
<section id="social-insights" data-view-group="social-insights" data-posts="__INSIGHT_ROWS__"><div class="section-head"><div><div class="eyebrow">AUDIENCE &amp; CONTENT</div><h2>Social Insights</h2></div><p id="si-period-label" class="muted">Awaiting verified feed</p></div><div class="chart-card"><div class="si-controls"><label>Period <select id="si-period"><optgroup label="Rolling periods"><option value="1">Today</option><option value="yesterday">Yesterday</option><option value="7">Last 7 days</option><option value="14">Last 14 days</option><option value="30" selected>Last 30 days</option><option value="60">Last 60 days</option><option value="90">Last 90 days</option><option value="180">Last 180 days</option><option value="365">Last 365 days</option></optgroup><optgroup label="Calendar periods"><option value="wtd">Week to date</option><option value="mtd">Month to date</option><option value="last-month">Last month</option><option value="qtd">Quarter to date</option><option value="last-quarter">Last quarter</option><option value="ytd">Year to date</option><option value="last-year">Last year</option></optgroup><optgroup label="Other"><option value="all">All available history</option><option value="custom">Custom date range</option></optgroup></select></label><label>Channel <select id="si-channel"><option value="all">All channels</option><option value="facebook">Facebook</option><option value="instagram">Instagram</option><option value="telegram">Telegram</option><option value="linkedin">LinkedIn</option><option value="x">X</option></select></label><div id="si-custom" class="si-custom" hidden><label>From <input id="si-from" type="date" min="2000-01-01"></label><label>To <input id="si-to" type="date" min="2000-01-01"></label><button id="si-apply" type="button">Apply</button></div></div><p id="si-range-error" class="note" role="alert" hidden></p><div class="si-grid"><div><span>Verified posts</span><b id="si-posts">N/A</b><small id="si-posts-note">Awaiting data</small></div><div><span>Reactions / likes</span><b id="si-reactions">N/A</b><small id="si-reactions-note"></small></div><div><span>Comments</span><b id="si-comments">N/A</b><small id="si-comments-note"></small></div><div><span id="si-exposure-label">Views / impressions</span><b id="si-impressions">N/A</b><small id="si-impressions-note"></small></div><div><span>Engagement rate</span><b id="si-engagement">N/A</b><small id="si-engagement-note">Requires comparable metrics</small></div></div><p class="note">Publication-date cohorts, using latest measured lifetime post totals; not engagement occurring during the selected period. Coverage is limited to verified stored posts; older dates may have no records. Exposure totals are separated by metric type, not added together. Missing values remain N/A.</p></div></section><section id="x-account-insights" data-view-group="x-account-insights"><div class="section-head"><div><div class="eyebrow">DIRECT X API · PUBLIC ACCOUNT DATA</div><h2>X Account Insights</h2></div><p class="muted" id="xa-status">Awaiting account data</p></div><div class="chart-card"><div class="si-grid"><div hidden><span>Total followers</span><b id="xa-followers">N/A</b><small id="xa-followers-note">Daily official snapshot</small></div><div><span>Follower change</span><b id="xa-growth">N/A</b><small id="xa-growth-note">Requires two daily observations</small></div><div><span>Following</span><b id="xa-following">N/A</b><small>Current public account count</small></div><div><span>All-time posts</span><b id="xa-post-count">N/A</b><small>Official profile total, not campaign receipts</small></div><div><span>Measured post sample</span><b id="xa-sample">N/A</b><small id="xa-sample-note">Recent and imported history</small></div><div><span>Public interaction rate</span><b id="xa-engagement">N/A</b><small id="xa-engagement-note">Measured sample · not account-wide rate</small></div></div><h3>Follower history</h3><div id="xa-follower-trend" class="si-breakdown">Awaiting daily snapshots</div><h3 style="margin-top:20px">Impressions by publication cohort</h3><div id="xa-periods" class="si-breakdown">Awaiting verified feed</div><h3 style="margin-top:20px">Impressions by campaign</h3><div id="xa-campaigns" class="si-breakdown">Awaiting measured posts</div><h3 style="margin-top:20px">Top measured X posts</h3><div class="table-scroll"><table><thead><tr><th>Published</th><th>Campaign</th><th>Impressions</th><th>Likes</th><th>Reposts</th><th>Replies</th><th>Post</th></tr></thead><tbody id="xa-top"><tr><td colspan="7">Awaiting post metrics</td></tr></tbody></table></div><p class="note" id="xa-history-note" style="margin-top:14px">History is sampled within the API budget; totals are lifetime metrics on posts published in each selected date range, not all account impressions occurring during the period. No historic daily follower counts, profile visits or site clicks inferred.</p></div></section><section id="traffic" data-view-group="traffic"><div class="section-head"><div><div class="eyebrow">POST LINK PERFORMANCE</div><h2>Outbound link clicks</h2></div></div><article class="chart-card" id="link-coverage">
<div class="section-head"><h3>Link clicks by platform</h3><a href="#social-insights" id="link-period">Period Insights filters</a></div>
<div id="si-link-platforms" class="si-grid link-platforms">
<div id="link-facebook"><span>Facebook</span><b id="link-facebook-value">N/A</b><small id="link-facebook-note">Checking post measurements</small><small id="link-facebook-source"></small></div>
<!--PRIVATE_X_SUMMARY-->
<div id="link-instagram"><span>Instagram</span><b id="link-instagram-value">N/A</b><small id="link-instagram-note">Checking post measurements</small><small id="link-instagram-source"></small></div>
<div id="link-linkedin"><span>LinkedIn</span><b id="link-linkedin-value">N/A</b><small id="link-linkedin-note">Checking post measurements</small><small id="link-linkedin-source"></small></div>
<div id="link-telegram"><span>Telegram</span><b id="link-telegram-value">N/A</b><small id="link-telegram-note">Checking post measurements</small><small id="link-telegram-source"></small></div>
</div>
<p class="note">Counts cover measured posts published in the selected period. A zero means a reported count of zero for measured posts only, not the unmeasured remainder. N/A means no usable count, not zero. Clicks do not establish a website visit.</p>
<div id="native-link-details" data-view-empty="true">
<details id="link-breakdowns" hidden><summary>Link click breakdowns</summary>
<div class="traffic-grid" id="native-link-metrics" data-view-empty="true"><div class="card"><div class="card-label">Native post link clicks · excluding X</div><div class="card-value" id="si-link-clicks">N/A</div><div class="note" id="si-link-clicks-note"></div></div><div class="card"><div class="card-label">Post link CTR · excluding X</div><div class="card-value" id="si-ctr">N/A</div><div class="note" id="si-ctr-note"></div></div></div>
<h3>Reported link clicks by post type</h3><div id="si-link-series" class="si-breakdown">Awaiting verified feed</div>
<p class="note">Breakdowns use non-X platform link counts. Both counts and denominators exclude X; its authenticated report is separate. Facebook requires one verified CoinoSwap destination. CTR requires matching impressions, not views. Generic clicks and profile taps are excluded.</p></details></div>
</article></section>
<section id="insights" data-view-group="diagnostics"><details class="diagnostic-fold"><summary>Facebook post-view breakdown & reporting confidence</summary><div class="analysis-grid"><article class="reach-card"><h3>Facebook post views</h3><p class="muted">__REACH_NOTE__</p>__REACH_BARS__</article><article class="quality-card"><h3>Reporting confidence</h3><p>__QUALITY__</p><details><summary>Stored-source diagnostics</summary><div class="grid summary-legacy" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">__CARDS__</div></details><p><strong>Interpretation:</strong> N/A means a metric has not been measured, not that its value is zero. Coverage is shown alongside every aggregate.</p><p><strong>Freshness:</strong> Summary KPIs and platform totals refresh from the lightweight feed. Publication table and CSV refresh from verified live records when available. Planned schedule and stored-source diagnostics are build snapshots.</p></article></div></details></section>
<section id="health"><div class="section-head"><div><div class="eyebrow">COLLECTION HEALTH</div><h2>System health</h2></div><p class="muted">Feed freshness is independent of platform collection.</p></div><div class="health-panel"><div class="system-summary"><strong id="health-collection">Collection not yet checked</strong><p id="health-publishing" class="note">Publishing receipts awaiting feed</p><p id="health-buffer-usage" class="note">Buffer API usage: awaiting verified quota observation</p><p class="note">Build: __DISPLAY_UPDATED__</p></div><div id="live-source-health"><div class="health-row"><strong>Facebook</strong><div class="health-side"><span class="health-label" id="health-facebook">Not checked</span><small id="hb-facebook">Awaiting feed</small></div></div><div class="health-row"><strong>Instagram</strong><div class="health-side"><span class="health-label" id="health-instagram">Not checked</span><small id="hb-instagram">Awaiting feed</small></div></div><div class="health-row"><strong>Telegram</strong><div class="health-side"><span class="health-label" id="health-telegram">Not checked</span><small id="hb-telegram">Awaiting feed</small></div></div><div class="health-row"><strong>LinkedIn</strong><div class="health-side"><span class="health-label" id="health-linkedin">Not checked</span><small id="hb-linkedin">Awaiting feed</small></div></div><div class="health-row"><strong>X</strong><div class="health-side"><span class="health-label" id="health-x">Not checked</span><small id="hb-x">Awaiting feed</small></div></div></div><details class="diagnostic-fold" data-view-group="diagnostics"><summary>Stored-source diagnostics</summary>__HEALTH__<div class="tracking-stats"><span>Tracked last 7 days: __WEEK__</span><span>Tracked last 30 days: __MONTH__</span><span>Only verified source records counted</span></div></details></div></section>
<section id="performance" data-view-group="performance"><div class="section-head"><div><div class="eyebrow">POSTS</div><h2>Publication performance</h2></div><p class="muted">Latest 10 verified posts · CSV includes all records</p></div><details class="report-bar diagnostic-fold"><summary>Collection timestamps</summary><p id="live-collection-times" class="muted">Build snapshot (awaiting live feed) · Facebook latest metrics: __FB_SYNC__ · Instagram latest metrics: __IG_SYNC__ · Telegram latest metrics: __TG_SYNC__ · LinkedIn latest metrics: __LI_SYNC__ · X latest metrics: __X_SYNC__</p></details>

<div class="report-display"><input id="report-full" type="checkbox"><label for="report-full">Show detailed metrics</label><div class="table-scroll" role="region" aria-label="Verified publication performance table" tabindex="0"><table><thead><tr>
<th>Platform</th><th>Post name</th><th>Published SAST</th><th>Scheduled SAST</th>
<th title="Facebook: unique media viewers. Instagram, LinkedIn and X: reach where supported. Telegram: unavailable. These are separate provider metrics.">Unique audience</th><th>Views / impressions</th><th class="raw-metric">Views</th><th class="raw-metric">Impressions</th><th>Interactions</th><th>Likes / reactions</th><th>Comments</th><th>Shares</th><th>Saves</th><th>Reposts</th><th>Post link clicks</th><th>Age</th><th>Metrics sync</th><th>Source</th>
</tr></thead><tbody id="live-publication-rows">__ROWS__</tbody></table></div></div><p class="status-note">Unique audience = Facebook unique viewers / Instagram, LinkedIn and X reach where supported. Telegram views are approximate and include forwarded copies; unique audience is unavailable. The combined column uses each platform’s primary exposure metric, with its original unit. Detailed mode retains both raw metrics. Views and impressions are distinct provider measurements. Pending means a new post awaits its first measurement; Unavailable means an older post has no usable primary count. Post link clicks exclude generic post interactions and do not represent verified website arrivals. N/A means unavailable, not zero. * Facebook returned zero Unique viewers despite nonzero Views; this is an audience-reporting discrepancy. Off-slot posts are labeled.</p></section>
<section id="methodology" data-view-group="diagnostics"><div class="section-head"><div><div class="eyebrow">TRANSPARENCY</div><h2>Measurement status</h2></div></div><details class="measurement"><summary>Metric definitions and source limitations</summary><p>Facebook receives read-only Graph snapshots from verified publication receipts.
Facebook Unique viewers uses post_total_media_view_unique; Views uses post_media_view. The old Facebook reach metric is deprecated and is not substituted with total views.
Instagram uses Buffer automatic delivery receipts and read-only metrics; stored historical feed-post snapshots remain visible. LinkedIn uses verified Buffer company-page receipts and read-only post metrics, with impressions, reach, reactions, comments, reposts and clicks kept distinct. Buffer collection runs approximately every four hours; provider observations can lag by 24–48 hours. Buffer zero-filled values cannot distinguish unreported measurements, so ambiguous zeros stay N/A. Telegram tracks verified publication receipts and public post view counters. Telegram reach, unique viewers, interactions and comments are unavailable from this source. X uses verified Buffer publishing receipts and official X API public post metrics for recent posts. Daily public profile counts and budget-limited historical posts are reported separately from publishing receipts. New X measurements come only from the official X API. Archived Buffer measurements are retained as historical records; Buffer is used for delivery verification, not routine X metrics polling. Historical cohorts use measured lifetime post counts, not day-by-day account impression totals. Website UTM sessions and backend-verified completed swaps
are not connected. First-party incoming traffic tracking is deferred. Unmeasured counts are never treated as zero.
Only posts aged 24+ hours are eligible for mature-post comparisons. Off-slot/manual posts are excluded
from randomized-slot rankings.</p></details></section>
<footer>Source: CoinoSwap official GitHub + Meta Graph API + Buffer API + archived historical snapshots + Telegram public post counters. No social posts can be created from this dashboard.</footer>
</main></div></body></html>"""
    return (template.replace("__ASOF__",_esc(now.isoformat(timespec="minutes")))
        .replace("__INSIGHT_ROWS__",_esc(json.dumps([dict(platform=p["platform"],provider_post_id=p.get("provider_post_id"),public_url=p.get("public_url"),post_name=post_name(p),slot_label=_slot_label(p),date_sast=p["date_sast"],published_at_sast=_timestamp(p).isoformat(),campaign_key=campaign_key(p),provider=p.get("provider"),mode=p.get("mode"),status=p.get("status"),metric_status=p.get("metric_status"),fetched_at_sast=p.get("fetched_at_sast"),metrics_source=p.get("metrics_source"),metrics={k:p["metrics"].get(k) for k in FIELDS},collected_at_sast=p.get("collected_at_sast"),impressions=p.get("impressions"),reposts=p.get("reposts"),clicks=p.get("clicks"),quotes=p.get("quotes"),native_post_id=p.get("native_post_id")) for p in posts],separators=(",",":"))))
        .replace("__DISPLAY_UPDATED__",_esc(f"{now.day} {now:%b %Y} · {now:%H:%M} SAST"))
        .replace("__TODAY_ISO__",now.date().isoformat()).replace("__TODAY__",_esc(f"{now.day} {now:%b %Y}"))
        .replace("__SUNRISE__",sunrise_background()).replace("__OPERATIONS__",operations_cards)
        .replace("__CHARTS__",charts).replace("__UPCOMING__",schedule_html).replace("__DELIVERY__",delivery_html)
        .replace("__CARDS__",cards).replace("__ROWS__",table_html)
        .replace("__FB_SYNC__",_esc(fb_sync)).replace("__IG_SYNC__",_esc(ig_sync))
        .replace("__TG_SYNC__",_esc(tg_sync)).replace("__LI_SYNC__",_esc(li_sync)).replace("__X_SYNC__",_esc(x_sync)).replace("__PLATFORMS__",platform_cards).replace("__REACH_BARS__",reach_bars)
        .replace("__REACH_NOTE__",_esc(chart_note)).replace("__QUALITY__",_esc(data_quality))
        .replace("__HEALTH__",health_html).replace("__WEEK__",str(week_count))
        .replace("__MONTH__",str(month_count)))

def build(*, receipts=FACEBOOK_RECEIPTS, snapshots=SNAPSHOTS, output=OUTPUT,
          now=None) -> dict:
    now=now or datetime.now(SAST)
    posts=load_posts(facebook_receipts=Path(receipts), snapshots=Path(snapshots))
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(render(posts=posts,now=now,delivery_states=load_delivery_states(Path(receipts).parent.parent)),encoding="utf-8")
    copy_logo(output.parent)
    return {"status":"BUILT","verified_posts":len(posts),"facebook_posts":sum(x["platform"]=="facebook" for x in posts),
            "instagram_posts":sum(x["platform"]=="instagram" for x in posts),
            "telegram_posts":sum(x["platform"]=="telegram" for x in posts),
            "linkedin_posts":sum(x["platform"]=="linkedin" for x in posts),
            "x_posts":sum(x["platform"]=="x" for x in posts),
            "output":str(output)}

if __name__=="__main__":
    p=argparse.ArgumentParser(description="Build read-only CoinoSwap dashboard")
    p.add_argument("--output",default=str(OUTPUT))
    a=p.parse_args()
    print(json.dumps(build(output=a.output),sort_keys=True))
